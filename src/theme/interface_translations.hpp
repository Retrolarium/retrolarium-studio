#pragma once

#include <QApplication>
#include <QLocale>
#include <QTranslator>

namespace rl::theme {

// Keep both translators alive for the lifetime of the UI. Setup can switch
// languages while its first dialog is open, including switching back to English.
class InterfaceTranslations {
public:
    void use(const QString& code) {
        QApplication::removeTranslator(&studio_);
        QApplication::removeTranslator(&qt_);
        // English has a catalog too, for plurals. Qt's own dialogs use the
        // available regional or base catalog (e.g. qtbase_es for es_419).
        if (studio_.load(QStringLiteral(":/i18n/retrolarium_studio_%1").arg(code))) {
            if (code != QLatin1String("en") && qt_.load(QStringLiteral(":/i18n/qtbase_%1").arg(code))) {
                QApplication::installTranslator(&qt_);
            }
            QApplication::installTranslator(&studio_);
        }
        // Some SDKs ship no qtbase translation for the chosen language.
        QApplication::setLayoutDirection(QLocale(code).textDirection());
    }

private:
    QTranslator studio_;
    QTranslator qt_;
};

}  // namespace rl::theme
