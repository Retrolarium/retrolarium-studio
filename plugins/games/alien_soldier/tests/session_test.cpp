// Alien Soldier against a prepared project: every document of every view
// opens in its editor and inspects, the stages and screens draw, every text
// record reads back to the same glyphs through the editor's text, and every
// song and effect has notes on some channel; map sizes are the kit's, the
// metatiles of objects go into pieces whole, a map edit that would not fit
// its slot is refused, and the jointed boss's animations step as the game steps them.
// Reads the project only (the edits are undone).
//   alien_soldier_session_test <Alien Soldier project .rlj>

#include "alien_soldier/data/bosses.hpp"
#include "alien_soldier/data/lzss.hpp"
#include "alien_soldier/data/scene.hpp"
#include "alien_soldier/data/sprites.hpp"
#include "alien_soldier/plugin/map_edits.hpp"
#include "alien_soldier/plugin/session.hpp"
#include "sdk/editor_model.hpp"
#include "sdk/game_names.hpp"
#include "sdk/project_file.hpp"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QElapsedTimer>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonArray>
#include <QImage>
#include <QSet>
#include <QTemporaryDir>
#include <QUndoStack>

#include <algorithm>
#include <iostream>
#include <optional>
#include <stdexcept>

using namespace rl;
using namespace rl::alien_soldier;

