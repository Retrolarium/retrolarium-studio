#include "library_layout_checks.hpp"
#include "builtin_plugins.hpp"
#include "editors/library_sheet.hpp"
#include "editors/mime.hpp"
#include "editors/tilemap_editor.hpp"
#include "editors/tile_editor.hpp"
#include "editors/composition_editor.hpp"
#include "editors/sequencer_editor.hpp"
#include "frame/dll_search.hpp"
#include "sdk/editor_model.hpp"
#include "sdk/kit_session.hpp"
#include "runtime/process_runner.hpp"
#include "shell/main_window.hpp"
#include "shell/settings_dialog.hpp"
#include "theme/brand.hpp"
#include "theme/theme.hpp"
#include "theme/typography.hpp"
#include "widgets/document_list.hpp"
#include "widgets/primary_button.hpp"

#include <QAbstractButton>
#include <QAbstractItemModel>
#include <QAction>
#include <QApplication>
#include <QComboBox>
#include <QClipboard>
#include <QMimeData>
#include <QTableView>
#include <QCommandLineParser>
#include <QCryptographicHash>
#include <QCursor>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QKeySequence>
#include <QFontInfo>
#include <QLabel>
#include <QLineEdit>
#include <QMenu>
#include <QMenuBar>
#include <QMap>
#include <QWindow>
#include <QPlainTextEdit>
#include <QPointer>
#include <QPushButton>
#include <QSaveFile>
#include <QScreen>
#include <QScrollArea>
#include <QScrollBar>
#include <QSettings>
#include <QStandardPaths>
#include <QSet>
#include <QTimer>
#include <QToolButton>
#include <QTranslator>
#include <QtTest/QtTest>
#include <QtMath>

#ifdef Q_OS_WIN
#include <QtCore/qt_windows.h>
#endif

#include <algorithm>
#include <functional>
#include <memory>
#include <stdexcept>

namespace rl::shell {
#ifdef Q_OS_MACOS
qint64 guiClipboardChangeCount();
#endif
namespace {

constexpr int kPollMs = 25;

// Preserve advertised clipboard formats in memory only. If another application
// copies while this test runs, its newer clipboard takes precedence.
class ClipboardSnapshot final {
public:
    ClipboardSnapshot() : clipboard_(QApplication::clipboard()), previous_(std::make_unique<QMimeData>()) {
        if (const QMimeData* mime = clipboard_->mimeData()) {
            for (const auto& format : mime->formats()) previous_->setData(format, mime->data(format));
            if (mime->hasImage()) previous_->setImageData(mime->imageData());
            if (mime->hasColor()) previous_->setColorData(mime->colorData());
        }
#ifdef Q_OS_MACOS
        originalSerial_ = guiClipboardChangeCount();
#endif
        connection_ = QObject::connect(clipboard_, &QClipboard::dataChanged, qApp, [this] { ++changes_; });
    }
    ~ClipboardSnapshot() {
        restore();
        QObject::disconnect(connection_);
    }
    bool copied() const {
#ifdef Q_OS_MACOS
        // Qt Cocoa deliberately reports ownsClipboard() as false. The native
        // pasteboard serial still identifies a new copy and later replacements.
        return changes_ > 0 && guiClipboardChangeCount() != originalSerial_;
#else
        return changes_ > 0 && clipboard_->ownsClipboard();
#endif
    }
    void rememberTestCopy() {
        if (!copied()) throw std::runtime_error("The real Copy shortcut did not own new clipboard content");
        owned_ = clipboard_->mimeData();
        generation_ = changes_;
#ifdef Q_OS_MACOS
        copiedSerial_ = guiClipboardChangeCount();
#endif
    }
    QJsonObject restore() {
        if (restored_) return outcome_;
        restored_ = true;
        const QMimeData* current = clipboard_->mimeData();
#ifdef Q_OS_MACOS
        const bool ownershipUnchanged = guiClipboardChangeCount() == copiedSerial_;
#else
        const bool ownershipUnchanged = clipboard_->ownsClipboard();
#endif
        const bool ours = owned_ && generation_ == changes_ && current == owned_ && ownershipUnchanged;
        if (ours) clipboard_->setMimeData(previous_.release());
        outcome_ = {{QStringLiteral("snapshot_saved"), true},
                    {QStringLiteral("restored"), ours},
                    {QStringLiteral("newer_content_preserved"), !ours}};
        return outcome_;
    }

private:
    QClipboard* clipboard_;
    std::unique_ptr<QMimeData> previous_;
    QMetaObject::Connection connection_;
    const QMimeData* owned_ = nullptr;
    int changes_ = 0;
    int generation_ = -1;
#ifdef Q_OS_MACOS
    qint64 originalSerial_ = -1;
    qint64 copiedSerial_ = -1;
#endif
    bool restored_ = false;
    QJsonObject outcome_;
};

QString severityName(sdk::Severity severity) {
    switch (severity) {
        case sdk::Severity::Error:
            return QStringLiteral("error");
        case sdk::Severity::Warning:
            return QStringLiteral("warning");
        default:
            return QStringLiteral("info");
    }
}

QString buttonText(const QAbstractButton* button) {
    QString text = button ? button->text() : QString();
    text.remove(QLatin1Char('&'));
    return text;
}

QAbstractButton* findButton(QWidget* root, const QString& objectName, const QString& text) {
    if (!root) return nullptr;
    if (!objectName.isEmpty()) {
        if (auto* button = root->findChild<QAbstractButton*>(objectName)) return button;
    }
    for (QAbstractButton* button : root->findChildren<QAbstractButton*>()) {
        if (buttonText(button) == text) return button;
    }
    return nullptr;
}

QString dialogText(QWidget* dialog) {
    QStringList parts;
    if (dialog) parts << dialog->windowTitle();
    for (const QLabel* label : dialog ? dialog->findChildren<QLabel*>() : QList<QLabel*>()) {
        if (!label->text().trimmed().isEmpty()) parts << label->text().trimmed();
    }
    return parts.join(QStringLiteral(" | "));
}

QString sha256File(const QString& path) {
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) return {};
    QCryptographicHash hash(QCryptographicHash::Sha256);
    if (!hash.addData(&file)) return {};
    return QString::fromLatin1(hash.result().toHex());
}

}  // namespace

// Drives the private, ROM-dependent GUI scenario. All writes go through real
// widgets. Access to MainWindow's private state is read-only and used for
// assertions, bounded waits and coordinates derived from the visible editor.
class GuiRegression final : public QObject {
public:
    GuiRegression(MainWindow* window, const QJsonObject& scenario)
        : QObject(window),
          window_(window),
          scenario_(scenario),
          output_(scenario.value(QStringLiteral("output")).toString()) {
        output_.mkpath(QStringLiteral("."));
        results_.insert(QStringLiteral("scenario"), scenario_);
        results_.insert(QStringLiteral("input_sha256"), scenario_.value(QStringLiteral("input_sha256")));
        results_.insert(QStringLiteral("expected_sha256"), scenario_.value(QStringLiteral("expected_sha256")));
        results_.insert(QStringLiteral("native_windows_file_dialog_covered"), false);
        dialogTimer_ = new QTimer(this);
        dialogTimer_->setInterval(kPollMs);
        connect(dialogTimer_, &QTimer::timeout, this, &GuiRegression::handleDialog);
        clock_.start();
        window_->installEventFilter(this);
        connect(window_->processes_, &runtime::ProcessRunner::finished, this,
                [this](const QString& label, const sdk::ProcessResult& result) {
                    ++processCompletions_;
                    if (workflowKind() == QLatin1String("source-cancel") && preparationCancelClicked_ &&
                        !preparationCancelCompleted_ && result.cancelled) {
                        preparationCancelCompleted_ = true;
                        results_.insert(QStringLiteral("source_cancel_process"),
                                        QJsonObject{{QStringLiteral("label"), label},
                                                    {QStringLiteral("started"), result.started},
                                                    {QStringLiteral("cancelled"), result.cancelled},
                                                    {QStringLiteral("exit_code"), result.exitCode}});
                        note(QStringLiteral("preparation-cancelled"), label);
                    }
                });
        for (auto* action : window_->findChildren<QAction*>()) {
            connect(action, &QAction::triggered, this, [this, action] {
                note(QStringLiteral("menu-activated"), action->objectName() + QLatin1String(" | ") + action->text());
            });
        }
        connect(qApp, &QCoreApplication::aboutToQuit, this, [this] {
            if (!finished_) {
                note(QStringLiteral("unexpected-quit"),
                     QStringLiteral("Application quit before the scenario finished"));
                writeResults(QStringLiteral("FAIL"), QStringLiteral("Application quit before the scenario finished"));
            }
        });
    }

    int exitCode() const { return exitCode_; }

    void start() {
        // The timer also runs inside a modal dialog's nested exec() loop.
        dialogTimer_->start();
        QTimer::singleShot(0, this, [this] { run(); });
    }

private:
    bool eventFilter(QObject* watched, QEvent* event) override {
        if (watched == window_ && event->type() == QEvent::Close) {
            note(QStringLiteral("window-close"), QStringLiteral("MainWindow received a close event"));
            writeResults(QStringLiteral("RUNNING"), QString());
        }
        return QObject::eventFilter(watched, event);
    }

    void note(const QString& kind, const QString& text) {
        events_.append(QJsonObject{{QStringLiteral("at_ms"), double(clock_.elapsed())},
                                   {QStringLiteral("kind"), kind},
                                   {QStringLiteral("text"), text}});
    }

    void begin(const QString& step) {
        lastStep_ = step;
        note(QStringLiteral("step"), step);
        writeResults(QStringLiteral("RUNNING"), QString());
    }

    void verifyLibraryLayout(const QString& stage) {
        if (!window_->model_) return;
        const sdk::Library inspector = window_->model_->inspect().library;
        const sdk::Library sheetLibrary = window_->model_->sheet();
        QJsonArray checks = results_.value(QStringLiteral("library_layout_checks")).toArray();
        if (!inspector.grid && !inspector.items.isEmpty()) {
            QStringList ids;
            for (const sdk::LibraryItem& item : inspector.items) ids.append(item.id);
            const auto layout = rl::tests::inspectLibraryLayout(window_, ids);
            checks.append(QJsonObject{{QStringLiteral("stage"), stage},
                                      {QStringLiteral("kind"), QStringLiteral("cards")},
                                      {QStringLiteral("card_count"), layout.cards.size()},
                                      {QStringLiteral("overlap_free"), layout.error.isEmpty()},
                                      {QStringLiteral("error"), layout.error},
                                      {QStringLiteral("cards"), layout.cards}});
            results_.insert(QStringLiteral("library_layout_checks"), checks);
            if (!layout.error.isEmpty()) throw std::runtime_error(layout.error.toStdString());
        }
        QSet<QString> expected, found;
        if (inspector.grid && !inspector.items.isEmpty()) expected.insert(QStringLiteral("inspector"));
        if (!sheetLibrary.items.isEmpty()) expected.insert(QStringLiteral("sheet"));
        for (auto* widget : window_->findChildren<QWidget*>(QStringLiteral("librarySheet"))) {
            auto* sheet = dynamic_cast<editors::LibrarySheet*>(widget);
            if (!sheet || !sheet->isVisibleTo(window_)) continue;
            const QString source = sheet->property("librarySource").toString();
            if (!expected.contains(source) || found.contains(source))
                throw std::runtime_error("Unexpected or duplicate visible library grid");
            found.insert(source);
            const auto layout =
                rl::tests::inspectLibrarySheet(sheet, source == QLatin1String("sheet") ? sheetLibrary : inspector);
            checks.append(QJsonObject{
                {QStringLiteral("stage"), stage},
                {QStringLiteral("kind"), QStringLiteral("grid")},
                {QStringLiteral("source"), source},
                {QStringLiteral("card_count"), layout.cards.size()},
                {QStringLiteral("overlap_free"), layout.error.isEmpty()},
                {QStringLiteral("error"), layout.error},
                {QStringLiteral("geometry_sha256"), stateHash(QJsonObject{{QStringLiteral("cards"), layout.cards}})}});
            results_.insert(QStringLiteral("library_layout_checks"), checks);
            if (!layout.error.isEmpty()) throw std::runtime_error(layout.error.toStdString());
        }
        if (expected != found) throw std::runtime_error("Expected library grid is missing from the visible GUI");
        results_.insert(QStringLiteral("library_layout_contract"), 2);
    }

    void verifyDisplay(const QString& stage, QWidget* shown = nullptr) {
        const QJsonObject profile = scenario_.value(QStringLiteral("display_profile")).toObject();
        if (profile.isEmpty()) return;
        if (!shown) shown = window_;
        QScreen* screen = shown->windowHandle() ? shown->windowHandle()->screen() : nullptr;
        if (!screen) throw std::runtime_error("The visible window has no actual QScreen");
        const auto rectJson = [](const QRect& r) { return QJsonArray{r.x(), r.y(), r.width(), r.height()}; };
        const qreal dpr = screen->devicePixelRatio();
        const QSize pixels(qRound(screen->geometry().width() * dpr), qRound(screen->geometry().height() * dpr));
        const QRect work = screen->availableGeometry();
        const bool fits = work.adjusted(-1, -1, 1, 1).contains(shown->frameGeometry());
        bool accessible = true;
        QJsonArray controls;
        if (shown == window_) {
            const QList<QPair<QString, QAbstractButton*>> required{
                {QStringLiteral("project"), window_->projectButton_},
                {QStringLiteral("play-selected"), window_->playSelectedButton_},
                {QStringLiteral("build"), window_->buildButton_},
                {QStringLiteral("play"), window_->playButton_},
                {QStringLiteral("undo"), window_->undoButton_},
                {QStringLiteral("redo"), window_->redoButton_},
                {QStringLiteral("save"), window_->saveButton_},
                {QStringLiteral("revert"), window_->revertButton_},
                {QStringLiteral("pause"), window_->pauseButton_},
                {QStringLiteral("stop"), window_->stopButton_}};
            for (const auto& control : required) {
                auto* button = control.second;
                if (!button || !button->isVisibleTo(window_)) continue;
                const QRect global(button->mapToGlobal(QPoint()), button->size());
                const bool visible = work.contains(global) && !button->visibleRegion().isEmpty();
                controls.append(QJsonObject{{QStringLiteral("name"), control.first},
                                            {QStringLiteral("rect"), rectJson(global)},
                                            {QStringLiteral("accessible"), visible}});
                accessible = accessible && visible;
            }
            accessible = accessible && !controls.isEmpty();
        }
        bool railFits = true;
        QJsonArray railControls;
        if (shown == window_) {
            for (auto* button : window_->findChildren<QAbstractButton*>()) {
                if (!button->objectName().startsWith(QLatin1String("kind.")) || !button->isVisibleTo(window_)) continue;
                const QSize needed = button->minimumSizeHint();
                const bool sized = button->width() >= needed.width() && button->height() >= needed.height();
                const bool selectedVisible =
                    !button->isChecked() || button->visibleRegion().contains(button->rect().center());
                railFits = railFits && sized && selectedVisible;
                railControls.append(
                    QJsonObject{{QStringLiteral("name"), button->objectName()},
                                {QStringLiteral("size"), QJsonArray{button->width(), button->height()}},
                                {QStringLiteral("minimum"), QJsonArray{needed.width(), needed.height()}},
                                {QStringLiteral("selected_visible"), selectedVisible}});
            }
        }
        const QFont bodyFont = theme::font(theme::TextRole::Body, theme::size::kBody);
        const int bodyPixels = QFontInfo(bodyFont).pixelSize();
        const QJsonObject typography{{QStringLiteral("body_css_pixels"), theme::size::kBody},
                                     {QStringLiteral("body_resolved_pixels"), bodyPixels},
                                     {QStringLiteral("body_point_size"), bodyFont.pointSizeF()},
                                     {QStringLiteral("body_family"), QFontInfo(bodyFont).family()}};
        QJsonObject item{{QStringLiteral("stage"), stage},
                         {QStringLiteral("platform"), QGuiApplication::platformName()},
                         {QStringLiteral("screen_name"), screen->name()},
                         {QStringLiteral("device_pixel_ratio"), double(dpr)},
                         {QStringLiteral("logical_dpi"), screen->logicalDotsPerInch()},
                         {QStringLiteral("typography"), typography},
                         {QStringLiteral("kind_rail_controls_fit"), railFits},
                         {QStringLiteral("kind_rail_controls"), railControls},
                         {QStringLiteral("screen_geometry"), rectJson(screen->geometry())},
                         {QStringLiteral("available_geometry"), rectJson(work)},
                         {QStringLiteral("window_geometry"), rectJson(shown->geometry())},
                         {QStringLiteral("frame_geometry"), rectJson(shown->frameGeometry())},
                         {QStringLiteral("framebuffer"), QJsonArray{pixels.width(), pixels.height()}},
                         {QStringLiteral("fits_work_area"), fits},
                         {QStringLiteral("required_controls_accessible"), accessible},
                         {QStringLiteral("controls"), controls}};
        QJsonObject evidence = results_.value(QStringLiteral("display_acceptance")).toObject();
        QJsonArray checks = evidence.value(QStringLiteral("checks")).toArray();
        checks.append(item);
        evidence.insert(QStringLiteral("profile"), profile);
        evidence.insert(QStringLiteral("checks"), checks);
        evidence.insert(QStringLiteral("verified"), false);
        results_.insert(QStringLiteral("display_acceptance"), evidence);
        const QJsonArray wanted = profile.value(QStringLiteral("framebuffer")).toArray();
        if (QGuiApplication::platformName() != profile.value(QStringLiteral("platform")).toString() ||
            qAbs(dpr - profile.value(QStringLiteral("scale")).toDouble()) > 0.02 || wanted.size() != 2 ||
            qAbs(pixels.width() - wanted.at(0).toInt()) > qCeil(dpr) ||
            qAbs(pixels.height() - wanted.at(1).toInt()) > qCeil(dpr))
            throw std::runtime_error(
                "Actual Qt platform, framebuffer or device pixel ratio differs from the display profile");
        if (!railFits)
            throw std::runtime_error(
                "A kind button label is clipped or the selected kind is outside the rail viewport");
        if (qAbs(bodyPixels - theme::size::kBody) > 1.0)
            throw std::runtime_error("Resolved body font differs from its logical CSS pixel size");
        if (!fits || !accessible)
            throw std::runtime_error(
                "The actual window or a required control does not fit the available screen work area");
        evidence.insert(QStringLiteral("verified"), true);
        results_.insert(QStringLiteral("display_acceptance"), evidence);
    }

