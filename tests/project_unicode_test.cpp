// Real project directories, including the spelling returned by a native dialog.
#include "sdk/path_spelling.hpp"
#include "sdk/project_file.hpp"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QTemporaryDir>

#include <iostream>

namespace {
bool checkProject(const QString& folder) {
    const QString projectPath = folder + QStringLiteral("/game.rlj");
    QString error;
    const auto project = rl::sdk::ProjectFile::load(projectPath, &error);
    if (!project.isValid()) {
        std::cerr << error.toStdString() << '\n';
        return false;
    }
    // The source-project driver compares the file selected by Qt with the
    // requested file before it starts editing.
    if (!rl::sdk::samePathSpelling(QFileInfo(project.path()).canonicalFilePath(),
                                   project.resolve(QStringLiteral("game.rlj"))))
        return false;
    // Flicky writes its build record using directory() after Kit creates build/.
    const QString relative = QStringLiteral("build/studio-build.json");
    const QString record = QDir(project.directory()).filePath(relative);
    if (!project.writeFile(record, QByteArray("{}"), &error)) {
        std::cerr << error.toStdString() << '\n';
        return false;
    }
    QFile stored(project.resolve(relative));
    return stored.open(QIODevice::ReadOnly) && stored.readAll() == QByteArray("{}");
}
}  // namespace

int main(int argc, char** argv) {
    QCoreApplication app(argc, argv);
    QTemporaryDir tmp;
    if (!tmp.isValid()) return 1;
    const QString name = QStringLiteral("Мой тест Café 日本語");
    for (auto form : {QString::NormalizationForm_D, QString::NormalizationForm_C}) {
        const QString folder = tmp.filePath(name.normalized(form) + QStringLiteral("/.retrolarium/ue"));
        if (!QDir().mkpath(folder + QStringLiteral("/build"))) return 1;
        QFile descriptor(folder + QStringLiteral("/game.rlj"));
        const QByteArray text("[source]\nrepository = '../..'\n");
        if (!descriptor.open(QIODevice::WriteOnly) || descriptor.write(text) != text.size()) return 1;
        descriptor.close();
        if (!checkProject(folder)) return 1;
#ifdef Q_OS_UNIX
        const QString alias = tmp.filePath(QStringLiteral("alias-%1").arg(int(form)));
        if (!QFile::link(folder + QStringLiteral("/../.."), alias)) return 1;
        const QString viaAlias = alias + QStringLiteral("/.retrolarium/ue");
        if (!checkProject(viaAlias)) return 1;
        QString error;
        const auto project = rl::sdk::ProjectFile::load(viaAlias + QStringLiteral("/game.rlj"), &error);
        if (!project.isValid() || project.writeFile(tmp.filePath(QStringLiteral("outside")), "x", &error)) return 1;
#endif
    }
    return 0;
}
