// Keep SEH in a small translation unit. On i686 the Windows SEH backend
// must not generate stack probes for callproc.c's variable-size buffers.
#include <windows.h>
#include <ffi.h>

void rl_ffi_call(ffi_cif* cif, void (*proc)(void), void* result, void** args,
                 DWORD (*filter)(EXCEPTION_POINTERS*, DWORD*, EXCEPTION_RECORD*), DWORD* code,
                 EXCEPTION_RECORD* record) {
    __try {
        ffi_call(cif, proc, result, args);
    } __except (filter(GetExceptionInformation(), code, record)) {
        // The caller restores the Python thread state and translates the error.
    }
}
