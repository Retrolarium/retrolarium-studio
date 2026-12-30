#include "setup_operations.hpp"
#include "installed_files.hpp"
#include "user_data_paths.hpp"

#include "sdk/i18n.hpp"
#include "sdk/languages.hpp"
#include <QTranslator>

#include <QCoreApplication>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>
#include <QSaveFile>
#include <QSet>
#include <QSettings>
#include <QVector>
#include <QTemporaryDir>

#include <string>

#include <windows.h>
#include <psapi.h>
#include <objbase.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <tlhelp32.h>

namespace rl::setup {

const QString kUninstallerName = QStringLiteral("Uninstall.exe");

namespace {

const QString kProduct = QStringLiteral("Retrolarium Studio");
const QString kStudioName = QStringLiteral("retrolarium-studio.exe");
// HKEY_CURRENT_USER subkeys. Reading and removing them goes through Win32:
// QSettings creates a native key as soon as it opens one.
const QString kUninstallKey =
    QStringLiteral("Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\RetrolariumStudio");
const QString kExtensionKey = QStringLiteral("Software\\Classes\\.rlj");
const QString kProjectTypeKey = QStringLiteral("Software\\Classes\\Retrolarium.Project");
const QString kSettingsKey = QStringLiteral("Software\\Retrolarium\\Retrolarium Studio");
const QString kProjectType = QStringLiteral("Retrolarium.Project");
QString nativePath(const QString& path) { return QDir::toNativeSeparators(QDir::cleanPath(path)); }

QString registryString(const QString& key, const QString& value) {
    wchar_t data[2048] = {};
    DWORD size = sizeof(data);
    const std::wstring keyWide = key.toStdWString();
    const std::wstring valueWide = value.toStdWString();
    HKEY handle = nullptr;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, keyWide.c_str(), 0, KEY_QUERY_VALUE, &handle) != ERROR_SUCCESS) return {};
    DWORD type = 0;
    const LONG result = RegQueryValueExW(handle, value.isEmpty() ? nullptr : valueWide.c_str(), nullptr, &type,
                                         reinterpret_cast<BYTE*>(data), &size);
    RegCloseKey(handle);
    if (result != ERROR_SUCCESS || type != REG_SZ || size < sizeof(wchar_t) || size > sizeof(data) ||
        size % sizeof(wchar_t) || data[size / sizeof(wchar_t) - 1] != L'\0')
        return {};
    return QString::fromWCharArray(data);
}

bool deleteSubkey(HKEY parent, const wchar_t* name, unsigned depth = 0) {
    if (depth > 64) return false;
    HKEY handle = nullptr;
    const LONG opened = RegOpenKeyExW(parent, name, 0, KEY_ENUMERATE_SUB_KEYS | KEY_QUERY_VALUE | DELETE, &handle);
    if (opened == ERROR_FILE_NOT_FOUND) return true;
    if (opened != ERROR_SUCCESS) return false;
    bool complete = true;
    while (true) {
        wchar_t child[256];
        DWORD length = 256;
        const LONG next = RegEnumKeyExW(handle, 0, child, &length, nullptr, nullptr, nullptr, nullptr);
        if (next == ERROR_NO_MORE_ITEMS) break;
        if (next != ERROR_SUCCESS || !deleteSubkey(handle, child, depth + 1)) {
            complete = false;
            break;
        }
    }
    RegCloseKey(handle);
    return complete && RegDeleteKeyW(parent, name) == ERROR_SUCCESS;
}
void deleteKey(const QString& key) { deleteSubkey(HKEY_CURRENT_USER, key.toStdWString().c_str()); }

// Written through QSettings, which takes the full path.
QString writable(const QString& key) { return QStringLiteral("HKEY_CURRENT_USER\\") + key; }

QString shellFolder(int csidl) {
    wchar_t path[MAX_PATH] = {};
    if (SUCCEEDED(SHGetFolderPathW(nullptr, csidl | CSIDL_FLAG_CREATE, nullptr, SHGFP_TYPE_CURRENT, path))) {
        return QDir::fromNativeSeparators(QString::fromWCharArray(path));
    }
    return {};
}

bool inside(const QString& path, const QString& directory) {
    const QString root = QDir::cleanPath(QDir(directory).absolutePath()) + QLatin1Char('/');
    return QDir::cleanPath(QDir::fromNativeSeparators(path)).startsWith(root, Qt::CaseInsensitive);
}

