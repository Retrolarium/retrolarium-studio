// The MinGW narrow startup and fopen use the system ANSI code page. Keep
// assembler arguments in UTF-8 and use the wide CRT for filesystem calls.
#include <windows.h>
#ifdef RL_TOOL_WIN32_ARGV
#include <shellapi.h>
#endif

#include <direct.h>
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

// capacity is in bytes, including the terminator. A null destination asks
// the CRT for an allocated buffer of at least the requested size.
static char* utf8(const wchar_t* text, char* buffer, int capacity) {
    const int size = WideCharToMultiByte(CP_UTF8, 0, text, -1, NULL, 0, NULL, NULL);
    if (!size) {
        errno = EINVAL;
        return NULL;
    }
    if (buffer && size > capacity) {
        errno = ERANGE;
        return NULL;
    }
    char* result = buffer ? buffer : malloc(size > capacity ? size : capacity);
    if (!result) return NULL;
    if (!WideCharToMultiByte(CP_UTF8, 0, text, -1, result, size, NULL, NULL)) {
        if (!buffer) free(result);
        errno = EINVAL;
        return NULL;
    }
    return result;
}

char* rl_getdcwd(int drive, char* buffer, int capacity) {
    if (capacity < 0 || (buffer && !capacity)) {
        errno = EINVAL;
        return NULL;
    }
    // FExpand reuses a static buffer and ignores the CRT return value.
    if (buffer) buffer[0] = '\0';
    wchar_t* directory = _wgetdcwd(drive, NULL, 0);
    if (!directory) return NULL;
    char* result = utf8(directory, buffer, capacity);
    free(directory);
    return result;
}

// ASL retains the locale while it looks up AS_MSGPATH and PATH. Neither
// tool changes its environment, so keep one UTF-8 copy per variable until exit.
char* rl_getenv(const char* name) {
    struct entry {
        wchar_t* key;
        char* value;
        struct entry* next;
    };
    static struct entry* cache;
    wchar_t* key = wide_path(name);
    if (!key) return NULL;
    struct entry* item;
    for (item = cache; item; item = item->next) {
        if (!_wcsicmp(item->key, key)) {
            free(key);
            return item->value;
        }
    }
    const wchar_t* value = _wgetenv(key);
    item = value ? malloc(sizeof(*item)) : NULL;
    if (!item || !(item->value = utf8(value, NULL, 0))) {
        free(key);
        free(item);
        return NULL;
    }
    item->key = key;
    item->next = cache;
    cache = item;
    return item->value;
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

#ifdef RL_TOOL_WIN32_ARGV
// The compact SDK provides only a narrow startup object. Read the original
// wide arguments before doing the same UTF-8 conversion as wmain.
int main(void) {
    int argc;
    wchar_t** args = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!args) return EXIT_FAILURE;
#else
int wmain(int argc, wchar_t** args) {
#endif
    // Both tools modify argv in place. Keep each argument alive until exit.
    char** argv = calloc(argc + 1, sizeof(char*));
    if (!argv) return EXIT_FAILURE;
    int i;
    for (i = 0; i < argc; ++i) {
        argv[i] = utf8(args[i], NULL, 0);
        if (!argv[i]) return EXIT_FAILURE;
    }
#ifdef RL_TOOL_WIN32_ARGV
    LocalFree(args);
#endif
    return rl_tool_main(argc, argv);
}
