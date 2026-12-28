#include "shell/inspector_panel.hpp"

#include "editors/library_sheet.hpp"
#include "editors/mime.hpp"
#include "sdk/editor_model.hpp"
#include "sdk/i18n.hpp"
#include "theme/paint.hpp"
#include "theme/theme.hpp"
#include "theme/typography.hpp"
#include "widgets/collapsible_section.hpp"
#include "widgets/label.hpp"
#include "widgets/property_grid.hpp"

#include <QApplication>
#include <QComboBox>
#include <QCryptographicHash>
#include <QDrag>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QIntValidator>
#include <QLineEdit>
#include <QMimeData>
#include <QMouseEvent>
#include <QPainter>
#include <QScrollArea>
#include <QScrollBar>
#include <QStyle>
#include <QTimer>
#include <QVBoxLayout>

#include <algorithm>
#include <functional>

namespace rl::shell {

namespace {

// Crops transparent margins so small sprites fill the preview box.
QImage trimmed(const QImage& source) {
    if (source.isNull() || !source.hasAlphaChannel()) {
        return source;
    }
    const QImage image = source.convertToFormat(QImage::Format_ARGB32);
    int left = image.width();
    int top = image.height();
    int right = -1;
    int bottom = -1;
    for (int y = 0; y < image.height(); ++y) {
        const auto* line = reinterpret_cast<const QRgb*>(image.constScanLine(y));
        for (int x = 0; x < image.width(); ++x) {
            if (qAlpha(line[x]) != 0) {
                left = std::min(left, x);
                right = std::max(right, x);
                top = std::min(top, y);
                bottom = std::max(bottom, y);
            }
        }
    }
    return right < 0 ? source : image.copy(QRect(QPoint(left, top), QPoint(right, bottom)));
}

// Integer upscale when the art is smaller than the box, smooth downscale
// otherwise, so pixel art stays crisp.
QImage fitted(const QImage& image, const QSize& box) {
    if (image.isNull()) {
        return image;
    }
    const int factor = std::min(box.width() / image.width(), box.height() / image.height());
    if (factor >= 1) {
        return image.scaled(image.size() * factor, Qt::IgnoreAspectRatio, Qt::FastTransformation);
    }
    return image.scaled(box, Qt::KeepAspectRatio, Qt::SmoothTransformation);
}

// The string as the game prints it: white monospace on black.
class PreviewBox final : public QWidget {
public:
    PreviewBox(const QString& text, QWidget* parent) : QWidget(parent), text_(text) {
        font_ = theme::font(theme::TextRole::MonoSemiBold, 15.0);
        theme::setLetterSpacingEm(font_, 0.14);
        setFixedHeight(QFontMetrics(font_).height() + 28);
        setToolTip(text);
    }

protected:
    void paintEvent(QPaintEvent*) override {
        QPainter painter(this);
        painter.fillRect(rect(), Qt::black);
        painter.setFont(font_);
        painter.setPen(Qt::white);
        painter.drawText(rect().adjusted(12, 0, -12, 0), Qt::AlignVCenter | Qt::AlignLeft,
                         painter.fontMetrics().elidedText(text_, Qt::ElideRight, width() - 24));
    }

private:
    QString text_;
    QFont font_;
};

// One library entry: a framed preview and a label; click picks it for the
// "place" tool, dragging drops it onto the canvas.
class LibraryTile final : public QWidget {
public:
    LibraryTile(const sdk::LibraryItem& item, bool current, QWidget* parent)
        : QWidget(parent), item_(item), current_(current) {
        const int edge = item.detail.isEmpty() ? 22 : 38;
        icon_ = fitted(trimmed(item.icon), QSize(edge, edge));
        setObjectName(QStringLiteral("libraryItem.%1").arg(item.id));
        setFixedHeight(edge + 12);
        setCursor(Qt::OpenHandCursor);
        setAttribute(Qt::WA_Hover);
        setToolTip(item.hint.isEmpty() ? item.label : item.hint);
    }

    bool matches(const QString& text) const {
        return item_.label.contains(text, Qt::CaseInsensitive) || item_.detail.contains(text, Qt::CaseInsensitive) ||
               item_.hint.contains(text, Qt::CaseInsensitive);
    }

