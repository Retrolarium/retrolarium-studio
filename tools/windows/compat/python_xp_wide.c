// Private adapters for the wide-character operations used by CPython 3.14.
// XP's msvcrt.dll predates these five entry points.
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <wchar.h>

static int copy_part(wchar_t* dest, size_t size, const wchar_t* src, size_t limit, int append) {
    if (!dest || !size) return errno = EINVAL;
    size_t start = 0;
    if (append)
        while (start < size && dest[start]) ++start;
    if (!src || start == size) {
        dest[0] = 0;
        return errno = EINVAL;
    }
    size_t n = 0;
    while (n < limit && src[n]) {
        if (n == size - start - 1) {
            dest[0] = 0;
            return errno = ERANGE;
        }
        dest[start + n] = src[n];
        ++n;
    }
    dest[start + n] = 0;
    return 0;
}

static int xp_wcscpy_s(wchar_t* dest, size_t size, const wchar_t* src) {
    return copy_part(dest, size, src, SIZE_MAX, 0);
}

static int xp_wcscat_s(wchar_t* dest, size_t size, const wchar_t* src) {
    return copy_part(dest, size, src, SIZE_MAX, 1);
}

static int xp_wcsncpy_s(wchar_t* dest, size_t size, const wchar_t* src, size_t limit) {
    // The console reader and path conversion both pass explicit counts.
    return copy_part(dest, size, src, limit, 0);
}

static wchar_t* xp_wcstok_s(wchar_t* text, const wchar_t* delimiters, wchar_t** state) {
    // Keep tokenizer state in the caller, including across nested parses.
    wchar_t* next = text ? text : *state;
    if (!next) return NULL;
    next += wcsspn(next, delimiters);
    wchar_t* end = next + wcscspn(next, delimiters);
    if (*end) *end++ = 0;
    *state = end;
    return *next ? next : NULL;
}

static int xp__wputenv_s(const wchar_t* key, const wchar_t* value) {
    // getpath clears the launcher variable in both the process and CRT.
    if (!key || !*key || wcschr(key, L'=') || !value) return errno = EINVAL;
    size_t a = wcslen(key), b = wcslen(value);
    const size_t max_chars = SIZE_MAX / sizeof(wchar_t);
    if (a > max_chars - 2 || b > max_chars - 2 - a) return errno = ERANGE;
    wchar_t* pair = malloc((a + b + 2) * sizeof(wchar_t));
    if (!pair) return errno = ENOMEM;
    wmemcpy(pair, key, a);
    pair[a] = L'=';
    wmemcpy(pair + a + 1, value, b + 1);
    int rc = _wputenv(pair);
    int result = rc ? (errno ? errno : EINVAL) : 0;
    free(pair);
    return result;
}

// MinGW declares these functions dllimport. Resolve the COFF slots locally
// without exporting compatibility APIs from python314.dll.
#define XP_SLOT(name) __typeof__(&xp_##name) const slot_##name __asm__("__imp__" #name) = &xp_##name
XP_SLOT(wcscpy_s);
XP_SLOT(wcscat_s);
XP_SLOT(wcsncpy_s);
XP_SLOT(wcstok_s);
XP_SLOT(_wputenv_s);