// Deletes `path` and, for a directory, what is in it. A junction or symbolic
// link is removed itself, never followed: QDir::removeRecursively would empty
// the folder it points to.
bool removeTree(const QString& path) {
    const std::wstring wide = nativePath(path).toStdWString();
    const DWORD attributes = GetFileAttributesW(wide.c_str());
    if (attributes == INVALID_FILE_ATTRIBUTES) return GetLastError() == ERROR_FILE_NOT_FOUND;
    if (attributes & FILE_ATTRIBUTE_READONLY) SetFileAttributesW(wide.c_str(), attributes & ~FILE_ATTRIBUTE_READONLY);
    if (!(attributes & FILE_ATTRIBUTE_DIRECTORY)) return DeleteFileW(wide.c_str()) != 0;
    bool removed = true;
    if (!(attributes & FILE_ATTRIBUTE_REPARSE_POINT)) {
        const QFileInfoList entries =
            QDir(path).entryInfoList(QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot);
        for (const QFileInfo& entry : entries) removed = removeTree(entry.absoluteFilePath()) && removed;
    }
    return RemoveDirectoryW(wide.c_str()) != 0 && removed;
}

QStringList topLevelEntries(const QString& directory) {
    return QDir(directory).entryList(QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot);
}

// Keep the top-level list readable by older uninstallers. Updates also
// need the full names to distinguish packaged files from later additions.
const QString kPayloadList = QStringLiteral("installed-payload.txt");

bool writePayloadList(const QString& directory, const PayloadManifest& manifest) {
    QFile file(QDir(directory).filePath(kPayloadList));
    if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) return false;
    for (const PayloadEntry& entry : manifest.files) {
        const auto line = entry.path.toUtf8() + '\n';
        if (file.write(line) != line.size()) return false;
    }
    return file.flush();
}

bool writeInstallList(const QString& directory, const PayloadManifest& manifest) {
    QStringList names{kUninstallerName, kInstallListName, kPayloadList};
    for (const PayloadEntry& entry : manifest.files) {
        const QString name = entry.path.section(QLatin1Char('/'), 0, 0);
        if (!names.contains(name, Qt::CaseInsensitive)) names << name;
    }
    QFile file(QDir(directory).filePath(kInstallListName));
    if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) return false;
    const QByteArray text = names.join(QLatin1Char('\n')).toUtf8() + '\n';
    return file.write(text) == text.size() && file.flush();
}

bool listed(const QStringList& names, const QString& name) { return names.contains(name, Qt::CaseInsensitive); }

// Windows' Installed Apps entry names another installation that still exists.
bool registeredElsewhere(const QString& directory) {
    const QString registered = installedDirectory();
    return !registered.isEmpty() && QDir(registered).exists() && !sameFile(registered, directory);
}

bool createShortcut(const QString& shortcutPath, const QString& target, const QString& arguments,
                    const QString& description, QString* error) {
    const HRESULT initialized = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    const bool uninitialize = SUCCEEDED(initialized);
    IShellLinkW* link = nullptr;
    HRESULT result = CoCreateInstance(CLSID_ShellLink, nullptr, CLSCTX_INPROC_SERVER, IID_IShellLinkW,
                                      reinterpret_cast<void**>(&link));
    if (SUCCEEDED(result)) result = link->SetPath(reinterpret_cast<const wchar_t*>(nativePath(target).utf16()));
    if (SUCCEEDED(result) && !arguments.isEmpty()) {
        result = link->SetArguments(reinterpret_cast<const wchar_t*>(arguments.utf16()));
    }
    if (SUCCEEDED(result)) {
        result = link->SetWorkingDirectory(
            reinterpret_cast<const wchar_t*>(nativePath(QFileInfo(target).absolutePath()).utf16()));
    }
    if (SUCCEEDED(result)) result = link->SetDescription(reinterpret_cast<const wchar_t*>(description.utf16()));
    if (SUCCEEDED(result))
        result = link->SetIconLocation(reinterpret_cast<const wchar_t*>(nativePath(target).utf16()), 0);
    IPersistFile* persist = nullptr;
    if (SUCCEEDED(result)) result = link->QueryInterface(IID_IPersistFile, reinterpret_cast<void**>(&persist));
    if (SUCCEEDED(result)) {
        QDir().mkpath(QFileInfo(shortcutPath).absolutePath());
        result = persist->Save(reinterpret_cast<const wchar_t*>(nativePath(shortcutPath).utf16()), TRUE);
    }
    if (persist) persist->Release();
    if (link) link->Release();
    if (uninitialize) CoUninitialize();
    if (FAILED(result)) {
        if (error) {
            *error = rlTr("setup", "Could not create the shortcut %1.").arg(nativePath(shortcutPath));
        }
        return false;
    }
    return true;
}

QString startMenuDirectory() {
    const QString programs = shellFolder(CSIDL_PROGRAMS);
    return programs.isEmpty() ? QString() : QDir(programs).filePath(kProduct);
}

