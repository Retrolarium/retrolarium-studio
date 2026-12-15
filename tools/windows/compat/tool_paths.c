// The MinGW narrow startup and fopen use the system ANSI code page. Keep
// assembler arguments in UTF-8 and use the wide CRT for filesystem calls.
#include <windows.h>

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

static wchar_t* wide_path(const char* text) {
    const int size = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text, -1, NULL, 0);
    if (!size) {
        errno = EINVAL;
        return NULL;
    }
    wchar_t* result = malloc(size * sizeof(wchar_t));
    if (result && !MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text, -1, result, size)) {
        free(result);
        errno = EINVAL;
        return NULL;
    }
    return result;
}

FILE* rl_fopen(const char* path, const char* mode) {
    wchar_t* filename = wide_path(path);
    if (!filename) return NULL;
    wchar_t* access = wide_path(mode);
    FILE* file = access ? _wfopen(filename, access) : NULL;
    free(access);
    free(filename);
    return file;
}

int rl_remove(const char* path) {
    wchar_t* filename = wide_path(path);
    if (!filename) return -1;
    const int result = _wremove(filename);
    free(filename);
    return result;
}

int rl_tool_main(int argc, char** argv);

int wmain(int argc, wchar_t** args) {
    // Both tools modify argv in place. Keep each argument alive until exit.
    char** argv = calloc(argc + 1, sizeof(char*));
    if (!argv) return EXIT_FAILURE;
    int i;
    for (i = 0; i < argc; ++i) {
        const int size = WideCharToMultiByte(CP_UTF8, 0, args[i], -1, NULL, 0, NULL, NULL);
        if (!size || !(argv[i] = malloc(size)) ||
            !WideCharToMultiByte(CP_UTF8, 0, args[i], -1, argv[i], size, NULL, NULL)) {
            return EXIT_FAILURE;
        }
    }
    return rl_tool_main(argc, argv);
}