    std::function<void(const QString&)> onPick;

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
        if (event->button() == Qt::LeftButton) {
            pressPos_ = event->pos();
        }
    }
    void mouseMoveEvent(QMouseEvent* event) override {
        if (!(event->buttons() & Qt::LeftButton) ||
            (event->pos() - pressPos_).manhattanLength() < QApplication::startDragDistance()) {
            return;
        }
        auto* mime = new QMimeData;
        mime->setData(QString::fromLatin1(editors::kLibraryItemMime), item_.id.toUtf8());
        auto* drag = new QDrag(this);
        drag->setMimeData(mime);
        if (!item_.icon.isNull()) {
            drag->setPixmap(QPixmap::fromImage(item_.icon.scaled(48, 48, Qt::KeepAspectRatio)));
        }
        drag->exec(Qt::CopyAction);
    }
    void mouseReleaseEvent(QMouseEvent* event) override {
        if (event->button() == Qt::LeftButton && rect().contains(event->pos()) && onPick) {
            onPick(item_.id);
        }
    }
    void paintEvent(QPaintEvent*) override {
        const theme::Tokens& t = theme::current();
        QPainter painter(this);
        if (current_) {
            painter.fillRect(rect(), t.accentSoft);
        }
        theme::paint::hairlineRect(painter, rect(), current_ || hovered_ ? t.accent : t.line);
        const int edge = height() - 10;
        const QRect glyph = QStyle::visualRect(layoutDirection(), rect(), QRect(6, 5, edge, edge));
        if (icon_.isNull()) {
            theme::paint::hatch(painter, glyph, t.lineStrong, 5.0, 2.0);
        } else {
            painter.fillRect(glyph, t.canvas);
            painter.drawImage(glyph.left() + (glyph.width() - icon_.width()) / 2,
                              glyph.top() + (glyph.height() - icon_.height()) / 2, icon_);
        }
        theme::paint::hairlineRect(painter, glyph, t.lineStrong);
        painter.setFont(theme::font(theme::TextRole::Body, 12.0));
        painter.setPen(current_ ? t.accentInk : t.text);
        const QRect text = QStyle::visualRect(layoutDirection(), rect(), rect().adjusted(edge + 14, 0, -6, 0));
        const auto line = [&](const QRect& box, const QString& value) {
            painter.drawText(box, Qt::AlignVCenter,
                             painter.fontMetrics().elidedText(value, Qt::ElideRight, box.width()));
        };
        if (item_.detail.isEmpty()) {
            line(text, item_.label);
        } else {
            line(text.adjusted(0, 3, 0, -height() / 2), item_.label);
            painter.setFont(theme::font(theme::TextRole::Mono, 10.0));
            painter.setPen(current_ ? t.accentInk : t.muted);
            line(text.adjusted(0, height() / 2, 0, -3), item_.detail);
        }
    }

private:
    sdk::LibraryItem item_;
    QImage icon_;
    bool current_;
    bool hovered_ = false;
    QPoint pressPos_;
};

QWidget* block(QWidget* parent, const QMargins& margins, int spacing, QVBoxLayout** layout) {
    auto* widget = new QWidget(parent);
    *layout = new QVBoxLayout(widget);
    (*layout)->setContentsMargins(margins);
    (*layout)->setSpacing(spacing);
    return widget;
}

}  // namespace

InspectorPanel::InspectorPanel(QWidget* parent) : QFrame(parent) {
    setProperty("surface", QStringLiteral("panel"));
    auto* outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    scroll_ = new QScrollArea(this);
    scroll_->setWidgetResizable(true);
    scroll_->setFrameShape(QFrame::NoFrame);
    scroll_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    outer->addWidget(scroll_);
    showMessage(QString(), QString(), QString());
}

void InspectorPanel::setModel(sdk::EditorModel* model) {
    if (model_) {
        disconnect(model_, nullptr, this, nullptr);
    }
    model_ = model;
    libraryFilter_.clear();
    shown_.clear();
    if (model_) {
        connect(model_, &sdk::EditorModel::contentChanged, this, &InspectorPanel::scheduleRebuild);
        connect(model_, &sdk::EditorModel::selectionChanged, this, &InspectorPanel::scheduleRebuild);
        connect(model_, &sdk::EditorModel::toolsChanged, this, &InspectorPanel::scheduleRebuild);
    }
    rebuild();
}

