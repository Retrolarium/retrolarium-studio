#include "shell/bottom_panel.hpp"

#include "sdk/i18n.hpp"
#include "theme/icons.hpp"
#include "theme/paint.hpp"
#include "theme/theme.hpp"
#include "theme/typography.hpp"
#include "widgets/label.hpp"
#include "widgets/panel_tabs.hpp"

#include <QApplication>
#include <QClipboard>
#include <QHBoxLayout>
#include <QKeyEvent>
#include <QMenu>
#include <QMouseEvent>
#include <QPainter>
#include <QPlainTextEdit>
#include <QScrollArea>
#include <QScrollBar>
#include <QStackedWidget>
#include <QToolButton>
#include <QVBoxLayout>

#include <algorithm>
#include <functional>

namespace rl::shell {

namespace {

constexpr int kBodyHeight = 112;
constexpr int kStripHeight = 28;

// Severity mark: an accent square, filled for warnings, solid text color for
// errors.
class SeverityMark final : public QWidget {
public:
    SeverityMark(sdk::Severity severity, QWidget* parent) : QWidget(parent), severity_(severity) { setFixedSize(7, 7); }

protected:
    void paintEvent(QPaintEvent*) override {
        const theme::Tokens& t = theme::current();
        QPainter painter(this);
        if (severity_ == sdk::Severity::Error) {
            painter.fillRect(rect(), t.text);
            return;
        }
        if (severity_ == sdk::Severity::Warning) {
            painter.fillRect(rect(), t.accent);
        }
        theme::paint::hairlineRect(painter, rect(), t.accent);
    }

private:
    sdk::Severity severity_;
};

QString severityName(sdk::Severity severity) {
    switch (severity) {
        case sdk::Severity::Error:
            return rlTr("studio", "Error");
        case sdk::Severity::Warning:
            return rlTr("studio", "Warning");
        case sdk::Severity::Info:
            break;
    }
    return rlTr("studio", "Info");
}

class MessageRow final : public QWidget {
public:
    MessageRow(const sdk::Diagnostic& d, QWidget* parent) : QWidget(parent) {
        setFixedHeight(26);
        setAttribute(Qt::WA_Hover);
        setCursor(d.kind.isEmpty() ? Qt::ArrowCursor : Qt::PointingHandCursor);
        auto* layout = new QHBoxLayout(this);
        layout->setContentsMargins(12, 0, 12, 0);
        layout->setSpacing(0);
        auto* severity = new QWidget(this);
        auto* sevLayout = new QHBoxLayout(severity);
        sevLayout->setContentsMargins(0, 0, 0, 0);
        sevLayout->setSpacing(7);
        auto* mark = new SeverityMark(d.severity, severity);
        sevLayout->addWidget(mark);
        auto* name = new ui::Label(severityName(d.severity), ui::Label::Role::Row, severity);
        name->setTone(QStringLiteral("muted"));
        sevLayout->addWidget(name);
        // As wide as the longest of the three names in this language
        // ("Предупреждение" outgrows "Warning"), so every row lines up.
        int widest = 0;
        for (sdk::Severity s : {sdk::Severity::Info, sdk::Severity::Warning, sdk::Severity::Error}) {
            widest = std::max(widest, name->fontMetrics().horizontalAdvance(severityName(s)));
        }
        severity->setFixedWidth(std::max(84, mark->width() + 7 + widest + 12));
        sevLayout->addStretch(1);
        layout->addWidget(severity);
        auto* source = new ui::Label(d.source, ui::Label::Role::Mono, this);
        source->setTone(QStringLiteral("muted"));
        source->setFixedWidth(160);
        layout->addWidget(source);
        auto* message = new ui::Label(d.message, ui::Label::Role::Row, this);
        message->setToolTip(d.message);
        layout->addWidget(message, 1);
        auto* location = new ui::Label(d.location, ui::Label::Role::Mono, this);
        location->setTone(QStringLiteral("accent"));
        location->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
        location->setMinimumWidth(160);
        layout->addWidget(location);
    }

    std::function<void()> onActivate;
    // A click with its modifiers selects (see BottomPanel::selectRow).
    std::function<void(Qt::KeyboardModifiers)> onSelect;
    std::function<void(const QPoint&)> onMenu;

