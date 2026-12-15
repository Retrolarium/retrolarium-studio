// Included only in the Windows builds of the legacy C tools.
#pragma once

#include <io.h>
#include <stdio.h>

FILE* rl_fopen(const char* path, const char* mode);
int rl_remove(const char* path);

#define fopen rl_fopen
#define remove rl_remove
#define unlink rl_remove
#define main rl_tool_main
