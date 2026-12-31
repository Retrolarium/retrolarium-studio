// Adapter between the YY entry point and the MinGW DLL startup.
#include "bridge.c"

BOOL WINAPI DllMainCRTStartup(HINSTANCE, DWORD, LPVOID);
BOOL WINAPI YY_ThunksOriginalDllMainCRTStartup(HINSTANCE h, DWORD r, LPVOID p) { return DllMainCRTStartup(h, r, p); }

#ifdef __i386__
// The i686 SEH backend reads the static TLS vector from FS:0x2c.
// Both __chkstk and compiler-rt's i386 __alloca probe and allocate EAX
// bytes. The GNU probe-only ___chkstk_ms uses a different calling convention.
__asm__(".globl __tls_array\n.set __tls_array,44\n");
__asm__(".globl __chkstk\n__chkstk:\njmp __alloca\n");
// COFF floating-point marker. Division goes to LLVM compiler-rt.
int _fltused = 0x9875;
long long __stdcall win_div(long long, long long) __asm__("__alldiv");
long long __stdcall win_div(long long a, long long b) { return a / b; }
unsigned long long __stdcall win_udiv(unsigned long long, unsigned long long) __asm__("__aulldiv");
unsigned long long __stdcall win_udiv(unsigned long long a, unsigned long long b) { return a / b; }
#endif
