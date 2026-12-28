#include "nuts_milk/plugin/nuts_milk_session.hpp"
#include "nes/bundle.hpp"
#include "nes/palette.hpp"
#include "nes/record_table_model.hpp"
#include "nuts_milk/plugin/nuts_milk_level_model.hpp"
#include "nuts_milk/plugin/nuts_milk_motion_model.hpp"
#include "nuts_milk/plugin/nuts_milk_metatile_model.hpp"
#include "nuts_milk/plugin/nuts_milk_music_model.hpp"
#include "nuts_milk/plugin/nuts_milk_palette_model.hpp"
#include "nuts_milk/plugin/nuts_milk_screen_model.hpp"
#include "sdk/plugin.hpp"
#include "sdk/snapshot_command.hpp"
#include <QJsonArray>
#include <QJsonDocument>
#include <QFile>
#include <QFileInfo>
#include <QDir>
#include <QUndoStack>
#include <algorithm>
namespace rl::nuts_milk {
namespace {
sdk::Kind graphicsKind() {
    sdk::Kind v;
    v.id = QStringLiteral("graphics");
    v.label = QObject::tr("Graphics");
    v.icon = QStringLiteral("tiles");
    v.editor = sdk::EditorType::Tile;
    return v;
}
sdk::Kind levelsKind() {
    sdk::Kind v;
    v.id = QStringLiteral("levels");
    v.label = QObject::tr("Levels");
    v.icon = QStringLiteral("levels");
    v.editor = sdk::EditorType::TileMap;
    return v;
}
sdk::Kind musicKind() {
    sdk::Kind v;
    v.id = QStringLiteral("music");
    v.label = QObject::tr("Music");
    v.icon = QStringLiteral("sound");
    v.editor = sdk::EditorType::Sequencer;
    return v;
}
sdk::Kind animationsKind() {
    sdk::Kind v;
    v.id = QStringLiteral("animations");
    v.label = QObject::tr("Animations");
    v.icon = QStringLiteral("sprites");
    v.editor = sdk::EditorType::Composition;
    return v;
}
sdk::Kind palettesKind() {
    sdk::Kind v;
    v.id = QStringLiteral("palettes");
    v.label = QObject::tr("Palettes");
    v.icon = QStringLiteral("palettes");
    v.editor = sdk::EditorType::Palette;
    return v;
}
sdk::Kind screensKind() {
    sdk::Kind v;
    v.id = QStringLiteral("screens");
    v.label = QObject::tr("Screens");
    v.icon = QStringLiteral("tiles");
    v.editor = sdk::EditorType::TileMap;
    return v;
}
sdk::Kind playtestKind() {
    sdk::Kind v;
    v.id = QStringLiteral("playtest");
    v.label = QObject::tr("Playtest");
    v.icon = QStringLiteral("playtest");
    v.editor = sdk::EditorType::Emulator;
    return v;
}
QString actorConfigurationBoundsError(const nes::Bundle& bundle) {
    if (!bundle.contains(QStringLiteral("actor-configurations")))
        return QObject::tr("Project has no special-actor OAM configuration table.");
    const QJsonArray records =
        bundle.resource(QStringLiteral("actor-configurations")).value(QStringLiteral("records")).toArray();
    if (records.size() != 2) return QObject::tr("The OAM configuration table must contain exactly two records.");
    for (int row = 0; row < records.size(); ++row) {
        const QJsonObject record = records.at(row).toObject();
        const int direction = record.value(QStringLiteral("direction")).toInt(-1);
        const int startX = record.value(QStringLiteral("start_x")).toInt(-1);
        const bool validX =
            direction == 0 ? (startX >= 1 && startX <= 240) : direction == 1 && startX >= 0 && startX <= 239;
        if (!validX) {
            return QObject::tr("Configuration %1 needs X in %2 for its initial direction to avoid 8-bit wrap.")
                .arg(row == 0 ? QStringLiteral("A") : QStringLiteral("B"),
                     direction == 0 ? QStringLiteral("1–240") : QStringLiteral("0–239"));
        }
    }
    return {};
}
class NutsMilkPlaytestModel final : public sdk::EmulatorModel {
public:
    explicit NutsMilkPlaytestModel(NutsMilkSession* session) : sdk::EmulatorModel(session), session_(session) {
        connect(session_, &sdk::Session::selectedStartChanged, this, [this] { emit contentChanged(); });
    }

    QString title() const override { return QObject::tr("Build and run"); }
    QSize screenSize() const override { return {256, 240}; }
    QString coreLabel() const override { return QStringLiteral("MAME · nes"); }
    QString startLabel() const override { return session_->selectedStart(); }
    void play() override { session_->playSelected(); }

