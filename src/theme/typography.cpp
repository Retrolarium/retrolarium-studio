#include "theme/typography.hpp"

#include <QFontDatabase>
#include <QStringList>

namespace rl::theme {

namespace {

struct Face {
    const char* resource;
    QString family;  // as registered; empty when loading failed
};

// Qt 5 on Windows registers static TTF weights under their legacy family
// names ("Barlow Medium", "IBM Plex Mono SemiBold"), so each weight is looked
// up by the family its file reported instead of by weight alone.
Face gFaces[] = {
    {":/fonts/Barlow-Regular.ttf", {}},
    {":/fonts/Barlow-Medium.ttf", {}},
    {":/fonts/Barlow-SemiBold.ttf", {}},
    {":/fonts/BarlowCondensed-Medium.ttf", {}},
    {":/fonts/BarlowCondensed-SemiBold.ttf", {}},
    {":/fonts/IBMPlexMono-Regular.ttf", {}},
    {":/fonts/IBMPlexMono-Medium.ttf", {}},
    {":/fonts/IBMPlexMono-SemiBold.ttf", {}},
    // Use IBM Plex Sans for Cyrillic interfaces and as a fallback for
    // Cyrillic letters in Barlow.
    {":/fonts/IBMPlexSans-Regular.ttf", {}},
    {":/fonts/IBMPlexSans-Medium.ttf", {}},
    {":/fonts/IBMPlexSans-SemiBold.ttf", {}},
    {":/fonts/IBMPlexSansCondensed-Medium.ttf", {}},
    {":/fonts/IBMPlexSansCondensed-SemiBold.ttf", {}},
};

enum FaceIndex {
    kBarlow = 0,
    kBarlowMedium,
    kBarlowSemiBold,
    kCondensedMedium,
    kCondensedSemiBold,
    kMono,
    kMonoMedium,
    kMonoSemiBold,
    kSans,
    kSansMedium,
    kSansSemiBold,
    kSansCondensedMedium,
    kSansCondensedSemiBold,
};

bool gLoaded = false;
bool gCyrillic = false;
bool gKeepCase = false;
QString gSystemFamily;

// Prefer a UI face for the requested script. Let Qt choose its platform
// fallback when the suggested families aren't installed.
QString systemFamily(const QString& code) {
    QStringList choices;
    if (code == QLatin1String("zh_CN")) {
        choices << QStringLiteral("Microsoft YaHei UI") << QStringLiteral("PingFang SC")
                << QStringLiteral("Noto Sans CJK SC") << QStringLiteral("SimSun");
    } else if (code == QLatin1String("zh_TW")) {
        choices << QStringLiteral("Microsoft JhengHei UI") << QStringLiteral("PingFang TC")
                << QStringLiteral("Noto Sans CJK TC") << QStringLiteral("PMingLiU");
    } else if (code == QLatin1String("ja")) {
        choices << QStringLiteral("Yu Gothic UI") << QStringLiteral("Hiragino Sans")
                << QStringLiteral("Noto Sans CJK JP") << QStringLiteral("MS UI Gothic");
    } else if (code == QLatin1String("ko")) {
        choices << QStringLiteral("Malgun Gothic") << QStringLiteral("Apple SD Gothic Neo")
                << QStringLiteral("Noto Sans CJK KR") << QStringLiteral("Gulim");
    } else if (code == QLatin1String("ar")) {
        choices << QStringLiteral("Segoe UI") << QStringLiteral("Geeza Pro") << QStringLiteral("Noto Sans Arabic")
                << QStringLiteral("Tahoma");
    } else if (code == QLatin1String("th")) {
        choices << QStringLiteral("Leelawadee UI") << QStringLiteral("Thonburi") << QStringLiteral("Noto Sans Thai")
                << QStringLiteral("Tahoma");
    } else {
        return {};
    }
    const QStringList families = QFontDatabase().families();
    for (const QString& family : choices) {
        if (families.contains(family)) return family;
    }
    return QFontDatabase::systemFont(QFontDatabase::GeneralFont).family();
}

// Plex Sans is wider than Barlow; this keeps a line close to its Latin length.
constexpr double kPlexScale = 0.94;

QString familyOr(FaceIndex index, const char* fallback) {
    const QString& family = gFaces[index].family;
    return family.isEmpty() ? QString::fromLatin1(fallback) : family;
}

}  // namespace

void loadFonts() {
    bool all = true;
    for (Face& face : gFaces) {
        const int id = QFontDatabase::addApplicationFont(QString::fromLatin1(face.resource));
        const QStringList families = id >= 0 ? QFontDatabase::applicationFontFamilies(id) : QStringList();
        face.family = families.isEmpty() ? QString() : families.first();
        all = all && !face.family.isEmpty();
    }
    gLoaded = all;
    // Cyrillic text in a Barlow face falls back to the matching Plex face.
    const QPair<FaceIndex, FaceIndex> fallbacks[] = {{kBarlow, kSans},
                                                     {kBarlowMedium, kSansMedium},
                                                     {kBarlowSemiBold, kSansSemiBold},
                                                     {kCondensedMedium, kSansCondensedMedium},
                                                     {kCondensedSemiBold, kSansCondensedSemiBold}};
    for (const auto& [barlow, plex] : fallbacks) {
        if (!gFaces[barlow].family.isEmpty() && !gFaces[plex].family.isEmpty()) {
            QFont::insertSubstitution(gFaces[barlow].family, gFaces[plex].family);
        }
    }
}

void setInterfaceLanguage(const QString& code) {
    gCyrillic = code == QLatin1String("ru") || code == QLatin1String("uk");
    gSystemFamily = systemFamily(code);
    // Qt's generic uppercase conversion loses the Turkish dotted i.
    gKeepCase = !gSystemFamily.isEmpty() || code == QLatin1String("tr");
}

bool fontsLoaded() { return gLoaded; }

QString fontReport() {
    QStringList lines;
    for (const Face& face : gFaces) {
        lines << QStringLiteral("%1 -> %2")
                     .arg(QString::fromLatin1(face.resource),
                          face.family.isEmpty() ? QStringLiteral("<failed>") : face.family);
    }
    return lines.join(QLatin1Char('\n'));
}

void setLetterSpacingEm(QFont& font, double em) {
    if (!gSystemFamily.isEmpty()) return;
    font.setLetterSpacing(QFont::PercentageSpacing, 100.0 + em * 100.0);
}

QFont font(TextRole role, double cssPixels) {
    QFont result;
    const bool plex =
        gCyrillic && role != TextRole::Mono && role != TextRole::MonoMedium && role != TextRole::MonoSemiBold;
    switch (role) {
        case TextRole::Body:
            result = QFont(familyOr(plex ? kSans : kBarlow, "Segoe UI"));
            result.setWeight(QFont::Normal);
            break;
        case TextRole::BodyMedium:
            result = QFont(familyOr(plex ? kSansMedium : kBarlowMedium, "Segoe UI"));
            result.setWeight(QFont::Medium);
            break;
        case TextRole::Heading:
            result = QFont(familyOr(plex ? kSansCondensedSemiBold : kCondensedSemiBold, "Segoe UI Semibold"));
            result.setWeight(QFont::DemiBold);
            break;
        case TextRole::Caps:
            result = QFont(familyOr(plex ? kSansCondensedSemiBold : kCondensedSemiBold, "Segoe UI Semibold"));
            result.setWeight(QFont::DemiBold);
            if (!gKeepCase) result.setCapitalization(QFont::AllUppercase);
            setLetterSpacingEm(result, 0.08);
            break;
        case TextRole::Mono:
            result = QFont(familyOr(kMono, "Consolas"));
            result.setWeight(QFont::Normal);
            break;
        case TextRole::MonoMedium:
            result = QFont(familyOr(kMonoMedium, "Consolas"));
            result.setWeight(QFont::Medium);
            break;
        case TextRole::MonoSemiBold:
            result = QFont(familyOr(kMonoSemiBold, "Consolas"));
            result.setWeight(QFont::DemiBold);
            break;
    }
    const bool mono = role == TextRole::Mono || role == TextRole::MonoMedium || role == TextRole::MonoSemiBold;
    if (mono) {
        result.setStyleHint(QFont::Monospace);
        result.setFixedPitch(true);
        // Keep Latin numbers and code in Plex, but let UI text in scripts
        // missing from the mono face use the same fallback as the body.
        if (!gSystemFamily.isEmpty()) result.setFamilies({result.family(), gSystemFamily});
    } else {
        result.setStyleHint(QFont::SansSerif);
        if (!gSystemFamily.isEmpty()) result.setFamily(gSystemFamily);
    }
    // Keep fractional CSS sizes in points, using the platform's logical
    // baseline. Qt Cocoa uses 72 dpi, while Windows/X11 use 96 dpi; applying
    // the latter conversion on Cocoa makes every label 25% too small.
#ifdef Q_OS_MACOS
    constexpr double pointsPerPixel = 1.0;
#else
    constexpr double pointsPerPixel = 0.75;
#endif
    result.setPointSizeF(cssPixels * pointsPerPixel * (plex ? kPlexScale : 1.0));
    result.setHintingPreference(QFont::PreferVerticalHinting);
    return result;
}

}  // namespace rl::theme