// Setup may run in a different language from the original install.
QStringList uninstallNames() {
    QStringList names{QStringLiteral("Uninstall Retrolarium Studio.lnk")};
    for (const auto& language : interfaceLanguages()) {
        QTranslator catalog;
        if (!catalog.load(QStringLiteral(":/i18n/retrolarium_studio_%1").arg(language.code))) continue;
        const QString name = catalog.translate("setup", "Uninstall Retrolarium Studio.lnk");
        if (!name.isEmpty() && QFileInfo(name).fileName() == name) names << name;
    }
    names.removeDuplicates();
    return names;
}

bool linksTo(const QString& path, const QString& program) {
    const QString target = QFileInfo(path).symLinkTarget();
    return !target.isEmpty() && QDir::cleanPath(target).compare(QDir::cleanPath(program), Qt::CaseInsensitive) == 0;
}

QStringList ownedShortcuts(const QString& directory) {
    QStringList links;
    const QDir folder(directory);
    const QString studio = folder.filePath(kStudioName);
    const QString desktop = desktopShortcutPath();
    if (!desktop.isEmpty() && linksTo(desktop, studio)) links << desktop;
    const QString menu = startMenuDirectory();
    if (!menu.isEmpty()) {
        const QDir group(menu);
        const QString app = group.filePath(kProduct + QStringLiteral(".lnk"));
        if (linksTo(app, studio)) links << app;
        for (const QString& name : uninstallNames()) {
            const QString link = group.filePath(name);
            if (linksTo(link, folder.filePath(kUninstallerName))) links << link;
        }
    }
    return links;
}

void removeShortcuts(const QString& directory) {
    for (const QString& path : ownedShortcuts(directory)) QFile::remove(path);
    const QString menu = startMenuDirectory();
    if (!menu.isEmpty()) QDir().rmdir(menu);
}

bool keyExists(const QString& key) {
    HKEY handle = nullptr;
    if (RegOpenKeyExW(HKEY_CURRENT_USER, key.toStdWString().c_str(), 0, KEY_READ, &handle) != ERROR_SUCCESS) {
        return false;
    }
    RegCloseKey(handle);
    return true;
}

// Register only the fields we own. Remember existing values even when
// this is an update in another directory and the keys already exist.
struct RegistryChange {
    QString key;
    QVariantMap before;
    bool existed = false;
};

bool registerInstallation(const QString& directory, const QString& version, quint64 bytes, QString* error) {
    QVector<RegistryChange> changes;
    const auto apply = [&](const QString& key, const QVariantMap& fields) {
        RegistryChange change{key, {}, keyExists(key)};
        QSettings settings(writable(key), QSettings::NativeFormat);
        for (auto it = fields.cbegin(); it != fields.cend(); ++it) {
            change.before.insert(it.key(), settings.value(it.key()));
        }
        if (settings.status() != QSettings::NoError) return false;
        changes.append(change);
        for (auto it = fields.cbegin(); it != fields.cend(); ++it) settings.setValue(it.key(), it.value());
        settings.sync();
        return settings.status() == QSettings::NoError;
    };

    const QString studio = nativePath(QDir(directory).filePath(kStudioName));
    const bool written =
        apply(kUninstallKey,
              {{QStringLiteral("DisplayName"), kProduct},
               {QStringLiteral("DisplayVersion"), version},
               {QStringLiteral("Publisher"), QStringLiteral("Retrolarium")},
               {QStringLiteral("InstallLocation"), nativePath(directory)},
               {QStringLiteral("DisplayIcon"), studio},
               {QStringLiteral("UninstallString"),
                QStringLiteral("\"%1\" --uninstall").arg(nativePath(QDir(directory).filePath(kUninstallerName)))},
               {QStringLiteral("EstimatedSize"), static_cast<quint32>((bytes + 1023) / 1024)},
               {QStringLiteral("NoModify"), 1}}) &&
        apply(kExtensionKey, {{QStringLiteral("Default"), kProjectType}}) &&
        apply(kProjectTypeKey, {{QStringLiteral("Default"), rlTr("setup", "Retrolarium project")},
                                {QStringLiteral("DefaultIcon/Default"), studio + QStringLiteral(",0")},
                                {QStringLiteral("shell/open/command/Default"),
                                 QStringLiteral("\"%1\" \"%2\"").arg(studio, QStringLiteral("%1"))}});
    if (!written) {
        for (auto change = changes.crbegin(); change != changes.crend(); ++change) {
            if (!change->existed) {
                deleteKey(change->key);
                continue;
            }
            QSettings settings(writable(change->key), QSettings::NativeFormat);
            for (auto it = change->before.cbegin(); it != change->before.cend(); ++it) {
                if (it.value().isValid()) settings.setValue(it.key(), it.value());
                else settings.remove(it.key());
            }
            settings.sync();
        }
    }
    SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, nullptr, nullptr);
    if (!written) {
        if (error) *error = rlTr("setup", "Could not register Retrolarium Studio with Windows.");
        return false;
    }
    return true;
}

