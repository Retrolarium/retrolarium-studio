// The PE loader reads this before main(), when imported DLLs are resolved.
// GNU ld emits the load-config directory for the _load_config_used symbol.
// Only standalone static MinGW/LLVM installers supply it; shared host
// Qt builds need their Qt DLLs and retain the CRT's own configuration.
#include <cstddef>
#include <cstdint>

namespace {
struct LoadConfig {
    std::uint32_t size;
    std::uint32_t timeDateStamp;
    std::uint16_t majorVersion;
    std::uint16_t minorVersion;
    std::uint32_t globalFlagsClear;
    std::uint32_t globalFlagsSet;
    std::uint32_t criticalSectionDefaultTimeout;
    std::uintptr_t deCommitFreeBlockThreshold;
    std::uintptr_t deCommitTotalFreeThreshold;
    std::uintptr_t lockPrefixTable;
    std::uintptr_t maximumAllocationSize;
    std::uintptr_t virtualMemoryThreshold;
#if UINTPTR_MAX == UINT64_MAX
    std::uintptr_t processAffinityMask;
    std::uint32_t processHeapFlags;
#else
    std::uint32_t processHeapFlags;
    std::uintptr_t processAffinityMask;
#endif
    std::uint16_t csdVersion;
    std::uint16_t dependentLoadFlags;
    std::uintptr_t editList;
    std::uintptr_t securityCookie;
    std::uintptr_t seHandlerTable;
    std::uintptr_t seHandlerCount;
    // Keep the directory through CodeIntegrity. A 112-byte legacy prefix
    // carries the flag at offset 78 but Windows can ignore that flag: the
    // live DLL-shadowing regression checks the emitted image, not just bytes.
    std::uintptr_t guardCfCheckFunctionPointer;
    std::uintptr_t guardCfDispatchFunctionPointer;
    std::uintptr_t guardCfFunctionTable;
    std::uintptr_t guardCfFunctionCount;
    std::uint32_t guardFlags;
    std::uint16_t codeIntegrityFlags;
    std::uint16_t codeIntegrityCatalog;
    std::uint32_t codeIntegrityCatalogOffset;
    std::uint32_t codeIntegrityReserved;
};
static_assert(sizeof(LoadConfig) == (sizeof(void*) == 8 ? 160 : 104));
static_assert(offsetof(LoadConfig, dependentLoadFlags) == (sizeof(void*) == 8 ? 78 : 54));

constexpr LoadConfig config() {
    LoadConfig value{};
    value.size = sizeof(value);
    value.dependentLoadFlags = 0x800;  // LOAD_LIBRARY_SEARCH_SYSTEM32
    return value;
}
}  // namespace

extern "C" {
extern const LoadConfig _load_config_used = config();
}