    void setSelected(bool selected) {
        if (selected_ != selected) {
            selected_ = selected;
            update();
        }
    }
    bool isSelected() const { return selected_; }

protected:
    void enterEvent(QEvent*) override {
        hovered_ = true;
        update();
    }
    void leaveEvent(QEvent*) override {
        hovered_ = false;
        update();
    }
    void mousePressEvent(QMouseEvent* event) override {
        if (onSelect && (event->button() == Qt::LeftButton || (event->button() == Qt::RightButton && !selected_))) {
            onSelect(event->button() == Qt::LeftButton ? event->modifiers() : Qt::NoModifier);
        }
    }
    void mouseReleaseEvent(QMouseEvent* event) override {
        // A plain click still goes to the message's document; a click that
        // adds to the selection only selects.
        if (event->button() == Qt::LeftButton && onActivate &&
            !(event->modifiers() & (Qt::ControlModifier | Qt::ShiftModifier))) {
            onActivate();
        }
    }
    void contextMenuEvent(QContextMenuEvent* event) override {
        if (onMenu) onMenu(event->globalPos());
    }
    void paintEvent(QPaintEvent*) override {
        const theme::Tokens& t = theme::current();
        QPainter painter(this);
        if (selected_) {
            painter.fillRect(rect(), t.accentSoft);
        } else if (hovered_) {
            painter.fillRect(rect(), t.hover);
        }
        painter.fillRect(QRect(0, height() - 1, width(), 1), t.line);
    }

private:
    bool hovered_ = false;
    bool selected_ = false;
};

// One message as text: severity, source, message, location.
QString messageText(const sdk::Diagnostic& d) {
    QStringList parts{severityName(d.severity)};
    if (!d.source.isEmpty()) parts << d.source;
    parts << d.message;
    if (!d.location.isEmpty()) parts << d.location;
    return parts.join(QLatin1Char('\t'));
}

}  // namespace

BottomPanel::BottomPanel(QWidget* parent) : QFrame(parent) {
    setProperty("surface", QStringLiteral("panel"));
    auto* layout = new QVBoxLayout(this);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(0);
    layout->addWidget(new ui::Divider(Qt::Horizontal, ui::Divider::Strength::Strong, this));

    auto* strip = new QWidget(this);
    strip->setFixedHeight(kStripHeight);
    auto* stripLayout = new QHBoxLayout(strip);
    stripLayout->setContentsMargins(6, 0, 10, 0);
    stripLayout->setSpacing(2);
    chevron_ = new QToolButton(strip);
    chevron_->setAutoRaise(true);
    chevron_->setFixedSize(20, 20);
    chevron_->setIconSize(QSize(10, 10));
    chevron_->setToolTip(tr("Show or hide the panel (Ctrl+J)"));
    connect(chevron_, &QToolButton::clicked, this, [this] { setExpanded(!expanded_); });
    stripLayout->addWidget(chevron_);
    tabs_ = new ui::PanelTabs(strip);
    tabs_->addTab(tr("Messages"), QStringLiteral("0"));
    tabs_->addTab(tr("Build output"));
    stripLayout->addWidget(tabs_);
    stripLayout->addStretch(1);
    summary_ = new ui::Label(QString(), ui::Label::Role::Small, strip);
    summary_->setTone(QStringLiteral("faint"));
    stripLayout->addWidget(summary_);
    layout->addWidget(strip);
    layout->addWidget(new ui::Divider(Qt::Horizontal, ui::Divider::Strength::Line, this));

    stack_ = new QStackedWidget(this);
    stack_->setFixedHeight(kBodyHeight);
    auto* scroll = new QScrollArea(stack_);
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    messages_ = new QWidget(scroll);
    // Rows select like a list: Ctrl+C copies them, Ctrl+A takes them all.
    messages_->setFocusPolicy(Qt::ClickFocus);
    messages_->installEventFilter(this);
    messageLayout_ = new QVBoxLayout(messages_);
    messageLayout_->setContentsMargins(0, 0, 0, 0);
    messageLayout_->setSpacing(0);
    messageLayout_->addStretch(1);
    scroll->setWidget(messages_);
    stack_->addWidget(scroll);

    log_ = new QPlainTextEdit(stack_);
    log_->setLayoutDirection(Qt::LeftToRight);
    log_->setObjectName(QStringLiteral("buildOutput"));
    log_->setProperty("log", true);
    log_->setReadOnly(true);
    log_->setFont(theme::font(theme::TextRole::Mono, 11.5));
    log_->setLineWrapMode(QPlainTextEdit::NoWrap);
    // A long session must not grow the log without end.
    log_->setMaximumBlockCount(20000);
    stack_->addWidget(log_);
    layout->addWidget(stack_);

    connect(tabs_, &ui::PanelTabs::currentChanged, this, [this](int index) {
        stack_->setCurrentIndex(index);
        setExpanded(true);
    });
    connect(tabs_, &ui::PanelTabs::currentClicked, this, [this] { setExpanded(!expanded_); });
    connect(&theme::Theme::instance(), &theme::Theme::changed, this, [this] { updateChevron(); });
    updateChevron();
    setDiagnostics({});
}

void BottomPanel::updateChevron() {
    chevron_->setIcon(theme::icon(expanded_ ? QStringLiteral("chevron-down") : QStringLiteral("chevron-right"),
                                  theme::IconTone::Faint));
}

void BottomPanel::setExpanded(bool expanded) {
    expanded_ = expanded;
    stack_->setVisible(expanded);
    updateChevron();
}

void BottomPanel::showMessages() {
    tabs_->setCurrentIndex(0);
    setExpanded(true);
}

void BottomPanel::showBuildOutput() {
    tabs_->setCurrentIndex(1);
    setExpanded(true);
}

QString BottomPanel::summary() const {
    int errors = 0;
    int warnings = 0;
    for (const sdk::Diagnostic& d : diagnostics_) {
        errors += d.severity == sdk::Severity::Error;
        warnings += d.severity == sdk::Severity::Warning;
    }
    // Counted phrases (%n) take each language's plural forms; English's
    // come from retrolarium_studio_en.ts.
    return QStringLiteral("%1 · %2").arg(tr("%n errors", nullptr, errors), tr("%n warnings", nullptr, warnings));
}

void BottomPanel::setDiagnostics(const QVector<sdk::Diagnostic>& diagnostics) {
    diagnostics_ = diagnostics;
    while (messageLayout_->count() > 1) {
        QLayoutItem* item = messageLayout_->takeAt(0);
        if (QWidget* widget = item->widget()) {
            widget->deleteLater();
        }
        delete item;
    }
    selected_.clear();
    anchor_ = -1;
    int index = 0;
    for (const sdk::Diagnostic& d : diagnostics_) {
        auto* row = new MessageRow(d, messages_);
        row->onActivate = [this, d] { emit diagnosticActivated(d); };
        row->onSelect = [this, index](Qt::KeyboardModifiers modifiers) { selectRow(index, modifiers); };
        row->onMenu = [this](const QPoint& at) { showMenu(at); };
        messageLayout_->insertWidget(index++, row);
    }
    tabs_->setCount(0, QString::number(diagnostics_.size()));
    summary_->setText(summary());
    emit summaryChanged(summary());
}

void BottomPanel::selectRow(int index, Qt::KeyboardModifiers modifiers) {
    messages_->setFocus(Qt::MouseFocusReason);
    if (modifiers & Qt::ShiftModifier && anchor_ >= 0) {
        if (!(modifiers & Qt::ControlModifier)) selected_.clear();
        for (int i = std::min(anchor_, index); i <= std::max(anchor_, index); ++i) selected_.insert(i);
    } else if (modifiers & Qt::ControlModifier) {
        if (selected_.contains(index)) selected_.remove(index);
        else selected_.insert(index);
        anchor_ = index;
    } else {
        selected_ = {index};
        anchor_ = index;
    }
    paintSelection();
}

void BottomPanel::paintSelection() {
    for (int i = 0; i < messageLayout_->count(); ++i) {
        if (auto* row = dynamic_cast<MessageRow*>(messageLayout_->itemAt(i)->widget())) {
            row->setSelected(selected_.contains(i));
        }
    }
}

void BottomPanel::copyMessages(bool all) {
    QStringList lines;
    for (int i = 0; i < diagnostics_.size(); ++i) {
        if (all || selected_.contains(i)) lines << messageText(diagnostics_.at(i));
    }
    if (!lines.isEmpty()) QApplication::clipboard()->setText(lines.join(QLatin1Char('\n')));
}

void BottomPanel::showMenu(const QPoint& at) {
    QMenu menu(this);
    QAction* copy = menu.addAction(tr("Copy"));
    copy->setShortcut(QKeySequence::Copy);
    copy->setEnabled(!selected_.isEmpty());
    connect(copy, &QAction::triggered, this, [this] { copyMessages(false); });
    QAction* copyAll = menu.addAction(tr("Copy all"));
    copyAll->setEnabled(!diagnostics_.isEmpty());
    connect(copyAll, &QAction::triggered, this, [this] { copyMessages(true); });
    menu.addSeparator();
    QAction* selectAll = menu.addAction(tr("Select all"));
    selectAll->setShortcut(QKeySequence::SelectAll);
    connect(selectAll, &QAction::triggered, this, [this] {
        for (int i = 0; i < diagnostics_.size(); ++i) selected_.insert(i);
        paintSelection();
    });
    menu.exec(at);
}

bool BottomPanel::eventFilter(QObject* watched, QEvent* event) {
    if (watched == messages_ && (event->type() == QEvent::ShortcutOverride || event->type() == QEvent::KeyPress)) {
        auto* key = static_cast<QKeyEvent*>(event);
        const bool copy = key->matches(QKeySequence::Copy);
        const bool all = key->matches(QKeySequence::SelectAll);
        if (copy || all) {
            // Ahead of the window's own shortcuts while the list has focus.
            event->accept();
            if (event->type() == QEvent::KeyPress) {
                if (all) {
                    for (int i = 0; i < diagnostics_.size(); ++i) selected_.insert(i);
                    paintSelection();
                } else {
                    copyMessages(false);
                }
            }
            return true;
        }
    }
    if (watched == messages_ && event->type() == QEvent::ContextMenu) {
        showMenu(static_cast<QContextMenuEvent*>(event)->globalPos());
        return true;
    }
    return QFrame::eventFilter(watched, event);
}

void BottomPanel::appendLog(const QString& line) {
    log_->appendPlainText(line);
    ++logLines_;
    tabs_->setCount(1, QString::number(logLines_));
    log_->verticalScrollBar()->setValue(log_->verticalScrollBar()->maximum());
}

void BottomPanel::clearLog() {
    log_->clear();
    logLines_ = 0;
    tabs_->setCount(1, QString());
}

}  // namespace rl::shell
