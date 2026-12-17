#include "frame/studio_dialog.hpp"
#include "frame/title_bar.hpp"
#include "sdk/languages.hpp"
#include "theme/interface_translations.hpp"

#include "theme/theme.hpp"
#include "theme/typography.hpp"
#include "widgets/language_picker.hpp"

#include <QApplication>
#include <QLabel>
#include <QTimer>
#include <QFile>
#include <QMenuBar>
#include <QTranslator>
#include <iostream>

namespace {

bool checkCatalog(const QString& code) {
    QTranslator ui;
    const QString file = QStringLiteral(":/i18n/retrolarium_studio_%1.qm").arg(code);
    if (!QFile::exists(file) || !ui.load(file)) return false;
    if (code != QLatin1String("en")) {
        if (ui.translate("setup", "Setup language").isEmpty() ||
            ui.translate("rl::shell::SettingsDialog", "Language").isEmpty() ||
            ui.translate("QObject", "Open ROM").isEmpty())
            return false;
    }
    // Zero, dual, and both sides of the teen and hundred boundaries.
    for (int count : {0, 1, 2, 3, 5, 10, 11, 12, 14, 21, 22, 25, 99, 100, 101, 102, 111}) {
        if (!ui.translate("rl::shell::BottomPanel", "%n errors", nullptr, count).contains(QStringLiteral("%n")))
            return false;
    }
    return true;
}

bool checkPicker() {
    rl::ui::LanguagePicker picker(QStringLiteral("en"));
    QString selected;
    QObject::connect(&picker, &rl::ui::LanguagePicker::languageSelected, &picker,
                     [&](const QString& code) { selected = code; });
    for (const auto& language : rl::interfaceLanguages()) {
        const QString code = language.code;
        const int index = picker.findData(code);
        if (index < 0) return false;
        const QString previous = picker.currentData().toString();
        const bool available = rl::theme::hasInterfaceFont(code);
        if (rl::theme::readableLanguage(code) != (available ? code : QStringLiteral("en"))) return false;
        if (!available && picker.itemText(index).toLatin1().contains('?')) return false;
        if (available && picker.itemText(index) != language.name) return false;

        bool warned = false;
        selected.clear();
        // Dismiss only the picker's modal warning, in its nested event loop.
        QTimer dismiss;
        dismiss.setSingleShot(true);
        QObject::connect(&dismiss, &QTimer::timeout, &picker, [&] {
            auto* dialog = qobject_cast<QDialog*>(QApplication::activeModalWidget());
            if (!dialog) return;
            for (const auto* label : dialog->findChildren<QLabel*>()) {
                const auto text = label->text();
                if (text.contains(picker.itemText(index)) && text.contains(QStringLiteral("Noto Sans"))) warned = true;
            }
            dialog->reject();
        });
        picker.setCurrentIndex(index);
        dismiss.start(0);
        if (!QMetaObject::invokeMethod(&picker, "activated", Qt::DirectConnection, Q_ARG(int, index))) return false;
        if (available) {
            if (warned || selected != code || picker.currentData() != code) return false;
        } else if (!warned || !selected.isEmpty() || picker.currentData() != previous) {
            return false;
        }
    }
    return true;
}

bool checkMenu() {
    QWidget window;
    window.setAttribute(Qt::WA_DontShowOnScreen);
    rl::frame::TitleBar title(&window);
    title.resize(1280, rl::frame::TitleBar::kHeight);
    auto* bar = title.menuBar();
    for (const char* label : {"File", "Edit", "View", "Run", "Help"}) {
        bar->addMenu(QApplication::translate("rl::shell::MainWindow", label));
    }
    window.resize(title.size());
    window.show();
    QApplication::processEvents();
    for (auto* action : bar->actions()) {
        const QRect bounds = bar->actionGeometry(action);
        if (bounds.isEmpty() || !bar->rect().contains(bounds)) return false;
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    Q_INIT_RESOURCE(studio);
    QApplication app(argc, argv);
    rl::theme::Theme::instance().install(app, rl::theme::Mode::Dark);
    if (!checkPicker()) {
        std::cerr << "Language picker changed to an unreadable language or missed a warning\n";
        return 1;
    }
    rl::theme::InterfaceTranslations translations;
    for (const auto& language : rl::interfaceLanguages()) {
        const auto& code = language.code;
        const QLocale locale(code);
        translations.use(code);
        if (language.name.isEmpty() || rl::interfaceLanguageForLocale(locale) != code ||
            (locale.textDirection() == Qt::RightToLeft) != (code == QLatin1String("ar")) || !checkCatalog(code) ||
            app.layoutDirection() != locale.textDirection() || !checkMenu()) {
            std::cerr << "Interface language or resource mismatch: " << code.toStdString() << '\n';
            return 1;
        }
    }

    translations.use(QStringLiteral("ar"));
    translations.use(QStringLiteral("en"));
    if (app.isRightToLeft() || app.translate("setup", "Setup language") != QLatin1String("Setup language")) {
        std::cerr << "Switching back to English did not restore the UI\n";
        return 1;
    }

    struct Example {
        const char* locale;
        const char* expected;
    };
    const Example examples[] = {{"zh_HK", "zh_TW"},  {"zh_MO", "zh_TW"},  {"zh_Hans_HK", "zh_CN"}, {"zh_SG", "zh_CN"},
                                {"es_MX", "es_419"}, {"es_AR", "es_419"}, {"es_US", "es_419"},     {"es_ES", "es"},
                                {"es_GQ", "es"},     {"pt_PT", "pt_BR"},  {"ar_SA", "ar"},         {"uk_UA", "uk"},
                                {"sv_SE", "en"}};
    for (const auto& example : examples) {
        if (rl::interfaceLanguageForLocale(QLocale(QString::fromLatin1(example.locale))) !=
            QLatin1String(example.expected)) {
            std::cerr << "Unexpected interface language for " << example.locale << '\n';
            return 1;
        }
    }
    return 0;
}