void InspectorPanel::scheduleRebuild() {
    // Drags and strokes change the model on every mouse move; coalesce.
    if (!rebuildPending_) {
        rebuildPending_ = true;
        QTimer::singleShot(0, this, [this] {
            rebuildPending_ = false;
            rebuild();
        });
    }
}

void InspectorPanel::beginContent() {
    // Assemble the complete tree while detached. Adding cards to an already
    // visible scroll widget queues their show/layout events separately and can
    // publish a frame whose grid has not accounted for the fixed card heights.
    content_ = new QWidget;
    layout_ = new QVBoxLayout(content_);
    layout_->setContentsMargins(0, 0, 0, 0);
    layout_->setSpacing(0);
    layout_->setSizeConstraint(QLayout::SetMinAndMaxSize);
}

void InspectorPanel::publishContent() {
    const int position = scroll_->verticalScrollBar()->value();
    layout_->activate();
    if (QWidget* previous = scroll_->widget()) {
        // Hiding a focused field can advance focus through QScrollArea.
        // Keep its content installed until that focus transition is finished:
        // Qt 5's ensureWidgetVisible assumes widget() is non-null.
        previous->hide();
        scroll_->takeWidget();
        previous->deleteLater();
    }
    // QScrollArea receives the finished grid and its minimum size together:
    // a long library gets a scrollbar instead of compressing its rows.
    scroll_->setWidget(content_);
    scroll_->verticalScrollBar()->setValue(position);
}

void InspectorPanel::showMessage(const QString& kicker, const QString& title, const QString& note) {
    if (model_) {
        disconnect(model_, nullptr, this, nullptr);
        model_ = nullptr;
    }
    shown_.clear();
    beginContent();
    QVBoxLayout* head = nullptr;
    QWidget* box = block(content_, QMargins(14, 14, 14, 16), 10, &head);
    if (!kicker.isEmpty()) {
        head->addWidget(new ui::Label(kicker, ui::Label::Role::Caps, box));
    }
    if (!title.isEmpty()) {
        auto* label = new ui::Label(title, ui::Label::Role::Title, box);
        label->setWordWrap(true);
        head->addWidget(label);
    }
    if (!note.isEmpty()) {
        auto* label = new ui::Label(note, ui::Label::Role::Small, box);
        label->setWordWrap(true);
        head->addWidget(label);
    }
    layout_->addWidget(box);
    layout_->addStretch(1);
    publishContent();
}

namespace {

// A digest of everything an inspection shows, and whether its fields can be
// edited.
QByteArray signature(const sdk::Inspection& inspection, bool readOnly) {
    QCryptographicHash hash(QCryptographicHash::Sha1);
    const auto text = [&hash](const QString& value) {
        hash.addData(value.toUtf8());
        hash.addData(QByteArray(1, '\0'));
    };
    const auto image = [&hash](const QImage& value) {
        hash.addData(QByteArray::number(value.width()) + 'x' + QByteArray::number(value.height()));
        if (!value.isNull()) hash.addData(reinterpret_cast<const char*>(value.constBits()), int(value.sizeInBytes()));
    };
    text(readOnly ? QStringLiteral("ro") : QStringLiteral("rw"));
    text(inspection.kicker);
    text(inspection.title);
    for (const sdk::Field& field : inspection.fields) {
        text(field.key);
        text(field.label);
        text(QString::number(int(field.type)));
        text(field.value.toString());
        text(field.hint);
        text(field.choices.join(QLatin1Char('\n')));
        for (const QImage& icon : field.choiceIcons) image(icon);
        text(QStringLiteral("%1 %2 %3").arg(field.minimum).arg(field.maximum).arg(field.monospace));
    }
    text(inspection.note);
    text(inspection.library.hint);
    text(inspection.library.filterPlaceholder);
    text(QStringLiteral("%1 %2 %3x%4")
             .arg(inspection.library.grid)
             .arg(inspection.library.columns)
             .arg(inspection.library.cell.width())
             .arg(inspection.library.cell.height()));
    for (const sdk::LibraryItem& item : inspection.library.items) {
        text(item.id);
        text(item.label);
        text(item.hint);
        text(item.group);
        text(item.detail);
        image(item.icon);
        text(QStringLiteral("%1x%2").arg(item.cells.width()).arg(item.cells.height()));
    }
    for (const sdk::EngineRow& row : inspection.engine) {
        text(row.key);
        text(row.value);
    }
    text(inspection.engineTag);
    text(inspection.preview);
    return hash.result();
}

}  // namespace

