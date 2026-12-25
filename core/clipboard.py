import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.restype = wintypes.LPVOID

# Format terdaftar yang memberi tahu Windows agar isi clipboard tidak masuk
# riwayat (Win+V) maupun sinkronisasi cloud. Tanpa ini, password yang disalin
# bisa tertinggal di riwayat clipboard.
_EXCLUDE_FORMATS = (
    "ExcludeClipboardContentFromMonitorProcessing",
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
)


def _alloc(data: bytes) -> int:
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        raise OSError("GlobalAlloc gagal")
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    kernel32.GlobalUnlock(h)
    return h


def copy_private(teks: str) -> tuple[bool, str]:
    """Salin ke clipboard tanpa masuk riwayat dan tanpa sinkronisasi cloud."""
    if not user32.OpenClipboard(None):
        return False, "clipboard sedang dipakai aplikasi lain"

    try:
        user32.EmptyClipboard()

        isi = teks.encode("utf-16-le") + b"\x00\x00"
        user32.SetClipboardData(CF_UNICODETEXT, _alloc(isi))

        # nilai DWORD 0 = jangan simpan, jangan unggah
        nol = (0).to_bytes(4, "little")
        for nama in _EXCLUDE_FORMATS:
            fmt = user32.RegisterClipboardFormatW(nama)
            if fmt:
                user32.SetClipboardData(fmt, _alloc(nol))

        return True, "disalin"
    except OSError as e:
        return False, str(e)
    finally:
        user32.CloseClipboard()


def current_text() -> str:
    """Isi clipboard saat ini sebagai teks, atau string kosong."""
    if not user32.OpenClipboard(None):
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    except OSError:
        return ""
    finally:
        user32.CloseClipboard()


def clear_if_matches(teks: str) -> bool:
    """Kosongkan clipboard hanya kalau isinya masih sama.

    Penting: kalau pengguna sudah menyalin hal lain, jangan diganggu.
    """
    if current_text() != teks:
        return False
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        return True
    finally:
        user32.CloseClipboard()