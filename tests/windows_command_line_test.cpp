// Synthetic quoting and size-bound regressions; execution belongs to GitHub CI.
#include "../tools/python_yy/windows_command_line.h"

#include <QList>
#include <QPair>
#include <QString>
#include <QTextStream>

int main() {
    const QList<QPair<QString, QString>> cases{
        {QString(), QStringLiteral("\"\"")},
        {QStringLiteral("two words"), QStringLiteral("\"two words\"")},
        {QStringLiteral("C:\\path\\"), QStringLiteral("\"C:\\path\\\\\"")},
        {QStringLiteral("a\"b"), QStringLiteral("\"a\\\"b\"")},
    };
    for (const auto& pair : cases) {
        wchar_t command[128] = {};
        size_t length = 0;
        const auto argument = pair.first.toStdWString();
        if (!yy_quote_argument(command, 128, &length, argument.c_str()) ||
            QString::fromWCharArray(command) != pair.second)
            return 1;
    }
    wchar_t small[2] = {};
    size_t length = 0;
    if (yy_quote_argument(small, 2, &length, L"long argument")) return 2;
    QTextStream(stdout) << "Windows command-line quoting passed\n";
    return 0;
}
