// Retrolarium Studio setup: one program that installs, repairs and removes
// the studio. Its payload (the package folder) follows the program itself;
// the same program, copied into the installation, is the uninstaller.
//
//   retrolarium-setup --create-package <output.exe> <package folder> <version>
//   retrolarium-setup --verify-package <setup.exe>
//   Uninstall.exe --uninstall

#include "frame/dll_search.hpp"
#include "installer_package.hpp"
#include "sdk/languages.hpp"
#include "setup_window.hpp"
#include "setup_operations.hpp"
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include "theme/brand.hpp"
#include "theme/theme.hpp"
#include "theme/typography.hpp"

#include <QApplication>
#include <QCoreApplication>
#include <QLocale>
#include <QTextStream>
#include <QTranslator>

#include <windows.h>
#include <shellapi.h>

int main(int argc, char* argv[]) {
    // Setup is static and runs from wherever it was downloaded to: DLLs come
    // from System32 only.
    rl::frame::restrictDllSearch(false);
    // From Windows' wide command line: argv is in the ANSI code page, which
    // cannot hold every folder name.
    QStringList arguments;
    int count = 0;
    if (wchar_t** wide = CommandLineToArgvW(GetCommandLineW(), &count)) {
        for (int i = 0; i < count; ++i) arguments << QString::fromWCharArray(wide[i]);
        LocalFree(wide);
    }

    if (arguments.contains(QStringLiteral("--runtime-info"))) {
        QCoreApplication app(argc, argv);
        wchar_t modulePath[32768] = {};
        const HMODULE module = GetModuleHandleW(L"msvcr100.dll");
        const DWORD length = module ? GetModuleFileNameW(module, modulePath, 32768) : 0;
        QJsonObject info{{QStringLiteral("private_crt"), QString::fromWCharArray(modulePath, int(length))}};
        QTextStream(stdout) << QJsonDocument(info).toJson(QJsonDocument::Compact) << '\n';
        return 0;
    }

    const int create = arguments.indexOf(QStringLiteral("--create-package"));
    if (create >= 0) {
        QCoreApplication app(argc, argv);
        if (create + 3 >= arguments.size()) return 2;
        QString error;
        if (!rl::setup::InstallerPackage::create(QCoreApplication::applicationFilePath(), arguments.at(create + 2),
                                                 arguments.at(create + 1), arguments.at(create + 3), &error)) {
            QTextStream(stderr) << error << '\n';
            return 3;
        }
        return 0;
    }
    const int verify = arguments.indexOf(QStringLiteral("--verify-package"));
    if (verify >= 0) {
        QCoreApplication app(argc, argv);
        if (verify + 1 >= arguments.size()) return 2;
        QString error;
        if (!rl::setup::InstallerPackage::verify(arguments.at(verify + 1), &error)) {
            QTextStream(stderr) << error << '\n';
            return 4;
        }
        return 0;
    }

    // Deployment and positive package acceptance use the same operations as
    // the GUI. Silence is explicit; user data is always retained in this mode.
    if (arguments.contains(QStringLiteral("--silent"))) {
        QCoreApplication app(argc, argv);
        QCoreApplication::setApplicationName(QStringLiteral("Retrolarium Studio Setup"));
        QCoreApplication::setOrganizationName(QStringLiteral("Retrolarium"));
        rl::setup::Request request;
        request.packagePath = QCoreApplication::applicationFilePath();
        request.desktopShortcut = QFileInfo::exists(rl::setup::desktopShortcutPath());
        const bool remove = arguments.contains(QStringLiteral("--uninstall"));
        const int folder = arguments.indexOf(QStringLiteral("--install-dir"));
        if (!remove && (folder < 0 || folder + 1 >= arguments.size())) {
            QTextStream(stderr) << "Silent installation requires --install-dir <directory>.\n";
            return 2;
        }
        request.installDirectory = remove ? QCoreApplication::applicationDirPath() : arguments.at(folder + 1);
        if (!QFileInfo(request.installDirectory).isAbsolute() ||
            !rl::setup::runningPrograms(request.installDirectory).isEmpty()) {
            QTextStream(stderr) << "Choose an absolute installation directory and close its running programs.\n";
            return 2;
        }
        QString error, warning;
        // The outer NSIS launcher runs before this clock starts. Keep the
        // optional log free of filenames, user data and translated messages.
        QFile log;
        QElapsedTimer clock;
        rl::setup::ExtractionTiming extraction;
        const int timing = arguments.indexOf(QStringLiteral("--timings"));
        if (timing >= 0) {
            if (remove || timing + 1 >= arguments.size()) return 2;
            log.setFileName(arguments.at(timing + 1));
            if (!QFileInfo(log).isAbsolute() || !log.open(QIODevice::WriteOnly | QIODevice::NewOnly)) return 2;
            request.timing = &extraction;
            clock.start();
        }
        auto record = [&](const char* phase) {
            if (!log.isOpen()) return;
            QJsonObject sample{{QStringLiteral("phase"), QString::fromLatin1(phase)},
                               {QStringLiteral("elapsed_ms"), double(clock.elapsed())},
                               {QStringLiteral("files"), extraction.files},
                               {QStringLiteral("unpack_and_hash_ms"), extraction.unpackNs / 1e6},
                               {QStringLiteral("write_ms"), extraction.writeNs / 1e6}};
            log.write(QJsonDocument(sample).toJson(QJsonDocument::Compact) + '\n');
            log.flush();
        };
        record("start");
        const rl::setup::Progress progress = [&](int percent, const QString&) {
            if (percent == 80) record("staged");
            if (percent == 88) record("shortcuts");
            if (percent == 94) record("registration");
        };
        bool ok;
        if (remove) {
            request.mode = rl::setup::Mode::Uninstall;
            ok = rl::setup::uninstall(request, progress, &error, &warning);
            if (ok) ok = rl::setup::scheduleSelfRemoval(request.packagePath, request.installDirectory, &error);
        } else {
            ok = rl::setup::InstallerPackage::read(request.packagePath, &request.manifest, &error) &&
                 rl::setup::install(request, progress, &error);
        }
        record(ok ? "complete" : "failed");
        if (!warning.isEmpty()) QTextStream(stderr) << warning << '\n';
        if (!ok) QTextStream(stderr) << error << '\n';
        return ok ? 0 : 1;
    }

    QApplication::setAttribute(Qt::AA_EnableHighDpiScaling);
    QApplication::setAttribute(Qt::AA_UseHighDpiPixmaps);
    QApplication::setHighDpiScaleFactorRoundingPolicy(Qt::HighDpiScaleFactorRoundingPolicy::PassThrough);
    Q_INIT_RESOURCE(studio);
    QApplication app(argc, argv);
    // Qt's plugins are linked in; none is loaded from the download folder
    // (Qt 5 QFactoryLoader::update scans directories only with QT_SHARED).
    QCoreApplication::setLibraryPaths(QStringList());
    QApplication::setApplicationName(QStringLiteral("Retrolarium Studio Setup"));
    // Our titles already name the product: no " - <app>" suffix.
    QApplication::setApplicationDisplayName(QString());
    QApplication::setOrganizationName(QStringLiteral("Retrolarium"));

    // The language question itself is set for the system's language.
    rl::theme::setInterfaceLanguage(rl::systemInterfaceLanguage());
    rl::theme::Theme::instance().install(app, rl::theme::Mode::Dark);
    QApplication::setWindowIcon(rl::theme::brand::appIcon(rl::theme::Mode::Dark));

    // The studio's translations: setup's own text is among them.
    QTranslator studioTranslator;
    QTranslator qtTranslator;
    const auto use = [&](const QString& code) {
        QApplication::removeTranslator(&studioTranslator);
        QApplication::removeTranslator(&qtTranslator);
        if (studioTranslator.load(QStringLiteral(":/i18n/retrolarium_studio_%1").arg(code))) {
            QApplication::installTranslator(&studioTranslator);
            if (code != QLatin1String("en") && qtTranslator.load(QStringLiteral(":/i18n/qtbase_%1").arg(code))) {
                QApplication::installTranslator(&qtTranslator);
            }
        }
        QLocale::setDefault(QLocale(code));
        rl::setup::setLanguage(code);
    };
    rl::setup::LanguageDialog language(use);
    if (language.exec() != QDialog::Accepted) return 0;
    // The faces of the chosen language, as the studio will use them.
    rl::theme::setInterfaceLanguage(language.chosen());
    QApplication::setFont(rl::theme::font(rl::theme::TextRole::Body, rl::theme::size::kBody));

    rl::setup::SetupWindow window(QCoreApplication::applicationFilePath(),
                                  arguments.contains(QStringLiteral("--uninstall"), Qt::CaseInsensitive));
    window.show();
    return app.exec();
}
