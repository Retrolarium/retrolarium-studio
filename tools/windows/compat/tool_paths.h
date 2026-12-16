// Included only in the Windows builds of the legacy C tools.
#pragma once

#include <direct.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>

char* rl_getdcwd(int drive, char* buffer, int capacity);
char* rl_getenv(const char* name);
FILE* rl_fopen(const char* path, const char* mode);
int rl_remove(const char* path);

#define _getdcwd rl_getdcwd
#define _getcwd(buffer, capacity) rl_getdcwd(0, buffer, capacity)
#define getcwd(buffer, capacity) rl_getdcwd(0, buffer, capacity)
#define getenv rl_getenv
#define fopen rl_fopen
#define remove rl_remove
#define unlink rl_remove
#define main rl_tool_main