void unregisterInstallation(const QString& directory) {
    if (registeredElsewhere(directory)) {
        // An earlier installation elsewhere: Windows knows the current one.
        return;
    }
    deleteKey(kUninstallKey);
    // The association goes only when it still opens this installation.
    const QString command = registryString(kProjectTypeKey + QStringLiteral("\\shell\\open\\command"), QString());
    if (inside(command.section(QLatin1Char('"'), 1, 1), directory)) {
        deleteKey(kProjectTypeKey);
        if (registryString(kExtensionKey, QString()) == kProjectType) deleteKey(kExtensionKey);
        SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, nullptr, nullptr);
    }
}

QSet<QString> payloadPaths(const QString& root, const QStringList& top) {
    QSet<QString> shipped;
    QFile file(QDir(root).filePath(kPayloadList));
    if (listed(top, kPayloadList) && file.open(QIODevice::ReadOnly)) {
        const auto data = file.readAll();
        if (file.error() == QFileDevice::NoError) {
            for (const auto& name : data.split('\n')) shipped.insert(QString::fromUtf8(name).toCaseFolded());
        }
    }
    return shipped;
}

// Legacy lists identify only top-level entries. Preserve unknown nested files.
QStringList unaccountedFiles(const QString& root) {
    const QStringList top = installList(root);
    const auto shipped = payloadPaths(root, top);
    QStringList left;
    const auto visit = [&](auto&& self, const QString& relative) -> void {
        const QString path = QDir(root).filePath(relative);
        const auto attrs = GetFileAttributesW(nativePath(path).toStdWString().c_str());
        if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & FILE_ATTRIBUTE_REPARSE_POINT)) {
            left << nativePath(relative);
            return;
        }
        for (const auto& kept : keptMamePaths()) {
            if (relative.compare(kept, Qt::CaseInsensitive) == 0) return;  // handled by keepUserFiles
        }
        if (attrs & FILE_ATTRIBUTE_DIRECTORY) {
            if (shipped.isEmpty() || !QFileInfo(path).isReadable()) {
                left << nativePath(relative);
                return;
            }
            for (const auto& child : topLevelEntries(path)) self(self, relative + QLatin1Char('/') + child);
        } else if (!shipped.contains(relative.toCaseFolded()) &&
                   (relative.contains(QLatin1Char('/')) || !listed(top, relative))) {
            left << nativePath(relative);
        }
    };
    for (const auto& name : topLevelEntries(root)) visit(visit, name);
    return left;
}

// Copies what the user added to the old installation (the Disk System BIOS,
// MAME's settings) into the new one. Return the relative paths that still
// need the old installation so Setup can show where to recover them.
QStringList keepUserFiles(const QString& from, const QString& to) {
    QStringList left;
    for (const QString& kept : keptMamePaths()) {
        const QString source = QDir(from).filePath(kept);
        if (QFileInfo(source).isFile()) {
            const QString target = QDir(to).filePath(kept);
            if (QFile::exists(target) || !QDir().mkpath(QFileInfo(target).absolutePath()) ||
                !QFile::copy(source, target))
                left << nativePath(kept);
            continue;
        }
        if (!QDir(source).exists()) continue;
        QDirIterator it(source, QDir::Files | QDir::Hidden | QDir::NoDotAndDotDot, QDirIterator::Subdirectories);
        while (it.hasNext()) {
            const QString file = it.next();
            const QString target = QDir(to).filePath(QDir(from).relativeFilePath(file));
            if (QFile::exists(target) || !QDir().mkpath(QFileInfo(target).absolutePath()) ||
                !QFile::copy(file, target) || QFileInfo(target).size() != QFileInfo(file).size()) {
                left << nativePath(QDir(from).relativeFilePath(file));
            }
        }
    }
    return left;
}

}  // namespace

namespace {
QString gLanguage;
}  // namespace

void setLanguage(const QString& code) { gLanguage = code; }

QString language() { return gLanguage; }

QString defaultInstallDirectory() {
    QString base = shellFolder(CSIDL_LOCAL_APPDATA);
    if (base.isEmpty()) base = QDir::homePath();
    return QDir(base).filePath(QStringLiteral("Programs/Retrolarium Studio"));
}

QString installedDirectory() {
    return QDir::fromNativeSeparators(registryString(kUninstallKey, QStringLiteral("InstallLocation"))).trimmed();
}

QString installedVersion() { return registryString(kUninstallKey, QStringLiteral("DisplayVersion")).trimmed(); }

QString desktopShortcutPath() {
    const QString desktop = shellFolder(CSIDL_DESKTOPDIRECTORY);
    return desktop.isEmpty() ? QString() : QDir(desktop).filePath(kProduct + QStringLiteral(".lnk"));
}

