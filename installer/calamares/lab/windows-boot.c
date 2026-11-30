/* SPDX-License-Identifier: GPL-3.0-or-later */

#include <efi.h>
#include <efilib.h>

enum { HEADER_SIZE = 4, HD_SIZE = 42, PATH_LIMIT = 4096 };

static UINT16 read16(CONST UINT8 *p)
{
    return (UINT16)(p[0] | ((UINT16)p[1] << 8));
}

static CONST UINT8 *gpt_path(CONST UINT8 *path, UINTN length, UINTN *next)
{
    for (UINTN offset = 0; offset + HEADER_SIZE <= length;) {
        CONST UINT8 *node = path + offset;
        UINT16 size = read16(node + 2);
        if (size < HEADER_SIZE || size > length - offset || node[0] == 0x7f)
            return NULL;
        if (node[0] == 4 && node[1] == 1) {
            if (size != HD_SIZE || node[40] != 2 || node[41] != 2)
                return NULL;
            *next = offset + size;
            return node;
        }
        offset += size;
    }
    return NULL;
}

static BOOLEAN microsoft_loader(CONST UINT8 *path, UINTN length)
{
    static CONST CHAR16 loader[] = L"\\efi\\microsoft\\boot\\bootmgfw.efi";
    UINTN size = HEADER_SIZE + sizeof(loader);
    if (length != size + HEADER_SIZE || path[0] != 4 || path[1] != 4
        || read16(path + 2) != size || path[size] != 0x7f || path[size + 1] != 0xff
        || read16(path + size + 2) != HEADER_SIZE)
        return FALSE;

    for (UINTN i = 0; i < sizeof(loader) / sizeof(loader[0]); ++i) {
        UINT16 value = read16(path + HEADER_SIZE + i * 2);
        if (value >= 'A' && value <= 'Z')
            value += 'a' - 'A';
        if (value != loader[i])
            return FALSE;
    }
    return TRUE;
}

static BOOLEAN matches_windows(CONST UINT8 *data, UINTN size, CONST UINT8 *esp)
{
    static CONST UINT8 windows_data[] = "WINDOWS";
    if (size < 8 || !(data[0] & 1))
        return FALSE;
    UINT16 path_length = read16(data + 4);
    for (UINTN i = 6; i + 2 <= size; i += 2) {
        if (read16(data + i) != 0)
            continue;
        UINTN remaining = size - i - 2;
        if (!path_length || path_length > remaining || remaining - path_length < sizeof(windows_data))
            return FALSE;
        CONST UINT8 *path = data + i + 2;
        if (CompareMem(path + path_length, windows_data, sizeof(windows_data)) != 0)
            return FALSE;
        UINTN next = 0;
        CONST UINT8 *part = gpt_path(path, path_length, &next);
        return part && CompareMem(part + HEADER_SIZE, esp + HEADER_SIZE, HD_SIZE - HEADER_SIZE) == 0
            && microsoft_loader(path + next, path_length - next);
    }
    return FALSE;
}

static EFI_STATUS windows_option(CONST UINT8 *esp, UINT16 *selected)
{
    static CONST CHAR16 hex[] = L"0123456789ABCDEF";
    UINT16 order[256];
    UINTN size = sizeof(order);
    EFI_STATUS status = uefi_call_wrapper(RT->GetVariable, 5, L"BootOrder", &EfiGlobalVariable,
                                          NULL, &size, order);
    if (EFI_ERROR(status) || size % sizeof(order[0]) != 0)
        return EFI_NOT_FOUND;

    for (UINTN i = 0; i < size / sizeof(order[0]); ++i) {
        CHAR16 name[] = L"Boot0000";
        UINT16 number = order[i];
        for (UINTN digit = 0; digit < 4; ++digit)
            name[7 - digit] = hex[(number >> (4 * digit)) & 0xf];
        UINT8 option[PATH_LIMIT];
        UINTN option_size = sizeof(option);
        status = uefi_call_wrapper(RT->GetVariable, 5, name, &EfiGlobalVariable,
                                   NULL, &option_size, option);
        if (!EFI_ERROR(status) && matches_windows(option, option_size, esp)) {
            *selected = number;
            return EFI_SUCCESS;
        }
    }
    return EFI_NOT_FOUND;
}

EFI_STATUS efi_main(EFI_HANDLE handle, EFI_SYSTEM_TABLE *table)
{
    InitializeLib(handle, table);
    EFI_LOADED_IMAGE *image = NULL;
    EFI_STATUS status = uefi_call_wrapper(BS->HandleProtocol, 3, handle, &LoadedImageProtocol,
                                          (VOID **)&image);
    if (EFI_ERROR(status) || !image || !image->DeviceHandle)
        return EFI_NOT_FOUND;
    EFI_DEVICE_PATH *device = DevicePathFromHandle(image->DeviceHandle);
    UINTN next = 0;
    CONST UINT8 *esp = device ? gpt_path((CONST UINT8 *)device, DevicePathSize(device), &next) : NULL;
    UINT16 target;
    if (!esp || EFI_ERROR(windows_option(esp, &target))) {
        Print(L"Windows Boot Manager was not found on this startup partition.\r\n");
        return EFI_NOT_FOUND;
    }

    UINT16 pending;
    UINTN size = sizeof(pending);
    status = uefi_call_wrapper(RT->GetVariable, 5, L"BootNext", &EfiGlobalVariable,
                               NULL, &size, &pending);
    BOOLEAN set = status == EFI_NOT_FOUND;
    if (!set && (EFI_ERROR(status) || size != sizeof(pending) || pending != target)) {
        Print(L"A different startup is already scheduled.\r\n");
        return EFI_ACCESS_DENIED;
    }
    if (set) {
        status = uefi_call_wrapper(RT->SetVariable, 5, L"BootNext", &EfiGlobalVariable,
                                   EFI_VARIABLE_NON_VOLATILE | EFI_VARIABLE_BOOTSERVICE_ACCESS
                                       | EFI_VARIABLE_RUNTIME_ACCESS, sizeof(target), &target);
        if (EFI_ERROR(status))
            return status;
    }
    uefi_call_wrapper(RT->ResetSystem, 4, EfiResetCold, EFI_SUCCESS, 0, NULL);
    if (set)
        uefi_call_wrapper(RT->SetVariable, 5, L"BootNext", &EfiGlobalVariable, 0, 0, NULL);
    return EFI_DEVICE_ERROR;
}