    QString screenshot(const QString& name, QWidget* widget = nullptr) {
        if (name != QLatin1String("failure")) verifyDisplay(name, widget);
        if (name != QLatin1String("failure") && !widget && !QApplication::activeModalWidget())
            verifyLibraryLayout(name);
        const QString file = QStringLiteral("%1-%2.png").arg(shot_++, 3, 10, QLatin1Char('0')).arg(name);
        QWidget* shown = widget ? widget : QApplication::activeModalWidget();
        if (!shown) shown = window_;
        if (!shown->grab().save(output_.filePath(file), "PNG")) {
            throw std::runtime_error(QStringLiteral("Could not save screenshot %1").arg(file).toStdString());
        }
        screenshots_.append(QJsonObject{{QStringLiteral("step"), lastStep_}, {QStringLiteral("file"), file}});
        return file;
    }

    void rejectDialog(QWidget* modal, const QString& error) {
        dialogError_ = error;
        note(QStringLiteral("error"), error);
        if (auto* dialog = qobject_cast<QDialog*>(modal)) {
            dialog->reject();
        } else if (modal) {
            modal->close();
        }
    }

    void handleDialog() {
        QWidget* modal = QApplication::activeModalWidget();
        try {
            if (!modal) {
                maybeCancelSourcePreparation();
                return;
            }
            if (modal == window_ || modal == handledModal_) return;
            if (scenario_.contains(QStringLiteral("display_profile"))) {
                // Let the native window manager expose and place a new dialog
                // before checking its work-area bounds or sending input.
                if (pendingModal_ != modal) {
                    pendingModal_ = modal;
                    pendingModalFrame_ = modal->frameGeometry();
                    pendingModalSince_ = clock_.elapsed();
                    pendingModalStableSince_ = pendingModalSince_;
                    return;
                }
                if (pendingModalFrame_ != modal->frameGeometry()) {
                    pendingModalFrame_ = modal->frameGeometry();
                    pendingModalStableSince_ = clock_.elapsed();
                }
                if (clock_.elapsed() - pendingModalSince_ >= 5000)
                    throw std::runtime_error("The native modal window did not become exposed and stable");
                if (!modal->windowHandle() || !modal->windowHandle()->isExposed() ||
                    clock_.elapsed() - pendingModalStableSince_ < 75)
                    return;
            }
            verifyDisplay(QStringLiteral("modal-dialog"), modal);
            if (auto* dialog = qobject_cast<QFileDialog*>(modal)) {
                if (nextFilePath_.isEmpty()) {
                    rejectDialog(modal, QStringLiteral("Unexpected file dialog: %1").arg(dialogText(modal)));
                    return;
                }
                handledModal_ = modal;
                const QString path = nextFilePath_;
                nextFilePath_.clear();
                auto* name = dialog->findChild<QLineEdit*>(QStringLiteral("fileNameEdit"));
                if (!name) throw std::runtime_error("The Qt file dialog has no filename field");
                QTest::mouseClick(name, Qt::LeftButton, Qt::NoModifier, name->rect().center());
                const QString nativePath = QDir::toNativeSeparators(path);
                {
                    ClipboardSnapshot clipboard;
                    QApplication::clipboard()->setText(nativePath);
                    waitFor(QStringLiteral("the filename clipboard update is owned"), 10,
                            [&clipboard] { return clipboard.copied(); });
                    clipboard.rememberTestCopy();
                    QTest::keySequence(name, QKeySequence(QKeySequence::SelectAll));
                    QTest::keySequence(name, QKeySequence(QKeySequence::Paste));
                    clipboard.restore();
                }
                // A filename completer can own the next mouse click on X11.
                // Dismiss its popup before clicking the dialog's accept button.
                if (QWidget* popup = QApplication::activePopupWidget()) QTest::keyClick(popup, Qt::Key_Escape);
                const QStringList selected = dialog->selectedFiles();
                note(QStringLiteral("file-dialog-input"), selected.join(QLatin1Char('|')));
                writeResults(QStringLiteral("RUNNING"), QString());
                // Qt may move the directory part into its location control.
                if (selected.size() != 1 ||
                    QFileInfo(selected.front()).absoluteFilePath() != QFileInfo(path).absoluteFilePath())
                    throw std::runtime_error("The file dialog did not retain the exact requested filename");
                auto* box = dialog->findChild<QDialogButtonBox*>();
                const bool saving = dialog->acceptMode() == QFileDialog::AcceptSave;
                QAbstractButton* open =
                    box ? box->button(saving ? QDialogButtonBox::Save : QDialogButtonBox::Open) : nullptr;
                if (!open)
                    open = findButton(dialog, QString(), saving ? QStringLiteral("Save") : QStringLiteral("Open"));
                if (!open) throw std::runtime_error("The Qt file dialog has no appropriate accept button");
                QTest::mouseClick(open, Qt::LeftButton, Qt::NoModifier, open->rect().center());
                return;
            }
            if (patchConfirmationExpected_ && modal->windowTitle() == QLatin1String("Create IPS patch") &&
                dialogText(modal).contains(QLatin1String("Patch created"))) {
                handledModal_ = modal;
                note(QStringLiteral("dialog"), dialogText(modal));
                clickButton(findButton(modal, QString(), QStringLiteral("OK")), QStringLiteral("IPS confirmation OK"));
                patchConfirmationExpected_ = false;
                patchConfirmationHandled_ = true;
                return;
            }
            if (!unsavedChoice_.isEmpty() && modal->windowTitle() == QLatin1String("Unsaved changes")) {
                handledModal_ = modal;
                const QString choice = unsavedChoice_;
                unsavedChoice_.clear();
                const QString label = choice == QLatin1String("save")      ? QStringLiteral("Save")
                                      : choice == QLatin1String("discard") ? QStringLiteral("Don't save")
                                                                           : QStringLiteral("Cancel");
                note(QStringLiteral("unsaved-choice"), choice + QLatin1String(" | ") + dialogText(modal));
                screenshot(QStringLiteral("unsaved-") + choice, modal);
                clickButton(findButton(modal, QString(), label), QStringLiteral("Unsaved changes: ") + label);
                ++unsavedDialogCount_;
                return;
            }
            QAbstractButton* source =
                findButton(modal, QStringLiteral("setUpGameSource"), QStringLiteral("Set up the source"));
            if (source) {
                if (!source->isVisible() || !source->isEnabled()) return;
                handledModal_ = modal;
                note(QStringLiteral("dialog"), dialogText(modal));
                clickButton(source, QStringLiteral("Set up the source"));
                sourceChoiceHandled_ = true;
                return;
            }
            if (modal->windowTitle() == QLatin1String("Run the game's scripts")) {
                QAbstractButton* allow = findButton(modal, QString(), QStringLiteral("Run scripts"));
                if (!allow || !allow->isVisible() || !allow->isEnabled()) return;
                handledModal_ = modal;
                note(QStringLiteral("dialog"), dialogText(modal));
                clickButton(allow, QStringLiteral("Run scripts"));
                consentHandled_ = true;
                note(QStringLiteral("step"), QStringLiteral("Allow the pinned repository scripts through the dialog"));
                return;
            }
            rejectDialog(modal, QStringLiteral("Unexpected modal dialog: %1").arg(dialogText(modal)));
        } catch (const std::exception& error) {
            rejectDialog(modal, QString::fromUtf8(error.what()));
        } catch (...) {
            rejectDialog(modal, QStringLiteral("Unknown modal dialog failure"));
        }
    }

    void maybeCancelSourcePreparation() {
        if (workflowKind() != QLatin1String("source-cancel") || preparationRecoveryRequested_ ||
            preparationCancelClicked_ || !sourceChoiceHandled_ || window_->session_ || !window_->isBusy())
            return;
        auto* button = window_->buildButton_;
        if (!button || !button->isVisible() || !button->isEnabled() || buttonText(button) != QLatin1String("Cancel"))
            return;
        begin(QStringLiteral("Cancel the active source preparation through the toolbar"));
        screenshot(QStringLiteral("source-preparation-cancel"));
        preparationCancelClicked_ = true;
        clickButton(button, QStringLiteral("Cancel source preparation"));
    }

    void recoverCancelledPreparation() {
        begin(QStringLiteral("Wait for actual process cancellation and no opened project"));
        waitFor(QStringLiteral("the preparation cancellation"), timeout("open_s", 900), [this] {
            return preparationCancelCompleted_ && !window_->isBusy() && !QApplication::activeModalWidget();
        });
        if (window_->session_ || !window_->projectPath_.isEmpty())
            throw std::runtime_error("Cancelled preparation unexpectedly opened a project");
        const QString key =
            QStringLiteral("sourceProjects/") + scenario_.value(QStringLiteral("input_sha256")).toString();
        if (!QSettings().value(key).toString().isEmpty())
            throw std::runtime_error("Cancelled preparation remembered a source project");
        screenshot(QStringLiteral("source-preparation-cancelled"));
        preparationRecoveryRequested_ = true;
        sourceChoiceHandled_ = false;
        begin(QStringLiteral("Reopen the exact ROM and prepare its source normally after Cancel"));
        chooseFileInNextDialog(scenario_.value(QStringLiteral("rom_path")).toString());
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.openRom"));
        waitFor(QStringLiteral("the recovery source choice"), timeout("open_s", 900),
                [this] { return sourceChoiceHandled_; });
        results_.insert(QStringLiteral("source_cancellation"),
                        QJsonObject{{QStringLiteral("cancel_button_clicked"), preparationCancelClicked_},
                                    {QStringLiteral("cancelled_while_busy"), true},
                                    {QStringLiteral("process_cancelled"), preparationCancelCompleted_},
                                    {QStringLiteral("no_project_after_cancel"), true},
                                    {QStringLiteral("recovery_requested"), true}});
    }

    bool waitFor(const QString& what, int timeoutSeconds, const std::function<bool()>& ready) {
        QElapsedTimer waited;
        waited.start();
        while (!ready()) {
            checkEditDiagnostics();
            if (!dialogError_.isEmpty()) {
                const QString error = dialogError_;
                dialogError_.clear();
                throw std::runtime_error(error.toStdString());
            }
            if (waited.elapsed() >= timeoutSeconds * 1000) {
                throw std::runtime_error(
                    QStringLiteral("Timed out after %1 s waiting for %2").arg(timeoutSeconds).arg(what).toStdString());
            }
            QTest::qWait(kPollMs);
        }
        checkEditDiagnostics();
        if (!dialogError_.isEmpty()) {
            const QString error = dialogError_;
            dialogError_.clear();
            throw std::runtime_error(error.toStdString());
        }
        return true;
    }

    int timeout(const char* key, int fallback) const {
        return scenario_.value(QStringLiteral("timeouts")).toObject().value(QString::fromLatin1(key)).toInt(fallback);
    }

    QAction* menuAction(QMenu* menu, const QString& objectName) const {
        for (QAction* action : menu ? menu->actions() : QList<QAction*>()) {
            if (action->objectName() == objectName) return action;
        }
        return nullptr;
    }

    void clickMenuAction(const QString& topLevelText, const QString& objectName) {
        QMenuBar* bar = window_->menus();
        QAction* top = nullptr;
        for (QAction* candidate : bar->actions()) {
            if (candidate->text().remove(QLatin1Char('&')) == topLevelText) {
                top = candidate;
                break;
            }
        }
        if (!top || !top->menu())
            throw std::runtime_error(QStringLiteral("Menu not found: %1").arg(topLevelText).toStdString());
        QTest::mouseClick(bar, Qt::LeftButton, Qt::NoModifier, bar->actionGeometry(top).center());
        QMenu* menu = top->menu();
        waitFor(QStringLiteral("menu %1").arg(topLevelText), 10, [menu] { return menu->isVisible(); });
        QAction* action = menuAction(menu, objectName);
        if (!action)
            throw std::runtime_error(QStringLiteral("Menu action not found: %1").arg(objectName).toStdString());
        if (!action->isEnabled())
            throw std::runtime_error(QStringLiteral("Menu action is disabled: %1").arg(objectName).toStdString());
        const QRect rect = menu->actionGeometry(action);
        if (rect.isEmpty() || menu->actionAt(rect.center()) != action)
            throw std::runtime_error("The menu action has no valid visible hit target");
        // Navigate the visible popup with real key events. Synthetic mouse
        // motion is not delivered consistently by every desktop backend.
        QTest::keyClick(menu, Qt::Key_Home);
        for (int i = 0; menu->activeAction() != action && i < menu->actions().size(); ++i)
            QTest::keyClick(menu, Qt::Key_Down);
        if (menu->activeAction() != action)
            throw std::runtime_error("The requested menu item could not be highlighted through key events");
        note(QStringLiteral("menu-enter"), objectName);
        QTest::keyClick(menu, Qt::Key_Return);
    }

    void clickButton(QAbstractButton* button, const QString& description) {
        if (!button) throw std::runtime_error(QStringLiteral("Button not found: %1").arg(description).toStdString());
        if (!button->isVisible() || !button->isEnabled()) {
            throw std::runtime_error(QStringLiteral("Button is not available: %1").arg(description).toStdString());
        }
        QTest::mouseClick(button, Qt::LeftButton, Qt::NoModifier, button->rect().center());
    }

    // The non-native Qt dialog is deliberate: native Windows file dialogs are
    // outside this scenario's coverage. The path is typed into the real field.
    void chooseFileInNextDialog(const QString& path) {
        if (path.isEmpty()) throw std::runtime_error("The file-dialog path is empty");
        if (!nextFilePath_.isEmpty()) throw std::runtime_error("The file-dialog queue is already occupied");
        dialogError_.clear();
        nextFilePath_ = path;
    }

    sdk::TileMapModel* mapModel() const { return dynamic_cast<sdk::TileMapModel*>(window_->model_.get()); }

    void selectDocument(const QString& kind, const QString& document) {
        QPointer<QAbstractButton> kindButton =
            window_->findChild<QAbstractButton*>(QStringLiteral("kind.%1").arg(kind));
        waitFor(QStringLiteral("kind button %1").arg(kind), 30,
                [kindButton] { return kindButton && kindButton->isVisible() && kindButton->isEnabled(); });
        revealPoint(kindButton, kindButton->rect().center());
        clickButton(kindButton, QStringLiteral("kind %1").arg(kind));
        waitFor(QStringLiteral("kind %1").arg(kind), 30, [this, kind] { return window_->kind_ == kind; });
        auto* list = window_->findChild<ui::DocumentList*>(QStringLiteral("documentList"));
        if (!list) throw std::runtime_error("The document list was not found");
        QModelIndex selected;
        for (int row = 0; row < list->model()->rowCount(); ++row) {
            const QModelIndex index = list->model()->index(row, 0);
            if (index.data(ui::DocumentRole::Id).toString() == document && !list->isRowHidden(row)) {
                selected = index;
                break;
            }
        }
        if (!selected.isValid()) {
            throw std::runtime_error(QStringLiteral("Document %1/%2 was not found").arg(kind, document).toStdString());
        }
        list->scrollTo(selected, QAbstractItemView::PositionAtCenter);
        QTest::qWait(0);
        QTest::mouseClick(list->viewport(), Qt::LeftButton, Qt::NoModifier, list->visualRect(selected).center());
        waitFor(QStringLiteral("editor for %1/%2").arg(kind, document), timeout("editor_s", 120),
                [this, document] { return window_->document_ == document && window_->model_ && !window_->isBusy(); });
        note(QStringLiteral("document"), kind + QLatin1Char('/') + document);
    }

    void inspectDocuments() {
        QJsonArray inventory;
        const auto kinds = window_->session_->kinds();
        for (const auto& kind : kinds) {
            if (kind.id == QLatin1String("demo") || kind.id == QLatin1String("playtest")) continue;
            begin(QStringLiteral("Inspect the real %1 tab").arg(kind.id));
            QJsonArray documents;
            QString first;
            for (const auto& group : window_->session_->documents(kind.id)) {
                for (const auto& document : group.documents) {
                    if (first.isEmpty()) first = document.id;
                    documents.append(QJsonObject{{QStringLiteral("id"), document.id},
                                                 {QStringLiteral("label"), document.label},
                                                 {QStringLiteral("group"), group.title},
                                                 {QStringLiteral("meta"), document.meta}});
                }
            }
            QJsonObject item{{QStringLiteral("kind"), kind.id}, {QStringLiteral("documents"), documents}};
            if (first.isEmpty()) throw std::runtime_error("An available tab has no documents");
            QJsonArray selected =
                scenario_.value(QStringLiteral("inspect_documents")).toObject().value(kind.id).toArray();
            if (selected.isEmpty()) selected.append(first);
            QJsonArray samples;
            for (const auto& value : selected) {
                const QString document = value.toString();
                selectDocument(kind.id, document);
                const auto* model = window_->model_.get();
                QJsonArray fields, tools, library, frames;
                for (const auto& field : model->inspect().fields) {
                    QJsonArray choices;
                    for (const auto& choice : field.choices) choices.append(choice);
                    fields.append(QJsonObject{{QStringLiteral("key"), field.key},
                                              {QStringLiteral("label"), field.label},
                                              {QStringLiteral("type"), int(field.type)},
                                              {QStringLiteral("value"), QJsonValue::fromVariant(field.value)},
                                              {QStringLiteral("minimum"), field.minimum},
                                              {QStringLiteral("maximum"), field.maximum},
                                              {QStringLiteral("choices"), choices}});
                }
                if (auto* map = dynamic_cast<const sdk::TileMapModel*>(model))
                    for (const auto& tool : map->tools()) tools.append(tool.id);
                auto sheet = model->sheet();
                if (sheet.items.isEmpty()) sheet = model->inspect().library;
                for (const auto& entry : sheet.items)
                    library.append(
                        QJsonObject{{QStringLiteral("id"), entry.id}, {QStringLiteral("label"), entry.label}});
                if (auto* composition = dynamic_cast<const sdk::CompositionModel*>(model))
                    for (const auto& frame : composition->frames()) frames.append(frame.label);
                samples.append(QJsonObject{{QStringLiteral("document"), document},
                                           {QStringLiteral("editor"), sdk::editorName(model->type())},
                                           {QStringLiteral("state"), semanticState()},
                                           {QStringLiteral("fields"), fields},
                                           {QStringLiteral("tools"), tools},
                                           {QStringLiteral("library"), library},
                                           {QStringLiteral("frames"), frames},
                                           {QStringLiteral("read_only"), model->isReadOnly()},
                                           {QStringLiteral("read_only_reason"), model->readOnlyReason()}});
                screenshot(QStringLiteral("inspect-%1").arg(kind.id));
            }
            item.insert(QStringLiteral("samples"), samples);
            inventory.append(item);
            results_.insert(QStringLiteral("inventory"), inventory);
        }
        if (window_->session_->isModified()) throw std::runtime_error("Read-only GUI inspection changed the project");
    }

