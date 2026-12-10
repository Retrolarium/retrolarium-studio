#include <sys/utime.h>
int __cdecl utime(const char* filename, struct utimbuf* times) {
#ifdef _USE_32BIT_TIME_T
    _Static_assert(sizeof(time_t) == sizeof(__time32_t), "time_t ABI mismatch");
    if (!times) return _utime32(filename, 0);
    struct __utimbuf32 value = {times->actime, times->modtime};
    return _utime32(filename, &value);
#else
    _Static_assert(sizeof(time_t) == sizeof(__time64_t), "time_t ABI mismatch");
    if (!times) return _utime64(filename, 0);
    struct __utimbuf64 value = {times->actime, times->modtime};
    return _utime64(filename, &value);
#endif
}