namespace {

void expect(bool condition, const QString& message) {
    if (!condition) throw std::runtime_error(message.toStdString());
}

// More than one colour: the scene drew something.
bool drawn(const QImage& image) {
    QSet<QRgb> colours;
    for (int y = 0; y < image.height(); y += 4) {
        for (int x = 0; x < image.width(); x += 4) {
            colours.insert(image.pixel(x, y));
            if (colours.size() > 1) return true;
        }
    }
    return false;
}

// Small or solid-colour parts still count as visible hit areas. The scene
// smoke check above samples every fourth pixel and is unsuitable for these.
bool hasPixels(const QImage& image) {
    for (int y = 0; y < image.height(); ++y)
        for (int x = 0; x < image.width(); ++x)
            if (qAlpha(image.pixel(x, y))) return true;
    return false;
}

QJsonObject referenceFacts(const QString& project, const QString& explicitPath) {
    QString path = explicitPath;
    if (path.isEmpty()) {
        QDir directory = QFileInfo(project).absoluteDir();
        do {
            const QString candidate = directory.filePath(QStringLiteral("tests/fixtures/retrolarium.json"));
            if (QFileInfo(candidate).isFile()) {
                path = candidate;
                break;
            }
        } while (directory.cdUp());
    }
    QFile file(path);
    expect(file.open(QIODevice::ReadOnly), QStringLiteral("Cannot open independent test references: %1").arg(path));
    QJsonParseError error;
    const QJsonObject document = QJsonDocument::fromJson(file.readAll(), &error).object();
    expect(
        error.error == QJsonParseError::NoError &&
            document.value(QStringLiteral("schema")).toString() == QLatin1String("alien-soldier.retrolarium-tests") &&
            document.value(QStringLiteral("schema_version")).toInt() == 1 &&
            document.value(QStringLiteral("studio")).isObject(),
        QStringLiteral("Invalid independent test references: %1").arg(path));
    return document.value(QStringLiteral("studio")).toObject();
}

QVector<int> referenceInts(const QJsonValue& value) {
    expect(value.isArray(), QStringLiteral("An integer reference list is required"));
    QVector<int> result;
    for (const QJsonValue& item : value.toArray()) {
        expect(item.isDouble(), QStringLiteral("A reference list contains a non-number"));
        result.append(item.toInt());
    }
    return result;
}

// Deterministic bytes with little to match, as the kit's codec tests make.
QByteArray noise(int length) {
    QByteArray out;
    quint32 value = 1;
    for (int index = 0; index < length; ++index) {
        value = (value * 1103515245u + 12345u) & 0x7FFFFFFF;
        out.append(char((value >> 16) & 0xFF));
    }
    return out;
}

// No game input: two independent stages backed by different cells of a
// single map payload and different records of a single levels document.
void scopedRevert() {
    QTemporaryDir root;
    expect(root.isValid(), QStringLiteral("temporary snapshot"));
    const auto write = [](const QString& path, const QByteArray& data) {
        QFile file(path);
        expect(QDir().mkpath(QFileInfo(path).absolutePath()) && file.open(QIODevice::WriteOnly) &&
                   file.write(data) == data.size(),
               path);
    };
    const QDir folder(root.filePath(QStringLiteral("alien-soldier-source")));
    const QString path = root.filePath(QStringLiteral("project.rlj"));
    write(path, "[project]\nname = \"Test\"\n");
    write(folder.filePath(QStringLiteral("retrolarium-source-snapshot.json")), R"({"revision":"test"})");
    for (int i = 0; i < kDocCount; ++i) {
        const auto which = static_cast<Doc>(i);
        QByteArray data = "{}";
        if (which == Doc::Levels) {
            data = R"({"records":[{"label":"A","player_x":1,"spawn_list":"shared"},
                                    {"label":"B","player_x":2,"spawn_list":"shared"},
                                    {"label":"C","spawn_list":"local"}],
                         "handlers":{"$4":"Example"},
                         "spawn_lists":[{"label":"shared","placements":[]},
                                        {"label":"local","placements":[
                                            {"x":49,"y":161,"type":5,"parameter":7,"slot_first":50720,"slot_limit":50816}
                                        ]}]})";
        } else if (which == Doc::Maps) {
            data = R"({"payloads":[{"label":"map","values":[1,1]}, {"label":"fight","values":[3,4]}]})";
        } else if (which == Doc::Stages) {
            data = R"({"block_sets":[{"id":"test","stages":[0,1,2]}],"scenes":[
                {"record":"A","area":{"x":0,"width":256,"height":224},
                 "planes":[{"coarse":4294901760},null],"map_writes":[{"source":"map","ram":4294901760}]},
                {"record":"B","area":{"x":256,"width":256,"height":224},
                 "arenas":[{"x":0,"y":0,"width":256,"height":224,"map_writes":[{"source":"fight","ram":4294901760}]}],
                 "planes":[{"coarse":4294901760},null],"map_writes":[{"source":"map","ram":4294901760}]},
                {"record":"C","area":{"x":0,"width":256,"height":224}}
            ]})";
        } else if (which == Doc::Demos) {
            data = R"({"demos":[{"steps":[{"frames":1}]},{"steps":[{"frames":2}]}]})";
        }
        write(folder.filePath(documentPath(which)), data);
        write(root.filePath(QStringLiteral("original/") + documentPath(which)), data);
    }
    QString error;
    const auto project = sdk::ProjectFile::load(path, &error);
    expect(project.isValid(), error);
    auto session = AlienSoldierSession::open(project, &error);
    expect(session != nullptr, error);
    {
        const auto digest = [](const QString& fileName) {
            QFile file(fileName);
            expect(file.open(QIODevice::ReadOnly), fileName);
            return QString::fromLatin1(QCryptographicHash::hash(file.readAll(), QCryptographicHash::Sha256).toHex());
        };
        QJsonArray inputs;
        for (int i = 0; i < kDocCount; ++i) {
            const auto doc = static_cast<Doc>(i);
            if (!isEditable(doc)) continue;
            const QString file = folder.filePath(documentPath(doc));
            inputs.append(QJsonObject{{"path", QDir(root.path()).relativeFilePath(file)}, {"sha256", digest(file)}});
        }
        const QString record = folder.filePath(QStringLiteral("retrolarium-source-snapshot.json"));
        const QString artifact = root.filePath(QStringLiteral("build/test.bin"));
        write(artifact, "built");
        QJsonObject report{{"schema", "retrolarium.studio-build-result"},
                           {"status", "built"},
                           {"project", QJsonObject{{"sha256", digest(path)}}},
                           {"snapshot_sha256", digest(record)},
                           {"documents", inputs},
                           {"artifact", QJsonObject{{"path", "build/test.bin"}, {"sha256", digest(artifact)}}}};
        const QString result = root.filePath(QStringLiteral("build/studio-build-result.json"));
        write(result, QJsonDocument(report).toJson());
        expect(session->buildIsCurrent(), QStringLiteral("reuse the complete build"));
        write(record, R"({"revision":"test","generation":2})");
        expect(!session->buildIsCurrent(), QStringLiteral("refresh after a source-only update"));
        report["snapshot_sha256"] = digest(record);
        inputs.removeLast();
        report["documents"] = inputs;
        write(result, QJsonDocument(report).toJson());
        expect(!session->buildIsCurrent(), QStringLiteral("a new document needs a rebuild"));
    }
    const QString levels = QStringLiteral("levels"), first = QStringLiteral("stage-01");
    const auto original = session->doc(Doc::Levels);
    const auto second = QStringLiteral("stage-02");
    const auto third = QStringLiteral("stage-03");
    {
        auto a = session->openEditor(levels, first), b = session->openEditor(levels, second);
        auto c = session->openEditor(levels, third), all = session->openEditor(levels, QStringLiteral("set-1"));
        auto* map = qobject_cast<sdk::TileMapModel*>(a.get());
        auto* other = qobject_cast<sdk::TileMapModel*>(b.get());
        auto* local = qobject_cast<sdk::TileMapModel*>(c.get());
        auto* whole = qobject_cast<sdk::TileMapModel*>(all.get());
        expect(map && other && local && whole, QStringLiteral("placement editors"));
        const auto library = map->inspect().library;
        expect(library.items.size() == 1 && !library.filterPlaceholder.isEmpty(), QStringLiteral("searchable library"));
        const auto id = library.items.first().id;
        map->setCurrentLibraryItem(id);
        expect(map->currentLibraryItem() == id && !map->placeObject(QStringLiteral("unknown"), {1, 1}, &error) &&
                   !map->placeObject(id, {-1, 1}, &error) && !whole->placeObject(id, {1, 1}, &error) &&
                   !map->removeObject(QStringLiteral("p2.0"), &error) && !session->undoStack()->index(),
               QStringLiteral("invalid template, cell, overlap or foreign stage changed the document"));
        expect(map->placeObject(id, {1, 2}, &error) && map->objects().size() == 1 && other->objects().isEmpty() &&
                   whole->objects().size() == 2 && session->undoStack()->index() == 1,
               QStringLiteral("place in just one shared stage"));
        const auto placed = session->doc(Doc::Levels);
        const auto rows = [](const QJsonObject& doc) {
            return doc.value(QStringLiteral("records"))
                .toArray()
                .at(0)
                .toObject()
                .value(QStringLiteral("placements"))
                .toArray();
        };
        auto expected = original.value(QStringLiteral("spawn_lists"))
                            .toArray()
                            .at(1)
                            .toObject()
                            .value(QStringLiteral("placements"))
                            .toArray()
                            .at(0)
                            .toObject();
        expected.insert(QStringLiteral("x"), 16);
        expected.insert(QStringLiteral("y"), 152);
        expect(rows(placed).at(0).toObject() == expected && map->actions().size() == 1 &&
                   map->actions().first().shortcut == QStringLiteral("Ctrl+D"),
               QStringLiteral("template fields and shortcut"));
        map->triggerAction(map->actions().first().id);
        expected.insert(QStringLiteral("x"), 24);
        const auto duplicated = session->doc(Doc::Levels);
        expect(rows(duplicated).size() == 2 && rows(duplicated).at(1).toObject() == expected &&
                   session->undoStack()->index() == 2,
               QStringLiteral("duplicate preserves settings"));
        expect(!map->setField(QStringLiteral("x"), 0x7FFF, &error) &&
                   !map->setField(QStringLiteral("slot_limit"), 1, &error) &&
                   !map->removeObject(QStringLiteral("p0.bad"), &error),
               QStringLiteral("invalid placement accepted"));
        expect(map->removeObject(map->selectedObject(), &error) && session->doc(Doc::Levels) == placed &&
                   map->selectedObject().isEmpty(),
               QStringLiteral("remove selected duplicate"));
        session->undoStack()->undo();
        expect(session->doc(Doc::Levels) == duplicated, QStringLiteral("undo deletion"));
        session->undoStack()->redo();
        expect(session->doc(Doc::Levels) == placed, QStringLiteral("redo deletion"));
        expect(map->removeObject(map->objects().first().id, &error) && session->doc(Doc::Levels) == original,
               QStringLiteral("remove private list after its last object"));
        session->undoStack()->undo();
        expect(session->save(&error), error);
    }
    session = AlienSoldierSession::open(project, &error);
    expect(session && session->doc(Doc::Levels) != original, QStringLiteral("saved private list"));
    {
        auto editor = session->openEditor(levels, first);
        auto* map = qobject_cast<sdk::TileMapModel*>(editor.get());
        expect(map && map->objects().size() == 1, QStringLiteral("private list after reopening"));
        expect(session->revert(levels, first, &error) && session->doc(Doc::Levels) == original,
               QStringLiteral("revert restores shared list"));
        auto stage = session->openEditor(levels, third);
        auto* local = qobject_cast<sdk::TileMapModel*>(stage.get());
        const auto placed = local->objects().first();
        local->beginDrag(placed.id);
        expect(!local->dragObject(placed.id, placed.cells.topLeft()), QStringLiteral("keep fractional cell position"));
        expect(local->dragObject(placed.id, placed.cells.topLeft() + QPoint(1, 1)), QStringLiteral("one cell drag"));
        local->endDrag();
        const auto shifted = session->doc(Doc::Levels)
                                 .value(QStringLiteral("spawn_lists"))
                                 .toArray()
                                 .last()
                                 .toObject()
                                 .value(QStringLiteral("placements"))
                                 .toArray()
                                 .first()
                                 .toObject();
        expect(shifted.value(QStringLiteral("x")).toInt() == 57 && shifted.value(QStringLiteral("y")).toInt() == 169,
               QStringLiteral("keep pixel offsets"));
        session->undoStack()->undo();
        const auto id = local->inspect().library.items.first().id;
        expect(local->removeObject(local->objects().first().id, &error) && local->objects().isEmpty() &&
                   local->inspect().library.items.size() == 1,
               QStringLiteral("keep last template"));
        session->undoStack()->undo();
        expect(local->placeObject(id, {1, 2}, &error) && local->selectedObject() == local->objects().first().id,
               QStringLiteral("insert before existing object"));
        const auto beforeDrag = session->doc(Doc::Levels);
        const auto selected = local->selectedObject();
        local->beginDrag(selected);
        expect(!local->dragObject(selected, local->objects().first().cells.topLeft()) &&
                   session->doc(Doc::Levels) == beforeDrag,
               QStringLiteral("no movement inside a cell"));
        expect(local->dragObject(selected, {10, 2}), QStringLiteral("move across another spawn"));
        local->endDrag();
        expect(local->selectedObject() == local->objects().last().id, QStringLiteral("keep moved object selected"));
        session->undoStack()->undo();
        expect(session->doc(Doc::Levels) == beforeDrag && local->selectedObject().isEmpty(),
               QStringLiteral("undo whole move"));
        session->undoStack()->undo();
        expect(session->doc(Doc::Levels) == original, QStringLiteral("undo insertion"));
        local->setCurrentLayer(QStringLiteral("chunks"));
        expect(local->inspect().library.items.isEmpty() && !local->placeObject(id, {0, 0}, &error),
               QStringLiteral("object tools on chunk layer"));
    }
    {
        const QString arena = QStringLiteral("arena-02-1");
        auto editor = session->openEditor(levels, arena);
        auto* view = qobject_cast<sdk::TileMapModel*>(editor.get());
        expect(view && view->cellValue({0, 0}) == 3, QStringLiteral("read the arena map"));
        const auto before = session->doc(Doc::Maps);
        view->beginStroke();
        expect(view->paintCell({0, 0}, 0), QStringLiteral("paint the arena"));
        view->endStroke();
        expect(view->cellValue({0, 0}) == 0 &&
                   session->doc(Doc::Maps).value(QStringLiteral("payloads")).toArray().first() ==
                       before.value(QStringLiteral("payloads")).toArray().first(),
               QStringLiteral("base map retained"));
        expect(session->revert(levels, arena, &error) && session->doc(Doc::Maps) == before,
               QStringLiteral("revert the arena"));
    }
    const auto change = [&](const QString& id) {
        auto editor = session->openEditor(levels, id);
        auto* view = qobject_cast<sdk::TileMapModel*>(editor.get());
        expect(view && view->setField(QStringLiteral("player_x"), 9, &error), QStringLiteral("edit stage"));
        view->beginStroke();
        expect(view->paintCell({0, 0}, 0), QStringLiteral("edit a shared map cell"));
        view->endStroke();
    };
    change(QStringLiteral("stage-02"));
    const auto secondLevel = session->doc(Doc::Levels), secondMap = session->doc(Doc::Maps);
    change(first);
    const auto bothLevels = session->doc(Doc::Levels), bothMaps = session->doc(Doc::Maps);
    expect(secondLevel != bothLevels && secondMap != bothMaps && session->save(&error),
           QStringLiteral("save both stages"));
    expect(session->revert(levels, first, &error) && session->doc(Doc::Levels) == secondLevel &&
               session->doc(Doc::Maps) == secondMap,
           QStringLiteral("restore only stage one"));
    session->undoStack()->undo();
    expect(session->doc(Doc::Levels) == bothLevels && session->doc(Doc::Maps) == bothMaps,
           QStringLiteral("one undo restores the entire edit"));
    session->undoStack()->redo();
    expect(session->save(&error), error);
    session = AlienSoldierSession::open(project, &error);
    expect(session && session->doc(Doc::Levels) == secondLevel && session->doc(Doc::Maps) == secondMap,
           QStringLiteral("stage two retained after reopening"));
    const QString demo = QStringLiteral("demo");
    for (const auto& id : {QStringLiteral("demo-2"), QStringLiteral("demo-1")}) {
        auto editor = session->openEditor(demo, id);
        auto* table = qobject_cast<sdk::TableModel*>(editor.get());
        expect(table && table->setCell(0, 1, QStringLiteral("7"), &error), QStringLiteral("edit demo"));
    }
    const QString demos = QStringLiteral("demos");
    auto expected = session->doc(Doc::Demos).value(demos).toArray();
    expected.replace(0, session->savedDoc(Doc::Demos).value(demos).toArray().at(0));
    expect(session->revert(demo, QStringLiteral("demo-1"), &error) &&
               session->doc(Doc::Demos).value(demos).toArray() == expected,
           QStringLiteral("demo two retained"));

    // Two visits to one rest instruction, then stop. Duration changes the
    // second visit's time but should leave its identity intact.
    session->live(Doc::Sound) = QJsonDocument::fromJson(R"({"payloads":[{"label":"loop","data":"8002F70002FFFAF2",
        "channels":[{"sequence":0}],"instructions":[{"offset":0,"size":2},{"offset":2,"size":5},{"offset":7,"size":1}]}]})")
                                    .object();
    session->touch(Doc::Sound);
    auto sound = session->openEditor(QStringLiteral("sound"), QStringLiteral("loop"));
    auto* roll = qobject_cast<sdk::SequencerModel*>(sound.get());
    expect(roll && roll->notes(0).size() == 2, QStringLiteral("repeat a rest"));
    const QString repeat = roll->notes(0).last().id;
    roll->beginEdit(repeat);
    expect(roll->editNote(repeat, -1, 3) && roll->editNote(repeat, -1, 4) && roll->notes(0).last().length == 4,
           QStringLiteral("resize a repeated rest twice"));
    roll->endEdit();

    session->live(Doc::Text) =
        QJsonDocument::fromJson(R"({"payloads":[{"label":"line","records":[{"roles":"gg","values":[7,8]}]}]})")
            .object();
    session->touch(Doc::Text);
    auto text = session->openEditor(QStringLiteral("text"), QStringLiteral("line"));
    auto* line = qobject_cast<sdk::TableModel*>(text.get());
    expect(line && line->maxLength(0, 1) < 0 && line->setCell(0, 1, QStringLiteral("[$01][$02]"), &error),
           QStringLiteral("accept two glyph escapes"));
    expect(line->cellBudget(0, 2).capacity == 2 && !line->setCell(0, 1, QStringLiteral("[$01][$02][$03]"), &error),
           QStringLiteral("measure encoded glyphs"));
}

}  // namespace