    void selectScenarioDocument() {
        const auto project = scenario_.value(QStringLiteral("project")).toObject();
        selectDocument(project.value(QStringLiteral("kind")).toString(),
                       project.value(QStringLiteral("document")).toString());
        const QString expected = project.value(QStringLiteral("editor")).toString();
        if (!expected.isEmpty() && sdk::editorName(window_->model_->type()) != expected)
            throw std::runtime_error("The pinned document opened in the wrong editor");
    }

    QString operation() const {
        return scenario_.value(QStringLiteral("edit")).toObject().value(QStringLiteral("operation")).toString();
    }

    QWidget* visibleWidget(const QString& name) {
        QPointer<QWidget> result;
        waitFor(QStringLiteral("visible widget %1").arg(name), 15, [this, &result, name] {
            int count = 0;
            for (QWidget* widget : window_->findChildren<QWidget*>(name)) {
                if (widget->isVisibleTo(window_) && widget->isEnabled()) {
                    result = widget;
                    ++count;
                }
            }
            if (count > 1) throw std::runtime_error(QStringLiteral("Ambiguous widget: %1").arg(name).toStdString());
            return count == 1;
        });
        return result;
    }

    void revealPoint(QWidget* widget, const QPoint& point) {
        for (QWidget* parent = widget->parentWidget(); parent; parent = parent->parentWidget()) {
            if (auto* scroll = qobject_cast<QScrollArea*>(parent)) {
                const QPoint at = widget->mapTo(scroll->widget(), point);
                scroll->ensureVisible(at.x(), at.y(), 24, 24);
                break;
            }
        }
        waitFor(QStringLiteral("unclipped input point in %1").arg(widget->objectName()), 10,
                [widget, point] { return widget->visibleRegion().contains(point); });
    }

    void clickNamed(const QString& name) {
        QWidget* widget = visibleWidget(name);
        revealPoint(widget, widget->rect().center());
        QTest::mouseClick(widget, Qt::LeftButton, Qt::NoModifier, widget->rect().center());
    }

    QJsonObject semanticState() const {
        QJsonObject state;
        auto* model = window_->model_.get();
        if (auto* table = dynamic_cast<sdk::TableModel*>(model)) {
            QJsonArray cells;
            QJsonArray columns;
            for (const auto& column : table->columns()) columns.append(column.key);
            for (int r = 0; r < table->rowCount(); ++r) {
                QJsonArray row;
                for (int c = 0; c < columns.size(); ++c) row.append(table->cell(r, c));
                cells.append(row);
            }
            state.insert(QStringLiteral("columns"), columns);
            state.insert(QStringLiteral("cells"), cells);
        } else if (auto* tiles = dynamic_cast<sdk::TileModel*>(model)) {
            QJsonArray all;
            for (int t = 0; t < tiles->tileCount(); ++t) {
                QJsonArray pixels;
                for (int value : tiles->tilePixels(t)) pixels.append(value);
                all.append(pixels);
            }
            state.insert(QStringLiteral("tiles"), all);
        } else if (auto* palette = dynamic_cast<sdk::PaletteModel*>(model)) {
            QJsonArray rows;
            for (const auto& row : palette->rows()) {
                QJsonArray values, colors;
                for (const QString& label : row.labels) values.append(label);
                for (const QColor& color : row.colors) colors.append(color.name(QColor::HexArgb));
                rows.append(QJsonObject{{QStringLiteral("label"), row.label},
                                        {QStringLiteral("values"), values},
                                        {QStringLiteral("colors"), colors}});
            }
            state.insert(QStringLiteral("rows"), rows);
        } else if (auto* map = dynamic_cast<sdk::TileMapModel*>(model)) {
            QJsonArray cells;
            for (int y = 0; y < map->gridSize().height(); ++y) {
                QJsonArray row;
                for (int x = 0; x < map->gridSize().width(); ++x) row.append(map->cellValue(QPoint(x, y)));
                cells.append(row);
            }
            state.insert(QStringLiteral("cells"), cells);
            state.insert(QStringLiteral("objects"), objectSnapshot());
        } else if (auto* composition = dynamic_cast<sdk::CompositionModel*>(model)) {
            QJsonArray pieces;
            for (const auto& piece : composition->pieces())
                pieces.append(QJsonObject{{QStringLiteral("id"), piece.id},
                                          {QStringLiteral("label"), piece.label},
                                          {QStringLiteral("x"), piece.pixels.x()},
                                          {QStringLiteral("y"), piece.pixels.y()},
                                          {QStringLiteral("width"), piece.pixels.width()},
                                          {QStringLiteral("height"), piece.pixels.height()}});
            state.insert(QStringLiteral("frame"), composition->currentFrame());
            state.insert(QStringLiteral("pieces"), pieces);
        } else if (auto* sequencer = dynamic_cast<sdk::SequencerModel*>(model)) {
            QJsonArray channels;
            const auto list = sequencer->channels();
            for (int c = 0; c < list.size(); ++c) {
                QJsonArray notes;
                for (const auto& note : sequencer->notes(c)) {
                    QJsonObject value{{QStringLiteral("id"), note.id},
                                      {QStringLiteral("start"), note.start},
                                      {QStringLiteral("length"), note.length},
                                      {QStringLiteral("pitch"), note.pitch},
                                      {QStringLiteral("pitch_editable"), note.pitchEditable}};
                    if (operation() == QLatin1String("sequence-length"))
                        value.insert(QStringLiteral("length_editable"), note.lengthEditable);
                    notes.append(value);
                }
                channels.append(QJsonObject{{QStringLiteral("id"), list.at(c).id}, {QStringLiteral("notes"), notes}});
            }
            state.insert(QStringLiteral("channels"), channels);
        } else throw std::runtime_error("No semantic snapshot for this editor type");
        if (operation() == QLatin1String("inspector-field") || operation() == QLatin1String("composition-inspector")) {
            QJsonObject fields;
            for (const auto& field : model->inspect().fields)
                fields.insert(field.key, QJsonValue::fromVariant(field.value));
            state.insert(QStringLiteral("fields"), fields);
        }
        if (operation() == QLatin1String("palette-channel")) {
            auto* palette = dynamic_cast<sdk::PaletteModel*>(model);
            if (!palette) throw std::runtime_error("Expected a channel palette editor");
            QJsonArray channels;
            for (int value : palette->currentChannels()) channels.append(value);
            state.insert(QStringLiteral("channels"), channels);
        }
        return state;
    }

    static QJsonValue patched(QJsonValue value, const QStringList& path, int index, const QJsonValue& replacement) {
        if (index == path.size()) return replacement;
        if (value.isArray()) {
            QJsonArray array = value.toArray();
            bool ok = false;
            const int at = path.at(index).toInt(&ok);
            if (!ok || at < 0 || at >= array.size()) throw std::runtime_error("Invalid snapshot array address");
            array.replace(at, patched(array.at(at), path, index + 1, replacement));
            return array;
        }
        QJsonObject object = value.toObject();
        if (!object.contains(path.at(index))) throw std::runtime_error("Invalid snapshot field address");
        object.insert(path.at(index), patched(object.value(path.at(index)), path, index + 1, replacement));
        return object;
    }

    static QString stateHash(const QJsonObject& state) {
        return QString::fromLatin1(
            QCryptographicHash::hash(QJsonDocument(state).toJson(QJsonDocument::Compact), QCryptographicHash::Sha256)
                .toHex());
    }

    void chooseFrame(int frame) {
        auto* model = dynamic_cast<sdk::CompositionModel*>(window_->model_.get());
        if (!model || frame < 0 || frame >= model->frames().size())
            throw std::runtime_error("Missing pinned animation frame");
        clickNamed(QStringLiteral("composition.frame.%1").arg(frame));
        waitFor(QStringLiteral("animation frame %1").arg(frame), 10,
                [model, frame] { return model->currentFrame() == frame; });
    }

    void clickSegment(const QString& control, const QString& id) {
        auto* bar = visibleWidget(control);
        auto* button = bar->findChild<QToolButton*>(QStringLiteral("segment.%1").arg(id));
        if (!button || !button->isVisibleTo(window_) || !button->isEnabled())
            throw std::runtime_error("Missing or unavailable pinned toolbar segment");
        QTest::mouseClick(button, Qt::LeftButton);
    }

    void waitForSelectionPresentation() {
        // SelectionChanged schedules normal inspector/editor refreshes for the
        // next GUI event pass. Capture the selected target, not the old header.
        QTest::qWait(0);
        waitFor(QStringLiteral("the visible inspector matches the selected target"), 10, [this] {
            const QString expected = window_->model_->inspect().title;
            for (auto* title : window_->findChildren<QLabel*>(QStringLiteral("inspector.title")))
                if (title->isVisibleTo(window_) && title->text() == expected) return true;
            return false;
        });
        if (auto* palette = dynamic_cast<sdk::PaletteModel*>(window_->model_.get())) {
            waitFor(QStringLiteral("all palette row labels fit their actual font size"), 10, [this, palette] {
                QJsonArray labels;
                bool fit = true;
                for (auto* label : window_->findChildren<QLabel*>()) {
                    if (!label->objectName().startsWith(QLatin1String("palette.row-label.")) ||
                        !label->isVisibleTo(window_))
                        continue;
                    const int textWidth = QFontMetrics(label->font()).horizontalAdvance(label->text());
                    const int available = label->contentsRect().width();
                    labels.append(QJsonObject{{QStringLiteral("id"), label->objectName()},
                                              {QStringLiteral("text"), label->text()},
                                              {QStringLiteral("text_width"), textWidth},
                                              {QStringLiteral("available_width"), available}});
                    fit = fit && textWidth <= available;
                }
                results_.insert(QStringLiteral("palette_row_labels"), labels);
                return labels.size() == palette->rows().size() && fit;
            });
            results_.insert(QStringLiteral("palette_row_labels_fit"), true);
            const QPoint entry = palette->currentEntry();
            const QString name = QStringLiteral("palette.entry.%1.%2").arg(entry.y()).arg(entry.x());
            results_.remove(QStringLiteral("palette_presentation_pixels"));
            waitFor(QStringLiteral("the selected palette swatch is visibly painted with its current color"), 10,
                    [this, palette, entry, name] {
                        const auto rows = palette->rows();
                        const QColor expected = rows.at(entry.y()).colors.at(entry.x());
                        for (auto* widget : window_->findChildren<QWidget*>(name)) {
                            if (!widget->isVisibleTo(window_) || widget->width() < 20 || widget->height() < 20)
                                continue;
                            // Undo/Redo rebuilds these widgets on a later event
                            // pass. Reveal the current instance on every poll;
                            // a one-time scroll may target its retired predecessor.
                            for (QWidget* parent = widget->parentWidget(); parent; parent = parent->parentWidget()) {
                                if (auto* scroll = qobject_cast<QScrollArea*>(parent)) {
                                    scroll->ensureWidgetVisible(widget, 4, 4);
                                    break;
                                }
                            }
                            const bool visible = widget->visibleRegion().contains(QPoint(8, 8));
                            results_.insert(QStringLiteral("palette_selection_visible"), visible);
                            if (!visible) continue;
                            const QImage frame = widget->grab().toImage();
                            const qreal ratio = frame.devicePixelRatio();
                            const QColor body = frame.pixelColor(qRound(8 * ratio), qRound(8 * ratio));
                            const QColor selection = frame.pixelColor(0, 0);
                            results_.insert(
                                QStringLiteral("palette_presentation_pixels"),
                                QJsonObject{{QStringLiteral("expected_body"), expected.name(QColor::HexArgb)},
                                            {QStringLiteral("observed_body"), body.name(QColor::HexArgb)},
                                            {QStringLiteral("observed_selection"), selection.name(QColor::HexArgb)},
                                            {QStringLiteral("expected_selection"),
                                             rl::theme::current().accent.name(QColor::HexArgb)}});
                            if (body == expected && selection == rl::theme::current().accent) return true;
                        }
                        return false;
                    });
            results_.insert(QStringLiteral("palette_presentation_verified"), true);
        }
    }

