import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

# Tanda tangan WAJIB diset. Tanpa argtypes, ctypes mengirim handle 64-bit
# sebagai int 32-bit; handle terpotong dan SetClipboardData menerima sampah.
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalFree.restype = wintypes.HGLOBAL

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
user32.RegisterClipboardFormatW.restype = wintypes.UINT

# Format terdaftar yang memberi tahu Windows agar isi clipboard tidak masuk
# riwayat (Win+V) maupun sinkronisasi cloud. Tanpa ini, password yang disalin
# bisa tertinggal di riwayat clipboard.
_EXCLUDE_FORMATS = (
    "ExcludeClipboardContentFromMonitorProcessing",
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
)


def _open(percobaan: int = 10, jeda: float = 0.05) -> bool:
    """Clipboard sering dikunci sesaat oleh aplikasi lain, jadi dicoba beberapa kali."""
    for _ in range(percobaan):
        if user32.OpenClipboard(None):
            return True
        time.sleep(jeda)
    return False


def _alloc(data: bytes):
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        raise OSError("GlobalAlloc gagal")
    p = kernel32.GlobalLock(h)
    if not p:
        kernel32.GlobalFree(h)
        raise OSError("GlobalLock gagal")
    ctypes.memmove(p, data, len(data))
    kernel32.GlobalUnlock(h)
    return h


def _set(fmt: int, data: bytes) -> None:
    h = _alloc(data)
    if not user32.SetClipboardData(fmt, h):
        # gagal: kepemilikan memori masih di kita, jadi harus dibebaskan sendiri
        kernel32.GlobalFree(h)
        raise OSError(f"SetClipboardData gagal (format {fmt})")


def copy_private(teks: str) -> tuple[bool, str]:
    """Salin ke clipboard tanpa masuk riwayat dan tanpa sinkronisasi cloud."""
    if not _open():
        return False, "clipboard sedang dipakai aplikasi lain"

    try:
        user32.EmptyClipboard()
        _set(CF_UNICODETEXT, teks.encode("utf-16-le") + b"\x00\x00")

        nol = (0).to_bytes(4, "little")     # DWORD 0 = jangan simpan, jangan unggah
        for nama in _EXCLUDE_FORMATS:
            fmt = user32.RegisterClipboardFormatW(nama)
            if not fmt:
                continue
            try:
                _set(fmt, nol)
            except OSError:
                pass        # gagal mengecualikan riwayat bukan alasan membatalkan salinan
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    finally:
        user32.CloseClipboard()

    # verifikasi: baca kembali, jangan melapor berhasil tanpa bukti
    if current_text() != teks:
        return False, "isi clipboard tidak cocok setelah disalin"
    return True, "disalin"


def current_text() -> str:
    """Isi clipboard saat ini sebagai teks, atau string kosong."""
    if not _open():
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
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def clear_if_matches(teks: str) -> bool:
    """Kosongkan clipboard hanya kalau isinya masih sama.

    Penting: kalau pengguna sudah menyalin hal lain, jangan diganggu.
    """
    if current_text() != teks:
        return False
    if not _open():
        return False
    try:
        user32.EmptyClipboard()
        return True
    finally:
        user32.CloseClipboard()