// Where the kit unpacks its assemblers (build_toolchains.default_cache_root):
// a cache that belongs to the installation.
QString toolchainDirectory() {
    const QString base = shellFolder(CSIDL_LOCAL_APPDATA);
    return base.isEmpty() ? QString() : QDir(base).filePath(QStringLiteral("Retrolarium/toolchains"));
}

QString gamesDirectory() {
    // Never a relative path: removing the games would start from the current directory.
    const QString documents = shellFolder(CSIDL_PERSONAL);
    return documents.isEmpty() ? QString() : QDir(documents).filePath(QStringLiteral("Retrolarium"));
}

QStringList runningPrograms(const QString& directory) {
    QStringList running;
    if (directory.isEmpty() || !QDir(directory).exists()) return running;
    const HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snapshot == INVALID_HANDLE_VALUE) return running;
    PROCESSENTRY32W entry = {};
    entry.dwSize = sizeof(entry);
    const DWORD self = GetCurrentProcessId();
    if (Process32FirstW(snapshot, &entry)) {
        do {
            if (entry.th32ProcessID == self) continue;
            HANDLE process = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, FALSE, entry.th32ProcessID);
            if (!process) process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, entry.th32ProcessID);
            if (!process) continue;
            wchar_t image[MAX_PATH * 2] = {};
            DWORD length = MAX_PATH * 2;
            using QueryImage = BOOL(WINAPI*)(HANDLE, DWORD, LPWSTR, PDWORD);
            static const auto queryImage = reinterpret_cast<QueryImage>(
                GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "QueryFullProcessImageNameW"));
            bool named = queryImage && queryImage(process, 0, image, &length);
            if (!named) {
                length = GetModuleFileNameExW(process, nullptr, image, MAX_PATH * 2);
                named = length > 0 && length < MAX_PATH * 2;
            }
            if (named && inside(QString::fromWCharArray(image, static_cast<int>(length)), directory)) {
                const QString name = QString::fromWCharArray(entry.szExeFile);
                if (!running.contains(name, Qt::CaseInsensitive)) running << name;
            }
            CloseHandle(process);
        } while (Process32NextW(snapshot, &entry));
    }
    CloseHandle(snapshot);
    return running;
}

bool replaceableDirectory(const QString& directory) {
    const QDir dir(directory);
    if (!dir.exists() || dir.isEmpty(QDir::AllEntries | QDir::Hidden | QDir::NoDotAndDotDot)) return true;
    // Either program is enough: repairing is for an installation missing one.
    return !dir.isRoot() && (QFile::exists(dir.filePath(kInstallListName)) ||
                             QFile::exists(dir.filePath(kStudioName)) || QFile::exists(dir.filePath(kUninstallerName)));
}