    void prepareEdit() {
        const QJsonObject edit = scenario_.value(QStringLiteral("edit")).toObject();
        const QString op = operation();
        if (op == QLatin1String("inspector-field") && edit.contains(QStringLiteral("object"))) {
            auto* map = mapModel();
            auto* canvas = qobject_cast<editors::MapCanvas*>(visibleWidget(QStringLiteral("mapCanvas")));
            const QString id = edit.value(QStringLiteral("object")).toString();
            clickSegment(QStringLiteral("mapTools"), QStringLiteral("select"));
            bool found = false;
            for (const auto& object : map->objects()) {
                if (object.id != id) continue;
                const QPoint point = canvasCellCenter(canvas, object.cells.center());
                revealPoint(canvas, point);
                QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, point);
                found = true;
                break;
            }
            if (!found) throw std::runtime_error("Missing pinned map object for inspector editing");
            waitFor(QStringLiteral("pinned map object"), 10, [map, id] { return map->selectedObject() == id; });
        } else if (op == QLatin1String("inspector-field") && edit.contains(QStringLiteral("frame"))) {
            auto* model = dynamic_cast<sdk::CompositionModel*>(window_->model_.get());
            if (!model) throw std::runtime_error("Expected a framed document inspector");
            const int frame = edit.value(QStringLiteral("frame")).toInt(-1);
            if (model->frames().size() > 1) chooseFrame((frame + 1) % model->frames().size());
            chooseFrame(frame);
        } else if (op == QLatin1String("map-toolbar-cell")) {
            auto* map = mapModel();
            const QString layer = edit.value(QStringLiteral("layer")).toString();
            if (map->currentLayer() != layer) clickSegment(QStringLiteral("mapLayers"), layer);
            waitFor(QStringLiteral("pinned map layer"), 10, [map, layer] { return map->currentLayer() == layer; });
        } else if (op == QLatin1String("tile-pixel") || op == QLatin1String("tile-fill")) {
            auto* model = dynamic_cast<sdk::TileModel*>(window_->model_.get());
            auto* atlas = qobject_cast<editors::TileAtlas*>(visibleWidget(QStringLiteral("tileAtlas")));
            if (!model || !atlas || model->tileSize() != QSize(8, 8))
                throw std::runtime_error("Expected an 8x8 tile editor");
            const int tile = edit.value(QStringLiteral("tile")).toInt(-1);
            const QPoint point((tile % 16) * editors::TileAtlas::kCell + 17,
                               (tile / 16) * atlas->cellHeight() + atlas->cellHeight() / 2);
            revealPoint(atlas, point);
            QTest::mouseClick(atlas, Qt::LeftButton, Qt::NoModifier, point);
            waitFor(QStringLiteral("pinned tile"), 10, [model, tile] { return model->currentTile() == tile; });
        } else if (op == QLatin1String("palette-color") || op == QLatin1String("palette-channel")) {
            auto* model = dynamic_cast<sdk::PaletteModel*>(window_->model_.get());
            const int row = edit.value(QStringLiteral("row")).toInt(-1),
                      entry = edit.value(QStringLiteral("entry")).toInt(-1);
            if (!model) throw std::runtime_error("Expected palette editor");
            clickNamed(QStringLiteral("palette.entry.%1.%2").arg(row).arg(entry));
            waitFor(QStringLiteral("palette entry"), 10,
                    [model, row, entry] { return model->currentEntry() == QPoint(entry, row); });
        } else if (op == QLatin1String("composition-field") || op == QLatin1String("composition-inspector")) {
            auto* model = dynamic_cast<sdk::CompositionModel*>(window_->model_.get());
            if (!model) throw std::runtime_error("Expected animation editor");
            const int frame = edit.value(QStringLiteral("frame")).toInt(-1);
            if (model->frames().isEmpty()) {
                if (frame != -1) throw std::runtime_error("An unframed composition must declare frame -1");
            } else {
                if (model->frames().size() > 1) chooseFrame((frame + 1) % model->frames().size());
                chooseFrame(frame);
            }
            const QString pieceId = edit.value(QStringLiteral("piece")).toString();
            auto* canvas =
                qobject_cast<editors::CompositionCanvas*>(visibleWidget(QStringLiteral("compositionCanvas")));
            bool found = false;
            for (const auto& piece : model->pieces()) {
                if (piece.id != pieceId) continue;
                const QRect image = canvas->imageRect();
                const qreal zoom = canvas->displayZoom();
                const QRect focus = model->focusRect();
                const QPoint point = image.topLeft() + QPoint(qRound((piece.pixels.center().x() - focus.x()) * zoom),
                                                              qRound((piece.pixels.center().y() - focus.y()) * zoom));
                revealPoint(canvas, point);
                QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, point);
                found = true;
                break;
            }
            if (!found) throw std::runtime_error("Missing pinned sprite piece");
            waitFor(QStringLiteral("sprite piece"), 10, [model, pieceId] { return model->selectedPiece() == pieceId; });
        } else if ((op == QLatin1String("sequence-note") || op == QLatin1String("sequence-length"))) {
            auto* model = dynamic_cast<sdk::SequencerModel*>(window_->model_.get());
            if (!model) throw std::runtime_error("Expected music editor");
            const QString channel = edit.value(QStringLiteral("channel")).toString();
            const auto channels = model->channels();
            if (channels.size() > 1)
                clickNamed(QStringLiteral("sequencer.channel.%1")
                               .arg(channels.at((model->currentChannel() + 1) % channels.size()).id));
            clickNamed(QStringLiteral("sequencer.channel.%1").arg(channel));
            waitFor(QStringLiteral("music channel"), 10,
                    [model, channel] { return model->channels().at(model->currentChannel()).id == channel; });
            auto* roll = qobject_cast<editors::PianoRoll*>(visibleWidget(QStringLiteral("pianoRoll")));
            const QString id = edit.value(QStringLiteral("note")).toString();
            bool found = false;
            for (const auto& note : model->notes(model->currentChannel())) {
                if (note.id != id) continue;
                if (op == QLatin1String("sequence-note") && (!note.pitchEditable || note.pitch < 0))
                    throw std::runtime_error("The pinned note cannot change pitch");
                if (op == QLatin1String("sequence-length") &&
                    (!note.lengthEditable || note.pitch < 0 ||
                     note.pitch != edit.value(QStringLiteral("pitch")).toInt(-1)))
                    throw std::runtime_error("The pinned note cannot change duration");
                const QPoint point(editors::PianoRoll::kKeyWidth + note.start * roll->pixelsPerTick() +
                                       std::max(1, note.length * roll->pixelsPerTick() / 2),
                                   (model->pitchMaximum() - note.pitch) * editors::PianoRoll::kRowHeight + 5);
                revealPoint(roll, point);
                QTest::mouseClick(roll, Qt::LeftButton, Qt::NoModifier, point);
                found = true;
                break;
            }
            if (!found) throw std::runtime_error("Missing pinned music note");
            waitFor(QStringLiteral("music note"), 10, [model, id] { return model->selectedNote() == id; });
        }
        waitForSelectionPresentation();
    }

    void editField(const QString& key, const QString& value) {
        QWidget* widget = visibleWidget(QStringLiteral("inspector.field.%1").arg(key));
        revealPoint(widget, widget->rect().center());
        if (auto* combo = qobject_cast<QComboBox*>(widget)) {
            const int index = combo->findData(value);
            if (index < 0) throw std::runtime_error("Missing pinned field choice");
            QTest::mouseClick(combo, Qt::LeftButton, Qt::NoModifier, combo->rect().center());
            // Send navigation to the open popup, as a user does. Sending it
            // directly to QComboBox activates every intermediate value and
            // creates multiple edit commands before the final choice.
            auto* popup = combo->view();
            waitFor(QStringLiteral("the inspector choice popup opens"), 10, [popup] { return popup->isVisible(); });
            QTest::keyClick(popup, Qt::Key_Home);
            for (int i = 0; i < index; ++i) QTest::keyClick(popup, Qt::Key_Down);
            QTest::keyClick(popup, Qt::Key_Return);
        } else if (auto* line = qobject_cast<QLineEdit*>(widget)) {
            if (line->isReadOnly()) throw std::runtime_error("The pinned field is read-only");
            QTest::mouseClick(line, Qt::LeftButton, Qt::NoModifier, line->rect().center());
            QTest::keySequence(line, QKeySequence(QKeySequence::SelectAll));
            QTest::keyClicks(line, value);
            QTest::keyClick(line, Qt::Key_Return);
        } else throw std::runtime_error("Unsupported inspector control");
    }

    QJsonArray expectedFillRegion(const QJsonObject& before, const QJsonObject& edit) {
        const auto tiles = before.value(QStringLiteral("tiles")).toArray();
        const int tile = edit.value(QStringLiteral("tile")).toInt(-1);
        const int x = edit.value(QStringLiteral("x")).toInt(-1), y = edit.value(QStringLiteral("y")).toInt(-1);
        if (tile < 0 || tile >= tiles.size() || x < 0 || x >= 8 || y < 0 || y >= 8)
            throw std::runtime_error("The fixed fill point is outside its 8x8 tile");
        const auto pixels = tiles.at(tile).toArray();
        const int old = edit.value(QStringLiteral("old")).toInt(-1);
        if (pixels.size() != 64 || pixels.at(y * 8 + x).toInt(-2) != old)
            throw std::runtime_error("The fill's pinned original pixel differs");
        QSet<int> region;
        QVector<int> pending{y * 8 + x};
        while (!pending.isEmpty()) {
            const int at = pending.takeLast();
            if (region.contains(at) || pixels.at(at).toInt(-2) != old) continue;
            region.insert(at);
            const int px = at % 8, py = at / 8;
            if (px > 0) pending.append(at - 1);
            if (px < 7) pending.append(at + 1);
            if (py > 0) pending.append(at - 8);
            if (py < 7) pending.append(at + 8);
        }
        auto sorted = region.values();
        std::sort(sorted.begin(), sorted.end());
        QJsonArray indices;
        for (int at : sorted) indices.append(at);
        const QString sha = QString::fromLatin1(
            QCryptographicHash::hash(QJsonDocument(indices).toJson(QJsonDocument::Compact), QCryptographicHash::Sha256)
                .toHex());
        if (indices.size() <= 1 || indices.size() != edit.value(QStringLiteral("region_count")).toInt() ||
            sha != edit.value(QStringLiteral("region_sha256")).toString())
            throw std::runtime_error("The connected fill region differs from its predeclared size or hash");
        results_.insert(QStringLiteral("tile_fill_region"),
                        QJsonObject{{QStringLiteral("count"), indices.size()}, {QStringLiteral("sha256"), sha}});
        return indices;
    }

    void copyPasteMapObjectThroughGui() {
#ifdef Q_OS_WIN
        // Qt 5 may return an undefined position when the input desktop cannot
        // be read. Reject that environment before any preparatory document edit.
        POINT initialPointer{};
        SetLastError(ERROR_SUCCESS);
        const bool initialPointerAvailable = GetCursorPos(&initialPointer) != FALSE;
        const DWORD initialPointerError = GetLastError();
        if (!initialPointerAvailable) {
            results_.insert(QStringLiteral("paste_pointer"),
                            QJsonObject{{QStringLiteral("qt_platform"), QGuiApplication::platformName()},
                                        {QStringLiteral("windows_cursor_read_ok"), false},
                                        { QStringLiteral("windows_cursor_read_error"),
                                          int(initialPointerError) }});
            throw std::runtime_error(QStringLiteral("Windows cannot read the input desktop cursor (error %1); "
                                                    "unlock the interactive desktop before Copy/Paste")
                                         .arg(initialPointerError)
                                         .toStdString());
        }
#endif
        const auto edit = scenario_.value(QStringLiteral("edit")).toObject();
        if (edit.contains(QStringLiteral("delete_before_paste"))) {
            const auto preparation = edit.value(QStringLiteral("delete_before_paste")).toObject();
            scenario_.insert(QStringLiteral("edit"), preparation);
            try {
                deleteMapObjectThroughGui();
            } catch (...) {
                scenario_.insert(QStringLiteral("edit"), edit);
                throw;
            }
            results_.insert(
                QStringLiteral("paste_preparation"),
                QJsonObject{
                    {QStringLiteral("edit"), preparation},
                    {QStringLiteral("original"), results_.value(QStringLiteral("semantic_before"))},
                    {QStringLiteral("expected"), results_.value(QStringLiteral("semantic_expected"))},
                    {QStringLiteral("after"), results_.value(QStringLiteral("semantic_after"))},
                    {QStringLiteral("undo_redo_verified"), results_.value(QStringLiteral("undo_redo_verified"))}});
            scenario_.insert(QStringLiteral("edit"), edit);
        }
        const auto source = edit.value(QStringLiteral("object")).toObject();
        const auto pasted = edit.value(QStringLiteral("pasted")).toObject();
        const QString id = source.value(QStringLiteral("id")).toString();
        auto* map = mapModel();
        auto* canvas = qobject_cast<editors::MapCanvas*>(visibleWidget(QStringLiteral("mapCanvas")));
        const QString layer = edit.value(QStringLiteral("layer")).toString();
        if (!layer.isEmpty() && map->currentLayer() != layer) clickSegment(QStringLiteral("mapLayers"), layer);
        clickSegment(QStringLiteral("mapTools"), QStringLiteral("select"));
        const QPoint cell(
            source.value(QStringLiteral("x")).toInt() + (source.value(QStringLiteral("width")).toInt() - 1) / 2,
            source.value(QStringLiteral("y")).toInt() + (source.value(QStringLiteral("height")).toInt() - 1) / 2);
        const QPoint point = canvasCellCenter(canvas, cell);
        revealPoint(canvas, point);
        QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, point);
        waitFor(QStringLiteral("the fixed clipboard source is selected"), 10,
                [map, id] { return map->selectedObject() == id; });
        waitForSelectionPresentation();
        const QJsonObject before = semanticState();
        QMap<QString, QJsonObject> objects;
        int found = 0;
        for (const auto& value : before.value(QStringLiteral("objects")).toArray()) {
            const auto object = value.toObject();
            const QString key = object.value(QStringLiteral("id")).toString();
            if (key == id) {
                if (object != source) throw std::runtime_error("The fixed clipboard source differs");
                ++found;
            }
            objects.insert(key, object);
        }
        const QString pastedId = pasted.value(QStringLiteral("id")).toString();
        if (found != 1 || objects.contains(pastedId))
            throw std::runtime_error("Missing source or reused pasted identity");
        objects.insert(pastedId, pasted);
        QJsonArray expectedObjects;
        for (const auto& object : objects) expectedObjects.append(object);
        expectedState_ = before;
        expectedState_.insert(QStringLiteral("objects"), expectedObjects);
        results_.insert(QStringLiteral("semantic_before"), before);
        results_.insert(QStringLiteral("semantic_expected"), expectedState_);
        screenshot(QStringLiteral("before-copy-paste"));
        editHostMessages_ = window_->hostMessages_.size();
        editSessionMessages_ = window_->session_->diagnostics().size();
        monitorEdit_ = true;
        {
            // A closed source dialog or rebuilt inspector can leave X11 focus
            // on another widget. Activate the test window and click the same
            // already-selected object before sending a WindowShortcut.
            window_->activateWindow();
            if (!QTest::qWaitForWindowActive(window_, 10000))
                throw std::runtime_error("The Studio window is not active before Copy");
            QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, point);
            waitFor(QStringLiteral("the active Studio window and canvas keyboard focus before Copy"), 10,
                    [this, canvas] { return window_->isActiveWindow() && canvas->hasFocus(); });
            if (semanticState() != before || map->selectedObject() != id)
                throw std::runtime_error("Focusing Copy changed the fixed selected object or document");
            results_.insert(QStringLiteral("copy_keyboard_focus_verified"), true);
            ClipboardSnapshot clipboard;
            QTest::keySequence(canvas, QKeySequence(QKeySequence::Copy));
            waitFor(QStringLiteral("the Copy shortcut creates fresh clipboard content"), 10,
                    [&clipboard] { return clipboard.copied(); });
            QTest::qWait(0);
            clipboard.rememberTestCopy();
            const QMimeData* mime = QApplication::clipboard()->mimeData();
            if (!mime || !mime->hasFormat(editors::kMapObjectMime))
                throw std::runtime_error("The test clipboard copy was replaced before paste");
            const auto payload = QJsonDocument::fromJson(mime->data(editors::kMapObjectMime)).object();
            if (payload != edit.value(QStringLiteral("payload")).toObject())
                throw std::runtime_error("The actual clipboard payload differs from the fixed source");
            results_.insert(QStringLiteral("copied_payload"), payload);
            const auto preferred = edit.value(QStringLiteral("destination")).toObject();
            const QPoint destination = canvasCellCenter(canvas, QPoint(preferred.value(QStringLiteral("x")).toInt(),
                                                                       preferred.value(QStringLiteral("y")).toInt()));
            revealPoint(canvas, destination);
            // QPA mouse simulation sends Qt events but need not move the OS
            // cursor. The real Paste shortcut reads QCursor::pos(), so move
            // that visible pointer as well and verify it before pressing Paste.
            QCursor::setPos(canvas->mapToGlobal(destination));
            const QPoint cursorAfterSet = QCursor::pos();
            QTest::mouseMove(canvas, destination, 25);
            const auto cursorCell = [this, canvas] {
                const QPoint cursor = canvas->mapFromGlobal(QCursor::pos());
                const QRect area = canvas->mapRect();
                const QSize cell = mapModel()->cellSize() * canvas->zoom() / 4;
                if (!area.contains(cursor) || !canvas->visibleRegion().contains(cursor)) return QPoint(-1, -1);
                return QPoint((cursor.x() - area.left()) / cell.width(), (cursor.y() - area.top()) / cell.height());
            };
            const QPoint requestedCell(preferred.value(QStringLiteral("x")).toInt(),
                                       preferred.value(QStringLiteral("y")).toInt());
            const QPoint actualGlobal = QCursor::pos();
            const QPoint expectedGlobal = canvas->mapToGlobal(destination);
            const QPoint observedCell = cursorCell();
            results_.insert(QStringLiteral("paste_pointer"),
                            QJsonObject{{QStringLiteral("expected_global_x"), expectedGlobal.x()},
                                        {QStringLiteral("expected_global_y"), expectedGlobal.y()},
                                        {QStringLiteral("actual_global_x"), actualGlobal.x()},
                                        {QStringLiteral("actual_global_y"), actualGlobal.y()},
                                        {QStringLiteral("actual_cell_x"), observedCell.x()},
                                        {QStringLiteral("actual_cell_y"), observedCell.y()},
                                        {QStringLiteral("device_pixel_ratio"), canvas->devicePixelRatioF()}});
            QJsonObject pointerEvidence = results_.value(QStringLiteral("paste_pointer")).toObject();
            pointerEvidence.insert(QStringLiteral("qt_platform"), QGuiApplication::platformName());
            pointerEvidence.insert(QStringLiteral("qt_x_after_set"), cursorAfterSet.x());
            pointerEvidence.insert(QStringLiteral("qt_y_after_set"), cursorAfterSet.y());
#ifdef Q_OS_WIN
            POINT systemPointer{};
            SetLastError(ERROR_SUCCESS);
            const bool systemPointerRead = GetCursorPos(&systemPointer) != FALSE;
            const DWORD systemPointerError = GetLastError();
            pointerEvidence.insert(QStringLiteral("windows_cursor_read_ok"), systemPointerRead);
            pointerEvidence.insert(QStringLiteral("windows_cursor_read_error"), int(systemPointerError));
            if (systemPointerRead) {
                pointerEvidence.insert(QStringLiteral("windows_global_x"), int(systemPointer.x));
                pointerEvidence.insert(QStringLiteral("windows_global_y"), int(systemPointer.y));
            }
