// Open ROM keeps a usable fallback when Kit is unavailable or fails, asks
// before creating a project, reuses remembered projects, and respects cancel.
// All ROM bytes, settings and project files belong to this test's temp folder.
#include "editors/table_editor.hpp"
#include "editors/sequencer_editor.hpp"
#include "editors/editor_view.hpp"
#include <QScrollArea>
#include "frame/studio_dialog.hpp"
#include "widgets/primary_button.hpp"
#include "rom/rom_plugin.hpp"
#include "rom/rom_session.hpp"
#include "shell/tas_editor.hpp"
#include "runtime/tool_locator.hpp"
#include "runtime/emulator_runner.hpp"
#include "sdk/plugin.hpp"
#include "sdk/project_file.hpp"
#include "shell/main_window.hpp"
#include "shell/side_panels.hpp"
#include "shell/inspector_panel.hpp"
#include "editors/tilemap_editor.hpp"
#include "sdk/editor_model.hpp"
#include "widgets/project_input.hpp"

#include <QAbstractButton>
#include <QApplication>
#include <QCloseEvent>
#include <QCryptographicHash>
#include <QJsonDocument>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QIntValidator>
#include <QJsonObject>
#include <QLineEdit>
#include <QMouseEvent>
#include <QPushButton>
#include <QTableView>
#include <QAction>
#include <QSettings>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QThread>
#include <QTimer>
#include <QUndoStack>

#include <iostream>

namespace {
int failures = 0;
void expect(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAIL: " << message << '\n';
        ++failures;
    }
}

void runCase(const QString& mode, bool accept, bool close = false, bool repeat = false) {
    QTemporaryDir home;
    expect(home.isValid(), "the test home exists");
    qputenv("RETROLARIUM_STUDIO_HOME", home.path().toUtf8());
    qputenv("RETROLARIUM_ROM_TEST_MODE", mode.toUtf8());
    const QString marker = home.filePath(QStringLiteral("started"));
    qputenv("RETROLARIUM_ROM_TEST_MARKER", marker.toUtf8());
    QSettings().clear();

    const QString rom = home.filePath(QStringLiteral("example.nes"));
    QFile image(rom);
    QByteArray bytes(16 + 16384, '\0');
    bytes.replace(0, 4, QByteArray("NES\x1a", 4));
    bytes[4] = 1;
    expect(image.open(QIODevice::WriteOnly) && image.write(bytes) == bytes.size(), "a synthetic ROM is written");
    image.close();
    if (mode == QLatin1String("missing")) {
#ifdef Q_OS_WIN
        const QString kit = home.filePath(QStringLiteral("rltool.cmd"));
#else
        const QString kit = home.filePath(QStringLiteral("rltool.py"));
#endif
        QFile stub(kit);
        expect(stub.open(QIODevice::WriteOnly), "the unavailable Kit fixture is written");
        stub.close();
        qputenv("RETROLARIUM_KIT", kit.toUtf8());
        QString error;
        expect(rl::runtime::ToolLocator::kitCommand({}, home.path(), &error).program.isEmpty(),
               "Kit is unavailable in the fixture");
    } else {
        qputenv("RETROLARIUM_KIT", QCoreApplication::applicationFilePath().toUtf8());
    }

    const bool cancelled = mode == QLatin1String("wait");
    const bool unknown = mode == QLatin1String("unknown");
    for (int attempt = 0; attempt < (repeat ? 2 : 1); ++attempt) {
        rl::shell::MainWindow window;
        int questions = 0;
        bool finished = false;
        QTimer timer;
        timer.setInterval(10);
        QObject::connect(&timer, &QTimer::timeout, &window, [&] {
            if (cancelled && QFile::exists(marker) && window.isBusy()) window.cancel();
            auto* dialog = qobject_cast<rl::frame::MessageDialog*>(QApplication::activeModalWidget());
            if (!dialog) return;
            ++questions;
            if (close) {
                dialog->reject();
            } else {
                const QString answer = accept ? QStringLiteral("Open the ROM") : QStringLiteral("Cancel");
                for (auto* button : dialog->findChildren<QAbstractButton*>()) {
                    if (button->text() == answer) {
                        button->click();
                        return;
                    }
                }
                expect(false, "the fallback dialog has an explicit answer");
                dialog->reject();
            }
        });
        timer.start();
        QTimer::singleShot(8000, &window, [&] {
            finished = true;
            expect(false, "opening the ROM finishes in time");
            if (auto* modal = qobject_cast<QDialog*>(QApplication::activeModalWidget())) modal->reject();
            window.cancel();
        });
        window.openRomFile(rom);
        QElapsedTimer elapsed;
        elapsed.start();
        while (!finished) {
            QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
            if (!window.isBusy() && (questions || window.hasProject() || elapsed.elapsed() > 1500)) break;
            QThread::msleep(1);
        }
        timer.stop();
        expect(questions == (cancelled || unknown ? 0 : 1), "only a Kit failure asks once");
        const bool opened = unknown || (!cancelled && accept && !close);
        expect(window.hasProject() == opened, "only an accepted fallback or an unknown ROM opens a project");
        const QString root = home.filePath(QStringLiteral("Documents/Retrolarium/ROMs"));
        const QStringList folders = QDir(root).entryList(QDir::Dirs | QDir::NoDotAndDotDot);
        expect(folders.size() == (opened ? 1 : 0), "cancel creates nothing and remembered projects are reused");
    }
    std::cout << "checked " << mode.toStdString() << " accept=" << accept << " close=" << close << '\n';
}
}  // namespace

