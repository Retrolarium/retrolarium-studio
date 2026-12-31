#pragma once
// Win32 declarations missing in the pinned MinGW-w64 headers. Keep this
// overlay private to YY, after the SDK and C++ standard library headers.
// Layouts and flag values checked against windows-sys 0.61.2 and fileapi.h.
#include <devpropdef.h>
#include <new>
#include <utility>
#include <stddef.h>
#include <windns.h>
#include <winevt.h>
typedef EVT_HANDLE* PEVT_HANDLE;
typedef int MIB_IF_ENTRY_LEVEL;
#define __in
#define UFIELD_OFFSET(t, f) __builtin_offsetof(t, f)
#ifdef __i386__
#define CONTEXT_XSTATE 0x10040
#define CONTEXT_EXCEPTION_ACTIVE 0x08000000
#define CONTEXT_SERVICE_ACTIVE 0x10000000
#define CONTEXT_EXCEPTION_REQUEST 0x40000000
#define CONTEXT_EXCEPTION_REPORTING 0x80000000
#endif
#define DWM_E_COMPOSITIONDISABLED ((HRESULT)0x80263001)
#define E_STRING_NOT_NULL_TERMINATED ((HRESULT)0x80000017)
#define DEVICE_NOTIFY_CALLBACK 2
typedef struct {
    DWORD(CALLBACK* Callback)(void*, DWORD, void*);
    void* Context;
} DEVICE_NOTIFY_SUBSCRIBE_PARAMETERS;
#define SPCRP_LOWERFILTERS 18
#define SPCRP_UPPERFILTERS 17
#define NDF_E_BAD_PARAM ((HRESULT)0x8008f905)
#define NCRYPT_NAMED_DESCRIPTOR_FLAG 1
#define NCRYPT_PROTECTION_INFO_TYPE_DESCRIPTOR_STRING 1
#define NCRYPT_UNPROTECT_NO_DECRYPT 1

typedef struct _DSREG_JOIN_INFO* PDSREG_JOIN_INFO;
typedef CREATEFILE2_EXTENDED_PARAMETERS CREATEFILE3_EXTENDED_PARAMETERS, *LPCREATEFILE3_EXTENDED_PARAMETERS;
typedef struct {
    CHAR MaxSa[32];
    DWORD Data[8];
} DNS_ADDR;
typedef struct _DnsAddrArray {
    DWORD MaxCount, AddrCount, Tag;
    WORD Family, WordReserved;
    DWORD Flags, MatchFlag, Reserved1, Reserved2;
    DNS_ADDR AddrArray[1];
} DNS_ADDR_ARRAY, *PDNS_ADDR_ARRAY;
typedef struct {
    DWORD Version;
    PCWSTR QueryName;
    WORD QueryType;
    ULONG64 QueryOptions;
    PDNS_ADDR_ARRAY pDnsServerList;
    ULONG InterfaceIndex;
    PDNS_QUERY_COMPLETION_ROUTINE pQueryCompletionCallback;
    void* pQueryContext;
} DNS_QUERY_REQUEST, *PDNS_QUERY_REQUEST;
typedef struct _DNS_QUERY_CANCEL {
    BYTE Reserved[32];
} DNS_QUERY_CANCEL, *PDNS_QUERY_CANCEL;
#define _CRTALLOCATOR
#define _VCRT_ALLOCATOR
#define __analysis_noreturn __attribute__((noreturn))
#define _NODISCARD
#define __CRTDECL __cdecl
#define _Interlocked_operand_
#define __out_data_source(...)
#define __out
#define min(a, b) (((a) < (b)) ? (a) : (b))
#define max(a, b) (((a) > (b)) ? (a) : (b))
#define _Out_writes_bytes_opt_(...)
#define _Post_ptr_invalid_
#define _Pre_maybenull_
#define _Post_invalid_
#define __callback

static_assert(sizeof(DNS_ADDR) == 64 && offsetof(DNS_ADDR_ARRAY, AddrArray) == 32);
static_assert(sizeof(DNS_QUERY_CANCEL) == 32);
static_assert(offsetof(DNS_QUERY_REQUEST, QueryOptions) == (sizeof(void*) == 4 ? 16 : 24));
static_assert(sizeof(DNS_QUERY_REQUEST) == (sizeof(void*) == 4 ? 40 : 64));
static_assert(sizeof(DEVICE_NOTIFY_SUBSCRIBE_PARAMETERS) == 2 * sizeof(void*));
static_assert(sizeof(CREATEFILE3_EXTENDED_PARAMETERS) == (sizeof(void*) == 4 ? 24 : 32));