#endif
            results_.insert(QStringLiteral("paste_pointer"), pointerEvidence);
            waitFor(QStringLiteral("the OS pointer reaches the fixed paste cell"), 10,
                    [cursorCell, requestedCell] { return cursorCell() == requestedCell; });
            results_.insert(QStringLiteral("paste_cursor_verified"), true);
            if (!canvas->visibleRegion().contains(destination))
                throw std::runtime_error("The fixed paste destination is not visible");
            QTest::keySequence(canvas, QKeySequence(QKeySequence::Paste));
            results_.insert(QStringLiteral("editor_tool_selected"), QStringLiteral("map.copy-paste-keys"));
            waitFor(QStringLiteral("one exact pasted object and all other records unchanged"), 15,
                    [this] { return semanticState() == expectedState_; });
            results_.insert(QStringLiteral("clipboard_guard"), clipboard.restore());
        }
        monitorEdit_ = false;
        results_.insert(QStringLiteral("semantic_after"), semanticState());
        results_.insert(QStringLiteral("semantic_before_sha256"), stateHash(before));
        results_.insert(QStringLiteral("semantic_after_sha256"), stateHash(expectedState_));
        waitFor(QStringLiteral("Undo paste button becomes enabled"), 10,
                [this] { return window_->undoButton_->isEnabled(); });
        clickButton(window_->undoButton_, QStringLiteral("Undo paste"));
        waitFor(QStringLiteral("Undo removes only the pasted object"), 10,
                [this, before] { return semanticState() == before; });
        waitFor(QStringLiteral("Redo paste button becomes enabled"), 10,
                [this] { return window_->redoButton_->isEnabled(); });
        clickButton(window_->redoButton_, QStringLiteral("Redo paste"));
        waitFor(QStringLiteral("Redo restores only the exact pasted object"), 10,
                [this] { return semanticState() == expectedState_; });
        results_.insert(QStringLiteral("undo_redo_verified"), true);
    }

    QJsonObject allAnimationFrames() {
        auto* composition = dynamic_cast<sdk::CompositionModel*>(window_->model_.get());
        const auto edit = scenario_.value(QStringLiteral("edit")).toObject();
        const int count = edit.value(QStringLiteral("frame_count")).toInt();
        if (!composition || count < 2 || composition->frames().size() != count)
            throw std::runtime_error("The pinned animation frame count differs");
        QJsonArray frames;
        for (int frame = 0; frame < count; ++frame) {
            chooseFrame(frame);
            waitForSelectionPresentation();
            QJsonObject state = semanticState();
            const auto identity = composition->frames().at(frame);
            const QImage image = composition->render().convertToFormat(QImage::Format_RGBA8888);
            if (image.isNull() || image.sizeInBytes() > 16 * 1024 * 1024)
                throw std::runtime_error("A frame has no bounded rendered image");
            const QByteArray pixels(reinterpret_cast<const char*>(image.constBits()), int(image.sizeInBytes()));
            state.insert(QStringLiteral("render_sha256"),
                         QString::fromLatin1(QCryptographicHash::hash(pixels, QCryptographicHash::Sha256).toHex()));
            state.insert(QStringLiteral("render_width"), image.width());
            state.insert(QStringLiteral("render_height"), image.height());
            state.insert(QStringLiteral("frame_id"), identity.id);
            state.insert(QStringLiteral("frame_label"), identity.label);
            state.insert(QStringLiteral("frame_detail"), identity.detail);
            state.insert(QStringLiteral("duration_ms"), composition->frameDurationMs(frame));
            state.insert(QStringLiteral("play_steps"), composition->playSteps(frame));
            frames.append(state);
        }
        chooseFrame(edit.value(QStringLiteral("from")).toInt());
        waitForSelectionPresentation();
        return {{QStringLiteral("frames"), frames}};
    }

    void reorderAnimationThroughGui() {
        const auto edit = scenario_.value(QStringLiteral("edit")).toObject();
        const int from = edit.value(QStringLiteral("from")).toInt(-1), to = edit.value(QStringLiteral("to")).toInt(-1);
        const QJsonObject before = allAnimationFrames();
        QJsonArray frames = before.value(QStringLiteral("frames")).toArray();
        if (from < 0 || to < 0 || from >= frames.size() || to >= frames.size() || std::abs(from - to) != 1)
            throw std::runtime_error("The pinned reorder must move one adjacent frame");
        QJsonObject first = frames.at(from).toObject(), second = frames.at(to).toObject();
        first.remove(QStringLiteral("frame"));
        second.remove(QStringLiteral("frame"));
        const QString behavior = edit.value(QStringLiteral("frame_identity")).toString();
        if (behavior != QLatin1String("slot") && behavior != QLatin1String("content"))
            throw std::runtime_error("Missing fixed frame identity behavior");
        const QStringList slotFields{QStringLiteral("frame_id"), QStringLiteral("frame_label"),
                                     QStringLiteral("frame_detail")};
        QJsonObject firstContent = first, secondContent = second;
        if (behavior == QLatin1String("slot")) {
            for (const auto& key : slotFields) {
                firstContent.remove(key);
                secondContent.remove(key);
                first.insert(key, frames.at(to).toObject().value(key));
                second.insert(key, frames.at(from).toObject().value(key));
            }
        }
        if (firstContent == secondContent) throw std::runtime_error("Identical frames cannot prove a reorder");
        first.insert(QStringLiteral("frame"), to);
        second.insert(QStringLiteral("frame"), from);
        frames.replace(from, second);
        frames.replace(to, first);
        expectedState_ = {{QStringLiteral("frames"), frames}};
        results_.insert(QStringLiteral("semantic_before"), before);
        results_.insert(QStringLiteral("semantic_expected"), expectedState_);
        screenshot(QStringLiteral("before-reorder"));
        editHostMessages_ = window_->hostMessages_.size();
        editSessionMessages_ = window_->session_->diagnostics().size();
        monitorEdit_ = true;
        clickNamed(to > from ? QStringLiteral("composition.reorder.later")
                             : QStringLiteral("composition.reorder.earlier"));
        results_.insert(QStringLiteral("editor_tool_selected"), QStringLiteral("composition.reorder"));
        waitFor(QStringLiteral("reorder Undo becomes enabled"), 10,
                [this] { return window_->undoButton_->isEnabled(); });
        const QJsonObject after = allAnimationFrames();
        if (after != expectedState_) throw std::runtime_error("Reorder changed another frame or lost frame content");
        monitorEdit_ = false;
        results_.insert(QStringLiteral("semantic_after"), after);
        results_.insert(QStringLiteral("semantic_before_sha256"), stateHash(before));
        results_.insert(QStringLiteral("semantic_after_sha256"), stateHash(expectedState_));
        waitFor(QStringLiteral("Undo frame reorder button becomes enabled"), 10,
                [this] { return window_->undoButton_->isEnabled(); });
        clickButton(window_->undoButton_, QStringLiteral("Undo frame reorder"));
        if (allAnimationFrames() != before) throw std::runtime_error("Undo failed to restore all animation frames");
        waitFor(QStringLiteral("Redo frame reorder button becomes enabled"), 10,
                [this] { return window_->redoButton_->isEnabled(); });
        clickButton(window_->redoButton_, QStringLiteral("Redo frame reorder"));
        if (allAnimationFrames() != expectedState_)
            throw std::runtime_error("Redo failed to restore the exact frame order");
        results_.insert(QStringLiteral("undo_redo_verified"), true);
    }

    QJsonObject expectedDeletion(const QJsonObject& before, const QJsonObject& edit) {
        const QJsonObject target = edit.value(QStringLiteral("object")).toObject();
        const QString id = target.value(QStringLiteral("id")).toString();
        const QString prefix = edit.value(QStringLiteral("renumber_prefix")).toString();
        QMap<QString, QJsonObject> remaining;
        int found = 0;
        for (const auto& value : before.value(QStringLiteral("objects")).toArray()) {
            QJsonObject object = value.toObject();
            const QString key = object.value(QStringLiteral("id")).toString();
            if (key == id) {
                if (object != target) throw std::runtime_error("The fixed deletion target differs");
                ++found;
                continue;
            }
            if (!prefix.isEmpty() && key.startsWith(prefix)) {
                bool numeric = false;
                const int index = key.mid(prefix.size()).toInt(&numeric);
                if (numeric && index > id.mid(prefix.size()).toInt())
                    object.insert(QStringLiteral("id"), prefix + QString::number(index - 1));
            }
            remaining.insert(object.value(QStringLiteral("id")).toString(), object);
        }
        if (found != 1) throw std::runtime_error("Missing or ambiguous fixed deletion target");
        QJsonArray objects;
        for (const auto& object : remaining) objects.append(object);
        QJsonObject expected = before;
        expected.insert(QStringLiteral("objects"), objects);
        for (const auto& value : edit.value(QStringLiteral("state_changes")).toArray()) {
            const auto change = value.toObject();
            QStringList address;
            for (const auto& part : change.value(QStringLiteral("path")).toArray()) address.append(part.toString());
            if (address.size() != 3 || address.first() != QLatin1String("cells"))
                throw std::runtime_error("Unsupported coupled deletion state change");
            const auto old = before.value(QStringLiteral("cells"))
                                 .toArray()
                                 .at(address.at(1).toInt())
                                 .toArray()
                                 .at(address.at(2).toInt());
            if (old != change.value(QStringLiteral("old"))) throw std::runtime_error("The fixed deletion cell differs");
            expected = patched(expected, address, 0, change.value(QStringLiteral("new"))).toObject();
        }
        return expected;
    }

    void deleteMapObjectThroughGui() {
        const auto edit = scenario_.value(QStringLiteral("edit")).toObject();
        const auto target = edit.value(QStringLiteral("object")).toObject();
        const QString id = target.value(QStringLiteral("id")).toString();
        auto* map = mapModel();
        auto* canvas = qobject_cast<editors::MapCanvas*>(visibleWidget(QStringLiteral("mapCanvas")));
        const QString layer = edit.value(QStringLiteral("layer")).toString();
        if (!layer.isEmpty() && map->currentLayer() != layer) clickSegment(QStringLiteral("mapLayers"), layer);
        clickSegment(QStringLiteral("mapTools"), QStringLiteral("select"));
        const QPoint cell(
            target.value(QStringLiteral("x")).toInt() + (target.value(QStringLiteral("width")).toInt() - 1) / 2,
            target.value(QStringLiteral("y")).toInt() + (target.value(QStringLiteral("height")).toInt() - 1) / 2);
        const QPoint point = canvasCellCenter(canvas, cell);
        revealPoint(canvas, point);
        QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, point);
        waitFor(QStringLiteral("the exact object selected for deletion"), 10,
                [map, id] { return map->selectedObject() == id; });
        waitForSelectionPresentation();
        const auto before = semanticState();
        expectedState_ = expectedDeletion(before, edit);
        results_.insert(QStringLiteral("semantic_before"), before);
        results_.insert(QStringLiteral("semantic_expected"), expectedState_);
        screenshot(QStringLiteral("before-delete"));
        editHostMessages_ = window_->hostMessages_.size();
        editSessionMessages_ = window_->session_->diagnostics().size();
        monitorEdit_ = true;
        QTest::keyClick(canvas, Qt::Key_Delete);
        results_.insert(QStringLiteral("editor_tool_selected"), QStringLiteral("map.delete-key"));
        waitFor(QStringLiteral("one exact deletion, every remaining object and map cell unchanged"), 15,
                [this] { return semanticState() == expectedState_; });
        monitorEdit_ = false;
        results_.insert(QStringLiteral("semantic_after"), semanticState());
        results_.insert(QStringLiteral("semantic_before_sha256"), stateHash(before));
        results_.insert(QStringLiteral("semantic_after_sha256"), stateHash(expectedState_));
        waitFor(QStringLiteral("deletion Undo becomes enabled"), 10,
                [this] { return window_->undoButton_->isEnabled(); });
        clickButton(window_->undoButton_, QStringLiteral("Undo deletion"));
        waitFor(QStringLiteral("Undo restores the exact deleted record and all cells"), 10,
                [this, before] { return semanticState() == before; });
        waitFor(QStringLiteral("Redo deletion button becomes enabled"), 10,
                [this] { return window_->redoButton_->isEnabled(); });
        clickButton(window_->redoButton_, QStringLiteral("Redo deletion"));
        waitFor(QStringLiteral("Redo deletes only the pinned record"), 10,
                [this] { return semanticState() == expectedState_; });
        results_.insert(QStringLiteral("undo_redo_verified"), true);
    }

    void applyTabEdit() {
        if (operation() == QLatin1String("copy-paste-map-object")) return copyPasteMapObjectThroughGui();
        if (operation() == QLatin1String("reorder-animation-frames")) return reorderAnimationThroughGui();
        if (operation() == QLatin1String("delete-map-object")) return deleteMapObjectThroughGui();
        results_.insert(QStringLiteral("initial_editor_state"), semanticState());
        prepareEdit();
        const QJsonObject before = semanticState();
        expectedState_ = before;
        results_.insert(QStringLiteral("semantic_before"), before);
        const QJsonObject edit = scenario_.value(QStringLiteral("edit")).toObject();
        const QString op = operation();
        const QJsonValue desired = edit.value(QStringLiteral("new"));
        QStringList path;
        if (op == QLatin1String("table-cell")) {
            path = QStringList{QStringLiteral("cells"), QString::number(edit.value(QStringLiteral("row")).toInt()),
                               QString::number(edit.value(QStringLiteral("column")).toInt())};
        } else if (op == QLatin1String("tile-pixel") || op == QLatin1String("tile-fill")) {
            path = QStringList{
                QStringLiteral("tiles"), QString::number(edit.value(QStringLiteral("tile")).toInt()),
                QString::number(edit.value(QStringLiteral("y")).toInt() * 8 + edit.value(QStringLiteral("x")).toInt())};
        } else if (op == QLatin1String("map-brush-cell") || op == QLatin1String("map-toolbar-cell")) {
            path = QStringList{QStringLiteral("cells"), QString::number(edit.value(QStringLiteral("y")).toInt()),
                               QString::number(edit.value(QStringLiteral("x")).toInt())};
        } else if (op == QLatin1String("inspector-field") || op == QLatin1String("composition-inspector")) {
            path = QStringList{QStringLiteral("fields"), edit.value(QStringLiteral("field")).toString()};
        } else if (op == QLatin1String("palette-channel")) {
            path =
                QStringList{QStringLiteral("channels"), QString::number(edit.value(QStringLiteral("channel")).toInt())};
        } else if (op == QLatin1String("palette-color")) {
            path = QStringList{QStringLiteral("rows"), QString::number(edit.value(QStringLiteral("row")).toInt()),
                               QStringLiteral("values"), QString::number(edit.value(QStringLiteral("entry")).toInt())};
        } else if (op == QLatin1String("composition-field")) {
            const auto pieces = before.value(QStringLiteral("pieces")).toArray();
            for (int i = 0; i < pieces.size(); ++i)
                if (pieces.at(i).toObject().value(QStringLiteral("id")) == edit.value(QStringLiteral("piece")))
                    path = QStringList{QStringLiteral("pieces"), QString::number(i), QStringLiteral("label")};
        } else if ((op == QLatin1String("sequence-note") || op == QLatin1String("sequence-length"))) {
            const auto channels = before.value(QStringLiteral("channels")).toArray();
            for (int c = 0; c < channels.size(); ++c) {
                const auto notes = channels.at(c).toObject().value(QStringLiteral("notes")).toArray();
                for (int n = 0; n < notes.size(); ++n)
                    if (notes.at(n).toObject().value(QStringLiteral("id")) == edit.value(QStringLiteral("note")))
                        path = QStringList{QStringLiteral("channels"), QString::number(c), QStringLiteral("notes"),
                                           QString::number(n),
                                           op == QLatin1String("sequence-length") ? QStringLiteral("length")
                                                                                  : QStringLiteral("pitch")};
            }
        }
        if (path.isEmpty()) throw std::runtime_error("Unsupported or missing pinned edit target");
        QJsonValue oldValue = before;
        for (const auto& key : path)
            oldValue = oldValue.isArray() ? oldValue.toArray().at(key.toInt()) : oldValue.toObject().value(key);
        if (oldValue != edit.value(QStringLiteral("old")))
            throw std::runtime_error(
                QStringLiteral("Pinned initial value differs: got %1")
                    .arg(QString::fromUtf8(QJsonDocument(QJsonArray{oldValue}).toJson(QJsonDocument::Compact)))
                    .toStdString());
        if (oldValue == desired) throw std::runtime_error("The scenario edit must change ROM content");
        expectedState_ = patched(before, path, 0, desired).toObject();
        if (op == QLatin1String("tile-fill")) {
            const auto region = expectedFillRegion(before, edit);
            for (const auto& at : region)
                expectedState_ =
                    patched(expectedState_,
                            {QStringLiteral("tiles"), QString::number(edit.value(QStringLiteral("tile")).toInt()),
                             QString::number(at.toInt())},
                            0, desired)
                        .toObject();
        }
        if (op == QLatin1String("palette-color")) {
            const int color = edit.value(QStringLiteral("gamut")).toInt(-1);
            auto* palette = dynamic_cast<sdk::PaletteModel*>(window_->model_.get());
            expectedState_ =
                patched(expectedState_,
                        {QStringLiteral("rows"), QString::number(edit.value(QStringLiteral("row")).toInt()),
                         QStringLiteral("colors"), QString::number(edit.value(QStringLiteral("entry")).toInt())},
                        0, palette->gamut().at(color).name(QColor::HexArgb))
                    .toObject();
        }
        for (const auto& value : edit.value(QStringLiteral("object_labels")).toArray()) {
            const QJsonObject change = value.toObject();
            const QJsonArray objects = before.value(QStringLiteral("objects")).toArray();
            int found = 0;
            for (int i = 0; i < objects.size(); ++i) {
                const auto object = objects.at(i).toObject();
                if (object.value(QStringLiteral("id")) != change.value(QStringLiteral("id"))) continue;
                if (object.value(QStringLiteral("label")) != change.value(QStringLiteral("old")))
                    throw std::runtime_error("Pinned derived object label differs");
                expectedState_ =
                    patched(expectedState_, {QStringLiteral("objects"), QString::number(i), QStringLiteral("label")}, 0,
                            change.value(QStringLiteral("new")))
                        .toObject();
                ++found;
            }
            if (found != 1) throw std::runtime_error("Missing or ambiguous derived object label");
        }
        QSet<QString> movedObjects;
        for (const auto& value : edit.value(QStringLiteral("object_positions")).toArray()) {
            const QJsonObject move = value.toObject();
            const QString id = move.value(QStringLiteral("id")).toString();
            if (id.isEmpty() || movedObjects.contains(id))
                throw std::runtime_error("Missing or duplicate pinned moved-object ID");
            movedObjects.insert(id);
            const int dx = move.value(QStringLiteral("dx")).toInt(), dy = move.value(QStringLiteral("dy")).toInt();
            if (dx == 0 && dy == 0) throw std::runtime_error("A declared object position must change");
            const QJsonArray objects = before.value(QStringLiteral("objects")).toArray();
            int found = 0;
            for (int i = 0; i < objects.size(); ++i) {
                const auto object = objects.at(i).toObject();
                if (object.value(QStringLiteral("id")).toString() != id) continue;
                for (const auto& delta :
                     QVector<QPair<QString, int>>{{QStringLiteral("x"), dx}, {QStringLiteral("y"), dy}}) {
                    if (delta.second == 0) continue;
                    expectedState_ =
                        patched(expectedState_, {QStringLiteral("objects"), QString::number(i), delta.first}, 0,
                                object.value(delta.first).toInt() + delta.second)
                            .toObject();
                }
                ++found;
            }
            if (found != 1) throw std::runtime_error("Missing or ambiguous moved map object");
        }
        QSet<QString> changedPaths;
        changedPaths.insert(path.join(QLatin1Char('/')));
        for (const auto& value : edit.value(QStringLiteral("state_changes")).toArray()) {
            const QJsonObject change = value.toObject();
            QStringList target;
            for (const auto& part : change.value(QStringLiteral("path")).toArray()) target.append(part.toString());
            const QString address = target.join(QLatin1Char('/'));
            if (target.isEmpty() || changedPaths.contains(address))
                throw std::runtime_error("Missing or duplicate pinned state change address");
            changedPaths.insert(address);
            QJsonValue previous = before;
            for (const auto& part : target)
                previous = previous.isArray() ? previous.toArray().at(part.toInt()) : previous.toObject().value(part);
            if (previous != change.value(QStringLiteral("old")) || previous == change.value(QStringLiteral("new")))
                throw std::runtime_error("Pinned coupled state change precondition differs");
            expectedState_ = patched(expectedState_, target, 0, change.value(QStringLiteral("new"))).toObject();
        }
        results_.insert(QStringLiteral("semantic_expected"), expectedState_);
        screenshot(QStringLiteral("before-edit"));
        editHostMessages_ = window_->hostMessages_.size();
        editSessionMessages_ = window_->session_->diagnostics().size();
        monitorEdit_ = true;
        if (op == QLatin1String("table-cell")) {
            auto* view = qobject_cast<QTableView*>(visibleWidget(QStringLiteral("documentTable")));
            const QModelIndex index = view->model()->index(edit.value(QStringLiteral("row")).toInt(),
                                                           edit.value(QStringLiteral("column")).toInt());
            if (!(index.flags() & Qt::ItemIsEditable)) throw std::runtime_error("Pinned table cell is not editable");
            view->scrollTo(index);
            QTest::mouseClick(view->viewport(), Qt::LeftButton, Qt::NoModifier, view->visualRect(index).center());
#ifdef Q_OS_MACOS
            QTest::keyClick(view, Qt::Key_Return);
#else
            QTest::keyClick(view, Qt::Key_F2);
#endif
            QPointer<QLineEdit> line;
            waitFor(QStringLiteral("table cell editor"), 10, [&] {
                for (auto* candidate : view->findChildren<QLineEdit*>())
                    if (candidate->isVisible()) line = candidate;
                return bool(line);
            });
            QTest::keySequence(line, QKeySequence(QKeySequence::SelectAll));
            QTest::keyClicks(line, desired.toString());
            QTest::keyClick(line, Qt::Key_Return);
        } else if (op == QLatin1String("inspector-field") || op == QLatin1String("composition-inspector"))
            editField(edit.value(QStringLiteral("field")).toString(), desired.toVariant().toString());
        else if (op == QLatin1String("composition-field"))
            editField(QStringLiteral("tile"), edit.value(QStringLiteral("tile_value")).toVariant().toString());
        else if (op == QLatin1String("palette-channel"))
            clickNamed(QStringLiteral("palette.channel.%1.%2")
                           .arg(edit.value(QStringLiteral("channel")).toInt())
                           .arg(desired.toInt()));
        else if (op == QLatin1String("palette-color"))
            clickNamed(QStringLiteral("palette.gamut.%1").arg(edit.value(QStringLiteral("gamut")).toInt()));
        else if (op == QLatin1String("tile-pixel") || op == QLatin1String("tile-fill")) {
            auto* pens = qobject_cast<editors::PenRow*>(visibleWidget(QStringLiteral("tilePens")));
            auto* tiles = dynamic_cast<sdk::TileModel*>(window_->model_.get());
            const int pen = desired.toInt();
            if (!pens || !tiles || pen < 0 || pen >= tiles->penCount())
                throw std::runtime_error("Pinned pixel pen is not available");
            QTest::mouseClick(pens, Qt::LeftButton, Qt::NoModifier, pens->penRect(pen).center());
            waitFor(QStringLiteral("pinned pixel pen"), 10, [tiles, pen] { return tiles->currentPen() == pen; });
            if (op == QLatin1String("tile-fill")) {
                auto* editor = dynamic_cast<editors::TileEditor*>(window_->editor_.get());
                if (!editor) throw std::runtime_error("The fill scenario has no tile editor");
                clickNamed(QStringLiteral("segment.fill"));
                waitFor(QStringLiteral("the actual Fill toolbar tool"), 10,
                        [editor] { return editor->currentTool() == QLatin1String("fill"); });
                results_.insert(QStringLiteral("editor_tool_selected"), editor->currentTool());
            }
            auto* canvas = visibleWidget(QStringLiteral("pixelCanvas"));
            const QPoint at(8 + edit.value(QStringLiteral("x")).toInt() * 41 + 20,
                            8 + edit.value(QStringLiteral("y")).toInt() * 41 + 20);
            revealPoint(canvas, at);
            QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, at);
        } else if (op == QLatin1String("map-toolbar-cell")) {
            auto* map = mapModel();
            clickSegment(QStringLiteral("mapTools"), QStringLiteral("paint"));
            clickSegment(QStringLiteral("mapBrushes"), QString::number(desired.toInt()));
            waitFor(QStringLiteral("toolbar paint brush"), 10,
                    [map, desired] { return map->currentBrush() == desired.toInt(); });
            auto* canvas = qobject_cast<editors::MapCanvas*>(visibleWidget(QStringLiteral("mapCanvas")));
            const QPoint at = canvasCellCenter(
                canvas, QPoint(edit.value(QStringLiteral("x")).toInt(), edit.value(QStringLiteral("y")).toInt()));
            revealPoint(canvas, at);
            QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, at);
        } else if (op == QLatin1String("map-brush-cell")) {
            auto* map = mapModel();
            sdk::Library library = map->sheet();
            QString source = QStringLiteral("sheet");
            if (library.items.isEmpty()) {
                library = map->inspect().library;
                source = QStringLiteral("inspector");
            }
            const QString item =
                edit.value(QStringLiteral("library_item")).toString(QStringLiteral("tile:%1").arg(desired.toInt()));
            int index = -1;
            for (int i = 0; i < library.items.size(); ++i)
                if (library.items.at(i).id == item) index = i;
            if (index < 0) throw std::runtime_error("Pinned pattern missing from the GUI sheet");
            editors::LibrarySheet* sheet = nullptr;
            for (auto* widget : window_->findChildren<QWidget*>(QStringLiteral("librarySheet"))) {
                auto* candidate = dynamic_cast<editors::LibrarySheet*>(widget);
                if (candidate && candidate->isVisibleTo(window_) &&
                    candidate->property("librarySource").toString() == source)
                    sheet = candidate;
            }
            if (!sheet || sheet->itemId(index) != item)
                throw std::runtime_error("Pinned library grid is missing or stale");
            const QPoint pick = sheet->itemRect(index).center();
            revealPoint(sheet, pick);
            QTest::mouseClick(sheet, Qt::LeftButton, Qt::NoModifier, pick);
            waitFor(QStringLiteral("paint brush"), 10, [map, item] { return map->currentLibraryItem() == item; });
            auto* canvas = qobject_cast<editors::MapCanvas*>(visibleWidget(QStringLiteral("mapCanvas")));
            const QPoint at = canvasCellCenter(
                canvas, QPoint(edit.value(QStringLiteral("x")).toInt(), edit.value(QStringLiteral("y")).toInt()));
            revealPoint(canvas, at);
            QTest::mouseClick(canvas, Qt::LeftButton, Qt::NoModifier, at);
        } else if (op == QLatin1String("sequence-length")) {
            auto* roll = qobject_cast<editors::PianoRoll*>(visibleWidget(QStringLiteral("pianoRoll")));
            auto* model = dynamic_cast<sdk::SequencerModel*>(window_->model_.get());
            bool found = false;
            for (const auto& note : model->notes(model->currentChannel())) {
                if (note.id != edit.value(QStringLiteral("note")).toString()) continue;
                if (!note.lengthEditable || note.pitch < 0 || note.length != oldValue.toInt())
                    throw std::runtime_error("The fixed note duration is not editable");
                const QPoint press(editors::PianoRoll::kKeyWidth + note.start * roll->pixelsPerTick() +
                                       std::max(1, note.length * roll->pixelsPerTick() / 2),
                                   (model->pitchMaximum() - note.pitch) * editors::PianoRoll::kRowHeight + 5);
                const QPoint release = press + QPoint((desired.toInt() - oldValue.toInt()) * roll->pixelsPerTick(), 0);
                revealPoint(roll, (press + release) / 2);
                if (!roll->visibleRegion().contains(press) || !roll->visibleRegion().contains(release))
                    throw std::runtime_error("Both fixed duration drag endpoints must be visible");
                QWindow* surface = window_->windowHandle();
                QTest::mousePress(surface, Qt::LeftButton, Qt::ShiftModifier, roll->mapTo(window_, press));
                // QTest::mouseMove drops modifiers; mouseEvent preserves the user's Shift drag.
                QTest::mouseEvent(QTest::MouseMove, surface, Qt::NoButton, Qt::ShiftModifier,
                                  roll->mapTo(window_, release), 25);
                QTest::mouseRelease(surface, Qt::LeftButton, Qt::ShiftModifier, roll->mapTo(window_, release));
                results_.insert(QStringLiteral("editor_tool_selected"), QStringLiteral("sequencer.shift-drag"));
                found = true;
                break;
            }
            if (!found) throw std::runtime_error("Missing fixed note for duration drag");
        } else if (op == QLatin1String("sequence-note")) {
            auto* roll = visibleWidget(QStringLiteral("pianoRoll"));
            const int delta = desired.toInt() - oldValue.toInt();
            for (int i = 0; i < std::abs(delta); ++i) QTest::keyClick(roll, delta > 0 ? Qt::Key_Up : Qt::Key_Down);
        }
        waitFor(QStringLiteral("the exact edited semantic state"), 15,
                [this] { return semanticState() == expectedState_; });
        monitorEdit_ = false;
        results_.insert(QStringLiteral("semantic_after"), semanticState());
        results_.insert(QStringLiteral("semantic_before_sha256"), stateHash(before));
        results_.insert(QStringLiteral("semantic_after_sha256"), stateHash(expectedState_));
        waitFor(QStringLiteral("Undo becomes enabled"), 10, [this] { return window_->undoButton_->isEnabled(); });
        clickButton(window_->undoButton_, QStringLiteral("Undo"));
        waitFor(QStringLiteral("undo restores the exact original state"), 10,
                [this, before] { return semanticState() == before; });
        waitFor(QStringLiteral("Redo becomes enabled"), 10, [this] { return window_->redoButton_->isEnabled(); });
        clickButton(window_->redoButton_, QStringLiteral("Redo"));
        waitFor(QStringLiteral("redo restores the exact edit"), 10,
                [this] { return semanticState() == expectedState_; });
        results_.insert(QStringLiteral("undo_redo_verified"), true);
        verifyPresentation();
    }

    void verifyPresentation() {
        waitForSelectionPresentation();
        const auto edit = scenario_.value(QStringLiteral("edit")).toObject();
        if (operation() == QLatin1String("inspector-field") || operation() == QLatin1String("composition-field") ||
            operation() == QLatin1String("composition-inspector")) {
            const QString key = operation() == QLatin1String("composition-field")
                                    ? QStringLiteral("tile")
                                    : edit.value(QStringLiteral("field")).toString();
            const QString value = operation() == QLatin1String("composition-field")
                                      ? edit.value(QStringLiteral("tile_value")).toVariant().toString()
                                      : edit.value(QStringLiteral("new")).toVariant().toString();
            waitFor(QStringLiteral("the visible inspector displays the edited value"), 10, [this, key, value] {
                for (auto* widget : window_->findChildren<QWidget*>(QStringLiteral("inspector.field.%1").arg(key))) {
                    if (!widget->isVisibleTo(window_)) continue;
                    if (auto* combo = qobject_cast<QComboBox*>(widget)) return combo->currentData().toString() == value;
                    if (auto* line = qobject_cast<QLineEdit*>(widget)) return line->text() == value;
                }
                return false;
            });
        } else if (operation() == QLatin1String("table-cell")) {
            waitFor(QStringLiteral("the table displays the edited value"), 10, [this, edit] {
                auto* view = window_->findChild<QTableView*>(QStringLiteral("documentTable"));
                return view && view->model()
                                       ->data(view->model()->index(edit.value(QStringLiteral("row")).toInt(),
                                                                   edit.value(QStringLiteral("column")).toInt()))
                                       .toString() == edit.value(QStringLiteral("new")).toString();
            });
        }
    }

    void verifyTabEdit() {
        if (operation() == QLatin1String("delete-map-object") ||
            operation() == QLatin1String("copy-paste-map-object")) {
            const QString layer =
                scenario_.value(QStringLiteral("edit")).toObject().value(QStringLiteral("layer")).toString();
            if (!layer.isEmpty() && mapModel()->currentLayer() != layer)
                clickSegment(QStringLiteral("mapLayers"), layer);
            waitForSelectionPresentation();
        }
        if (operation() == QLatin1String("reorder-animation-frames")) {
            const auto actual = allAnimationFrames();
            if (actual != expectedState_) throw std::runtime_error("Reopened animation lost its exact frame order");
            results_.insert(QStringLiteral("semantic_reopened"), actual);
            results_.insert(QStringLiteral("semantic_reopened_sha256"), stateHash(actual));
            return;
        }
        if (operation() != QLatin1String("delete-map-object") && operation() != QLatin1String("copy-paste-map-object"))
            prepareEdit();
        if (semanticState() != expectedState_)
            throw std::runtime_error("The exact tab edit did not survive navigation or save/reopen");
        verifyPresentation();
        results_.insert(QStringLiteral("semantic_reopened_sha256"), stateHash(semanticState()));
        results_.insert(QStringLiteral("semantic_reopened"), semanticState());
    }

    void switchDocuments() {
        const QJsonObject project = scenario_.value(QStringLiteral("project")).toObject();
        const QString kind = project.value(QStringLiteral("kind")).toString();
        const QJsonArray mirrors = scenario_.value(QStringLiteral("mirrored_documents")).toArray();
        QJsonArray verified;
        for (const auto& document : scenario_.value(QStringLiteral("switch_documents")).toArray()) {
            selectDocument(kind, document.toString());
            if (mirrors.contains(document)) {
                if (semanticState() != expectedState_)
                    throw std::runtime_error("A declared shared document does not display the exact expected edit");
                verified.append(document);
            }
        }
        if (!mirrors.isEmpty()) results_.insert(QStringLiteral("mirrored_documents_verified"), verified);
        selectScenarioDocument();
        note(QStringLiteral("navigation"),
             QStringLiteral("Returned to the pinned document after explicit document switches"));
    }

    QPoint canvasCellCenter(editors::MapCanvas* canvas, QPoint cell) const {
        const sdk::TileMapModel* map = mapModel();
        const QRect mapRect = canvas->mapRect();
        const int width = std::max(1, map->cellSize().width() * canvas->zoom() / 4);
        const int height = std::max(1, map->cellSize().height() * canvas->zoom() / 4);
        return QPoint(mapRect.left() + cell.x() * width + width / 2, mapRect.top() + cell.y() * height + height / 2);
    }

    QPoint editPoint(const QString& key) const {
        const QJsonObject point = scenario_.value(QStringLiteral("edit")).toObject().value(key).toObject();
        return QPoint(point.value(QStringLiteral("x")).toInt(-1), point.value(QStringLiteral("y")).toInt(-1));
    }

    QJsonArray objectSnapshot() const {
        QMap<QString, QJsonObject> sorted;
        for (const sdk::MapObject& object : mapModel()->objects()) {
            sorted.insert(object.id, QJsonObject{{QStringLiteral("id"), object.id},
                                                 {QStringLiteral("label"), object.label},
                                                 {QStringLiteral("x"), object.cells.x()},
                                                 {QStringLiteral("y"), object.cells.y()},
                                                 {QStringLiteral("width"), object.cells.width()},
                                                 {QStringLiteral("height"), object.cells.height()},
                                                 {QStringLiteral("movable"), object.movable},
                                                 {QStringLiteral("outlined"), object.outlined}});
        }
        QJsonArray result;
        for (const QJsonObject& object : sorted) result.append(object);
        return result;
    }

    QJsonObject budgetSnapshot() const {
        const sdk::Budget budget = mapModel()->budget();
        return {{QStringLiteral("used"), double(budget.used)},
                {QStringLiteral("capacity"), double(budget.capacity)},
                {QStringLiteral("text"), budget.text}};
    }

    void checkEditDiagnostics() const {
        if (!monitorEdit_) return;
        for (int i = editHostMessages_; i < window_->hostMessages_.size(); ++i) {
            const sdk::Diagnostic& diagnostic = window_->hostMessages_.at(i);
            if (diagnostic.severity != sdk::Severity::Info) throw std::runtime_error(diagnostic.message.toStdString());
        }
        const auto diagnostics = window_->session_->diagnostics();
        for (int i = editSessionMessages_; i < diagnostics.size(); ++i) {
            if (diagnostics.at(i).severity != sdk::Severity::Info)
                throw std::runtime_error(diagnostics.at(i).message.toStdString());
        }
    }

    void verifyMovedBlock() const {
        if (objectSnapshot() != expectedObjects_)
            throw std::runtime_error("The moved block or another map object differs from the exact expected state");
        if (budgetSnapshot() != originalBudget_)
            throw std::runtime_error("Moving the block changed the level or shared-pool byte budget");
    }

    void moveBlock() {
        const QJsonObject edit = scenario_.value(QStringLiteral("edit")).toObject();
        if (edit.value(QStringLiteral("operation")).toString() != QLatin1String("move-object-vertical"))
            throw std::runtime_error("Unsupported GUI edit operation");
        const QPoint from = editPoint(QStringLiteral("from"));
        const QPoint to = editPoint(QStringLiteral("to"));
        sdk::TileMapModel* map = mapModel();
        if (!map || from.x() != to.x() || std::abs(from.y() - to.y()) != 1 ||
            !QRect(QPoint(0, 0), map->gridSize()).contains(from) || !QRect(QPoint(0, 0), map->gridSize()).contains(to))
            throw std::runtime_error("The scenario must move vertically by exactly one valid cell");
        const QString label = edit.value(QStringLiteral("object_label")).toString();
        QString selectedId;
        int matches = 0;
        for (const sdk::MapObject& object : map->objects()) {
            if (object.cells.topLeft() == from && object.label == label &&
                object.id.startsWith(QLatin1String("object:")) && object.cells.size() == QSize(1, 1) &&
                object.movable) {
                selectedId = object.id;
                ++matches;
            }
            if (object.cells.contains(to)) throw std::runtime_error("The fixed destination cell is occupied");
        }
        if (matches != 1) throw std::runtime_error("The fixed source cell does not contain exactly one matching block");
        const QJsonArray original = objectSnapshot();
        expectedObjects_ = {};
        for (const QJsonValue& value : original) {
            QJsonObject object = value.toObject();
            if (object.value(QStringLiteral("id")).toString() == selectedId) object.insert(QStringLiteral("y"), to.y());
            expectedObjects_.append(object);
        }
        originalBudget_ = budgetSnapshot();
        results_.insert(QStringLiteral("objects_before"), original);
        results_.insert(QStringLiteral("budget_before"), originalBudget_);
        auto* canvas = window_->findChild<editors::MapCanvas*>(QStringLiteral("mapCanvas"));
        auto* editor = dynamic_cast<editors::TileMapEditor*>(window_->editor_.get());
        if (!canvas || !editor) throw std::runtime_error("The real level canvas and editor were not found");
        if (editor->currentTool() != QLatin1String("select")) {
            QTest::keyClick(window_, Qt::Key_Escape);
            waitFor(QStringLiteral("Select tool"), 10,
                    [editor] { return editor->currentTool() == QLatin1String("select"); });
        }
        QTest::qWait(0);
        revealPoint(canvas, canvasCellCenter(canvas, from));
        revealPoint(canvas, canvasCellCenter(canvas, to));
        QTest::qWait(0);
        const QPoint begin = canvasCellCenter(canvas, from);
        const QPoint end = canvasCellCenter(canvas, to);
        if (!canvas->visibleRegion().contains(begin) || !canvas->visibleRegion().contains(end))
            throw std::runtime_error("Both fixed drag endpoints must be visible");
        screenshot(QStringLiteral("before-edit"));
        editHostMessages_ = window_->hostMessages_.size();
        editSessionMessages_ = window_->session_->diagnostics().size();
        monitorEdit_ = true;
        QWindow* surface = window_->windowHandle();
        const QPoint press = canvas->mapTo(window_, begin);
        const QPoint release = canvas->mapTo(window_, end);
        QTest::mousePress(surface, Qt::LeftButton, Qt::NoModifier, press);
        QTest::mouseMove(surface, release, 25);
        QTest::mouseRelease(surface, Qt::LeftButton, Qt::NoModifier, release);
        waitFor(QStringLiteral("the fixed block moved from %1,%2 to %3,%4")
                    .arg(from.x())
                    .arg(from.y())
                    .arg(to.x())
                    .arg(to.y()),
                15, [this] { return objectSnapshot() == expectedObjects_; });
        monitorEdit_ = false;
        verifyMovedBlock();
        results_.insert(QStringLiteral("objects_after"), objectSnapshot());
        results_.insert(QStringLiteral("budget_after"), budgetSnapshot());
        results_.insert(QStringLiteral("only_fixed_block_moved"), true);
        waitFor(QStringLiteral("Undo becomes enabled"), 10, [this] { return window_->undoButton_->isEnabled(); });
        clickButton(window_->undoButton_, QStringLiteral("Undo"));
        waitFor(QStringLiteral("undo restores every original map object and its budget"), 10,
                [this, original] { return objectSnapshot() == original && budgetSnapshot() == originalBudget_; });
        waitFor(QStringLiteral("Redo becomes enabled"), 10, [this] { return window_->redoButton_->isEnabled(); });
        clickButton(window_->redoButton_, QStringLiteral("Redo"));
        waitFor(QStringLiteral("redo restores the exact map edit and budget"), 10,
                [this] { return objectSnapshot() == expectedObjects_ && budgetSnapshot() == originalBudget_; });
        results_.insert(QStringLiteral("undo_redo_verified"), true);
    }

    bool newError(int hostCount, int sessionCount) const {
        if (window_->hostMessages_.size() > hostCount) {
            for (int i = hostCount; i < window_->hostMessages_.size(); ++i) {
                if (window_->hostMessages_.at(i).severity == sdk::Severity::Error) return true;
            }
        }
        const QVector<sdk::Diagnostic> diagnostics =
            window_->session_ ? window_->session_->diagnostics() : QVector<sdk::Diagnostic>();
        for (int i = sessionCount; i < diagnostics.size(); ++i) {
            if (diagnostics.at(i).severity == sdk::Severity::Error) return true;
        }
        return false;
    }

    QJsonArray messages(int hostStart = 0, int sessionStart = 0) const {
        QJsonArray result;
        auto append = [&result](const sdk::Diagnostic& diagnostic) {
            result.append(QJsonObject{{QStringLiteral("severity"), severityName(diagnostic.severity)},
                                      {QStringLiteral("source"), diagnostic.source},
                                      {QStringLiteral("message"), diagnostic.message},
                                      {QStringLiteral("location"), diagnostic.location},
                                      {QStringLiteral("kind"), diagnostic.kind},
                                      {QStringLiteral("document"), diagnostic.document}});
        };
        for (int i = hostStart; i < window_->hostMessages_.size(); ++i) append(window_->hostMessages_.at(i));
        if (window_->session_) {
            const auto diagnostics = window_->session_->diagnostics();
            for (int i = sessionStart; i < diagnostics.size(); ++i) append(diagnostics.at(i));
        }
        return result;
    }

    QString workflowKind() const {
        return scenario_.value(QStringLiteral("workflow")).toObject().value(QStringLiteral("kind")).toString();
    }

    QString buildFresh(const QString& stage) {
        begin(QStringLiteral("Build through the toolbar button and verify a fresh ROM"));
        const QString relative = scenario_.value(QStringLiteral("artifact")).toString();
        if (relative.isEmpty() || QDir::isAbsolutePath(relative) ||
            QDir::cleanPath(relative).startsWith(QLatin1String(".."))) {
            throw std::runtime_error("The scenario's artifact path is not a safe project-relative path");
        }
        const QString artifact = QDir(QFileInfo(projectPath_).absolutePath()).filePath(relative);
        const bool existed = QFileInfo::exists(artifact);
        results_.insert(QStringLiteral("previous_artifact_existed"), existed);
        const bool removed = existed && QFile::remove(artifact);
        results_.insert(QStringLiteral("previous_artifact_removed"), removed);
        if (existed && !removed) {
            throw std::runtime_error(
                "The previous build artifact could not be "
                "removed; refusing to accept a stale ROM");
        }
        const int hostErrors = window_->hostMessages_.size();
        const int sessionErrors = window_->session_->diagnostics().size();
        clickButton(window_->buildButton_, QStringLiteral("Build"));
        waitFor(QStringLiteral("the build"), timeout("build_s", 900), [this, hostErrors, sessionErrors] {
            const auto* kit = dynamic_cast<sdk::KitSession*>(window_->session_.get());
            return !window_->isBusy() && ((kit && !kit->lastBuild().isEmpty()) || newError(hostErrors, sessionErrors));
        });
        const auto* kit = dynamic_cast<sdk::KitSession*>(window_->session_.get());
        if (!kit || kit->lastBuild().isEmpty() || newError(hostErrors, sessionErrors)) {
            throw std::runtime_error("The build did not report a successfully built ROM");
        }
        const QFileInfo built(artifact);
        if (!built.isFile() || built.size() == 0) throw std::runtime_error("The build produced no fresh artifact");
        const qint64 expectedSize = qint64(scenario_.value(QStringLiteral("artifact_size")).toDouble(0));
        if (expectedSize > 0 && built.size() != expectedSize)
            throw std::runtime_error(QStringLiteral("Built ROM container has %1 bytes; expected %2")
                                         .arg(built.size())
                                         .arg(expectedSize)
                                         .toStdString());
        const QString actual = sha256File(artifact);
        if (actual.isEmpty()) throw std::runtime_error("The built ROM could not be hashed");
        results_.insert(QStringLiteral("artifact_path"), artifact);
        results_.insert(QStringLiteral("artifact_size"), double(built.size()));
        results_.insert(QStringLiteral("artifact_last_modified"), built.lastModified().toString(Qt::ISODate));
        results_.insert(QStringLiteral("actual_sha256"), actual);
        screenshot(stage == QLatin1String("edited") ? QStringLiteral("built") : QStringLiteral("built-") + stage);
        if (!workflowKind().isEmpty()) {
            if (!output_.mkpath(QStringLiteral("rom-evidence")))
                throw std::runtime_error("Could not create the isolated ROM evidence folder");
            const QString copy = output_.filePath(QStringLiteral("rom-evidence/%1.%2").arg(stage, built.suffix()));
            if (!QFile::copy(artifact, copy) || sha256File(copy) != actual)
                throw std::runtime_error("Could not preserve the exact fresh build evidence");
            QJsonArray builds = results_.value(QStringLiteral("workflow_builds")).toArray();
            builds.append(QJsonObject{{QStringLiteral("stage"), stage},
                                      {QStringLiteral("path"), copy},
                                      {QStringLiteral("sha256"), actual},
                                      {QStringLiteral("previous_artifact_existed"), existed},
                                      {QStringLiteral("previous_artifact_removed"), removed}});
            results_.insert(QStringLiteral("workflow_builds"), builds);
        }
        return actual;
    }

    int runRoundtrip() {
        begin(QStringLiteral("Record the exact original state before any edit"));
        prepareEdit();
        const QJsonObject original = semanticState();
        const QString input = scenario_.value(QStringLiteral("input_sha256")).toString();
        if (buildFresh(QStringLiteral("unmodified")) != input)
            throw std::runtime_error("The untouched GUI build differs from the exact input ROM");

        begin(QStringLiteral("Apply the pinned edit and verify Undo/Redo through widgets"));
        if (operation() == QLatin1String("move-object-vertical"))
            throw std::runtime_error("Roundtrip requires a semantic-state edit recipe");
        applyTabEdit();
        const QString edited =
            scenario_.value(QStringLiteral("workflow")).toObject().value(QStringLiteral("edited_sha256")).toString();
        if (edited.isEmpty() || edited == input || buildFresh(QStringLiteral("edited")) != edited)
            throw std::runtime_error("The intermediate edited build differs from its reviewed baseline");

        begin(QStringLiteral("Undo through the toolbar and restore the exact original state"));
        waitFor(QStringLiteral("Undo after the edited build"), 10,
                [this] { return window_->undoButton_->isEnabled(); });
        clickButton(window_->undoButton_, QStringLiteral("Undo"));
        waitFor(QStringLiteral("the exact original semantic state"), 15,
                [this, original] { return semanticState() == original; });
        if (buildFresh(QStringLiteral("after-undo")) != input)
            throw std::runtime_error("The fresh build after Undo differs from the original ROM");

        begin(QStringLiteral("Close the restored project through the File menu"));
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.closeProject"));
        waitFor(QStringLiteral("restored project close"), 30, [this] { return !window_->session_; });
        begin(QStringLiteral("Reopen the restored project through File > Open project"));
        chooseFileInNextDialog(projectPath_);
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.openProject"));
        waitFor(QStringLiteral("restored project reopen"), timeout("reopen_s", 120),
                [this] { return window_->session_ && window_->projectPath_ == projectPath_ && !window_->isBusy(); });
        selectScenarioDocument();
        prepareEdit();
        if (semanticState() != original || window_->session_->isModified())
            throw std::runtime_error("The reopened project does not retain the exact original state");
        screenshot(QStringLiteral("reopened-original"));
        if (workflowKind() == QLatin1String("source-cancel")) {
            QJsonObject cancellation = results_.value(QStringLiteral("source_cancellation")).toObject();
            cancellation.insert(QStringLiteral("recovery_profile_verified"), true);
            results_.insert(QStringLiteral("source_cancellation"), cancellation);
        }
        results_.insert(QStringLiteral("workflow_result"),
                        QJsonObject{{QStringLiteral("kind"), workflowKind()},
                                    {QStringLiteral("complete"), true},
                                    {QStringLiteral("original_state_restored"), true},
                                    {QStringLiteral("reopened_original"), true},
                                    {QStringLiteral("original_semantic_sha256"), stateHash(original)},
                                    {QStringLiteral("reopened_semantic_sha256"), stateHash(semanticState())}});
        return finish(
            QStringLiteral("PASS"),
            QStringLiteral(
                "Untouched and Undo builds match the input; the intermediate edit matches its reviewed hash."),
            0);
    }

    void exportPatchThroughGui() {
        begin(QStringLiteral("Export IPS through File > Create IPS patch and the save dialog"));
        const QString patch = output_.filePath(QStringLiteral("exported.ips"));
        if (QFileInfo::exists(patch)) throw std::runtime_error("The fresh run already contains an IPS artifact");
        patchConfirmationExpected_ = true;
        chooseFileInNextDialog(patch);
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.createPatch"));
        waitFor(
            QStringLiteral("the exported IPS and its normal GUI confirmation"), timeout("build_s", 900),
            [this, patch] { return patchConfirmationHandled_ && !window_->isBusy() && QFileInfo(patch).size() >= 8; });
        if (sha256File(results_.value(QStringLiteral("artifact_path")).toString()) !=
            results_.value(QStringLiteral("actual_sha256")).toString())
            throw std::runtime_error("Exporting the IPS changed the previously verified ROM");
        screenshot(QStringLiteral("ips-exported"));
        results_.insert(QStringLiteral("workflow_result"),
                        QJsonObject{{QStringLiteral("kind"), QStringLiteral("ips")},
                                    {QStringLiteral("complete"), true},
                                    {QStringLiteral("exported_through_menu"), true},
                                    {QStringLiteral("confirmation_handled"), true},
                                    {QStringLiteral("ips_path"), patch},
                                    {QStringLiteral("ips_sha256"), sha256File(patch)}});
    }

    int finishBuiltRom(const QString& actual) {
        const QString expected = scenario_.value(QStringLiteral("expected_sha256")).toString();
        if (expected.isEmpty()) {
            results_.insert(QStringLiteral("baseline_candidate"),
                            QJsonObject{{QStringLiteral("sha256"), actual},
                                        {QStringLiteral("before_screenshot"), QStringLiteral("before-edit")},
                                        {QStringLiteral("after_screenshot"), QStringLiteral("after-edit")},
                                        {QStringLiteral("change"), workflowKind() == QLatin1String("combined")
                                                                       ? scenario_.value(QStringLiteral("workflow"))
                                                                       : scenario_.value(QStringLiteral("edit"))}});
            return finish(QStringLiteral("BASELINE_PENDING"),
                          QStringLiteral("The full GUI path completed, but no "
                                         "expected SHA-256 has been approved."),
                          3);
        }
        if (actual != expected) {
            return finish(QStringLiteral("FAIL"),
                          QStringLiteral("Built SHA-256 %1 does not match approved %2").arg(actual, expected), 1);
        }
        return finish(QStringLiteral("PASS"), QStringLiteral("The fresh built ROM matches the approved SHA-256."), 0);
    }

    void setWorkflowContext(const QJsonObject& step) {
        // Only driver configuration changes here; actual project changes are QTest input.
        for (const auto& key : {QStringLiteral("project"), QStringLiteral("edit"), QStringLiteral("switch_documents"),
                                QStringLiteral("mirrored_documents")}) {
            if (step.contains(key)) scenario_.insert(key, step.value(key));
            else scenario_.remove(key);
        }
    }

    int runCombined() {
        const QJsonObject originalScenario = scenario_;
        const QJsonArray steps =
            scenario_.value(QStringLiteral("workflow")).toObject().value(QStringLiteral("steps")).toArray();
        if (steps.size() < 3) throw std::runtime_error("Combined workflow needs at least three pinned edits");
        QJsonArray records;
        for (int i = 0; i < steps.size(); ++i) {
            const QJsonObject step = steps.at(i).toObject();
            setWorkflowContext(step);
            begin(QStringLiteral("Apply combined step %1 through the real tab and widgets").arg(i + 1));
            selectScenarioDocument();
            if (operation() == QLatin1String("move-object-vertical"))
                throw std::runtime_error("Combined workflow requires semantic-state edit recipes");
            applyTabEdit();
            waitFor(QStringLiteral("the combined project is modified"), 10,
                    [this] { return window_->session_->isModified() && window_->dirtyIndicator_->isVisible(); });
            screenshot(QStringLiteral("combined-%1-edited").arg(i + 1));
            switchDocuments();
            verifyTabEdit();
            records.append(QJsonObject{{QStringLiteral("step"), step},
                                       {QStringLiteral("before"), results_.value(QStringLiteral("semantic_before"))},
                                       {QStringLiteral("expected"), expectedState_},
                                       {QStringLiteral("after"), semanticState()},
                                       {QStringLiteral("undo_redo_verified"), true}});
            results_.insert(QStringLiteral("workflow_steps"), records);
        }
        auto verifyAll = [this, &steps, &records](const QString& phase) {
            for (int i = 0; i < steps.size(); ++i) {
                setWorkflowContext(steps.at(i).toObject());
                selectScenarioDocument();
                QJsonObject record = records.at(i).toObject();
                expectedState_ = record.value(QStringLiteral("expected")).toObject();
                verifyTabEdit();
                record.insert(phase, semanticState());
                records[i] = record;
                results_.insert(QStringLiteral("workflow_steps"), records);
                screenshot(QStringLiteral("combined-%1-%2").arg(i + 1).arg(phase));
            }
        };
        begin(QStringLiteral("Navigate all edited tabs and verify every fixed edit remains"));
        verifyAll(QStringLiteral("navigated"));
        begin(QStringLiteral("Save all combined edits through the toolbar"));
        clickButton(window_->saveButton_, QStringLiteral("Save all"));
        waitFor(QStringLiteral("saving the combined project"), timeout("save_s", 30),
                [this] { return !window_->session_->isModified() && !window_->saveButton_->isEnabled(); });
        begin(QStringLiteral("Close the project through the File menu"));
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.closeProject"));
        waitFor(QStringLiteral("combined project close"), 30, [this] { return !window_->session_; });
        begin(QStringLiteral("Reopen the saved project through File > Open project"));
        chooseFileInNextDialog(projectPath_);
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.openProject"));
        waitFor(QStringLiteral("combined project reopen"), timeout("reopen_s", 120),
                [this] { return window_->session_ && window_->projectPath_ == projectPath_ && !window_->isBusy(); });
        verifyAll(QStringLiteral("reopened"));
        if (window_->session_->isModified()) throw std::runtime_error("The reopened combined project is dirty");
        scenario_ = originalScenario;
        const QString actual = buildFresh(QStringLiteral("combined"));
        results_.insert(
            QStringLiteral("workflow_result"),
            QJsonObject{{QStringLiteral("kind"), QStringLiteral("combined")}, {QStringLiteral("complete"), true}});
        return finishBuiltRom(actual);
    }

    int runUnsavedClose() {
        const QString choice =
            scenario_.value(QStringLiteral("workflow")).toObject().value(QStringLiteral("choice")).toString();
        if (choice != QLatin1String("save") && choice != QLatin1String("discard") && choice != QLatin1String("cancel"))
            throw std::runtime_error("Unsupported unsaved-close decision");
        prepareEdit();
        const QJsonObject before = semanticState();
        applyTabEdit();
        const QJsonObject edited = expectedState_;
        waitFor(QStringLiteral("an unsaved fixed edit before closing"), 10,
                [this] { return window_->session_->isModified() && window_->saveButton_->isEnabled(); });
        screenshot(QStringLiteral("unsaved-before-close"));
        const auto* originalSession = window_->session_.get();
        begin(QStringLiteral("Close the unsaved project and choose %1 through the real dialog").arg(choice));
        unsavedChoice_ = choice;
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.closeProject"));
        waitFor(QStringLiteral("the declared unsaved dialog decision"), 10,
                [this] { return unsavedDialogCount_ == 1 && !QApplication::activeModalWidget(); });
        bool retainedSession = false, retainedEdit = false;
        if (choice == QLatin1String("cancel")) {
            retainedSession = window_->session_.get() == originalSession && window_->projectPath_ == projectPath_;
            retainedEdit = retainedSession && window_->session_->isModified() && semanticState() == edited;
            if (!retainedSession || !retainedEdit)
                throw std::runtime_error("Cancel closed the session or lost its exact unsaved edit");
            screenshot(QStringLiteral("cancel-retained-edit"));
            begin(QStringLiteral("Save the retained edit through the toolbar after Cancel"));
            clickButton(window_->saveButton_, QStringLiteral("Save all"));
            waitFor(QStringLiteral("saving after Cancel"), timeout("save_s", 30),
                    [this] { return !window_->session_->isModified() && !window_->saveButton_->isEnabled(); });
            clickMenuAction(QStringLiteral("File"), QStringLiteral("file.closeProject"));
        }
        waitFor(QStringLiteral("the project closes after its planned choice"), 30,
                [this] { return !window_->session_ && window_->projectPath_.isEmpty(); });
        begin(QStringLiteral("Reopen the project and verify the exact Save/Discard/Cancel outcome"));
        chooseFileInNextDialog(projectPath_);
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.openProject"));
        waitFor(QStringLiteral("unsaved-choice project reopen"), timeout("reopen_s", 120),
                [this] { return window_->session_ && window_->projectPath_ == projectPath_ && !window_->isBusy(); });
        selectScenarioDocument();
        prepareEdit();
        const QJsonObject expected = choice == QLatin1String("discard") ? before : edited;
        if (semanticState() != expected || window_->session_->isModified())
            throw std::runtime_error("Reopening lost a saved edit or retained an unsaved discarded edit");
        const QJsonObject reopened = semanticState();
        screenshot(QStringLiteral("reopened-after-") + choice);
        const QString actual = buildFresh(QStringLiteral("close-") + choice);
        results_.insert(QStringLiteral("workflow_result"),
                        QJsonObject{{QStringLiteral("kind"), QStringLiteral("close")},
                                    {QStringLiteral("complete"), true},
                                    {QStringLiteral("choice"), choice},
                                    {QStringLiteral("dialog_count"), unsavedDialogCount_},
                                    {QStringLiteral("before"), before},
                                    {QStringLiteral("edited"), edited},
                                    {QStringLiteral("reopened"), reopened},
                                    {QStringLiteral("cancel_retained_session"), retainedSession},
                                    {QStringLiteral("cancel_retained_dirty_edit"), retainedEdit}});
        return finishBuiltRom(actual);
    }

    int runBuildRecovery() {
        begin(QStringLiteral("Apply the fixed edit before the output-write recovery scenario"));
        applyTabEdit();
        const QJsonObject before = results_.value(QStringLiteral("semantic_before")).toObject();
        const QJsonObject expected = expectedState_;
        const QString pinned = scenario_.value(QStringLiteral("expected_sha256")).toString();
        if (buildFresh(QStringLiteral("before-failure")) != pinned)
            throw std::runtime_error("The seed build does not match the reviewed edited ROM");
        const QString artifact = results_.value(QStringLiteral("artifact_path")).toString();
        const QString projectRoot = QFileInfo(QFileInfo(projectPath_).absolutePath()).canonicalFilePath();
        const QFileInfo target(artifact);
        const QString relative = QDir(projectRoot).relativeFilePath(target.canonicalFilePath());
        if (projectRoot.isEmpty() || !target.isFile() || QDir::isAbsolutePath(relative) ||
            relative == QLatin1String("..") || relative.startsWith(QLatin1String("../")))
            throw std::runtime_error("The temporary output fixture is outside the isolated project");
        // Only the known isolated output is replaced; no permissions or scripts change.
        if (!QFile::remove(artifact) || !QDir().mkdir(artifact))
            throw std::runtime_error("Could not create the ordinary output-unavailable fixture");
        prepareEdit();
        const QJsonObject beforeFailure = semanticState();
        if (beforeFailure != expected) throw std::runtime_error("The fixed edit changed before the planned failure");
        const int hostErrors = window_->hostMessages_.size();
        const int sessionErrors = window_->session_->diagnostics().size();
        const int completions = processCompletions_;
        begin(QStringLiteral("Build through the GUI and require the controlled output-write error"));
        clickButton(window_->buildButton_, QStringLiteral("Build"));
        waitFor(QStringLiteral("the planned failed build"), timeout("build_s", 900),
                [this, completions, hostErrors, sessionErrors] {
                    return !window_->isBusy() &&
                           (processCompletions_ > completions || newError(hostErrors, sessionErrors));
                });
        if (!newError(hostErrors, sessionErrors) || QFileInfo(artifact).isFile() || !QFileInfo(artifact).isDir())
            throw std::runtime_error("The output fixture did not produce the expected real build failure");
        const QJsonArray failureDiagnostics = messages(hostErrors, sessionErrors);
        prepareEdit();
        const QJsonObject afterFailure = semanticState();
        if (afterFailure != expected) throw std::runtime_error("A failed build lost the exact fixed edit");
        screenshot(QStringLiteral("expected-output-write-failure"));
        // Remove the exact empty fixture directory, never a recursive tree.
        if (!QDir(target.absolutePath()).rmdir(target.fileName()))
            throw std::runtime_error("The known empty output fixture could not be removed non-recursively");
        begin(QStringLiteral("Build again through the toolbar after restoring the output location"));
        const QString actual = buildFresh(QStringLiteral("recovered"));
        if (actual != pinned) throw std::runtime_error("The recovered build differs from the reviewed ROM");
        begin(QStringLiteral("Close and reopen the recovered project through the File menu"));
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.closeProject"));
        waitFor(QStringLiteral("recovered project close"), 30, [this] { return !window_->session_; });
        chooseFileInNextDialog(projectPath_);
        clickMenuAction(QStringLiteral("File"), QStringLiteral("file.openProject"));
        waitFor(QStringLiteral("recovered project reopen"), timeout("reopen_s", 120),
                [this] { return window_->session_ && window_->projectPath_ == projectPath_ && !window_->isBusy(); });
        selectScenarioDocument();
        prepareEdit();
        const QJsonObject reopened = semanticState();
        if (reopened != expected || window_->session_->isModified())
            throw std::runtime_error("The reopened project lost its exact recovered edit");
        screenshot(QStringLiteral("reopened-after-build-recovery"));
        results_.insert(QStringLiteral("workflow_result"),
                        QJsonObject{{QStringLiteral("kind"), QStringLiteral("build-recovery")},
                                    {QStringLiteral("complete"), true},
                                    {QStringLiteral("seed_artifact_removed"), true},
                                    {QStringLiteral("output_directory_fixture_created"), true},
                                    {QStringLiteral("failed_build_observed"), true},
                                    {QStringLiteral("failure_diagnostics"), failureDiagnostics},
                                    {QStringLiteral("no_regular_artifact_after_failure"), true},
                                    {QStringLiteral("fixture_removed_nonrecursively"), true},
                                    {QStringLiteral("before"), before},
                                    {QStringLiteral("expected"), expected},
                                    {QStringLiteral("before_failure"), beforeFailure},
                                    {QStringLiteral("after_failure"), afterFailure},
                                    {QStringLiteral("reopened"), reopened}});
        return finishBuiltRom(actual);
    }

    void writeResults(const QString& status, const QString& reason) {
        results_.insert(QStringLiteral("status"), status);
        results_.insert(QStringLiteral("last_step"), lastStep_);
        results_.insert(QStringLiteral("stop_reason"), reason);
        results_.insert(QStringLiteral("events"), events_);
        results_.insert(QStringLiteral("screenshots"), screenshots_);
        results_.insert(QStringLiteral("studio_messages"), messages());
        results_.insert(QStringLiteral("seconds"), double(clock_.elapsed()) / 1000.0);
        if (auto* log = window_->findChild<QPlainTextEdit*>(QStringLiteral("buildOutput"))) {
            const QString text = log->toPlainText();
            results_.insert(QStringLiteral("build_log"), text);
            QFile file(output_.filePath(QStringLiteral("build.log")));
            if (file.open(QIODevice::WriteOnly | QIODevice::Truncate | QIODevice::Text)) file.write(text.toUtf8());
        }
        QSaveFile file(output_.filePath(QStringLiteral("result.json")));
        if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) return;
        file.write(QJsonDocument(results_).toJson(QJsonDocument::Indented));
        file.commit();
    }

    int finish(const QString& status, const QString& reason, int exitCode) {
        finished_ = true;
        exitCode_ = exitCode;
        dialogTimer_->stop();
        if (status == QLatin1String("FAIL")) {
            try {
                if (window_->model_ && operation() != QLatin1String("move-object-vertical"))
                    results_.insert(QStringLiteral("semantic_at_failure"), semanticState());
                screenshot(QStringLiteral("failure"));
            } catch (...) {
            }
        }
        lastStep_ = status == QLatin1String("FAIL") ? lastStep_ : QStringLiteral("complete");
        writeResults(status, reason);
        QApplication::exit(exitCode);
        return exitCode;
    }

    int run() {
        try {
            begin(QStringLiteral("show the real Studio window"));
            if (!QTest::qWaitForWindowExposed(window_, 10000))
                throw std::runtime_error("The Studio window was not exposed");
            if (!QTest::qWaitForWindowActive(window_, 10000))
                throw std::runtime_error("The Studio window did not become active on the input desktop");
            verifyDisplay(QStringLiteral("initial-window"));

            begin(QStringLiteral("File > Open ROM and choose the hash-matched ROM"));
            chooseFileInNextDialog(scenario_.value(QStringLiteral("rom_path")).toString());
            clickMenuAction(QStringLiteral("File"), QStringLiteral("file.openRom"));

            begin(QStringLiteral("Choose Set up the source through the independent dialog timer"));
            waitFor(QStringLiteral("the source preparation choice"), timeout("open_s", 900),
                    [this] { return sourceChoiceHandled_; });

            if (workflowKind() == QLatin1String("source-cancel")) recoverCancelledPreparation();

            begin(QStringLiteral("Wait for the prepared game project"));
            waitFor(QStringLiteral("the prepared project"), timeout("open_s", 900),
                    [this] { return window_->session_ && !window_->isBusy() && !QApplication::activeModalWidget(); });
            if (!window_->session_) throw std::runtime_error("No project session was opened");
            if (!consentHandled_) {
                note(QStringLiteral("dialog"),
                     QStringLiteral("No repository-script consent was requested while opening"));
            }
            const sdk::Profile profile = window_->session_->profile();
            const QJsonObject expectedProject = scenario_.value(QStringLiteral("project")).toObject();
            results_.insert(QStringLiteral("actual_profile"),
                            QJsonObject{{QStringLiteral("name"), profile.name},
                                        {QStringLiteral("revision"), profile.revision},
                                        {QStringLiteral("platform"), profile.platform},
                                        {QStringLiteral("codec"), profile.codec}});
            if (operation() != QLatin1String("inspect") &&
                (profile.name != expectedProject.value(QStringLiteral("name")).toString() ||
                 profile.revision != expectedProject.value(QStringLiteral("revision")).toString() ||
                 profile.platform != expectedProject.value(QStringLiteral("platform")).toString() ||
                 profile.codec != expectedProject.value(QStringLiteral("codec")).toString())) {
                throw std::runtime_error(QStringLiteral("Wrong game project: %1 %2 %3 %4")
                                             .arg(profile.name, profile.revision, profile.platform, profile.codec)
                                             .toStdString());
            }
            QJsonArray availableKinds;
            QStringList actualKinds, expectedKinds;
            for (const auto& kind : window_->session_->kinds()) {
                actualKinds.append(kind.id);
                availableKinds.append(kind.id);
            }
            for (const auto& kind : scenario_.value(QStringLiteral("expected_kinds")).toArray())
                expectedKinds.append(kind.toString());
            results_.insert(QStringLiteral("available_kinds"), availableKinds);
            actualKinds.sort();
            expectedKinds.sort();
            if (!expectedKinds.isEmpty() && actualKinds != expectedKinds)
                throw std::runtime_error("The available tab set changed; coverage needs review");
            projectPath_ = window_->projectPath_;
            results_.insert(QStringLiteral("project_path"), projectPath_);
            screenshot(QStringLiteral("project-ready"));

            if (operation() == QLatin1String("inspect")) {
                inspectDocuments();
                return finish(
                    QStringLiteral("INSPECTED"),
                    QStringLiteral(
                        "Read-only GUI inventory captured. No edit, ROM build or regression PASS is claimed."),
                    4);
            }

            begin(QStringLiteral("Open the pinned tab and document through GUI"));
            selectScenarioDocument();

            if (scenario_.contains(QStringLiteral("workflow")) && workflowKind() != QLatin1String("roundtrip") &&
                workflowKind() != QLatin1String("ips") && workflowKind() != QLatin1String("combined") &&
                workflowKind() != QLatin1String("close") && workflowKind() != QLatin1String("source-cancel") &&
                workflowKind() != QLatin1String("build-recovery") && workflowKind() != QLatin1String("editor"))
                throw std::runtime_error("Unsupported GUI workflow");
            if (workflowKind() == QLatin1String("roundtrip") || workflowKind() == QLatin1String("source-cancel"))
                return runRoundtrip();
            if (workflowKind() == QLatin1String("combined")) return runCombined();
            if (workflowKind() == QLatin1String("close")) return runUnsavedClose();
            if (workflowKind() == QLatin1String("build-recovery")) return runBuildRecovery();

            begin(QStringLiteral("Apply the pinned %1 edit through widgets").arg(operation()));
            if (operation() == QLatin1String("move-object-vertical")) moveBlock();
            else applyTabEdit();

            begin(QStringLiteral("Verify the edit and unsaved-change indicator"));
            waitFor(QStringLiteral("the GUI unsaved-change indicators"), 10, [this] {
                return window_->session_->isModified() && window_->dirtyIndicator_->isVisible() &&
                       window_->saveButton_->isEnabled();
            });
            screenshot(QStringLiteral("after-edit"));
            begin(QStringLiteral("Switch documents and return to the edited document"));
            switchDocuments();
            if (operation() == QLatin1String("move-object-vertical")) verifyMovedBlock();
            else verifyTabEdit();
            screenshot(QStringLiteral("after-navigation"));

            begin(QStringLiteral("Save through the toolbar button"));
            clickButton(window_->saveButton_, QStringLiteral("Save all"));
            waitFor(QStringLiteral("saving"), timeout("save_s", 30),
                    [this] { return !window_->session_->isModified() && !window_->saveButton_->isEnabled(); });
            screenshot(QStringLiteral("saved"));

            begin(QStringLiteral("Close the project through the File menu"));
            clickMenuAction(QStringLiteral("File"), QStringLiteral("file.closeProject"));
            waitFor(QStringLiteral("project close"), 30, [this] { return !window_->session_; });

            begin(QStringLiteral("Reopen the saved project through File > Open project"));
            chooseFileInNextDialog(projectPath_);
            clickMenuAction(QStringLiteral("File"), QStringLiteral("file.openProject"));
            waitFor(QStringLiteral("project reopen"), timeout("reopen_s", 120), [this] {
                return window_->session_ && window_->projectPath_ == projectPath_ && !window_->isBusy();
            });
            selectScenarioDocument();
            if (operation() == QLatin1String("move-object-vertical")) {
                verifyMovedBlock();
                results_.insert(QStringLiteral("objects_reopened"), objectSnapshot());
                results_.insert(QStringLiteral("budget_reopened"), budgetSnapshot());
            } else verifyTabEdit();
            if (window_->session_->isModified())
                throw std::runtime_error("The reopened project is unexpectedly modified");
            screenshot(QStringLiteral("reopened-edit"));

            const QString actual = buildFresh(QStringLiteral("edited"));
            if (workflowKind() == QLatin1String("ips")) exportPatchThroughGui();
            if (workflowKind() == QLatin1String("editor")) {
                const QString tool =
                    scenario_.value(QStringLiteral("workflow")).toObject().value(QStringLiteral("tool")).toString();
                if (!((tool == QLatin1String("fill") && operation() == QLatin1String("tile-fill")) ||
                      (tool == QLatin1String("delete-object") && operation() == QLatin1String("delete-map-object")) ||
                      (tool == QLatin1String("reorder-frames") &&
                       operation() == QLatin1String("reorder-animation-frames")) ||
                      (tool == QLatin1String("note-length") && operation() == QLatin1String("sequence-length")) ||
                      (tool == QLatin1String("copy-paste") && operation() == QLatin1String("copy-paste-map-object"))))
                    throw std::runtime_error("Unsupported editor tool workflow");
                results_.insert(QStringLiteral("workflow_result"),
                                QJsonObject{{QStringLiteral("kind"), QStringLiteral("editor")},
                                            {QStringLiteral("complete"), true},
                                            {QStringLiteral("tool"), tool},
                                            {QStringLiteral("tool_selected"),
                                             results_.value(QStringLiteral("editor_tool_selected"))}});
            }

            return finishBuiltRom(actual);
        } catch (const std::exception& error) {
            return finish(QStringLiteral("FAIL"), QString::fromUtf8(error.what()), 1);
        } catch (...) {
            return finish(QStringLiteral("FAIL"), QStringLiteral("Unknown GUI regression failure"), 1);
        }
    }

    MainWindow* window_;
    QJsonObject scenario_;
    QDir output_;
    QJsonObject results_;
    QJsonArray events_;
    QJsonArray screenshots_;
    QElapsedTimer clock_;
    QString lastStep_ = QStringLiteral("initialization");
    QString dialogError_;
    QTimer* dialogTimer_ = nullptr;
    QPointer<QWidget> handledModal_;
    QPointer<QWidget> pendingModal_;
    QRect pendingModalFrame_;
    qint64 pendingModalSince_ = 0;
    qint64 pendingModalStableSince_ = 0;
    QString nextFilePath_;
    bool sourceChoiceHandled_ = false;
    bool consentHandled_ = false;
    bool patchConfirmationExpected_ = false;
    bool patchConfirmationHandled_ = false;
    QString unsavedChoice_;
    int unsavedDialogCount_ = 0;
    int processCompletions_ = 0;
    bool preparationCancelClicked_ = false;
    bool preparationCancelCompleted_ = false;
    bool preparationRecoveryRequested_ = false;
    QString projectPath_;
    QJsonObject expectedState_;
    QJsonArray expectedObjects_;
    QJsonObject originalBudget_;
    bool monitorEdit_ = false;
    int editHostMessages_ = 0;
    int editSessionMessages_ = 0;
    int shot_ = 0;
    bool finished_ = false;
    int exitCode_ = 1;
};

}  // namespace rl::shell

