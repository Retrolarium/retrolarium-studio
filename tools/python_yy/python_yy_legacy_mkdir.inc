#ifdef MS_WINDOWS
// XP does not recognize the Vista Owner Rights SID. Resolve the effective
// token's default owner and keep a protected DACL. A Creator Owner entry
// gives descendants their own creator's access instead of the parent's SID.
static BOOL
win32_mkdir_legacy_sd(PSECURITY_DESCRIPTOR *descriptor, ULONG *size)
{
    HANDLE token = NULL;
    PTOKEN_OWNER owner = NULL;
    LPWSTR owner_sid = NULL;
    LPWSTR sddl = NULL;
    DWORD needed = 0;
    DWORD error = ERROR_SUCCESS;
    BOOL ok = FALSE;

    if (!OpenThreadToken(GetCurrentThread(), TOKEN_QUERY, TRUE, &token)) {
        error = GetLastError();
        if (error != ERROR_NO_TOKEN ||
            !OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) {
            if (error == ERROR_NO_TOKEN) error = GetLastError();
            goto cleanup;
        }
    }
    if (GetTokenInformation(token, TokenOwner, NULL, 0, &needed) ||
        GetLastError() != ERROR_INSUFFICIENT_BUFFER) {
        error = ERROR_INVALID_DATA;
        goto cleanup;
    }
    owner = (PTOKEN_OWNER)LocalAlloc(LMEM_FIXED, needed);
    if (!owner) {
        error = ERROR_NOT_ENOUGH_MEMORY;
        goto cleanup;
    }
    if (!GetTokenInformation(token, TokenOwner, owner, needed, &needed) ||
        !ConvertSidToStringSidW(owner->Owner, &owner_sid)) {
        error = GetLastError();
        goto cleanup;
    }
    const WCHAR prefix[] = L"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;;FA;;;";
    const WCHAR suffix[] = L")(A;OICIIO;FA;;;CO)";
    size_t count = wcslen(prefix) + wcslen(owner_sid) + wcslen(suffix) + 1;
    sddl = (LPWSTR)LocalAlloc(LMEM_FIXED, count * sizeof(WCHAR));
    if (!sddl) {
        error = ERROR_NOT_ENOUGH_MEMORY;
        goto cleanup;
    }
    if (wcscpy_s(sddl, count, prefix) ||
        wcscat_s(sddl, count, owner_sid) ||
        wcscat_s(sddl, count, suffix)) {
        error = ERROR_INVALID_DATA;
        goto cleanup;
    }
    ok = ConvertStringSecurityDescriptorToSecurityDescriptorW(
        sddl, SDDL_REVISION_1, descriptor, size);
    if (!ok) error = GetLastError();

cleanup:
    if (sddl) LocalFree(sddl);
    if (owner_sid) LocalFree(owner_sid);
    if (owner) LocalFree(owner);
    if (token) CloseHandle(token);
    if (!ok) SetLastError(error);
    return ok;
}
#endif
