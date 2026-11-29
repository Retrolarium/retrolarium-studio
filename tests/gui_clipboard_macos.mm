#include <AppKit/NSPasteboard.h>
#include <QtGlobal>

namespace rl::shell {
qint64 guiClipboardChangeCount() {
    @autoreleasepool {
        return [[NSPasteboard generalPasteboard] changeCount];
    }
}
}  // namespace rl::shell
