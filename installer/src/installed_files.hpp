#pragma once

#include <QDir>
#include <QFile>
#include <QStringList>

namespace rl::setup {

inline const QString kInstallListName = QStringLiteral("installed-files.txt");

inline const QStringList& keptMamePaths() {
    static const QStringList paths{QStringLiteral("mame/roms"), QStringLiteral("mame/cfg"),
                                   QStringLiteral("mame/nvram"), QStringLiteral("mame/ui.ini"),
                                   QStringLiteral("mame/ini")};
    return paths;
}

// Only trust the installer's own plain top-level names. An empty result
// disables uninstall, including when a legacy installation has no list.
inline QStringList installList(const QString& directory) {
    QFile file(QDir(directory).filePath(kInstallListName));
    if (!file.open(QIODevice::ReadOnly)) return {};
    const QByteArray text = file.readAll();
    if (file.error() != QFileDevice::NoError) return {};
    QStringList names;
    for (const QByteArray& line : text.split('\n')) {
        const QString name = QString::fromUtf8(line).trimmed();
        if (name.isEmpty()) continue;
        if (name == QLatin1String(".") || name == QLatin1String("..") || name.contains(QLatin1Char('/')) ||
            name.contains(QLatin1Char('\\')) || name.contains(QLatin1Char(':')))
            return {};
        names << name;
    }
    if (!names.contains(kInstallListName, Qt::CaseInsensitive) ||
        !names.contains(QStringLiteral("retrolarium-studio.exe"), Qt::CaseInsensitive))
        return {};
    return names;
}

// The caller has already checked that the installation's MAME directory
// is a real directory. Never descend into retained user directories.
template <typename Remove>
bool removeMameProgramFiles(const QString& path, bool removeUserData, Remove remove) {
    if (removeUserData) return remove(path);
    const QDir mame(path);
    bool ok = true;
    bool retained = false;
    const auto names = mame.entryList(QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot);
    for (const auto& name : names) {
        if (keptMamePaths().contains(QStringLiteral("mame/") + name, Qt::CaseInsensitive)) {
            retained = true;
            continue;
        }
        if (!remove(mame.filePath(name))) ok = false;
    }
    return ok && (retained || QDir().rmdir(path));
}

}  // namespace rl::setup
