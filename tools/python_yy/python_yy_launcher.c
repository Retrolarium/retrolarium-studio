#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>
int wmain(int argc, wchar_t** argv) {
    if (argc != 4) return 2;
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    wchar_t command[32768];
    if (_snwprintf_s(command, 32768, _TRUNCATE, L"\"%s\" -I -S \"%s\" \"%s\"", argv[1], argv[2], argv[3]) < 0) return 3;
    STARTUPINFOW start = {0};
    PROCESS_INFORMATION child = {0};
    start.cb = sizeof(start);
    if (!CreateProcessW(argv[1], command, NULL, NULL, TRUE, 0, NULL, NULL, &start, &child)) {
        printf("create_process_error=%lu\n", GetLastError());
        return 4;
    }
    DWORD wait = WaitForSingleObject(child.hProcess, 120000);
    DWORD code = 0;
    if (wait != WAIT_OBJECT_0) {
        TerminateProcess(child.hProcess, 124);
        WaitForSingleObject(child.hProcess, 5000);
        code = 124;
    } else {
        GetExitCodeProcess(child.hProcess, &code);
    }
    CloseHandle(child.hThread);
    CloseHandle(child.hProcess);
    printf("python_exit=0x%08lx\n", code);
    return (int)code;
}
