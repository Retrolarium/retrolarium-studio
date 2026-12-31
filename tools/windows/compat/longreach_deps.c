#include <ffi.h>
#include <openssl/ssl.h>
#include <sqlite3.h>
#include <sys/types.h>
#include <time.h>

_Static_assert(sizeof(off_t) == 8, "64-bit file offsets required");
_Static_assert(sizeof(time_t) == sizeof(void*), "Unexpected time ABI");

int main(void) {
    ffi_cif cif;
    return ffi_prep_cif(&cif, FFI_DEFAULT_ABI, 0, &ffi_type_void, 0) != FFI_OK ||
           sqlite3_libversion_number() != SQLITE_VERSION_NUMBER || !OPENSSL_init_ssl(0, 0) || !TLS_client_method();
}