namespace rl::shell {

class ProjectActionsTest {
public:
    static void rememberedRoms() {
        QTemporaryDir home;
        if (!home.isValid()) {
            expect(false, "temporary home");
            return;
        }
        qputenv("RETROLARIUM_STUDIO_HOME", home.path().toUtf8());
        qputenv("RETROLARIUM_KIT", QCoreApplication::applicationFilePath().toUtf8());
        qputenv("RETROLARIUM_ROM_TEST_MODE", "unknown");
        QSettings settings;
        settings.clear();
        const auto write = [&](const QString& name, const QByteArray& data) {
            QFile output(home.filePath(name));
            expect(output.open(QIODevice::WriteOnly) && output.write(data) == data.size(), "write ROM fixture");
            return output.fileName();
        };
        const auto digest = [](const QByteArray& data) {
            return QCryptographicHash::hash(data, QCryptographicHash::Sha256).toHex();
        };
        const QByteArray a(64, 'A'), b(64, 'B'), c(64, 'C');
        const QString original = write(QStringLiteral("original.bin"), a);
        const QString edited = write(QStringLiteral("edited.bin"), b);
        const QString latest = write(QStringLiteral("latest.bin"), c);
        write(QStringLiteral("working.bin"), a);
        const QString project =
            write(QStringLiteral("game.rlj"),
                  QByteArray("[project]\nprofile = \"rom.v1\"\nname = \"Example\"\n[source]\nrom = \"working.bin\"\n"
                             "original = \"original.bin\"\nsha256 = \"") +
                      digest(a) + "\"\n");
        const QString key = QStringLiteral("romProjects/");
        settings.setValue(key + QString::fromLatin1(digest(a)), project);
        {
            MainWindow window;
            if (!window.openProjectFile(project)) {
                expect(false, "open remembered project");
                return;
            }
            auto* session = static_cast<rom::RomSession*>(window.session_.get());
            QString error;
            session->write(0, b, QStringLiteral("B"));
            expect(session->save(&error), "save B");
            session->write(0, c, QStringLiteral("C"));
            expect(session->save(&error), "save C");
            expect(!settings.contains(key + QString::fromLatin1(digest(b))), "forget the previous edit");
        }
        // Simulate an association left by an older Studio.
        settings.setValue(key + QString::fromLatin1(digest(b)), project);
        const auto open = [&](const QString& input, const QByteArray& expected, bool reuse,
                              const QString& broken = {}) {
            MainWindow window;
            window.openRomFile(input);
            QElapsedTimer elapsed;
            elapsed.start();
            while (window.isBusy() && elapsed.elapsed() < 8000) {
                QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
                QThread::msleep(1);
            }
            expect(window.hasProject() && (window.projectPath_ == project) == reuse &&
                       static_cast<rom::RomSession*>(window.session_.get())->rom() == expected,
                   "open the intended ROM version");
            if (!broken.isEmpty()) {
                expect(window.projectPath_ != broken && !window.hostMessages_.isEmpty() &&
                           window.hostMessages_.last().severity == sdk::Severity::Warning &&
                           window.hostMessages_.last().message.contains(QFileInfo(broken).fileName()),
                       "a damaged association is reported after opening the selected image");
            }
        };
        open(original, c, true);
        open(latest, c, true);
        open(edited, b, false);
        const auto invalid = [&](const QByteArray& source) {
            QString error;
            const auto file = sdk::ProjectFile::parse(
                QString::fromUtf8("[project]\nprofile = \"rom.v1\"\n[source]\n" + source), project, &error);
            return !file.isValid() && !error.isEmpty();
        };
        expect(invalid("rom = \"./original.bin\"\noriginal = \"original.bin\"\n"),
               "a working image must not replace its original");
        expect(invalid("rom = \"\"\n"), "a remembered project must identify its working image");

        for (const bool matching : {true, false}) {
            const QByteArray bytes(64, matching ? 'D' : 'E');
            const QString stem = matching ? QStringLiteral("same") : QStringLiteral("different");
            const QString input = write(stem + QStringLiteral(".bin"), bytes);
            const QString folder = QStringLiteral("Documents/Retrolarium/ROMs/") + stem;
            expect(QDir().mkpath(home.filePath(folder)), "create damaged association folder");
            const QString broken =
                write(folder + QLatin1Char('/') + stem + QStringLiteral(".rlj"),
                      QByteArray("[project]\nprofile = \"rom.v1\"\n[source]\nrom = \"\"\nsha256 = \"") +
                          digest(matching ? bytes : a) + "\"\n");
            settings.setValue(key + QString::fromLatin1(digest(bytes)), broken);
            open(input, bytes, false, broken);
        }

        for (const bool missing : {true, false}) {
            const QByteArray bytes(64, missing ? 'F' : 'G');
            const QString stem = missing ? QStringLiteral("missing-working") : QStringLiteral("bad-original");
            const QString input = write(stem + QStringLiteral(".bin"), bytes);
            const QString folder = QStringLiteral("Documents/Retrolarium/ROMs/") + stem;
            expect(QDir().mkpath(home.filePath(folder)), "create unusable project folder");
            const QString broken = write(folder + QLatin1Char('/') + stem + QStringLiteral(".rlj"),
                                         QByteArray("[project]\nprofile = \"rom.v1\"\n[source]\nrom = "
                                                    "\"working.bin\"\noriginal = \"original.bin\"\nsha256 = \"") +
                                             digest(bytes) + "\"\n");
            write(folder + QStringLiteral("/original.bin"), missing ? bytes : a);
            if (!missing) write(folder + QStringLiteral("/working.bin"), bytes);
            settings.setValue(key + QString::fromLatin1(digest(bytes)), broken);
            open(input, bytes, false, broken);
            expect(QFile::exists(broken), "recovery preserves the old project");
            settings.remove(key + QString::fromLatin1(digest(bytes)));
            // Also cover discovery by the automatic project folder alone.
            const QString second = write(stem + QStringLiteral("-2.bin"), bytes);
            open(second, bytes, false);
        }

        const QString revision = QStringLiteral("game/.retrolarium/jp/");
        expect(QDir().mkpath(home.filePath(revision)), "create revision folder");
        write(QStringLiteral("game/game.rlj"), "schema = \"retrolarium.game\"\n");
        write(revision + QStringLiteral("working.bin"), c);
        const QString restored =
            write(revision + QStringLiteral("project.rlj"),
                  "[project]\nprofile = \"rom.v1\"\nname = \"Restored\"\n[source]\nrom = \"working.bin\"\n");
        settings.setValue(QStringLiteral("sourceProjects/") + QString::fromLatin1(digest(a)), restored);
        open(original, c, false);
        expect(QFile::exists(home.filePath(QStringLiteral("restored"))), "retry a missing image with the selected ROM");
    }
    static void run() {
        QTemporaryDir home;
        if (!home.isValid()) {
            expect(false, "temporary project directory");
            return;
        }
        const QString path = home.filePath(QStringLiteral("game.rlj"));
        const auto write = [](const QString& name, const QByteArray& data) {
            QFile output(name);
            return output.open(QIODevice::WriteOnly) && output.write(data) == data.size();
        };
        expect(write(path,
                     "[project]\nprofile = \"rom.v1\"\nname = \"Example\"\nplatform = \"nes\"\n[source]\nrom = "
                     "\"game.bin\"\n") &&
                   write(home.filePath(QStringLiteral("game.bin")), QByteArray(64, '\0')),
               "synthetic project");
        MainWindow window;
        if (!window.openProjectFile(path)) {
            expect(false, "open the synthetic project");
            return;
        }
        const auto session = [&] { return static_cast<rom::RomSession*>(window.session_.get()); };
        {
            class Notes final : public sdk::SequencerModel {
            public:
                QString title() const override { return {}; }
                sdk::Inspection inspect() const override { return {}; }
                QString chipLabel() const override { return {}; }
                QVector<sdk::SequencerChannel> channels() const override { return {}; }
                int currentChannel() const override { return 0; }
                void setCurrentChannel(int) override {}
                QVector<sdk::SequencerNote> notes(int) const override { return {{QStringLiteral("note"), 0, 4, 95}}; }
                bool editNote(const QString&, int pitch, int) override {
                    draft = pitch;
                    return true;
                }
                void endEdit() override {
                    ++commits;
                    saved = draft;
                }
                int draft = 95, saved = 95, commits = 0;
            } notes;
            QScrollArea scroll;
            editors::PianoRoll roll(&notes, &scroll, window.editor_.get());
            QMouseEvent press(QEvent::MouseButtonPress, QPointF(44, 5), Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
            QMouseEvent move(QEvent::MouseMove, QPointF(44, 15), Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
            QMouseEvent release(QEvent::MouseButtonRelease, QPointF(44, 15), Qt::LeftButton, Qt::NoButton,
                                Qt::NoModifier);
            QApplication::sendEvent(&roll, &press);
            QApplication::sendEvent(&roll, &move);
            expect(notes.draft == 94 && window.commitInput() && notes.saved == 94,
                   "commit the pending note before Play");
            QApplication::sendEvent(&roll, &release);
            expect(notes.commits == 1, "mouse release does not commit the note twice");
        }
        // A toolbar action or Ctrl+S may leave the editor focused. Exercise
        // a real focus-out callback with no other modification in the session.
        window.show();
        QLineEdit input(&window);
        input.setProperty("projectInput", true);
        QObject::connect(&input, &QLineEdit::editingFinished, &window, [&] {
            if (input.isModified()) {
                input.setModified(false);
                session()->write(4, input.text().toLatin1(), QStringLiteral("Pending field"));
            }
        });
        input.show();
        window.activateWindow();
        input.setFocus();
        QCoreApplication::processEvents();
        QIntValidator range(16, 48, &input);
        input.setValidator(&range);
        input.insert(QStringLiteral("1"));
        window.saveAction_->trigger();
        expect(input.isModified() && input.text() == QStringLiteral("1") && !window.hostMessages_.isEmpty() &&
                   window.hostMessages_.last().message.contains(QStringLiteral("16")) &&
                   window.hostMessages_.last().message.contains(QStringLiteral("48")),
               "an incomplete number keeps the input and explains the range");
        const auto initialKind = window.kind_;
        const auto initialDocument = window.document_;
        window.rail_->kindChosen(QStringLiteral("other"));
        expect(window.kind_ == initialKind && window.document_ == initialDocument && input.hasFocus() &&
                   input.isModified() && input.text() == "1",
               "section navigation keeps an incomplete number");
        expect(!window.emulatorKind().isEmpty(), "synthetic project has Playtest");
        using Mode = runtime::MovieRequest::Mode;
        for (Mode mode : {Mode::Record, Mode::Play, Mode::Resume}) {
            input.clearFocus();
            window.launchMovie({}, int(mode), {}, {}, 0, false, {}, {});
            expect(window.kind_ == initialKind && window.document_ == initialDocument && input.hasFocus() &&
                       input.isModified() && input.text() == "1",
                   "movie plan cannot replace an incomplete inspector value");
        }
        input.setValidator(nullptr);
        input.clear();
        input.insert(QStringLiteral("P"));
        expect(input.hasFocus() && window.saveAction_->isEnabled(), "save available for the first pending edit");
        window.saveAction_->trigger();
        QFile saved(home.filePath(QStringLiteral("game.bin")));
        expect(saved.open(QIODevice::ReadOnly) && saved.readAll().mid(4, 1) == "P" && !session()->isModified(),
               "save commits input before writing the project");
        saved.close();
        QObject::disconnect(&input, &QLineEdit::editingFinished, &window, nullptr);
        ui::bindProjectInput(&input, [&] {
            if (input.text().size() > 1) return false;
            session()->write(4, input.text().toLatin1(), QStringLiteral("Pending field"));
            return true;
        });
        input.setFocus();
        input.insert(QStringLiteral("Q"));
        window.documents_->documentChosen(QStringLiteral("other"));
        expect(window.document_ == initialDocument && input.hasFocus() && input.isModified() && input.text() == "PQ",
               "document navigation keeps a rejected project field");
        expect(!window.confirmDiscard() && input.hasFocus() && input.isModified() && input.text() == "PQ",
               "a model refusal preserves the pending text and stops closing");
        input.selectAll();
        input.insert(QStringLiteral("Q"));
        window.updateDirtyState();
        window.undoAction_->trigger();
        expect(session()->rom().at(4) == 'P' && session()->undoStack()->canRedo(),
               "toolbar undo commits then undoes the focused input");
        window.redoAction_->trigger();
        expect(session()->rom().at(4) == 'Q', "redo restores the input");
        session()->undoStack()->undo();
        input.hide();

        {
            class Map final : public sdk::TileMapModel {
            public:
                QString title() const override { return {}; }
                sdk::Inspection inspect() const override { return {}; }
                QSize gridSize() const override { return {2, 1}; }
                QSize cellSize() const override { return {8, 8}; }
                QVector<sdk::Tool> tools() const override { return {}; }
                QImage render() const override { return {}; }
            } map;
            editors::MapCanvas canvas(&map);
            QLineEdit draft(window.inspector_);
            draft.setValidator(&range);
            draft.setProperty("projectInput", true);
            draft.show();
            draft.insert(QStringLiteral("1"));
            QMouseEvent press(QEvent::MouseButtonPress, QPointF(12, 4), Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
            expect(window.eventFilter(&canvas, &press) && draft.hasFocus() && draft.isModified(),
                   "map selection leaves incomplete inspector input on the old cell");
        }

        {
            class RejectingTable final : public sdk::TableModel {
            public:
                QString title() const override { return {}; }
                sdk::Inspection inspect() const override { return {}; }
                QVector<sdk::TableColumn> columns() const override {
                    sdk::TableColumn column;
                    column.editable = true;
                    return {column};
                }
                int rowCount() const override { return 1; }
                int currentRow() const override { return 0; }
                void setCurrentRow(int) override {}
                QString cell(int, int) const override { return {}; }
                bool setCell(int, int, const QString&, QString* reason) override {
                    *reason = QStringLiteral("Unsupported character");
                    return false;
                }
            } model;
            editors::TableAdapter adapter(&model);
            QTableView table(&window);
            table.setModel(&adapter);
            table.setItemDelegate(new editors::TableDelegate(&model, &table));
            table.show();
            table.setFocus();
            table.edit(adapter.index(0, 0));
            auto* cell = table.findChild<QLineEdit*>();
            expect(cell != nullptr, "a real table input opens");
            if (cell) {
                cell->setFocus();
                cell->insert(QStringLiteral("?"));
                for (auto* button :
                     QVector<QAbstractButton*>{window.buildButton_, window.playButton_, window.playSelectedButton_}) {
                    expect(!(button->focusPolicy() & Qt::ClickFocus), "toolbar preserves focus until click");
                    // The synthetic ROM session has no build or play action.
                    // Exercise the same gate on the actual toolbar click.
                    const bool enabled = button->isEnabled();
                    button->setEnabled(true);
                    bool rejected = false;
                    auto connection = QObject::connect(button, &QAbstractButton::clicked, &table,
                                                       [&] { rejected = !window.commitInput(); });
                    QMouseEvent down(QEvent::MouseButtonPress, button->rect().center(), Qt::LeftButton, Qt::LeftButton,
                                     Qt::NoModifier);
                    QMouseEvent up(QEvent::MouseButtonRelease, button->rect().center(), Qt::LeftButton, Qt::NoButton,
                                   Qt::NoModifier);
                    QApplication::sendEvent(button, &down);
                    QApplication::sendEvent(button, &up);
                    QObject::disconnect(connection);
                    button->setEnabled(enabled);
                    expect(rejected && cell->hasFocus() && cell->text() == QStringLiteral("?"),
                           "rejected table text survives a click");
                }
            }
        }

        QStringList answers;
        QTimer timer;
        QObject::connect(&timer, &QTimer::timeout, &window, [&] {
            auto* dialog = qobject_cast<frame::MessageDialog*>(QApplication::activeModalWidget());
            if (!dialog) return;
            const QString answer = answers.isEmpty() ? QString() : answers.takeFirst();
            for (auto* button : dialog->findChildren<QAbstractButton*>()) {
                if (!answer.isEmpty() && button->text() == answer) {
                    button->click();
                    return;
                }
            }
            expect(false, "expected a specific question while changing projects");
            dialog->reject();
        });
        timer.start(10);

        // The handoff after Kit prepared the current revision. A late edit is
        // saved in the handoff dialog and must be in the replacement session.
        session()->write(0, "A", QStringLiteral("Edit"));
        answers << QStringLiteral("Save");
        expect(window.openProjectFile(path, true) && answers.isEmpty() && session()->rom().at(0) == 'A',
               "a late save is visible in the reopened project");
        session()->write(1, "B", QStringLiteral("Edit"));
        QString error;
        expect(session()->save(&error) && window.openProjectFile(path, true) && session()->rom().startsWith("AB"),
               "the next save retains the first edit");

        // A file picker abandoned after Don't save must not authorise the
        // next Open action to discard the same edits.
        session()->write(2, "C", QStringLiteral("Edit"));
        answers << QStringLiteral("Don't save");
        expect(window.confirmDiscard() && answers.isEmpty(), "first open answered");
        answers << QStringLiteral("Cancel");
        window.openProject(path);
        expect(answers.isEmpty() && session()->isModified() && session()->rom().startsWith("ABC"),
               "a new open asks again and keeps the edits on cancel");

        {
            QTemporaryDir first, second;
            QString snapshotError;
            const auto before = session()->rom();
            const QString image = session()->prepareMovieRom(first.path(), &snapshotError);
            QFile snapshot(image), working(home.filePath(QStringLiteral("game.bin")));
            expect(snapshotError.isEmpty() && snapshot.open(QIODevice::ReadOnly) && snapshot.readAll() == before,
                   "Movie snapshots contain current unsaved edits");
            expect(working.open(QIODevice::ReadOnly) && working.readAll() != before && session()->isModified(),
                   "taking a Movie snapshot keeps disk and dirty state unchanged");
            session()->write(3, "D", QStringLiteral("Later edit"));
            const QString other = session()->prepareMovieRom(second.path(), &snapshotError);
            snapshot.seek(0);
            QFile later(other);
            expect(image != other && snapshot.readAll() == before && later.open(QIODevice::ReadOnly) &&
                       later.readAll() == session()->rom(),
                   "another playback cannot overwrite the running Movie image");
            session()->undoStack()->undo();
        }

        const QString title = QStringLiteral("Take");
        std::shared_ptr<QLockFile> firstLock, secondLock;
        const QString active = MainWindow::movieFileName(home.path(), title, {}, &firstLock);
        const QString next = MainWindow::movieFileName(home.path(), title, {}, &secondLock);
        expect(firstLock && secondLock && active != next && !QFile::exists(active),
               "a recording reserves its name before the first save");
        secondLock.reset();
        expect(write(active, "# retrolarium movie 1\nplatform nes\nsource mame\nframes 1\noffset 0\n---\n1 00 00\n") &&
                   MainWindow::movieFileName(home.path(), title, {}, &secondLock) == next,
               "the saved first take keeps its name");
        const QString sha1(40, QLatin1Char('a'));
        const QJsonObject plan{
            {QStringLiteral("movies_dir"), home.path()},
            {QStringLiteral("rom"), QJsonObject{{QStringLiteral("sha1"), sha1}}},
            {QStringLiteral("plan"), QJsonObject{{QStringLiteral("machine"), QStringLiteral("nespal")}}}};
        QString header = QStringLiteral("platform nes\nsource mame\n");
        const QString take = MainWindow::resumeMovieFile(active, plan, next, &header, &error, &firstLock);
        QFile original(active);
        QFile resumed(take);
        expect(!take.isEmpty() && take != active && take != next && original.open(QIODevice::ReadOnly) &&
                   resumed.open(QIODevice::ReadOnly) && original.readAll() == resumed.readAll(),
               "resume without a revision preserves the original and the reserved take");
        expect(header.contains(QStringLiteral("rom ") + sha1) && header.contains(QStringLiteral("machine nespal")),
               "the next save records the selected revision and machine");
        const QString bound = header;
        expect(MainWindow::resumeMovieFile(take, plan, {}, &header, &error, &firstLock) == take && header == bound,
               "a bound take continues in place without duplicate fields");
        original.close();
        resumed.close();
        const QString working = home.filePath(QStringLiteral("working.rlmovie"));
        window.tasEditor_ = new TasEditorWindow(window.emulator_, &window);
        auto* editor = window.tasEditor_;
        if (!QFile::copy(active, working) || !editor->open(working, active, &error)) {
            expect(false, "open a synthetic movie");
            return;
        }
        editor->insertFrame();
        answers << QStringLiteral("Don't save") << QStringLiteral("Cancel");
        QCloseEvent close;
        window.closeEvent(&close);
        expect(!close.isAccepted() && answers.isEmpty() && editor->isModified() && editor->undoStack()->canUndo(),
               "cancelling the project close keeps the movie edits and undo history");
        answers << QStringLiteral("Don't save") << QStringLiteral("Save");
        window.closeEvent(&close);
        expect(close.isAccepted() && answers.isEmpty() && !editor->isModified() && !editor->undoStack()->canUndo(),
               "discard the movie only on a committed close");
    }
};

}  // namespace rl::shell

int main(int argc, char** argv) {
    if (argc >= 3 && QByteArray(argv[1]) == "studio" && QByteArray(argv[2]) == "prepare") {
        QCoreApplication app(argc, argv);
        const auto args = app.arguments();
        const QDir home(qEnvironmentVariable("RETROLARIUM_STUDIO_HOME"));
        if (!args.contains(QStringLiteral("--rom"))) {
            std::cout << "{\"status\":\"needs-rom\"}";
            return 0;
        }
        if (args.last() != home.filePath(QStringLiteral("original.bin"))) return 1;
        QFile marker(home.filePath(QStringLiteral("restored")));
        if (!marker.open(QIODevice::WriteOnly)) return 1;
        std::cout << QJsonDocument(QJsonObject{{QStringLiteral("status"), QStringLiteral("ready")},
                                               {QStringLiteral("project"),
                                                home.filePath(QStringLiteral("game/.retrolarium/jp/project.rlj"))}})
                         .toJson()
                         .constData();
        return 0;
    }
    if (argc >= 3 && QByteArray(argv[1]) == "studio" && QByteArray(argv[2]) == "identify") {
        const QByteArray mode = qgetenv("RETROLARIUM_ROM_TEST_MODE");
        if (mode == "wait") {
            QFile marker(QString::fromUtf8(qgetenv("RETROLARIUM_ROM_TEST_MARKER")));
            if (!marker.open(QIODevice::WriteOnly)) return 2;
            marker.close();
            QThread::sleep(10);
        }
        if (mode == "failure") {
            std::cerr << "Kit identification failed\n";
            return 1;
        }
        std::cout << (mode == "unknown" ? "{\"matches\":[]}" : "invalid response");
        return 0;
    }
    QApplication app(argc, argv);
    app.setQuitOnLastWindowClosed(false);
    QStandardPaths::setTestModeEnabled(true);
    QTemporaryDir settings;
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, settings.path());
    QCoreApplication::setOrganizationName(QStringLiteral("RetrolariumTests"));
    QCoreApplication::setApplicationName(QStringLiteral("RomOpening"));
    qunsetenv("RETROLARIUM_DEV");
    qunsetenv("RETROLARIUM_TEST_HOOKS");
    rl::rom::registerPlugin(rl::sdk::PluginRegistry::instance());
    rl::shell::ProjectActionsTest::run();
    if (app.arguments().contains(QStringLiteral("--project-actions"))) return failures == 0 ? 0 : 1;
    runCase(QStringLiteral("missing"), false);
    runCase(QStringLiteral("missing"), true, false, true);
    runCase(QStringLiteral("failure"), false);
    runCase(QStringLiteral("failure"), true);
    runCase(QStringLiteral("malformed"), true);
    runCase(QStringLiteral("malformed"), false, true);
    rl::shell::ProjectActionsTest::rememberedRoms();
    runCase(QStringLiteral("unknown"), true);
    runCase(QStringLiteral("wait"), false);
    return failures == 0 ? 0 : 1;
}
