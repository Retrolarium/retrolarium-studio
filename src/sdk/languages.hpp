#pragma once

#include <QLocale>
#include <QString>
#include <QVector>

namespace rl {

// A language the studio and its setup speak: its code (the suffix of
// resources/i18n/retrolarium_studio_<code>.ts) and its name in itself.
struct InterfaceLanguage {
    QString code;
    QString name;
};

// English is the source text; the others come from resources/i18n.
inline const QVector<InterfaceLanguage>& interfaceLanguages() {
    static const QVector<InterfaceLanguage> languages{
        {QStringLiteral("en"), QStringLiteral("English")},
        {QStringLiteral("pt_BR"), QString::fromUtf8("Português (Brasil)")},
        {QStringLiteral("es"), QString::fromUtf8("Español (España)")},
        {QStringLiteral("es_419"), QString::fromUtf8("Español (Latinoamérica)")},
        {QStringLiteral("zh_CN"), QString::fromUtf8("简体中文")},
        {QStringLiteral("zh_TW"), QString::fromUtf8("繁體中文")},
        {QStringLiteral("ja"), QString::fromUtf8("日本語")},
        {QStringLiteral("fr"), QString::fromUtf8("Français")},
        {QStringLiteral("de"), QStringLiteral("Deutsch")},
        {QStringLiteral("it"), QStringLiteral("Italiano")},
        {QStringLiteral("pl"), QStringLiteral("Polski")},
        {QStringLiteral("ru"), QString::fromUtf8("Русский")},
        {QStringLiteral("uk"), QString::fromUtf8("Українська")},
        {QStringLiteral("ko"), QString::fromUtf8("한국어")},
        {QStringLiteral("tr"), QString::fromUtf8("Türkçe")},
        {QStringLiteral("cs"), QString::fromUtf8("Čeština")},
        {QStringLiteral("vi"), QString::fromUtf8("Tiếng Việt")},
        {QStringLiteral("id"), QString::fromUtf8("Bahasa Indonesia")},
        {QStringLiteral("th"), QString::fromUtf8("ไทย")},
        {QStringLiteral("ar"), QString::fromUtf8("العربية")},
    };
    return languages;
}

inline bool isInterfaceLanguage(const QString& code) {
    for (const InterfaceLanguage& language : interfaceLanguages()) {
        if (language.code == code) return true;
    }
    return false;
}

// Respect the script even when it differs from the region's default.
inline QString interfaceLanguageForLocale(const QLocale& locale) {
    switch (locale.language()) {
        case QLocale::Portuguese:
            return QStringLiteral("pt_BR");
        case QLocale::Chinese:
            return locale.script() == QLocale::TraditionalHanScript ? QStringLiteral("zh_TW") : QStringLiteral("zh_CN");
        case QLocale::Spanish:
            switch (locale.country()) {
                case QLocale::LatinAmerica:
                case QLocale::Argentina:
                case QLocale::Bolivia:
                case QLocale::Brazil:
                case QLocale::Chile:
                case QLocale::Colombia:
                case QLocale::CostaRica:
                case QLocale::Cuba:
                case QLocale::DominicanRepublic:
                case QLocale::Ecuador:
                case QLocale::ElSalvador:
                case QLocale::Guatemala:
                case QLocale::Honduras:
                case QLocale::Mexico:
                case QLocale::Nicaragua:
                case QLocale::Panama:
                case QLocale::Paraguay:
                case QLocale::Peru:
                case QLocale::PuertoRico:
                case QLocale::UnitedStates:
                case QLocale::Uruguay:
                case QLocale::Venezuela:
                    return QStringLiteral("es_419");
                default:
                    return QStringLiteral("es");
            }
        default:
            const QString code = locale.name().section(QLatin1Char('_'), 0, 0);
            return isInterfaceLanguage(code) ? code : QStringLiteral("en");
    }
}

inline QString systemInterfaceLanguage() { return interfaceLanguageForLocale(QLocale::system()); }

}  // namespace rl
