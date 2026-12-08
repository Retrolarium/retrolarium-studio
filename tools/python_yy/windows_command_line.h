#pragma once

#include <stddef.h>
#include <wchar.h>

static inline int yy_command_char(wchar_t* command, size_t capacity, size_t* length, wchar_t value) {
    if (*length + 1 >= capacity) return 0;
    command[(*length)++] = value;
    command[*length] = L'\0';
    return 1;
}

/* Microsoft argv rules: double backslashes preceding a quote or the end. */
static inline int yy_quote_argument(wchar_t* command, size_t capacity, size_t* length, const wchar_t* argument) {
    if (!yy_command_char(command, capacity, length, L'"')) return 0;
    for (;;) {
        size_t slashes = 0;
        while (*argument == L'\\') {
            ++slashes;
            ++argument;
        }
        size_t count = (*argument == L'"' || *argument == L'\0') ? slashes * 2 : slashes;
        if (*argument == L'"') ++count;
        while (count--)
            if (!yy_command_char(command, capacity, length, L'\\')) return 0;
        if (*argument == L'\0') break;
        if (!yy_command_char(command, capacity, length, *argument++)) return 0;
    }
    return yy_command_char(command, capacity, length, L'"');
}