int main(int argc, char* argv[]) {
    if (qEnvironmentVariable("RETROLARIUM_STUDIO_HOME").isEmpty()) {
        qCritical(
            "RETROLARIUM_STUDIO_HOME is required: the GUI regression refuses "
            "to touch user settings");
        return 2;
    }
    rl::frame::restrictDllSearch(true);
    QApplication::setAttribute(Qt::AA_EnableHighDpiScaling);
    QApplication::setAttribute(Qt::AA_UseHighDpiPixmaps);
    QApplication::setAttribute(Qt::AA_DontUseNativeDialogs);
    QApplication::setHighDpiScaleFactorRoundingPolicy(Qt::HighDpiScaleFactorRoundingPolicy::PassThrough);
    Q_INIT_RESOURCE(studio);
    QApplication app(argc, argv);
#ifdef Q_OS_WIN
    // Report native failures to the runner instead of opening a system report UI.
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
#endif
    QApplication::setApplicationName(QStringLiteral("Retrolarium Studio"));
    QApplication::setOrganizationName(QStringLiteral("Retrolarium"));
    QApplication::setApplicationVersion(QStringLiteral(RETROLARIUM_STUDIO_VERSION));

    const QString home = qEnvironmentVariable("RETROLARIUM_STUDIO_HOME");
    QSettings::setDefaultFormat(QSettings::IniFormat);
    QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, QDir(home).filePath(QStringLiteral("settings")));
    QStandardPaths::setTestModeEnabled(true);
    QSettings().setValue(QStringLiteral("ui/language"), QStringLiteral("en"));
    const QString language = rl::shell::SettingsDialog::language();
    rl::theme::setInterfaceLanguage(language);
    QTranslator studioTranslator;
    QTranslator qtTranslator;
    if (studioTranslator.load(QStringLiteral(":/i18n/retrolarium_studio_%1").arg(language))) {
        QApplication::installTranslator(&studioTranslator);
        if (language != QLatin1String("en") && qtTranslator.load(QStringLiteral(":/i18n/qtbase_%1").arg(language))) {
            QApplication::installTranslator(&qtTranslator);
        }
    }

    QCommandLineParser parser;
    parser.setApplicationDescription(QStringLiteral("Retrolarium Studio private GUI regression"));
    parser.addHelpOption();
    parser.addVersionOption();
    const QCommandLineOption scenarioOption(QStringLiteral("scenario"), QStringLiteral("Effective scenario JSON"),
                                            QStringLiteral("path"));
    parser.addOption(scenarioOption);
    parser.process(app);
    const QString scenarioPath = parser.value(scenarioOption);
    QFile scenarioFile(scenarioPath);
    if (scenarioPath.isEmpty() || !scenarioFile.open(QIODevice::ReadOnly)) {
        qCritical("A readable --scenario JSON is required");
        return 2;
    }
    const QJsonObject scenario = QJsonDocument::fromJson(scenarioFile.readAll()).object();
    if (scenario.isEmpty() || scenario.value(QStringLiteral("output")).toString().isEmpty()) {
        qCritical("The scenario is empty or has no output directory");
        return 2;
    }

    rl::plugins::registerBuiltinPlugins();
    rl::theme::Theme::instance().install(app, rl::theme::Mode::Dark);
    QApplication::setWindowIcon(rl::theme::brand::appIcon(rl::theme::Theme::instance().mode()));
    rl::shell::MainWindow window;
    window.resize(1600, 1000);
    if (QScreen* screen = QGuiApplication::primaryScreen()) {
        const QRect room = screen->availableGeometry();
        window.move(room.center() - window.rect().center());
    }
    if (scenario.contains(QStringLiteral("display_profile"))) window.showMaximized();
    else window.show();
    window.activateWindow();
    rl::shell::GuiRegression test(&window, scenario);
    test.start();
    app.exec();
    return test.exitCode();
}
