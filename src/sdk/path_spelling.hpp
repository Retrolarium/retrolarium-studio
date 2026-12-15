#pragma once

#include <QString>

#ifdef Q_OS_MACOS
#include <sys/stat.h>
#endif

namespace rl::sdk {

// Qt and macOS dialogs may return different Unicode compositions. Accept a
// different spelling only for the same existing file or directory on disk.
inline bool samePathSpelling(const QString& a, const QString& b) {
    if (a == b) return true;
#ifdef Q_OS_MACOS
    if (a.normalized(QString::NormalizationForm_C) != b.normalized(QString::NormalizationForm_C)) return false;
    struct stat first{}, second{};
    return ::stat(a.toUtf8().constData(), &first) == 0 && ::stat(b.toUtf8().constData(), &second) == 0 &&
           first.st_dev == second.st_dev && first.st_ino == second.st_ino;
#else
    return false;
#endif
}

}  // namespace rl::sdk
