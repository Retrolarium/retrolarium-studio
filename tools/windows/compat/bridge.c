#include <windows.h>
/* Upstream Build.cmd/FixObj supplies zero-valued weak defaults for these. */
__declspec(selectany) BOOL __YY_Thunks_Disable_Rreload_Dlls = FALSE;
__declspec(selectany) HMODULE(__fastcall* const __pfnYY_Thunks_CustomLoadLibrary)(const wchar_t*, DWORD) = 0;
__declspec(selectany) BOOL(WINAPI* const __pfnDllMainCRTStartupForYY_Thunks)(HINSTANCE, DWORD, LPVOID) = 0;
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved) {
    (void)module;
    (void)reason;
    (void)reserved;
    return TRUE;
}
