import ctypes
import os
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

WM_CLOSE = 0x0010
SETTLE_SECONDS = 4.0        # jeda sebelum mencatat jendela baru
CLOSE_TIMEOUT = 30.0        # batas menunggu satu jendela benar-benar tertutup
POLL = 0.25

user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

# jendela yang dibuka tiap profil, hanya bertahan selama widget berjalan.
# nama profil -> list of (hwnd, judul)
_tracked: dict[str, list[tuple[int, str]]] = {}


def _enum() -> dict[int, tuple[int, str]]:
    """hwnd -> (pid, judul) untuk semua jendela top-level yang terlihat."""
    hasil: dict[int, tuple[int, str]] = {}

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        panjang = user32.GetWindowTextLengthW(hwnd)
        if panjang <= 0:
            return True
        buf = ctypes.create_unicode_buffer(panjang + 1)
        user32.GetWindowTextW(hwnd, buf, panjang + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        hasil[hwnd] = (pid.value, buf.value)
        return True

    # referensi callback harus hidup selama EnumWindows berjalan
    proc = WNDENUMPROC(cb)
    user32.EnumWindows(proc, 0)
    return hasil


def snapshot() -> set[int]:
    """Handle jendela yang ada saat ini. Panggil sebelum profil dijalankan."""
    return set(_enum())


def capture(profile_name: str, before: set[int]) -> int:
    """Catat jendela baru sebagai milik profil. Panggil setelah profil selesai.

    Menunggu SETTLE_SECONDS lebih dulu agar aplikasi yang lambat sempat muncul.
    Mengembalikan jumlah jendela yang tercatat.
    """
    time.sleep(SETTLE_SECONDS)

    sendiri = os.getpid()
    baru = [
        (hwnd, judul)
        for hwnd, (pid, judul) in _enum().items()
        if hwnd not in before and pid != sendiri
    ]

    if baru:
        # gabungkan dengan catatan sebelumnya, buang duplikat
        lama = _tracked.get(profile_name, [])
        sudah = {h for h, _ in lama}
        _tracked[profile_name] = lama + [(h, j) for h, j in baru if h not in sudah]

    return len(baru)


def tracked(profile_name: str) -> list[tuple[int, str]]:
    """Jendela yang masih hidup untuk profil ini."""
    hidup = [(h, j) for h, j in _tracked.get(profile_name, []) if user32.IsWindow(h)]
    if hidup:
        _tracked[profile_name] = hidup
    else:
        _tracked.pop(profile_name, None)
    return hidup


def tracked_profiles() -> list[tuple[str, int]]:
    """(nama profil, jumlah jendela) untuk semua profil yang punya jendela hidup."""
    hasil = []
    for nama in list(_tracked):
        n = len(tracked(nama))
        if n:
            hasil.append((nama, n))
    return hasil


def forget(profile_name: str) -> None:
    _tracked.pop(profile_name, None)


def close_profile(profile_name: str, on_event=None) -> tuple[int, list[str]]:
    """Tutup jendela profil satu per satu, menunggu tiap jendela benar-benar hilang.

    Memakai WM_CLOSE — penutupan halus, sama seperti mengklik tombol X, sehingga
    dialog "simpan perubahan?" tetap muncul dan pengguna bisa menjawabnya.

    Mengembalikan (jumlah_tertutup, daftar_judul_yang_gagal).
    """
    daftar = tracked(profile_name)
    tertutup = 0
    gagal: list[str] = []

    for hwnd, judul in daftar:
        if not user32.IsWindow(hwnd):
            tertutup += 1                   # sudah ditutup pengguna sendiri
            continue

        if on_event:
            on_event(judul)

        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)

        batas = time.monotonic() + CLOSE_TIMEOUT
        while time.monotonic() < batas:
            if not user32.IsWindow(hwnd):
                break
            time.sleep(POLL)

        if user32.IsWindow(hwnd):
            gagal.append(judul)             # dibatalkan pengguna atau tidak merespons
        else:
            tertutup += 1

    tracked(profile_name)                   # bersihkan catatan yang sudah mati
    return tertutup, gagal