bool install(const Request& request, const Progress& progress, QString* error, QString* warning) {
    const QString target = QDir::cleanPath(QDir(request.installDirectory).absolutePath());
    const QString parent = QFileInfo(target).absolutePath();
    if (!runningPrograms(target).isEmpty()) {
        if (error) *error = rlTr("setup", "Retrolarium Studio is still running. Close it and try again.");
        return false;
    }
    if (QDir(target).isRoot() || !replaceableDirectory(target)) {
        if (error) *error = rlTr("setup", "%1 holds other files. Choose an empty folder.").arg(nativePath(target));
        return false;
    }
    // On Windows Qt 5 can reject mkpath("C:/") even when the drive exists.
    if (!QDir(parent).exists() && !QDir().mkpath(parent)) {
        if (error) *error = rlTr("setup", "Could not create the installation folder.");
        return false;
    }
    QTemporaryDir staging(QDir(parent).filePath(QStringLiteral(".Retrolarium Studio-setup-XXXXXX")));
    if (!staging.isValid()) {
        if (error) *error = rlTr("setup", "Could not create a temporary folder next to the installation.");
        return false;
    }
    if (!InstallerPackage::extract(
            request.packagePath, request.manifest, staging.path(),
            [&progress](quint64 done, quint64 total, const QString& path) {
                if (progress) {
                    progress(2 + static_cast<int>(total ? done * 76 / total : 76),
                             rlTr("setup", "Unpacking %1").arg(nativePath(path)));
                }
            },
            error, request.timing) ||
        !InstallerPackage::copyStub(request.packagePath, request.manifest.stubSize,
                                    QDir(staging.path()).filePath(kUninstallerName), error)) {
        return false;
    }
    if (!writePayloadList(staging.path(), request.manifest) || !writeInstallList(staging.path(), request.manifest)) {
        if (error) *error = rlTr("setup", "Could not move the new files into place.");
        return false;
    }
    const QStringList ours = installList(staging.path());
    if (ours.isEmpty()) {
        if (error) *error = rlTr("setup", "Could not move the new files into place.");
        return false;
    }
    quint64 bytes = request.manifest.stubSize;
    for (const PayloadEntry& entry : request.manifest.files) bytes += entry.size;

    if (progress) progress(80, rlTr("setup", "Replacing the earlier version"));
    const bool update = QDir(target).exists();
    const QString previous = target + QStringLiteral(".previous-%1").arg(GetCurrentProcessId());
    // What the user put in the old installation moves into the new one: the
    // old list says what was the studio's; without one, whatever the new
    // version does not ship stays.
    QStringList carried;
    if (update) {
        const QStringList old = installList(target);
        for (const QString& name : topLevelEntries(target)) {
            if (!listed(ours, name) && !listed(old, name)) carried << name;
        }
    }
    QStringList left;
    if (update) {
        left = keepUserFiles(target, staging.path());
        if (!QDir().rename(target, previous)) {
            if (error)
                *error = rlTr("setup", "Could not replace the earlier version: a program may still use its files.");
            return false;
        }
    }
    staging.setAutoRemove(false);
    if (!QDir().rename(staging.path(), target)) {
        removeTree(staging.path());
        if (update) QDir().rename(previous, target);
        if (error) *error = rlTr("setup", "Could not move the new files into place.");
        return false;
    }
    QMap<QString, QByteArray> savedLinks;
    auto rollback = [&] {
        removeTree(target);
        if (update) QDir().rename(previous, target);
        removeShortcuts(target);
        for (auto it = savedLinks.cbegin(); it != savedLinks.cend(); ++it) {
            QDir().mkpath(QFileInfo(it.key()).absolutePath());
            QSaveFile file(it.key());
            if (file.open(QIODevice::WriteOnly) && file.write(it.value()) == it.value().size()) file.commit();
        }
    };

    if (progress) progress(88, rlTr("setup", "Creating shortcuts"));
    const QString menu = startMenuDirectory();
    const QString studio = QDir(target).filePath(kStudioName);
    const auto saveLink = [&](const QString& path) {
        if (path.isEmpty() || !QFileInfo::exists(path)) return true;
        QFile file(path);
        if (!file.open(QIODevice::ReadOnly)) return false;
        savedLinks.insert(path, file.readAll());
        return file.error() == QFileDevice::NoError;
    };
    QStringList owned = ownedShortcuts(target);
    const QString registered = installedDirectory();
    if (!registered.isEmpty()) {
        for (const QString& link : ownedShortcuts(registered))
            if (!owned.contains(link, Qt::CaseInsensitive)) owned << link;
    }
    QStringList requested{QDir(menu).filePath(kProduct + QStringLiteral(".lnk")),
                          QDir(menu).filePath(rlTr("setup", "Uninstall Retrolarium Studio.lnk"))};
    if (request.desktopShortcut) requested << desktopShortcutPath();
    bool captured = !menu.isEmpty();
    for (const QString& path : requested) {
        if (QFileInfo::exists(path) && !owned.contains(path, Qt::CaseInsensitive)) captured = false;
    }
    for (const QString& link : owned)
        if (!saveLink(link)) captured = false;
    if (!captured) {
        removeTree(target);
        if (update) QDir().rename(previous, target);
        if (error) *error = rlTr("setup", "Could not register Retrolarium Studio with Windows.");
        return false;
    }
    removeShortcuts(target);
    if (!createShortcut(QDir(menu).filePath(kProduct + QStringLiteral(".lnk")), studio, {}, kProduct, error) ||
        !createShortcut(QDir(menu).filePath(rlTr("setup", "Uninstall Retrolarium Studio.lnk")),
                        QDir(target).filePath(kUninstallerName), QStringLiteral("--uninstall"),
                        rlTr("setup", "Uninstall Retrolarium Studio"), error) ||
        (request.desktopShortcut && !createShortcut(desktopShortcutPath(), studio, {}, kProduct, error))) {
        rollback();
        return false;
    }
    if (progress) progress(94, rlTr("setup", "Registering with Windows"));
    if (!registerInstallation(target, request.manifest.version, bytes, error)) {
        rollback();
        return false;
    }
    // The studio starts in the language setup ran in.
    if (!language().isEmpty()) {
        QSettings studioSettings(writable(kSettingsKey), QSettings::NativeFormat);
        studioSettings.setValue(QStringLiteral("ui/language"), language());
    }

    if (update) {
        for (const QString& name : carried) {
            if (!QDir().rename(QDir(previous).filePath(name), QDir(target).filePath(name))) left << name;
        }
        left.append(unaccountedFiles(previous));
        left.removeDuplicates();
        if (left.isEmpty()) {
            removeTree(previous);
        } else if (warning) {
            *warning = rlTr("setup", "Setup could not transfer these files. You can recover them from %1.")
                           .arg(nativePath(previous)) +
                       QLatin1Char('\n') + left.join(QLatin1Char('\n'));
        }
    }
    if (progress) progress(100, rlTr("setup", "Retrolarium Studio is installed"));
    return true;
}

