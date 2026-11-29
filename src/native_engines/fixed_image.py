"""Keep a non-relocatable native image's required address free during injection."""
from contextlib import contextmanager
import ctypes
from pathlib import Path


def fixed_image_range(path: str | Path) -> tuple[int, int] | None:
    import pefile
    image = pefile.PE(str(path), fast_load=True)
    try:
        header = image.OPTIONAL_HEADER
        reloc = header.DATA_DIRECTORY[5]
        # IMAGE_FILE_RELOCS_STRIPPED with no relocation table and no
        # IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE is a fixed-image contract.
        if not image.FILE_HEADER.Characteristics & 0x0001 or header.DllCharacteristics & 0x0040:
            return None
        if reloc.VirtualAddress or reloc.Size:
            return None
        base, size = int(header.ImageBase), int(header.SizeOfImage)
        if base <= 0 or size <= 0:
            raise ValueError('Invalid non-relocatable native image range')
        return base, size
    finally:
        image.close()


@contextmanager
def reserve_fixed_image(pid: int, path: str | Path):
    """Reserve before Frida attaches; release before the suspended player resumes.

    No image is executed or changed. Normal ASLR images need no reservation.
    The caller owns the suspended process and kills it if startup fails.
    """
    region = fixed_image_range(path)
    if region is None:
        yield
        return
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
    kernel.VirtualAllocEx.restype = ctypes.c_void_p
    kernel.VirtualFreeEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
    kernel.VirtualFreeEx.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x0408, False, pid)  # QUERY_INFORMATION | VM_OPERATION
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    address = None
    try:
        base, size = region
        address = kernel.VirtualAllocEx(handle, base, size, 0x2000, 0x01)  # RESERVE, NOACCESS
        if address != base:
            raise OSError(ctypes.get_last_error(), 'Cannot reserve the native image address before injection')
        yield
    finally:
        try:
            if address and not kernel.VirtualFreeEx(handle, address, 0, 0x8000):  # RELEASE
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.CloseHandle(handle)