void InspectorPanel::rebuild() {
    if (!model_) {
        return;
    }
    const sdk::Inspection inspection = model_->inspect();
    const QByteArray digest = signature(inspection, model_->isReadOnly());
    const QString picked = inspection.library.items.isEmpty() ? QString() : model_->currentLibraryItem();
    if (!forceRebuild_ && digest == shown_ && picked == shownItem_) return;
    shownItem_ = picked;
    forceRebuild_ = false;
    shown_ = digest;
    beginContent();

    // Selection: kicker, title, fields, note.
    QVBoxLayout* head = nullptr;
    QWidget* headBox = block(content_, QMargins(14, 14, 14, 16), 10, &head);
    if (!inspection.kicker.isEmpty()) {
        head->addWidget(new ui::Label(inspection.kicker, ui::Label::Role::Caps, headBox));
    }
    auto* title = new ui::Label(inspection.title, ui::Label::Role::Title, headBox);
    title->setObjectName(QStringLiteral("inspector.title"));
    title->setWordWrap(true);
    head->addWidget(title);

    if (!inspection.fields.isEmpty()) {
        auto* grid = new ui::PropertyGrid(headBox);
        const bool readOnly = model_->isReadOnly();
        for (const sdk::Field& field : inspection.fields) {
            const QString key = field.key;
            QPointer<sdk::EditorModel> model = model_;
            auto apply = [this, model, key](const QVariant& value) {
                QString error;
                if (model && !model->setField(key, value, &error)) {
                    emit fieldRejected(error);
                    // The field shows what was typed: put the value back.
                    forceRebuild_ = true;
                    scheduleRebuild();
                }
            };
            if (field.type == sdk::Field::Type::Choice && !readOnly) {
                QComboBox* combo =
                    grid->addChoice(field.label, field.choices,
                                    std::max(0, field.choices.indexOf(field.value.toString())), field.choiceIcons);
                combo->setObjectName(QStringLiteral("inspector.field.%1").arg(key));
                connect(combo, QOverload<int>::of(&QComboBox::activated), this,
                        [combo, apply](int) { apply(combo->currentData()); });
                continue;
            }
            ui::PropertyField* edit = grid->addField(
                field.label,
                field.type == sdk::Field::Type::Choice ? rlValue(field.value.toString()) : field.value.toString(),
                field.hint);
            edit->setObjectName(QStringLiteral("inspector.field.%1").arg(key));
            edit->setMonospace(field.monospace);
            const bool editable =
                !readOnly && (field.type == sdk::Field::Type::Text || field.type == sdk::Field::Type::Integer);
            edit->setReadOnly(!editable);
            if (field.type == sdk::Field::Type::Integer) {
                edit->setValidator(new QIntValidator(field.minimum, field.maximum, edit));
            }
            if (editable) {
                edit->setProperty("projectInput", true);
                const QString original = field.value.toString();
                connect(edit, &QLineEdit::editingFinished, this, [edit, original, apply, field] {
                    // Return and the focus leaving both finish the edit: apply it once.
                    if (!edit->isModified() || edit->text() == original) {
                        return;
                    }
                    edit->setModified(false);
                    apply(field.type == sdk::Field::Type::Integer ? QVariant(edit->text().toInt())
                                                                  : QVariant(edit->text()));
                });
            }
        }
        head->addWidget(grid);
    }

    if (!inspection.preview.isNull()) {
        head->addWidget(new PreviewBox(inspection.preview, headBox));
    }

    QString note = inspection.note;
    if (model_->isReadOnly() && !model_->readOnlyReason().isEmpty()) {
        note = note.isEmpty() ? model_->readOnlyReason() : model_->readOnlyReason() + QStringLiteral("\n\n") + note;
    }
    if (!note.isEmpty()) {
        auto* label = new ui::Label(note, ui::Label::Role::Small, headBox);
        label->setWordWrap(true);
        head->addWidget(label);
    }
    layout_->addWidget(headBox);
    layout_->addWidget(new ui::Divider(Qt::Horizontal, ui::Divider::Strength::Line, content_));

    // Library.
    if (!inspection.library.items.isEmpty()) {
        QVBoxLayout* lib = nullptr;
        QWidget* libBox = block(content_, QMargins(14, 12, 14, 16), 8, &lib);
        auto* header = new QHBoxLayout;
        header->addWidget(new ui::Label(tr("Library"), ui::Label::Role::Caps, libBox));
        if (inspection.library.hint.isEmpty()) {
            header->addStretch(1);
        } else {
            // A long hint must wrap rather than widen the whole scroll area
            // and push the second column of cards beyond its viewport.
            auto* hint = new ui::Label(inspection.library.hint, ui::Label::Role::Meta, libBox);
            hint->setWordWrap(true);
            hint->setAlignment(Qt::AlignTrailing | Qt::AlignVCenter);
            header->addWidget(hint, 1);
        }
        lib->addLayout(header);
        if (inspection.library.grid) {
            auto* sheet = new editors::LibrarySheet(libBox);
            sheet->setProperty("librarySource", QStringLiteral("inspector"));
            sheet->setItems(inspection.library.items, model_->currentLibraryItem(), inspection.library.columns,
                            inspection.library.cell);
            QPointer<sdk::EditorModel> model = model_;
            sheet->onPick = [model](const QString& id) {
                if (model) {
                    model->setCurrentLibraryItem(id);
                }
            };
            lib->addWidget(sheet);
        }
        if (!inspection.library.grid) {
            QLineEdit* filter = nullptr;
            if (!inspection.library.filterPlaceholder.isEmpty()) {
                filter = new QLineEdit(libBox);
                filter->setObjectName(QStringLiteral("library.filter"));
                filter->setPlaceholderText(inspection.library.filterPlaceholder);
                filter->setClearButtonEnabled(true);
                filter->setText(libraryFilter_);
                lib->addWidget(filter);
                connect(filter, &QLineEdit::textChanged, this, [this](const QString& text) { libraryFilter_ = text; });
            }
            const auto& entries = inspection.library.items;
            for (int first = 0; first < entries.size();) {
                const QString group = entries.at(first).group;
                auto* heading = group.isEmpty() ? nullptr : new ui::Label(group, ui::Label::Role::Caps, libBox);
                if (heading) lib->addWidget(heading);
                auto* items = new QGridLayout;
                items->setSpacing(6);
                const int columns = entries.at(first).detail.isEmpty() ? 2 : 1;
                for (int col = 0; col < columns; ++col) items->setColumnStretch(col, 1);
                lib->addLayout(items);
                QVector<LibraryTile*> cards;
                while (first < entries.size() && entries.at(first).group == group) {
                    const auto& item = entries.at(first++);
                    auto* tile = new LibraryTile(item, item.id == picked, libBox);
                    QPointer<sdk::EditorModel> model = model_;
                    tile->onPick = [model](const QString& id) {
                        if (model) model->pickLibraryItem(id);
                    };
                    cards.append(tile);
                }
                // Reflow matching cards without rebuilding the field that has focus.
                const auto arrange = [items, cards, heading, columns](const QString& text) {
                    while (items->count()) delete items->takeAt(0);
                    int index = 0;
                    for (auto* tile : cards) {
                        const bool show = tile->matches(text.trimmed());
                        tile->setVisible(show);
                        if (!show) continue;
                        items->addWidget(tile, index / columns, index % columns);
                        ++index;
                    }
                    if (heading) heading->setVisible(index > 0);
                };
                if (filter) connect(filter, &QLineEdit::textChanged, libBox, arrange);
                arrange(filter ? filter->text() : QString());
            }
        }
        layout_->addWidget(libBox);
        layout_->addWidget(new ui::Divider(Qt::Horizontal, ui::Divider::Strength::Line, content_));
    }

    // Engine data.
    if (!inspection.engine.isEmpty()) {
        auto* table = new ui::EngineTable;
        for (const sdk::EngineRow& row : inspection.engine) {
            table->addRow(row.key, row.value);
        }
        auto* section = new ui::CollapsibleSection(tr("Engine data"), table, content_);
        section->setTag(inspection.engineTag);
        section->setExpanded(engineExpanded_);
        connect(section, &ui::CollapsibleSection::expandedChanged, this,
                [this](bool expanded) { engineExpanded_ = expanded; });
        layout_->addWidget(section);
    }
    layout_->addStretch(1);
    publishContent();
}

}  // namespace rl::shell