bool uninstall(const Request& request, const Progress& progress, QString* error, QString* warning) {
    const QString directory = QDir::cleanPath(QDir(request.installDirectory).absolutePath());
    if (!runningPrograms(directory).isEmpty()) {
        if (error) *error = rlTr("setup", "Retrolarium Studio is still running. Close it and try again.");
        return false;
    }
    // A missing list is not proof of ownership. Stop before changing
    // shortcuts or the registry; the user can repair the installation first.
    const QStringList ours = installList(directory);
    if (request.installDirectory.trimmed().isEmpty() || QDir(directory).isRoot()) {
        if (error) *error = rlTr("setup", "Could not find the installed studio.");
        return false;
    }
    if (ours.isEmpty()) {
        if (error)
            *error = rlTr("setup",
                          "Could not read the installed file list. Run Setup to repair Studio before uninstalling.");
        return false;
    }
    if (progress) progress(10, rlTr("setup", "Removing shortcuts"));
    // Shortcuts and the Windows entry belong to the installation Windows
    // knows; an older copy elsewhere leaves them alone.
    if (!registeredElsewhere(directory)) removeShortcuts(directory);
    unregisterInstallation(directory);

    const QString self = QCoreApplication::applicationFilePath();
    const QFileInfoList entries =
        QDir(directory).entryInfoList(QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot);
    const auto shipped = payloadPaths(directory, ours);
    // Enumerate the actual tree. Never interpret an inventory entry as a path to delete.
    QStringList left;
    const auto removed = [&](bool ok, const QString& relative) {
        if (!ok) left << relative;
        return ok;
    };
    const auto removeOwned = [&](auto&& visit, const QString& relative) -> bool {
        const QString path = QDir(directory).filePath(relative);
        const auto attrs = GetFileAttributesW(nativePath(path).toStdWString().c_str());
        if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & FILE_ATTRIBUTE_REPARSE_POINT)) return false;
        if (keptMamePaths().contains(relative, Qt::CaseInsensitive))
            return request.removeUserData && removed(removeTree(path), relative);
        if (!(attrs & FILE_ATTRIBUTE_DIRECTORY)) {
            if (relative.contains(QLatin1Char('/')) && !shipped.contains(relative.toCaseFolded())) return false;
            return removed(removeTree(path), relative);
        }
        bool empty = true;
        for (const auto& child : topLevelEntries(path)) {
            if (!visit(visit, relative + QLatin1Char('/') + child)) empty = false;
        }
        return empty && removed(QDir().rmdir(path), relative);
    };
    for (int i = 0; i < entries.size(); ++i) {
        const QFileInfo& entry = entries.at(i);
        if (progress) {
            progress(20 + i * 60 / qMax(1, entries.size()), rlTr("setup", "Removing %1").arg(entry.fileName()));
        }
        if (sameFile(entry.absoluteFilePath(), self)) continue;
#ifdef RETROLARIUM_SETUP_PRIVATE_CRT
        // The uninstaller's private runtime remains mapped until this process
        // exits. Only its two owned files are deferred; unrelated files survive.
        if (inside(self, directory) && listed(ours, entry.fileName()) &&
            entry.fileName() == QLatin1String("Retrolarium.Setup.CRT") && entry.isDir() && !entry.isSymLink()) {
            continue;
        }
#endif
        if (listed(ours, entry.fileName())) removeOwned(removeOwned, entry.fileName());
    }
    if (!left.isEmpty() && warning) {
        *warning = rlTr("setup", "Some files stayed in %1: %2. Delete them by hand.")
                       .arg(nativePath(directory), left.join(QStringLiteral(", ")));
    }
    const QString toolchains = toolchainDirectory();
    if (!toolchains.isEmpty() && QFileInfo(toolchains).isDir()) {
        if (progress) progress(85, rlTr("setup", "Removing the unpacked assemblers"));
        removeTree(toolchains);
        QDir().rmdir(QFileInfo(toolchains).absolutePath());  // Retrolarium, if nothing else is in it
    }
    if (request.removeUserData) {
        if (progress) progress(90, rlTr("setup", "Removing your games and settings"));
        const QString localData = shellFolder(CSIDL_LOCAL_APPDATA);
        const QStringList data = userDataPaths(true, shellFolder(CSIDL_PERSONAL), localData);
        for (const QString& path : data) {
            if (!removeTree(path) && QFileInfo::exists(path) && warning) {
                if (!warning->isEmpty()) *warning += QLatin1Char('\n');
                *warning += rlTr("setup", "Some files stayed in %1: %2. Delete them by hand.")
                                .arg(nativePath(path), QFileInfo(path).fileName());
            }
        }
        const QString local = localUserDataDirectory(localData);
        if (!local.isEmpty()) {
            QDir(local).rmdir(QStringLiteral("Kit"));
            QDir().rmdir(local);  // Remove these parents only when empty.
        }
        deleteKey(kSettingsKey);
        // And the organisation's key, while nothing else is under it.
        RegDeleteKeyW(HKEY_CURRENT_USER, L"Software\\Retrolarium");
    }
    if (!inside(self, directory)) QDir().rmdir(directory);
    if (progress) progress(100, rlTr("setup", "Retrolarium Studio has been removed"));
    return true;
}

