#include <AppKit/NSPasteboard.h>
#include <AppKit/NSApplication.h>
#include <AppKit/NSView.h>
#include <AppKit/NSWindow.h>
#include <QtGlobal>

namespace rl::shell {
void guiActivateWindow(quintptr nativeView) {
    @autoreleasepool {
        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        [NSApp activateIgnoringOtherApps:YES];
        [[reinterpret_cast<NSView*>(nativeView) window] makeKeyAndOrderFront:nil];
    }
}

qint64 guiClipboardChangeCount() {
    @autoreleasepool {
        return [[NSPasteboard generalPasteboard] changeCount];
    }
}
}  // namespace rl::shell
