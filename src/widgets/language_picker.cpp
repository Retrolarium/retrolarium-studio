#include "widgets/language_picker.hpp"

#include "frame/studio_dialog.hpp"
#include "sdk/languages.hpp"
#include "theme/typography.hpp"

#include <QAbstractItemView>
#include <QKeyEvent>
#include <QSignalBlocker>

namespace rl::ui {

namespace {
QString latinName(const QString& code) {
    if (code == QLatin1String("zh_CN")) return QStringLiteral("Chinese (Simplified)");
    if (code == QLatin1String("zh_TW")) return QStringLiteral("Chinese (Traditional)");
    return QLocale::languageToString(QLocale(code).language());
}

QString suggestedFont(const QString& code) {
    if (code == QLatin1String("ar")) return QStringLiteral("Noto Sans Arabic");
    if (code == QLatin1String("th")) return QStringLiteral("Noto Sans Thai");
#ifdef Q_OS_LINUX
    return QStringLiteral("Noto Sans CJK (fonts-noto-cjk)");
#else
    return QStringLiteral("Noto Sans CJK");
#endif
}
}  // namespace

LanguagePicker::LanguagePicker(const QString& current, QWidget* parent) : QComboBox(parent) {
    setFont(theme::font(theme::TextRole::Body, 13.0));
    for (const auto& language : interfaceLanguages()) {
        const bool available = theme::hasInterfaceFont(language.code);
        addItem(available ? language.name : latinName(language.code), language.code);
        if (available && language.code == current) accepted_ = count() - 1;
    }
    setCurrentIndex(accepted_);
    connect(this, QOverload<int>::of(&QComboBox::activated), this, [this](int index) {
        const QString code = itemData(index).toString();
        if (!theme::hasInterfaceFont(code)) {
            {
                const QSignalBlocker blocker(this);
                setCurrentIndex(accepted_);
            }
            frame::MessageDialog::inform(
                this, QStringLiteral("Retrolarium Studio"), tr("Missing font"),
                tr("To use %1, install the language pack or a font such as %2, then restart the application.")
                    .arg(latinName(code), suggestedFont(code)));
            return;
        }
        accepted_ = index;
        emit languageSelected(code);
    });
}

void LanguagePicker::keyPressEvent(QKeyEvent* event) {
    // A closed combo activates on each arrow press. Let keyboard users
    // navigate past a language that would otherwise reset the selection.
    if (event->key() == Qt::Key_Up || event->key() == Qt::Key_Down) {
        const int next = currentIndex() + (event->key() == Qt::Key_Up ? -1 : 1);
        if (next >= 0 && next < count() && !theme::hasInterfaceFont(itemData(next).toString())) {
            showPopup();
            view()->setCurrentIndex(model()->index(next, 0));
            return;
        }
    }
    QComboBox::keyPressEvent(event);
}

}  // namespace rl::ui