    sdk::Inspection inspect() const override {
        sdk::Inspection result;
        result.kicker = QObject::tr("Session");
        result.title = startLabel();
        sdk::Field core;
        core.key = QStringLiteral("core");
        core.label = QObject::tr("Core");
        core.value = coreLabel();
        result.fields = {core};
        result.note = QObject::tr(
            "Play from selected builds the current source project and starts the chosen stage through the original "
            "title, menu and stage initialization. The one-byte launch-only stage operand does not change the "
            "saved ROM.");
        result.engineTag = QStringLiteral("nuts-milk-stage-playtest");
        return result;
    }

private:
    NutsMilkSession* session_;
};
sdk::DocumentEntry entry(const QString& id, const QString& label, const QString& meta, bool dirty = false) {
    sdk::DocumentEntry v;
    v.id = id;
    v.label = label;
    v.meta = meta;
    v.dirty = dirty;
    return v;
}
}  // namespace
std::unique_ptr<NutsMilkSession> NutsMilkSession::open(const sdk::ProjectFile& project, QString* error) {
    auto s = std::unique_ptr<NutsMilkSession>(new NutsMilkSession);
    s->project_ = project;
    try {
        const QString path = sdk::tabDocument(project, QStringLiteral("nes.chr-2bpp.v1"));
        if (path.isEmpty()) throw nes::BundleError("Project has no NES graphics resource bundle.");
        s->bundlePath_ = project.resolve(path);
        s->bundle_ = nes::Bundle::load(s->bundlePath_);
        s->previewPath_ = project.resolve(
            QDir::cleanPath(QDir(project.directory()).relativeFilePath(QFileInfo(s->bundlePath_).absolutePath()) +
                            QStringLiteral("/../generated/assets/native-preview.json")));
        QFile preview(s->previewPath_);
        if (!preview.open(QIODevice::ReadOnly))
            throw nes::BundleError("Re-run Kit studio prepare to extract local native preview data.");
        QJsonParseError previewError;
        s->nativePreview_ = QJsonDocument::fromJson(preview.readAll(), &previewError).object();
        const auto& native = s->nativePreview_;
        const int previewVersion = native.value(QStringLiteral("schema_version")).toInt();
        if (previewError.error != QJsonParseError::NoError ||
            native.value(QStringLiteral("schema")).toString() !=
                QLatin1String("retrolarium.nuts-milk-native-preview") ||
            (previewVersion != 3 && previewVersion != 4) ||
            native.value(QStringLiteral("terrain")).toArray().size() != 4 ||
            native.value(QStringLiteral("sprites")).toArray().size() != 5 ||
            native.value(QStringLiteral("title_attributes")).toArray().size() != 64 ||
            native.value(QStringLiteral("title_colors")).toArray().size() != 3 ||
            native.value(QStringLiteral("motion_tile_phases")).toArray().size() != 3 ||
            native.value(QStringLiteral("water_tiles")).toArray().size() != 2)
            throw nes::BundleError("Native preview data is missing or incompatible; re-run Kit studio prepare.");
        for (const QString& name : {QStringLiteral("terrain"), QStringLiteral("sprites")}) {
            for (const auto& value : native.value(name).toArray()) {
                const auto descriptor = value.toObject();
                if (descriptor.value(QStringLiteral("tiles")).toArray().size() != 4 ||
                    descriptor.value(QStringLiteral("palette")).toInt(-1) < 0 ||
                    descriptor.value(QStringLiteral("palette")).toInt(-1) > 3)
                    throw nes::BundleError("Invalid native preview descriptor; re-run Kit studio prepare.");
            }
        }
        if (!s->bundle_.contains(QStringLiteral("terrain-metatiles")) ||
            s->bundle_.resource(QStringLiteral("terrain-metatiles"))
                    .value(QStringLiteral("records"))
                    .toArray()
                    .size() != 4)
            throw nes::BundleError("Re-run Kit studio prepare to add the four editable terrain metatiles.");
        if (!s->bundle_.contains(QStringLiteral("graphics")) || s->bundle_.tileCount(QStringLiteral("graphics")) != 512)
            throw nes::BundleError("Project graphics must contain 512 NES CHR tiles.");
        if (!s->bundle_.contains(QStringLiteral("levels")) ||
            s->bundle_.resource(QStringLiteral("levels")).value(QStringLiteral("stages")).toArray().size() != 50)
            throw nes::BundleError("Project must contain the 50 decoded Nuts & Milk Japan stages.");
        if (!s->bundle_.contains(QStringLiteral("title-screen")))
            throw nes::BundleError("Project has no verified title screen display list.");
        if (!s->bundle_.contains(QStringLiteral("stage-timers")) ||
            s->bundle_.resource(QStringLiteral("stage-timers")).value(QStringLiteral("records")).toArray().size() != 6)
            throw nes::BundleError("Project must contain the six verified stage timer records.");
        const QString configurationError = actorConfigurationBoundsError(s->bundle_);
        if (!configurationError.isEmpty()) throw nes::BundleError(configurationError.toStdString());
        if (!s->bundle_.contains(QStringLiteral("stage-bonus-steps")) ||
            s->bundle_.resource(QStringLiteral("stage-bonus-steps"))
                    .value(QStringLiteral("records"))
                    .toArray()
                    .size() != 50)
            throw nes::BundleError("Project must contain the 50 verified stage bonus-step records.");
        if (!s->bundle_.contains(QStringLiteral("actor-motion")) ||
            s->bundle_.resource(QStringLiteral("actor-motion")).value(QStringLiteral("deltas")).toArray().size() != 48)
            throw nes::BundleError("Project must contain the verified 48-step actor motion sequence.");
        if (!s->bundle_.contains(QStringLiteral("music")) ||
            s->bundle_.resource(QStringLiteral("music")).value(QStringLiteral("tracks")).toArray().size() < 3)
            throw nes::BundleError("Project has no verified 2A03 score entries.");
        if (s->bundle_.tableValues(QStringLiteral("main-palettes")).size() != 32 ||
            s->bundle_.tableValues(QStringLiteral("stage-palettes")).size() != 32)
            throw nes::BundleError("Project palette tables must contain 32 colors each.");
        // Expand older three-score documents from the same private ROM owner.
        // Carry over edited bytes, including every shared stream alias.
        auto music = s->bundle_.resource(QStringLiteral("music"));
        auto tracks = native.value(QStringLiteral("audio")).toObject().value(QStringLiteral("tracks")).toArray();
        const auto sourcePool = music.value(QStringLiteral("source_pool")).toArray();
        QHash<int, int> edits;
        for (const auto& trackValue : music.value(QStringLiteral("tracks")).toArray()) {
            const auto track = trackValue.toObject();
            const int stride = track.value(QStringLiteral("stride")).toInt(3);
            for (const auto& laneValue : track.value(QStringLiteral("channels")).toArray()) {
                const auto lane = laneValue.toObject();
                const auto values = lane.value(QStringLiteral("values")).toArray();
                for (int i = 0; i < values.size(); ++i) {
                    const int at = lane.value(QStringLiteral("cpu_address")).toInt() - 0xF37A + i * stride;
                    if (at >= 0 && at < sourcePool.size() && values.at(i) != sourcePool.at(at))
                        edits.insert(at, values.at(i).toInt());
                }
            }
        }
        for (int t = 0; t < tracks.size(); ++t) {
            auto track = tracks.at(t).toObject();
            auto lanes = track.value(QStringLiteral("channels")).toArray();
            for (int l = 0; l < lanes.size(); ++l) {
                auto lane = lanes.at(l).toObject();
                auto values = lane.value(QStringLiteral("values")).toArray();
                for (int i = 0; i < values.size(); ++i) {
                    const int at = lane.value(QStringLiteral("cpu_address")).toInt() - 0xF37A +
                                   i * track.value(QStringLiteral("stride")).toInt();
                    if (edits.contains(at)) values.replace(i, edits.value(at));
                }
                lane.insert(QStringLiteral("values"), values);
                lanes.replace(l, lane);
            }
            track.insert(QStringLiteral("channels"), lanes);
            tracks.replace(t, track);
        }
        if (tracks.isEmpty())
            throw nes::BundleError("Re-prepare the project to extract its full native audio catalog.");
        music.insert(QStringLiteral("tracks"), tracks);
        s->bundle_.setResource(QStringLiteral("music"), music);
        s->saved_ = s->bundle_;
    } catch (const std::exception& e) {
        if (error) *error = QObject::tr("Cannot open Nuts & Milk: %1").arg(QString::fromUtf8(e.what()));
        return nullptr;
    }
    return s;
}
sdk::Profile NutsMilkSession::profile() const {
    sdk::Profile v;
    v.name = QStringLiteral("Nuts & Milk");
    v.badge = QStringLiteral("NES");
    v.platform = QStringLiteral("NES");
    v.revision = QStringLiteral("Japan");
    v.cpu = QStringLiteral("6502");
    v.chip = QStringLiteral("2A03");
    v.codec = QStringLiteral("nuts-milk.level-records.v1");
    return v;
}
QString NutsMilkSession::selectedStart() const {
    QString text = tr("Stage %1").arg(selectedStage_, 2, 10, QLatin1Char('0'));
    const int cell = playtestCell(selectedStage_);
    if (cell >= 0) text += tr(" · %1, %2").arg(cell % 16).arg(cell / 16);
    return text;
}
void NutsMilkSession::setPlaytestCell(int stage, int cell) {
    if (stage < 1 || stage > 50 || cell < 0 || cell >= 176) return;
    selectedStage_ = stage;
    playtestCells_.insert(stage, cell);
    emit selectedStartChanged();
}
QImage NutsMilkSession::playerIcon() const {
    const auto descriptor = nativePreview_.value(QStringLiteral("sprites")).toArray().at(4).toObject();
    const auto tiles = descriptor.value(QStringLiteral("tiles")).toArray();
    const auto palette = bundle_.tableValues(QStringLiteral("main-palettes"));
    QImage image(16, 16, QImage::Format_ARGB32_Premultiplied);
    image.fill(Qt::transparent);
    for (int part = 0; part < 4; ++part) {
        const auto pens = bundle_.tilePixels(QStringLiteral("graphics"), tiles.at(part).toInt());
        for (int y = 0; y < 8; ++y)
            for (int x = 0; x < 8; ++x) {
                const int pen = pens.value(y * 8 + x);
                if (pen)
                    image.setPixelColor(
                        (part % 2) * 8 + x, (part / 2) * 8 + y,
                        nes::color(palette.value(16 + descriptor.value(QStringLiteral("palette")).toInt() * 4 + pen)));
            }
    }
    return image;
}
QString NutsMilkSession::playSelectedLabel() const {
    return tr("Play Stage %1").arg(selectedStage_, 2, 10, QLatin1Char('0'));
}
void NutsMilkSession::play() {
    EmulatorPlan plan;
    plan.arguments = QStringList{QStringLiteral("studio"), QStringLiteral("launch-plan"), project_.path()};
    plan.label = tr("Plan Nuts & Milk launch");
    plan.title = tr("Nuts & Milk · Japan");
    plan.prepare = [](sdk::ProcessSpec& game) {
        for (int i = 0; i < 64; ++i) game.palette << nes::masterColor(i, "nes");
        game.screenCrop = QMargins(0, 9, 0, 0);  // Native top overscan artifact; the HUD starts below it.
    };
    launchPlanned(plan);
}
void NutsMilkSession::playSelected() {
    EmulatorPlan plan;
    plan.arguments = QStringList{QStringLiteral("studio"), QStringLiteral("nuts-milk-stage-playtest-plan"),
                                 project_.path(), QStringLiteral("--stage"), QString::number(selectedStage_)};
    if (playtestCell(selectedStage_) >= 0)
        plan.arguments << QStringLiteral("--cell") << QString::number(playtestCell(selectedStage_));
    plan.label = tr("Prepare native Stage %1 playtest").arg(selectedStage_, 2, 10, QLatin1Char('0'));
    plan.title = tr("Nuts & Milk · Stage %1").arg(selectedStage_, 2, 10, QLatin1Char('0'));
    plan.readyFile = QStringLiteral("build/playtest/nuts-milk-ready.json");
    plan.readyVariable = QStringLiteral("NUTS_MILK_PLAYTEST_READY");
    plan.prepare = [](sdk::ProcessSpec& game) {
        for (int i = 0; i < 64; ++i) game.palette << nes::masterColor(i, "nes");
        game.screenCrop = QMargins(0, 9, 0, 0);  // Native top overscan artifact; the HUD starts below it.
    };
    launchPlanned(plan);
}
QString NutsMilkSession::audioTitle(const QString& id, const QString& fallback) const {
    return nativePreview_.value(QStringLiteral("audio"))
        .toObject()
        .value(QStringLiteral("labels"))
        .toObject()
        .value(id)
        .toString(fallback);
}
QVector<sdk::Kind> NutsMilkSession::kinds() const {
    sdk::Kind metatiles;
    metatiles.id = QStringLiteral("metatiles");
    metatiles.label = tr("Metatiles");
    metatiles.icon = QStringLiteral("metatiles");
    metatiles.editor = sdk::EditorType::Composition;
    return {levelsKind(), screensKind(),  graphicsKind(),   metatiles,
            musicKind(),  palettesKind(), animationsKind(), playtestKind()};
}
QVector<sdk::DocumentGroup> NutsMilkSession::documents(const QString& kind) const {
    sdk::DocumentGroup g;
    if (kind == QLatin1String("metatiles")) {
        g.title = tr("Terrain blocks");
        const auto current =
            bundle_.resource(QStringLiteral("terrain-metatiles")).value(QStringLiteral("records")).toArray();
        const auto saved =
            saved_.resource(QStringLiteral("terrain-metatiles")).value(QStringLiteral("records")).toArray();
        for (int i = 0; i < 4; ++i)
            g.documents << entry(QStringLiteral("metatile/%1").arg(i), tr("Terrain block %1").arg(i), tr("16×16"),
                                 current.at(i) != saved.at(i));
        return {g};
    }
    if (kind == QLatin1String("playtest")) {
        g.title = tr("Session");
        g.documents << entry(QStringLiteral("playtest"), tr("Build and run"),
                             lastBuild().isEmpty() ? QString() : tr("built"));
        return {g};
    }
    if (kind == QLatin1String("graphics")) {
        g.title = tr("CHR patterns");
        for (int half = 0; half < 2; ++half) {
            bool dirty = false;
            for (int t = half * 256; t < (half + 1) * 256 && !dirty; ++t)
                dirty = bundle_.tilePixels(QStringLiteral("graphics"), t) !=
                        saved_.tilePixels(QStringLiteral("graphics"), t);
            g.documents << entry(QStringLiteral("graphics/%1").arg(half),
                                 half == 0 ? tr("Sprite patterns · PPU $0000") : tr("Background patterns · PPU $1000"),
                                 tr("256 tiles"), dirty);
        }
        return {g};
    }
    if (kind == QLatin1String("levels")) {
        g.title = tr("Japan stages");
        auto stages = bundle_.resource(QStringLiteral("levels")).value(QStringLiteral("stages")).toArray();
        const auto savedStages = saved_.resource(QStringLiteral("levels")).value(QStringLiteral("stages")).toArray();
        for (int i = 0; i < stages.size(); ++i) {
            auto r = stages.at(i).toObject();
            g.documents << entry(
                QStringLiteral("level/%1").arg(i + 1), tr("Stage %1").arg(i + 1, 2, 10, QLatin1Char('0')),
                tr("16 × 11 · %1 marker slots").arg(r.value(QStringLiteral("markers")).toArray().size()),
                stages.at(i) != savedStages.at(i));
        }
        sdk::DocumentGroup parameters;
        parameters.title = tr("Stage parameters");
        parameters.documents << entry(
            QStringLiteral("table:stage-timers"), tr("Stage timer allotments"),
            tr("6 rows · Stage 6+ shares the last value"),
            bundle_.resource(QStringLiteral("stage-timers")) != saved_.resource(QStringLiteral("stage-timers")));
        parameters.documents << entry(QStringLiteral("table:stage-bonus-steps"), tr("Bonus-mode collectible Y steps"),
                                      tr("50 stages · 0 off, 1–4 OAM-Y step per update"),
                                      bundle_.resource(QStringLiteral("stage-bonus-steps")) !=
                                          saved_.resource(QStringLiteral("stage-bonus-steps")));
        parameters.documents << entry(QStringLiteral("table:actor-configurations"), tr("Helicopter settings"),
                                      tr("2 records"),
                                      bundle_.resource(QStringLiteral("actor-configurations")) !=
                                          saved_.resource(QStringLiteral("actor-configurations")));
        return {g, parameters};
    }
    if (kind == QLatin1String("music")) {
        g.title = tr("Music");
        sdk::DocumentGroup effects;
        effects.title = tr("Sound effects");
        const auto tracks = bundle_.resource(QStringLiteral("music")).value(QStringLiteral("tracks")).toArray();
        const auto savedTracks = saved_.resource(QStringLiteral("music")).value(QStringLiteral("tracks")).toArray();
        for (int i = 0; i < tracks.size(); ++i) {
            const auto track = tracks.at(i).toObject();
            auto& group =
                track.value(QStringLiteral("id")).toString().startsWith(QLatin1String("effect-")) ? effects : g;
            group.documents << entry(track.value(QStringLiteral("id")).toString(),
                                     audioTitle(track.value(QStringLiteral("id")).toString(),
                                                track.value(QStringLiteral("label")).toString()),
                                     tr("%1 channels · %2 fixed steps")
                                         .arg(track.value(QStringLiteral("channels")).toArray().size())
                                         .arg(track.value(QStringLiteral("step_count")).toInt()),
                                     tracks.at(i) != savedTracks.at(i));
        }
        for (int i = 0; i < 3; ++i)
            effects.documents << entry(QStringLiteral("noise-%1").arg(i),
                                       audioTitle(QStringLiteral("noise-%1").arg(i), tr("Noise effect %1").arg(i + 1)),
                                       tr("Noise"));
        return {g, effects};
    }
    if (kind == QLatin1String("palettes")) {
        g.title = tr("NES palette tables");
        for (const QString& id : {QStringLiteral("main-palettes"), QStringLiteral("stage-palettes")}) {
            const QString title =
                id == QLatin1String("main-palettes") ? tr("Main NES palettes") : tr("Stage palette sets");
            g.documents << entry(id, title, tr("32 colors · 8 rows"),
                                 bundle_.tableValues(id) != saved_.tableValues(id));
        }
        return {g};
    }
    if (kind == QLatin1String("animations")) {
        g.title = tr("OAM animation sequences");
        for (const auto& value : nativePreview_.value(QStringLiteral("animations")).toArray()) {
            const auto item = value.toObject();
            g.documents << entry(QStringLiteral("animation/") + item.value(QStringLiteral("id")).toString(),
                                 item.value(QStringLiteral("label")).toString(),
                                 tr("%1 frames").arg(item.value(QStringLiteral("bases")).toArray().size()));
        }
        g.documents << entry(
            QStringLiteral("motion/special-actor"), tr("Helicopter"), tr("48 steps"),
            bundle_.resource(QStringLiteral("actor-motion")) != saved_.resource(QStringLiteral("actor-motion")));
        return {g};
    }
    if (kind == QLatin1String("screens")) {
        g.title = tr("Title screens");
        g.documents << entry(
            QStringLiteral("screen/title"), tr("Title and menu"), tr("18 PPU packets · 32 × 30"),
            bundle_.resource(QStringLiteral("title-screen")) != saved_.resource(QStringLiteral("title-screen")));
        return {g};
    }
    return {};
}
std::unique_ptr<sdk::EditorModel> NutsMilkSession::openEditor(const QString& kind, const QString& document) {
    if (kind == QLatin1String("metatiles") && document.startsWith(QLatin1String("metatile/"))) {
        bool ok = false;
        const int index = document.mid(9).toInt(&ok);
        if (ok && index >= 0 && index < 4) return std::make_unique<NutsMilkMetatileModel>(this, index);
        return nullptr;
    }
    if (kind == QLatin1String("playtest")) return std::make_unique<NutsMilkPlaytestModel>(this);
    if (kind == QLatin1String("levels") && document == QLatin1String("table:stage-bonus-steps")) {
        return std::make_unique<nes::RecordTableModel>(
            this, QStringLiteral("stage-bonus-steps"), tr("Bonus-mode collectible Y steps"),
            tr("The stage-indexed value at $C492 is loaded into $8F. Zero selects the standard round path; a nonzero "
               "value enables the bonus round and its stage-entry banner/extra timer display, selects a separate "
               "audio setup branch, and uses the faster timer-divider threshold ($0A instead of $64). Values 1–4 are "
               "also added to or subtracted from each active collectible record’s OAM Y in $5A by $D15D, then written "
               "through $D191 to $0700,Y. These are native counter/step values; real-time cadence and alternate audio "
               "semantics are not claimed."));
    }
    if (kind == QLatin1String("levels") && document == QLatin1String("table:stage-timers")) {
        return std::make_unique<nes::RecordTableModel>(
            this, QStringLiteral("stage-timers"), tr("Stage timer allotments"),
            tr("Raw timer units, not seconds. Stage 6+ shares this sixth value "
               "because the game clamps later stages "
               "to the last record. Allowed values are 1–99: the timer is an "
               "unsigned byte shown in two HUD digits, "
               "and starting at zero would wrap when decremented."));
    }
    if (kind == QLatin1String("levels") && document.startsWith(QLatin1String("level/"))) {
        bool ok = false;
        int n = document.mid(6).toInt(&ok);
        if (ok && n >= 1 && n <= 50) {
            if (selectedStage_ != n) {
                selectedStage_ = n;
                emit selectedStartChanged();
            }
            return std::make_unique<NutsMilkLevelModel>(this, n);
        }
        return nullptr;
    }
    if (kind == QLatin1String("music")) {
        if (document == QLatin1String("noise-0") || document == QLatin1String("noise-1") ||
            document == QLatin1String("noise-2"))
            return std::make_unique<NutsMilkMusicModel>(this, document);
        const auto tracks = bundle_.resource(QStringLiteral("music")).value(QStringLiteral("tracks")).toArray();
        for (const auto& value : tracks)
            if (value.toObject().value(QStringLiteral("id")).toString() == document)
                return std::make_unique<NutsMilkMusicModel>(this, document);
    }
    if (kind == QLatin1String("palettes") &&
        (document == QLatin1String("main-palettes") || document == QLatin1String("stage-palettes"))) {
        const QString title =
            document == QLatin1String("main-palettes") ? tr("Main NES palettes") : tr("Stage palette sets");
        return std::make_unique<NutsMilkPaletteModel>(this, document, title);
    }
    if (kind == QLatin1String("animations") && document.startsWith(QLatin1String("animation/"))) {
        const auto sequence = document.mid(10);
        for (const auto& value : nativePreview_.value(QStringLiteral("animations")).toArray())
            if (value.toObject().value(QStringLiteral("id")).toString() == sequence)
                return std::make_unique<NutsMilkMotionModel>(this, sequence);
        return nullptr;
    }
    if (kind == QLatin1String("animations") && document == QLatin1String("motion/special-actor"))
        return std::make_unique<NutsMilkMotionModel>(this);
    if ((kind == QLatin1String("levels") || kind == QLatin1String("animations")) &&
        document == QLatin1String("table:actor-configurations"))
        return std::make_unique<nes::RecordTableModel>(
            this, QStringLiteral("actor-configurations"), tr("Helicopter settings"),
            tr("The engine selects A when anchor OAM X is below $78, otherwise B. "
               "Direction is applied before the boundary check: left-moving records need X 1–240; "
               "right-moving records need X 0–239 to avoid 8-bit wrap. Sprite, cursor and palette "
               "are the values stored at $CAB6-$CABF."));
    if (kind == QLatin1String("screens") && document == QLatin1String("screen/title"))
        return std::make_unique<NutsMilkScreenModel>(this);
    if (kind == QLatin1String("graphics")) {
        int half = document.section(QLatin1Char('/'), -1).toInt();
        if (half < 0 || half > 1) return nullptr;
        return std::make_unique<nes::ChrTileModel>(
            this, QStringLiteral("graphics"), half * 256, 256,
            half == 0 ? tr("Sprite patterns · PPU $0000") : tr("Background patterns · PPU $1000"), half == 0);
    }
    return nullptr;
}
void NutsMilkSession::setBundle(const nes::Bundle& v, quint64 revision) {
    bundle_ = v;
    revision_ = revision;
    emit contentChanged();
    emit diagnosticsChanged();
    for (const auto& k :
         {QStringLiteral("graphics"), QStringLiteral("levels"), QStringLiteral("screens"), QStringLiteral("music"),
          QStringLiteral("palettes"), QStringLiteral("animations"), QStringLiteral("metatiles")})
        emit documentsChanged(k);
}
bool NutsMilkSession::editBundle(const QString& text, const std::function<void(nes::Bundle&)>& change, QString* error) {
    nes::Bundle next = bundle_;
    try {
        change(next);
        const QString configurationError = actorConfigurationBoundsError(next);
        if (!configurationError.isEmpty()) {
            if (error) *error = configurationError;
            return false;
        }
        for (const QString& id : {QStringLiteral("main-palettes"), QStringLiteral("stage-palettes")}) {
            const QJsonArray pairs = next.resource(id).value(QStringLiteral("mirror_pairs")).toArray();
            const QVector<int> before = bundle_.tableValues(id);
            const QVector<int> after = next.tableValues(id);
            for (const auto& value : pairs) {
                const QJsonArray pair = value.toArray();
                if (pair.size() != 2) continue;
                const int a = pair.at(0).toInt(-1);
                const int b = pair.at(1).toInt(-1);
                if (a < 0 || b < 0 || a >= after.size() || b >= after.size()) continue;
                if (after.at(a) != before.value(a)) next.setTableValue(id, b, after.at(a));
                else if (after.at(b) != before.value(b)) next.setTableValue(id, a, after.at(b));
            }
        }
    } catch (const std::exception& e) {
        if (error) *error = QString::fromUtf8(e.what());
        return false;
    }
    if (next == bundle_) return true;
    undoStack()->push(new sdk::SnapshotCommand<nes::Bundle>(
        [this](const nes::Bundle& v, quint64 revision) { setBundle(v, revision); }, bundle_, revision_, next,
        nextRevision_++, text));
    return true;
}
QVector<nes::PreviewPalette> NutsMilkSession::previewPalettes(const QString&, bool sprites) const {
    QVector<nes::PreviewPalette> result;
    const QVector<int> main = bundle_.tableValues(QStringLiteral("main-palettes"));
    if (sprites) {
        for (int palette = 4; palette < 8; ++palette) {
            result << nes::PreviewPalette{tr("Sprite palette %1").arg(palette - 3), main.mid(palette * 4, 4)};
        }
        return result;
    }
    const QVector<int> stages = bundle_.tableValues(QStringLiteral("stage-palettes"));
    for (int set = 0; set < 4; ++set) {
        QVector<int> effective = main;
        for (int i = 0; i < 8 && 8 + i < effective.size(); ++i)
            effective[8 + i] = stages.value(set * 8 + i, effective.at(8 + i));
        for (int palette = 0; palette < 4; ++palette) {
            result << nes::PreviewPalette{tr("Stage set %1 · background %2").arg(set + 1).arg(palette + 1),
                                          effective.mid(palette * 4, 4)};
        }
    }
    return result;
}

QStringList NutsMilkSession::paletteRowLabels(const QString& table) const {
    if (table == QLatin1String("main-palettes"))
        return {tr("BG 0"),     tr("BG 1"),     tr("BG 2"),     tr("BG 3"),
                tr("Sprite 0"), tr("Sprite 1"), tr("Sprite 2"), tr("Sprite 3")};
    if (table == QLatin1String("stage-palettes")) {
        QStringList rows;
        for (int set = 0; set < 4; ++set) {
            rows << tr("Stage set %1 · BG 2").arg(set + 1) << tr("Stage set %1 · BG 3").arg(set + 1);
        }
        return rows;
    }
    return {};
}

QVector<sdk::PaletteSample> NutsMilkSession::paletteSamples(const QString& table) const {
    QVector<sdk::PaletteSample> result;
    if (table == QLatin1String("main-palettes")) {
        auto* session = const_cast<NutsMilkSession*>(this);
        const QImage title = NutsMilkScreenModel(session).render();
        const QVector<int> colors = bundle_.tableValues(table);
        int spriteTile = 0;
        QVector<quint8> spritePixels;
        for (; spriteTile < 256; ++spriteTile) {
            spritePixels = bundle_.tilePixels(QStringLiteral("graphics"), spriteTile);
            if (std::any_of(spritePixels.cbegin(), spritePixels.cend(), [](quint8 pen) { return pen != 0; })) break;
        }
        for (int row = 0; row < 8; ++row) {
            sdk::PaletteSample sample;
            sample.row = row;
            sample.label = paletteRowLabels(table).value(row);
            if (row < 4) {
                sdk::PaletteSample gameplay;
                gameplay.row = row;
                gameplay.label = tr("Stage 01 · %1").arg(paletteRowLabels(table).value(row));
                gameplay.caption = tr("Stage 01 · main palette plus its stage override");
                gameplay.image = NutsMilkLevelModel(session, 1).render();
                result << gameplay;

                sample.label = tr("Title · %1").arg(sample.label);
                sample.caption =
                    tr("Title/menu · runtime palette writes at $3F06, "
                       "$3F07 and $3F0D are visible here");
                sample.image = title;
                result << sample;
                continue;
            } else {
                sample.caption =
                    tr("CHR sprite-bank tile %1 · palette preview only").arg(spriteTile, 2, 16, QLatin1Char('0'));
                sample.image = QImage(8, 8, QImage::Format_ARGB32);
                for (int y = 0; y < 8; ++y) {
                    for (int x = 0; x < 8; ++x) {
                        const int pen = spritePixels.value(y * 8 + x);
                        sample.image.setPixelColor(
                            x, y,
                            pen == 0 ? QColor(Qt::transparent)
                                     : QColor::fromRgb(nes::masterColor(colors.value(row * 4 + pen, 0x0f))));
                    }
                }
            }
            result << sample;
        }
        return result;
    }
    if (table == QLatin1String("stage-palettes")) {
        auto* session = const_cast<NutsMilkSession*>(this);
        for (int row = 0; row < 8; ++row) {
            const int stage = row / 2 + 1;
            sdk::PaletteSample sample;
            sample.row = row;
            sample.label = paletteRowLabels(table).value(row);
            sample.caption = tr("Stage %1 · effective gameplay palette").arg(stage, 2, 10, QLatin1Char('0'));
            sample.image = NutsMilkLevelModel(session, stage).render();
            result << sample;
        }
    }
    return result;
}
bool NutsMilkSession::save(QString* error) {
    if (!project_.validateEditablePaths(error) || !project_.validateWritePath(bundlePath_, error)) return false;
    try {
        bundle_.save(project_, bundlePath_);
    } catch (const std::exception& e) {
        if (error) *error = QString::fromUtf8(e.what());
        return false;
    }
    saved_ = bundle_;
    undoStack()->setClean();
    for (const auto& k :
         {QStringLiteral("graphics"), QStringLiteral("levels"), QStringLiteral("screens"), QStringLiteral("music"),
          QStringLiteral("palettes"), QStringLiteral("animations"), QStringLiteral("metatiles")})
        emit documentsChanged(k);
    return true;
}
void NutsMilkSession::build() {
    runBuild([](bool) {}, true);
}
}  // namespace rl::nuts_milk