bool launchStudio(const QString& directory, QString* error) {
    const QString studio = nativePath(QDir(directory).filePath(kStudioName));
    const HINSTANCE result =
        ShellExecuteW(nullptr, L"open", reinterpret_cast<const wchar_t*>(studio.utf16()), nullptr,
                      reinterpret_cast<const wchar_t*>(nativePath(directory).utf16()), SW_SHOWNORMAL);
    if (reinterpret_cast<INT_PTR>(result) <= 32) {
        if (error)
            *error =
                rlTr("setup", "Windows could not start the studio (error %1).").arg(reinterpret_cast<INT_PTR>(result));
        return false;
    }
    return true;
}

bool sameFile(const QString& left, const QString& right) {
    return QFileInfo(left).canonicalFilePath().compare(QFileInfo(right).canonicalFilePath(), Qt::CaseInsensitive) == 0;
}

bool scheduleSelfRemoval(const QString& self, const QString& directory, QString* error) {
    QString shell = qEnvironmentVariable("COMSPEC");
    if (shell.isEmpty()) shell = QStringLiteral("cmd.exe");
    // Paths travel in environment variables, which cmd expands once, so a
    // '%' in a folder name stays literal. The helper retries for two minutes
    // while the uninstaller exits or an antivirus holds the file.
    const QString suffix = QString::number(GetCurrentProcessId());
    const std::wstring selfVariable = QStringLiteral("RETROLARIUM_UNINSTALL_SELF_%1").arg(suffix).toStdWString();
    const std::wstring directoryVariable = QStringLiteral("RETROLARIUM_UNINSTALL_DIR_%1").arg(suffix).toStdWString();
    if (!SetEnvironmentVariableW(selfVariable.c_str(), nativePath(self).toStdWString().c_str()) ||
        !SetEnvironmentVariableW(directoryVariable.c_str(), nativePath(directory).toStdWString().c_str())) {
        if (error) *error = rlTr("setup", "The studio was removed, but setup could not remove itself.");
        return false;
    }
    const QString selfReference = QLatin1Char('%') + QString::fromStdWString(selfVariable) + QLatin1Char('%');
    const QString directoryReference = QLatin1Char('%') + QString::fromStdWString(directoryVariable) + QLatin1Char('%');
#ifdef RETROLARIUM_SETUP_PRIVATE_CRT
    const QString runtimeReference = directoryReference + QStringLiteral("\\Retrolarium.Setup.CRT");
    const QString afterExit = QStringLiteral(
                                  "del /f /q \"%1\\msvcr100.dll\" \"%1\\Retrolarium.Setup.CRT.manifest\" >nul 2>nul & "
                                  "if not exist \"%1\\msvcr100.dll\" (rmdir \"%1\" >nul 2>nul & "
                                  "rmdir \"%2\" >nul 2>nul & exit /b 0)")
                                  .arg(runtimeReference, directoryReference);
#else
    const QString afterExit = QStringLiteral("rmdir \"%1\" >nul 2>nul & exit /b 0").arg(directoryReference);
#endif
    const QString command = QStringLiteral(
                                "for /L %i in (1,1,120) do @(del /f /q \"%1\" >nul 2>nul & "
                                "if not exist \"%1\" (%2) & ping 127.0.0.1 -n 2 >nul)")
                                .arg(selfReference, afterExit);
    const std::wstring parameters = QStringLiteral("/D /C \"%1\"").arg(command).toStdWString();
    const std::wstring program = shell.toStdWString();
    // Not the uninstaller's directory as the working one: Windows would not
    // remove a directory a running process sits in.
    const std::wstring working = QDir::toNativeSeparators(QDir::tempPath()).toStdWString();
    SHELLEXECUTEINFOW execute = {};
    execute.cbSize = sizeof(execute);
    execute.fMask = SEE_MASK_FLAG_NO_UI | SEE_MASK_NOASYNC;
    execute.lpFile = program.c_str();
    execute.lpParameters = parameters.c_str();
    execute.lpDirectory = working.c_str();
    execute.nShow = SW_HIDE;
    const BOOL started = ShellExecuteExW(&execute);
    SetEnvironmentVariableW(selfVariable.c_str(), nullptr);
    SetEnvironmentVariableW(directoryVariable.c_str(), nullptr);
    if (!started) {
        if (error) *error = rlTr("setup", "The studio was removed, but setup could not remove itself.");
        return false;
    }
    return true;
}

}  // namespace rl::setup