int main(int argc, char** argv) {
    QCoreApplication app(argc, argv);
    if (argc == 1 || (argc == 2 && QByteArray(argv[1]) == "--scoped-revert")) {
        try {
            scopedRevert();
            std::cout << "[OK] scoped revert\n";
            return 0;
        } catch (const std::exception& e) {
            std::cerr << "FAIL: " << e.what() << '\n';
            return 1;
        }
    }
    if (argc != 2 && argc != 3) {
        std::cerr << "usage: alien_soldier_session_test <Alien Soldier project .rlj> [references.json]\n";
        return 2;
    }
    const QString path = QString::fromLocal8Bit(argv[1]);
    if (!QFileInfo::exists(path)) {
        std::cout << "skipped: no prepared Alien Soldier project at " << path.toStdString() << "\n";
        return 77;  // CTest's SKIP_RETURN_CODE
    }
    try {
        const QJsonObject facts = referenceFacts(path, argc == 3 ? QString::fromLocal8Bit(argv[2]) : QString());
        const auto reference = [&facts](const char* key) {
            const QString name = QString::fromLatin1(key);
            expect(facts.contains(name), QStringLiteral("Missing test reference: %1").arg(name));
            return facts.value(name);
        };
        QString error;
        const sdk::ProjectFile project = sdk::ProjectFile::load(path, &error);
        expect(!project.path().isEmpty(), error);
        sdk::GameNames::install(sdk::GameNames::forProject(project));
        std::unique_ptr<AlienSoldierSession> session = AlienSoldierSession::open(project, &error);
        expect(session != nullptr, error);

        int opened = 0, rows = 0, notes = 0;
        for (const sdk::Kind& kind : session->kinds()) {
            int documents = 0;
            for (const sdk::DocumentGroup& group : session->documents(kind.id)) {
                for (const sdk::DocumentEntry& entry : group.documents) {
                    std::unique_ptr<sdk::EditorModel> model = session->openEditor(kind.id, entry.id);
                    expect(model != nullptr, QStringLiteral("%1 %2 does not open").arg(kind.id, entry.id));
                    model->inspect();
                    model->statusText();
                    if (auto* table = qobject_cast<sdk::TableModel*>(model.get())) {
                        for (int row = 0; row < table->rowCount(); ++row) {
                            for (int column = 0; column < table->columns().size(); ++column) table->cell(row, column);
                        }
                        // A text reads back to the glyphs it shows.
                        if (kind.id == QLatin1String("text")) {
                            for (int row = 0; row < table->rowCount(); ++row) {
                                const QString text = table->cell(row, 1), bytes = table->cell(row, 3);
                                QString failure;
                                expect(table->setCell(row, 1, text, &failure),
                                       QStringLiteral("%1 row %2 does not take its own text: %3")
                                           .arg(entry.id)
                                           .arg(row)
                                           .arg(failure));
                                expect(table->cell(row, 3) == bytes,
                                       QStringLiteral("%1 row %2 changes when it takes its own text")
                                           .arg(entry.id)
                                           .arg(row));
                                ++rows;
                            }
                        }
                    }
                    if (auto* sequencer = qobject_cast<sdk::SequencerModel*>(model.get())) {
                        int found = 0;
                        for (int channel = 0; channel < sequencer->channels().size(); ++channel) {
                            found += sequencer->notes(channel).size();
                        }
                        // A voice or drum sample is one sound, without notes.
                        const bool sample =
                            entry.id.startsWith(QLatin1String("voice:")) || entry.id.startsWith(QLatin1String("drum:"));
                        expect(found > 0 || sample, QStringLiteral("%1 has no notes").arg(entry.id));
                        notes += found;
                    }
                    ++documents;
                    ++opened;
                }
            }
            expect(documents > 0, QStringLiteral("the %1 view lists nothing").arg(kind.id));
        }

        // Recorded object previews must agree with the independently decoded
        // assembled boss, including palette commands that share a CRAM line.
        for (const QJsonValue& value : reference("object_preview_contexts").toArray()) {
            const QJsonObject item = value.toObject();
            const QString label = item.value(QStringLiteral("block")).toString();
            const SpriteContext object = spriteContext(session->docs(), label);
            const SpriteContext boss =
                bossContext(session->docs(), bossById(session->docs(), item.value(QStringLiteral("boss")).toString()));
            expect(object.known && boss.known && object.vram == boss.vram,
                   QStringLiteral("object %1 uses different art from its assembled boss").arg(label));
            expect(object.cram == boss.cram,
                   QStringLiteral("object %1 uses different colours from its assembled boss").arg(label));
        }

        // Scene sprites use the palette their own initializer loads, not a
        // later write into the same CRAM line from a different encounter.
        for (const QJsonValue& value : reference("object_preview_palettes").toArray()) {
            const QJsonObject item = value.toObject();
            const QString label = item.value(QStringLiteral("block")).toString();
            const SpriteContext actual = spriteContext(session->docs(), label);
            const SpriteContext expected = spriteContextFrom(
                session->docs(), QJsonObject{{QStringLiteral("attribute"), 0},
                                             {QStringLiteral("palettes"), item.value(QStringLiteral("commands"))}});
            expect(actual.known && actual.cram == expected.cram,
                   QStringLiteral("scene object %1 uses unrelated palette writes").arg(label));
        }

        for (const QJsonValue& value : reference("object_outline_previews").toArray()) {
            const QString label = value.toString();
            expect(!spriteContext(session->docs(), label).known,
                   QStringLiteral("unverified object %1 borrowed unrelated art").arg(label));
            auto model = session->openEditor(QStringLiteral("objects"), label);
            auto* composition = qobject_cast<sdk::CompositionModel*>(model.get());
            expect(composition && !composition->render().isNull(),
                   QStringLiteral("unverified object %1 cannot draw its outlines").arg(label));
        }

        int stages = 0;
        for (int index = 0; index < session->stageCount(); ++index) {
            const Scene& scene = session->stage(index);
            if (!scene.planes[0].present) continue;
            expect(drawn(renderScene(scene, QRect(0, 0, 320, 224))),
                   QStringLiteral("stage slot %1 draws nothing").arg(index + 1));
            ++stages;
        }
        expect(stages > reference("minimum_stages").toInt(), QStringLiteral("only %1 stages draw").arg(stages));
        // the multi-form encounter's initializer moves its pattern words to high priority
        // (adds $8000) before the stage draws.
        const Scene& priorityStage = session->stage(reference("priority_stage").toInt());
        expect(priorityStage.transforms.size() == 1 &&
                   priorityStage.transforms.first().add == reference("priority_add").toInt() &&
                   (quint8(priorityStage.ram.at(priorityStage.transforms.first().offset + 0x20)) & 0x80),
               QStringLiteral("the multi-form encounter draws its maps unrewritten"));

        // The levels follow the block sets: every stage of a set shows its own
        // part of the layout, and the first stage's objects stand in it.
        const QVector<BlockSet> sets = session->blockSets();
        expect(sets.size() >= reference("minimum_block_sets").toInt(),
               QStringLiteral("only %1 block sets").arg(sets.size()));
        expect(sets.first().stages == referenceInts(reference("first_set_stages")),
               QStringLiteral("stages 1-4 are not one level"));
        for (const BlockSet& set : sets) {
            for (int stage : set.stages) {
                const QRect area = session->stageArea(stage);
                expect(!area.isEmpty(), QStringLiteral("stage %1 has no area").arg(stage + 1));
                const QString id = QStringLiteral("stage-%1").arg(stage + 1, 2, 10, QLatin1Char('0'));
                std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("levels"), id);
                auto* map = qobject_cast<sdk::TileMapModel*>(model.get());
                expect(map && map->gridSize() * 8 == area.size(), QStringLiteral("%1 shows another area").arg(id));
                expect(drawn(map->render()), QStringLiteral("%1 draws nothing").arg(id));
                if (stage == 0) {
                    const auto library = map->inspect().library;
                    const auto sizes = reference("placement_preview_sizes").toObject();
                    expect(library.items.size() == reference("placement_variants").toInt(),
                           QStringLiteral("unexpected placement variant count"));
                    const auto recipes =
                        session->doc(Doc::Objects).value(QStringLiteral("placement_previews")).toObject();
                    QHash<QString, int> counts;
                    for (const auto& item : library.items) {
                        const QString type = item.id.section(QLatin1Char('/'), 0, 0);
                        if (!sizes.contains(type)) continue;
                        const auto expected = sizes.value(type).toArray();
                        expect(item.icon.size() == QSize(expected.at(1).toInt(), expected.at(2).toInt()) &&
                                   hasPixels(item.icon) && !item.group.isEmpty() && item.cells == QSize(2, 2),
                               QStringLiteral("missing or malformed placement preview %1").arg(item.id));
                        const int base = type.mid(1).toInt(nullptr, 16) & ~3;
                        const auto key = QStringLiteral("$%1").arg(base, 1, 16).toUpper();
                        const auto recipe = recipes.value(key).toObject();
                        const bool marker = recipe.contains(QStringLiteral("marker"));
                        expect(!recipe.isEmpty() &&
                                   (marker ? item.placementIcon.size() == QSize(16, 16) && hasPixels(item.placementIcon)
                                           : item.placementIcon.isNull()),
                               QStringLiteral("wrong placement cursor %1").arg(item.id));
                        ++counts[type];
                    }
                    for (auto it = sizes.begin(); it != sizes.end(); ++it)
                        expect(counts.value(it.key()) == it.value().toArray().at(0).toInt(),
                               QStringLiteral("missing placement variants for %1").arg(it.key()));
                    const QRect grid(QPoint(0, 0), map->gridSize());
                    for (const sdk::MapObject& object : map->objects())
                        expect(grid.contains(object.cells.center()),
                               QStringLiteral("stage 1 object %1 is off the stage").arg(object.id));
                    // Without the planes, the objects' sprites are left.
                    map->setViewOption(QStringLiteral("plane-a"), QStringLiteral("off"));
                    map->setViewOption(QStringLiteral("plane-b"), QStringLiteral("off"));
                    expect(drawn(map->render()), QStringLiteral("stage 1 draws no objects"));
                }
            }
        }

        // the extended-reach boss's web, where the fight moves after the stage-backed boss, is shown
        // apart; the rising boss's fight above his stage is part of it.
        expect(session->stageArenas(reference("separate_arena_stage").toInt()).size() == 1,
               QStringLiteral("stage 16 lists no arena"));
        {
            std::unique_ptr<sdk::EditorModel> model =
                session->openEditor(QStringLiteral("levels"), reference("separate_arena_document").toString());
            auto* map = qobject_cast<sdk::TileMapModel*>(model.get());
            expect(map && drawn(map->render()), QStringLiteral("stage 16's arena draws nothing"));
            expect(map->inspect().library.items.isEmpty() && map->objects().isEmpty() && map->tools().size() == 1,
                   QStringLiteral("a separate arena offers placement editing"));
        }
        expect(session->stageArenas(reference("inline_arena_stage").toInt()).isEmpty() &&
                   session->stageParts(reference("inline_arena_stage").toInt()).size() ==
                       reference("inline_parts").toInt() &&
                   !session->stage(reference("inline_arena_stage").toInt()).arenas.empty(),
               QStringLiteral("the rising boss's fight is not shown with his stage"));
        // the airborne boss fights over the train on a screen of its own; the camera-only encounter's
        // stage is a screen apart from the train's run.
        expect(session->stageArenas(reference("wide_arena_stage").toInt()).size() == 1 &&
                   session->stageArenas(reference("wide_arena_stage").toInt()).first().width() > 320,
               QStringLiteral("the airborne boss's fight is not a screen apart"));
        expect(session->stageApart(reference("apart_stage").toInt()) &&
                   !session->stageApart(reference("wide_arena_stage").toInt()),
               QStringLiteral("the camera-only encounter's stage is in the train's run"));
        // Epsilon 1's floor, below a raster split, closes the bottom of his
        // screen.
        {
            const Scene& epsilon = session->stage(reference("floor_stage").toInt());
            const QImage floor = renderScene(epsilon, epsilon.floorRect);
            expect(!epsilon.floorRect.isEmpty() &&
                       epsilon.floorRect.bottom() == epsilon.floorRect.top() + reference("floor_height").toInt() - 1 &&
                       drawn(floor),
                   QStringLiteral("Epsilon 1's floor does not draw"));
        }

        // Objects the game repository records draw with their own tiles: more
        // colours than an outline has.
        int sprites = 0;
        const QJsonObject contexts = session->doc(Doc::Objects).value(QStringLiteral("contexts")).toObject();
        for (auto it = contexts.begin(); it != contexts.end(); ++it) {
            if (it.value().toObject().value(QStringLiteral("borrowed")).toBool()) continue;
            std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("objects"), it.key());
            auto* canvas = qobject_cast<sdk::CompositionModel*>(model.get());
            expect(canvas != nullptr, QStringLiteral("object %1 does not open").arg(it.key()));
            const QImage image = canvas->render();
            QSet<QRgb> colours;
            for (int y = 0; y < image.height(); ++y) {
                for (int x = 0; x < image.width(); ++x) colours.insert(image.pixel(x, y));
            }
            if (colours.size() > 3) ++sprites;
        }
        expect(contexts.isEmpty() || sprites * 10 >= contexts.size(),
               QStringLiteral("only %1 recorded objects draw").arg(sprites));

        // Every screen draws, the credits' scenes from their name tables.
        int screens = 0;
        for (const sdk::DocumentGroup& group : session->documents(QStringLiteral("screens"))) {
            for (const sdk::DocumentEntry& entry : group.documents) {
                std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("screens"), entry.id);
                auto* map = qobject_cast<sdk::TileMapModel*>(model.get());
                expect(map && drawn(map->render()), QStringLiteral("screen %1 draws nothing").arg(entry.id));
                ++screens;
            }
        }
        expect(screens >= reference("minimum_screens").toInt(), QStringLiteral("only %1 screens").arg(screens));

        // The size the kit's encoder gives a whole stream (lzss.py:
        // compress(data, blocks=False) is 1418 bytes for these 5006).
        {
            QByteArray data;
            for (int repeat = 0; repeat < 30; ++repeat) data += noise(0x40) + QByteArray(9, char(0xAA));
            data += QByteArray(0x100, '\0');
            for (int repeat = 0; repeat < 0x80; ++repeat) data += QByteArray("\x12\x34", 2);
            for (int index = 0; index < 0x80; ++index) data += QByteArray(1, char(0x11)) + QByteArray(1, char(index));
            data += noise(0x400) + noise(0x400);
            expect(data.size() == 5006 && lzssPayloadSize(data) == 1418,
                   QStringLiteral("the map size estimate is %1, the kit's 1418").arg(lzssPayloadSize(data)));
            const QJsonArray payloads = session->doc(Doc::Maps).value(QStringLiteral("payloads")).toArray();
            for (const QJsonValue& value : payloads) {
                const QJsonObject payload = value.toObject();
                const int width = payload.value(QStringLiteral("role")).toString() == QLatin1String("patterns") ? 2 : 1;
                expect(
                    mapPayloadSize(payload.value(QStringLiteral("values")).toArray(), width) <=
                        payload.value(QStringLiteral("capacity")).toInt(),
                    QStringLiteral("%1 does not fit its slot").arg(payload.value(QStringLiteral("label")).toString()));
            }
            // Noise in a chunk map does not fit; the edit is refused whole.
            QJsonObject maps = session->doc(Doc::Maps);
            const QJsonObject first = payloads.at(0).toObject();
            const int count = int(first.value(QStringLiteral("values")).toArray().size());
            MapValue target;
            target.payload = first.value(QStringLiteral("label")).toString();
            target.width = first.value(QStringLiteral("role")).toString() == QLatin1String("patterns") ? 2 : 1;
            bool refused = false;
            const QByteArray random = noise(count);
            try {
                for (int index = 0; index < count; ++index) {
                    target.index = index;
                    setMapValue(maps, target, quint8(random.at(index)));
                }
            } catch (const MapOverflow& full) {
                refused = full.size > full.capacity && full.payload == target.payload;
            }
            expect(refused, QStringLiteral("a map filled with noise still fits %1").arg(target.payload));
        }

        // Metatiles: the objects' by file, then the levels' planes.
        {
            const QVector<sdk::DocumentGroup> groups = session->documents(QStringLiteral("metatiles"));
            expect(groups.size() == 2 && !groups[0].documents.isEmpty() && !groups[1].documents.isEmpty() &&
                       groups[0].documents.first().id.startsWith(QLatin1String("obj:")) &&
                       groups[1].documents.first().id == QLatin1String("set-1-a"),
                   QStringLiteral("Metatiles do not list objects, then levels"));
            for (const sdk::DocumentEntry& entry : groups[0].documents) {
                std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("metatiles"), entry.id);
                auto* sheet = qobject_cast<sdk::CompositionModel*>(model.get());
                expect(sheet && !sheet->pieces().isEmpty() && drawn(sheet->render()),
                       QStringLiteral("%1 shows no metatiles").arg(entry.id));
            }
        }

        // An object's sheet offers its metatiles; one dropped on a piece
        // makes it draw that metatile (tile and size), in one undo step.
        {
            // The first recorded block whose first piece is static, with others to choose.
            QString block;
            const QJsonArray all = session->doc(Doc::Mappings).value(QStringLiteral("blocks")).toArray();
            for (auto it = contexts.begin(); it != contexts.end() && block.isEmpty(); ++it) {
                const QJsonObject piece = all.at(indexOfLabel(all, it.key()))
                                              .toObject()
                                              .value(QStringLiteral("mappings"))
                                              .toArray()
                                              .at(0)
                                              .toObject()
                                              .value(QStringLiteral("pieces"))
                                              .toArray()
                                              .at(0)
                                              .toObject();
                Metatile metatile;
                if (metatileOf(piece, &metatile) &&
                    metatilesOf(session->docs(), blocksDrawnLike(session->docs(), it.key())).size() > 1)
                    block = it.key();
            }
            expect(!block.isEmpty(), QStringLiteral("no object has metatiles to choose from"));
            std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("objects"), block);
            auto* canvas = qobject_cast<sdk::CompositionModel*>(model.get());
            expect(canvas != nullptr, QStringLiteral("%1 does not open").arg(block));
            const sdk::Library library = canvas->sheet();
            expect(library.items.size() > 1, QStringLiteral("%1 offers no metatiles").arg(block));
            canvas->selectPiece(QStringLiteral("0"));
            const QString before = canvas->currentLibraryItem();
            const auto other = std::find_if(library.items.begin(), library.items.end(),
                                            [&before](const sdk::LibraryItem& item) { return item.id != before; });
            QString failure;
            const int steps = session->undoStack()->index();
            expect(canvas->dropItem(other->id, QStringLiteral("0"), &failure) &&
                       canvas->currentLibraryItem() == other->id && session->undoStack()->index() == steps + 1,
                   QStringLiteral("a metatile does not go into a piece: %1").arg(failure));
            session->undoStack()->undo();
            expect(canvas->currentLibraryItem() == before, QStringLiteral("undo leaves the piece changed"));
        }

        // The hero's pieces upload their own art: the sheet offers its frames'
        // art; art of the piece's size goes in, other sizes stay out.
        {
            const QString block = reference("hero_mapping").toString();
            std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("objects"), block);
            auto* canvas = qobject_cast<sdk::CompositionModel*>(model.get());
            expect(canvas != nullptr, QStringLiteral("%1 does not open").arg(block));
            const QVector<PieceArt> arts = pieceArtsOf(session->docs(), groupBlocks(session->docs(), block));
            const sdk::Library library = canvas->sheet();
            const int offered = int(std::count_if(library.items.begin(), library.items.end(), [](const auto& item) {
                return item.id.startsWith(QLatin1String("art:"));
            }));
            expect(arts.size() > reference("hero_minimum_art").toInt() && offered == arts.size(),
                   QStringLiteral("the hero's sheet offers %1 of %2 art").arg(offered).arg(arts.size()));
            canvas->selectPiece(QStringLiteral("0"));
            PieceArt current;
            QString art;
            expect(PieceArt::labelFromId(canvas->currentLibraryItem(), &art),
                   QStringLiteral("the hero's piece shows no art in the sheet"));
            for (const PieceArt& item : arts) {
                if (item.art == art) current = item;
            }
            const auto same = std::find_if(arts.begin(), arts.end(), [&](const PieceArt& item) {
                return item.art != current.art && item.size == current.size;
            });
            const auto other =
                std::find_if(arts.begin(), arts.end(), [&](const PieceArt& item) { return item.size != current.size; });
            expect(same != arts.end() && other != arts.end(), QStringLiteral("the hero has no art to choose from"));
            QString failure;
            const int steps = session->undoStack()->index();
            expect(!canvas->dropItem(other->id(), QStringLiteral("0"), &failure) && !failure.isEmpty() &&
                       session->undoStack()->index() == steps,
                   QStringLiteral("art of another size goes into a dynamic piece"));
            expect(canvas->dropItem(same->id(), QStringLiteral("0"), &failure) &&
                       canvas->currentLibraryItem() == same->id() && session->undoStack()->index() == steps + 1,
                   QStringLiteral("art does not go into a dynamic piece: %1").arg(failure));
            session->undoStack()->undo();
            expect(canvas->currentLibraryItem() == current.id(), QStringLiteral("undo leaves the art changed"));
        }

        // The SEGA logo's colours are a table its code copies into line 2.
        if (contexts.contains(reference("logo_mapping").toString())) {
            const SpriteContext sega = spriteContext(session->docs(), reference("logo_mapping").toString());
            expect(sega.cram.value(reference("logo_palette_line").toInt() * 16 + 1) ==
                           referenceInts(reference("logo_colours")).at(1) &&
                       sega.cram.value(reference("logo_palette_line").toInt() * 16 + 2) ==
                           referenceInts(reference("logo_colours")).at(2),
                   QStringLiteral("the SEGA logo does not draw in its own colours"));
        }

        // the jointed boss: its idle animation's two keyframes of 33 frames each land
        // on their poses (a step of 1/32 for 33 frames overshoots by one
        // step, as in the game), and every frame of it draws.
        {
            const QVector<sdk::DocumentGroup> groups = session->documents(QStringLiteral("bosses"));
            const auto cycleGroup = std::find_if(groups.begin(), groups.end(), [&](const sdk::DocumentGroup& group) {
                return group.title == reference("idle_title").toString();
            });
            expect(cycleGroup != groups.end() &&
                       cycleGroup->documents.size() > reference("idle_minimum_documents").toInt(),
                   QStringLiteral("Bosses do not list the jointed boss's animations"));
            const QJsonObject boss =
                bossById(session->docs(), cycleGroup->documents.first().id.section(QLatin1Char(':'), 1, 1));
            const QJsonArray rows = session->doc(Doc::Bosses)
                                        .value(QStringLiteral("poses"))
                                        .toObject()
                                        .value(boss.value(QStringLiteral("poses")).toString())
                                        .toArray();
            const PoseRun run = poseRun(session->doc(Doc::Bosses), reference("idle_animation").toString());
            const QVector<int> start = poseValues(rows, reference("idle_initial_pose").toInt());
            const PoseFrames frames = stepPoses(boss, rows, run, start, 1000);
            expect(run.loops && run.commands.size() == reference("idle_keys").toInt() &&
                       frames.channels.size() == reference("idle_total_frames").toInt() &&
                       frames.ends == referenceInts(reference("idle_end_frames")),
                   QStringLiteral("the jointed boss's idle steps %1 frames").arg(frames.channels.size()));
            const QString document =
                QStringLiteral("anim:%1:%2")
                    .arg(boss.value(QStringLiteral("id")).toString(), reference("idle_animation").toString());
            std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("bosses"), document);
            auto* canvas = qobject_cast<sdk::CompositionModel*>(model.get());
            expect(canvas && canvas->frames().size() == reference("idle_keys").toInt() && drawn(canvas->render()) &&
                       canvas->pieces().size() > reference("idle_minimum_pieces").toInt(),
                   QStringLiteral("the jointed boss's idle does not draw"));
            // A channel of the keyframe's pose changes in one undo step.
            const int steps = session->undoStack()->index();
            QString failure;
            expect(canvas->setField(QStringLiteral("channel:0"), 0x40, &failure) &&
                       session->undoStack()->index() == steps + 1,
                   QStringLiteral("a pose channel does not change: %1").arg(failure));
            session->undoStack()->undo();
            // Played, a keyframe passes through the frames on its way (the
            // first, round again, from the last pose), one a game frame.
            expect(canvas->playSteps(0) == referenceInts(reference("idle_key_steps")).at(0) &&
                       canvas->playSteps(1) == referenceInts(reference("idle_key_steps")).at(1) &&
                       canvas->frameDurationMs(1) == referenceInts(reference("idle_key_steps")).at(1) * 17,
                   QStringLiteral("the jointed boss's idle plays %1 and %2 frames between its keyframes")
                       .arg(canvas->playSteps(0))
                       .arg(canvas->playSteps(1)));
            canvas->setCurrentFrame(1);
            const QImage landed = canvas->render();
            canvas->setPlayStep(0);
            const QImage leaving = canvas->render();
            canvas->setPlayStep(referenceInts(reference("idle_key_steps")).at(1) - 1);
            const QImage arrived = canvas->render();
            canvas->setPlayStep(-1);
            expect(leaving != landed && arrived == landed,
                   QStringLiteral("the jointed boss's idle does not play between its keyframes"));
            canvas->setCurrentFrame(0);
            canvas->setViewOption(QStringLiteral("steps"), canvas->viewOptions().last().choices.last());
            expect(canvas->frames().size() == reference("idle_total_frames").toInt(),
                   QStringLiteral("every frame of the jointed boss's idle is not listed"));
        }

        // Sound lists the songs, the effects, the voices and the drum
        // samples apart; a voice opens on its own, ready to listen to.
        {
            QStringList titles;
            const QVector<sdk::DocumentGroup> groups = session->documents(QStringLiteral("sound"));
            for (const sdk::DocumentGroup& group : groups) titles << group.title;
            expect(titles == QStringList({QStringLiteral("Music"), QStringLiteral("Sound effects"),
                                          QStringLiteral("Voices"), QStringLiteral("Drum samples")}),
                   QStringLiteral("Sound lists %1").arg(titles.join(QStringLiteral(", "))));
            expect(groups[2].documents.size() == reference("voices").toInt() &&
                       groups[3].documents.size() == reference("drums").toInt(),
                   QStringLiteral("Sound lists %1 voices and %2 drums")
                       .arg(groups[2].documents.size())
                       .arg(groups[3].documents.size()));
            std::unique_ptr<sdk::EditorModel> model =
                session->openEditor(QStringLiteral("sound"), groups[2].documents.first().id);
            auto* sample = qobject_cast<sdk::SequencerModel*>(model.get());
            expect(sample && sample->canPreview() && sample->title() == reference("first_voice").toString(),
                   QStringLiteral("the first voice does not open"));
        }

        // Sound uses the kit's instruction boundaries, including after editing
        // notes. Without that metadata it must not guess from the payload bytes.
        {
            const auto groups = session->documents(QStringLiteral("sound"));
            auto model = session->openEditor(QStringLiteral("sound"), groups.first().documents.first().id);
            auto* sequencer = qobject_cast<sdk::SequencerModel*>(model.get());
            expect(sequencer, QStringLiteral("the first song does not open"));
            const QJsonObject before = session->doc(Doc::Sound);
            QJsonArray payloads = before.value(QStringLiteral("payloads")).toArray();
            const int index = indexOfLabel(payloads, sequencer->title());
            QJsonObject payload = payloads.at(index).toObject();
            const QJsonArray instructions = payload.value(QStringLiteral("instructions")).toArray();
            expect(!instructions.isEmpty(), QStringLiteral("the song has no decoded instructions"));
            const int multiplier = std::max(1, payload.value(QStringLiteral("tick_multiplier")).toInt(1));
            std::optional<sdk::SequencerNote> editable;
            for (int channel = 0; channel < sequencer->channels().size() && !editable; ++channel) {
                for (const sdk::SequencerNote& note : sequencer->notes(channel)) {
                    if (note.pitchEditable && note.lengthEditable && note.length < 127 * multiplier) {
                        editable = note;
                        break;
                    }
                }
            }
            expect(editable.has_value(), QStringLiteral("the song has no editable note duration"));

            payload.remove(QStringLiteral("instructions"));
            payloads.replace(index, payload);
            session->live(Doc::Sound).insert(QStringLiteral("payloads"), payloads);
            session->touch(Doc::Sound);
            for (int channel = 0; channel < sequencer->channels().size(); ++channel) {
                expect(sequencer->notes(channel).isEmpty(),
                       QStringLiteral("sound guessed instruction boundaries without kit metadata"));
            }
            session->live(Doc::Sound) = before;
            session->touch(Doc::Sound);

            sequencer->beginEdit(editable->id);
            expect(sequencer->editNote(editable->id, editable->pitch, editable->length + multiplier),
                   QStringLiteral("a decoded note's duration cannot be edited"));
            const QJsonObject edited =
                session->doc(Doc::Sound).value(QStringLiteral("payloads")).toArray().at(index).toObject();
            expect(edited.value(QStringLiteral("instructions")).toArray() == instructions,
                   QStringLiteral("editing a note changed the decoded instruction boundaries"));
            const int channel = editable->id.section(QLatin1Char(':'), 0, 0).toInt();
            const auto notes = sequencer->notes(channel);
            const auto changed = std::find_if(notes.begin(), notes.end(),
                                              [&](const sdk::SequencerNote& note) { return note.id == editable->id; });
            expect(changed != notes.end() && changed->length == editable->length + multiplier,
                   QStringLiteral("the decoded note does not show its edited duration"));
            sequencer->endEdit();
            session->undoStack()->undo();
            expect(session->doc(Doc::Sound) == before, QStringLiteral("sound duration Undo lost source metadata"));
        }

        // A boss its code alone turns (the directly driven boss) is under Objects, one
        // assembled preview shared with Palettes, and not under Bosses.
        {
            const QVector<sdk::DocumentGroup> groups = session->documents(QStringLiteral("objects"));
            const auto coded = std::find_if(groups.begin(), groups.end(), [](const sdk::DocumentGroup& group) {
                return group.title == QLatin1String("Bosses (code)");
            });
            expect(coded != groups.end() && !coded->documents.isEmpty(),
                   QStringLiteral("Objects do not list the bosses their code turns"));
            const auto directEntry = std::find_if(
                coded->documents.begin(), coded->documents.end(),
                [&](const sdk::DocumentEntry& entry) { return entry.label == reference("coded_title").toString(); });
            expect(directEntry != coded->documents.end(),
                   QStringLiteral("Objects do not list the directly driven boss"));
            std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("objects"), directEntry->id);
            auto* canvas = qobject_cast<sdk::CompositionModel*>(model.get());
            expect(canvas && canvas->isReadOnly() && canvas->frames().size() == 1 && drawn(canvas->render()),
                   QStringLiteral("the directly driven boss does not draw as one still"));
            // Objects and Palettes must agree on every code-driven boss,
            // including presentation-only offsets, omissions and enlargement.
            for (const sdk::DocumentEntry& entry : coded->documents) {
                auto object = session->openEditor(QStringLiteral("objects"), entry.id);
                auto palette = session->openEditor(QStringLiteral("palettes"), entry.id);
                auto* composition = qobject_cast<sdk::CompositionModel*>(object.get());
                auto* colours = qobject_cast<sdk::PaletteModel*>(palette.get());
                expect(composition && colours, QStringLiteral("shared boss preview does not open: %1").arg(entry.id));
                const QImage image = composition->render();
                const QImage sample = colours->samples().first().image;
                const QJsonObject compact = reference("compact_boss_preview").toObject();
                if (entry.id.section(QLatin1Char(':'), 1) == compact.value(QStringLiteral("boss")).toString()) {
                    expect(image.width() >= compact.value(QStringLiteral("object_minimum_width")).toInt() &&
                               sample.width() <= compact.value(QStringLiteral("palette_maximum_width")).toInt(),
                           QStringLiteral("the full boss or its compact palette segment is clipped incorrectly"));
                    const auto pieces = composition->pieces();
                    expect(std::any_of(pieces.begin(), pieces.end(),
                                       [&](const sdk::CompositionPiece& piece) {
                                           return piece.id == compact.value(QStringLiteral("head_part")).toString();
                                       }),
                           QStringLiteral("the full boss has lost its detached head"));
                } else {
                    expect(image == sample,
                           QStringLiteral("Objects and Palettes show different boss pictures: %1").arg(entry.id));
                }
                expect(composition->canvasSize() == image.size() && composition->focusRect() == image.rect(),
                       QStringLiteral("boss preview canvas contains unused margins: %1").arg(entry.id));
                for (const sdk::CompositionPiece& piece : composition->pieces()) {
                    expect(!piece.movable && !piece.pixels.isEmpty() && image.rect().contains(piece.pixels),
                           QStringLiteral("boss preview hit area is outside its picture: %1").arg(entry.id));
                    expect(hasPixels(image.copy(piece.pixels)),
                           QStringLiteral("boss preview hit area has no visible part: %1").arg(entry.id));
                }
            }
            // Keep an Objects editor open while changing colours elsewhere:
            // its cached shared preview must repaint, then follow Undo.
            const QImage beforeColours = canvas->render();
            expect(session->edit(Doc::Palettes, QStringLiteral("Preview colour check"),
                                 [](QJsonObject& doc) {
                                     QJsonArray blocks = doc.value(QStringLiteral("blocks")).toArray();
                                     for (int b = 0; b < blocks.size(); ++b) {
                                         QJsonObject block = blocks.at(b).toObject();
                                         QJsonArray commands = block.value(QStringLiteral("commands")).toArray();
                                         for (int c = 0; c < commands.size(); ++c) {
                                             QJsonObject command = commands.at(c).toObject();
                                             QJsonArray colours = command.value(QStringLiteral("colours")).toArray();
                                             for (int i = 0; i < colours.size(); ++i)
                                                 colours.replace(i, colours.at(i).toInt() ^ 0xEEE);
                                             command.insert(QStringLiteral("colours"), colours);
                                             commands.replace(c, command);
                                         }
                                         block.insert(QStringLiteral("commands"), commands);
                                         blocks.replace(b, block);
                                     }
                                     doc.insert(QStringLiteral("blocks"), blocks);
                                 }),
                   QStringLiteral("cannot change preview colours"));
            expect(canvas->render() != beforeColours, QStringLiteral("Objects keeps stale boss colours"));
            session->undoStack()->undo();
            expect(canvas->render() == beforeColours, QStringLiteral("boss preview does not follow colour Undo"));
            for (const sdk::DocumentGroup& group : session->documents(QStringLiteral("bosses")))
                expect(group.title != reference("coded_title").toString(),
                       QStringLiteral("Bosses list the directly driven boss"));
        }

        // Every boss animation opens and paints at a click's pace: the view
        // asks its canvas, origin and pieces on every paint.
        {
            QElapsedTimer timer;
            qint64 slowest = 0;
            QString slow;
            QStringList stray;
            for (const sdk::DocumentGroup& group : session->documents(QStringLiteral("bosses"))) {
                for (const sdk::DocumentEntry& entry : group.documents) {
                    timer.start();
                    std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("bosses"), entry.id);
                    auto* canvas = qobject_cast<sdk::CompositionModel*>(model.get());
                    expect(canvas != nullptr, QStringLiteral("boss %1 does not open").arg(entry.id));
                    for (int paint = 0; paint < 5; ++paint) {
                        canvas->render();
                        canvas->pieces();
                        canvas->focusRect();
                    }
                    // No part it draws stands far off, where nothing put it
                    // (the radial-chain boss's core at the origin once did).
                    const QPoint middle = QPoint(canvas->canvasSize().width() / 2, canvas->canvasSize().height() / 2);
                    for (const sdk::CompositionPiece& piece : canvas->pieces()) {
                        const QPoint off = piece.pixels.center() - middle;
                        if (std::abs(off.x()) > 400 || std::abs(off.y()) > 400)
                            stray << QStringLiteral("%1 %2").arg(entry.id, piece.label);
                    }
                    if (timer.elapsed() > slowest) {
                        slowest = timer.elapsed();
                        slow = entry.id;
                    }
                }
            }
            expect(slowest < 3000, QStringLiteral("boss %1 takes %2 ms to open and paint").arg(slow).arg(slowest));
            expect(stray.isEmpty(),
                   QStringLiteral("boss parts stand far off: %1").arg(stray.mid(0, 8).join(QStringLiteral(", "))));
        }

        // Palettes list places, not bare commands: every place shows only
        // the lines its commands write and a preview, a boss fight shows its
        // stage's lines under its own, and every command is in some place.
        {
            const QJsonObject palettes = session->doc(Doc::Palettes);
            QSet<QString> reached;
            int fights = 0;
            for (const sdk::DocumentGroup& group : session->documents(QStringLiteral("palettes"))) {
                for (const sdk::DocumentEntry& entry : group.documents) {
                    std::unique_ptr<sdk::EditorModel> model = session->openEditor(QStringLiteral("palettes"), entry.id);
                    auto* palette = qobject_cast<sdk::PaletteModel*>(model.get());
                    expect(palette != nullptr, QStringLiteral("palette %1 does not open").arg(entry.id));
                    const QVector<sdk::PaletteRow> rows = palette->rows();
                    expect(!rows.isEmpty(), QStringLiteral("palette %1 shows no line").arg(entry.id));
                    for (const sdk::PaletteRow& row : rows) {
                        expect(std::any_of(row.labels.begin(), row.labels.end(),
                                           [](const QString& label) { return !label.isEmpty(); }),
                               QStringLiteral("palette %1 shows an empty line").arg(entry.id));
                        reached << row.group;
                    }
                    const QVector<sdk::PaletteSample> samples = palette->samples();
                    expect(!samples.isEmpty() && !samples.first().image.isNull(),
                           QStringLiteral("palette %1 has no preview").arg(entry.id));
                    if (entry.id.startsWith(QLatin1String("boss:"))) {
                        const QImage image = samples.first().image.convertToFormat(QImage::Format_ARGB32);
                        QRect ink;
                        for (int y = 0; y < image.height(); ++y) {
                            const QRgb* line = reinterpret_cast<const QRgb*>(image.constScanLine(y));
                            for (int x = 0; x < image.width(); ++x)
                                if (qAlpha(line[x])) ink |= QRect(x, y, 1, 1);
                        }
                        expect(
                            !ink.isEmpty() && ink == image.rect().adjusted(8, 8, -8, -8),
                            QStringLiteral("boss palette %1 has asymmetric margins or clipped pixels").arg(entry.id));
                        if (rows.size() > 4) ++fights;
                    }
                }
            }
            expect(fights > 0, QStringLiteral("no boss fight shows more than four lines"));
            for (const QJsonValue& value : palettes.value(QStringLiteral("blocks")).toArray()) {
                const QString label = value.toObject().value(QStringLiteral("label")).toString();
                const int commands = int(value.toObject().value(QStringLiteral("commands")).toArray().size());
                for (int command = 0; command < commands; ++command) {
                    const QString title = commands > 1 ? QStringLiteral("%1 · %2").arg(label).arg(command + 1) : label;
                    expect(reached.contains(title), QStringLiteral("no palette place plays %1").arg(title));
                }
            }
        }

        std::cout << "[OK] " << opened << " documents open, " << stages << " stages draw, " << sprites
                  << " objects draw, " << screens << " screens draw, " << rows << " text records read back, " << notes
                  << " notes\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n";
        return 1;
    }
}
