import ctypes
import json
import time
from ctypes import wintypes

from .paths import data_dir
from .runner import run_item

user32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

VERDICT_PATH = data_dir() / "verified.json"

# catatan hasil uji, diindeks per target agar berlaku lintas profil
_verdicts: dict[str, str] | None = None


def _visible_windows() -> dict[int, str]:
    """Jendela top-level yang terlihat dan punya judul, dipetakan hwnd -> judul."""
    hasil: dict[int, str] = {}

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        panjang = user32.GetWindowTextLengthW(hwnd)
        if panjang <= 0:
            return True
        buf = ctypes.create_unicode_buffer(panjang + 1)
        user32.GetWindowTextW(hwnd, buf, panjang + 1)
        hasil[hwnd] = buf.value
        return True

    # referensi callback harus hidup selama EnumWindows berjalan
    proc = WNDENUMPROC(cb)
    user32.EnumWindows(proc, 0)
    return hasil


# ---------- penyimpanan hasil uji ----------

def _key(item: dict) -> str:
    return f"{item.get('type', '')}|{item.get('target', '').casefold()}"


def _load() -> dict[str, str]:
    global _verdicts
    if _verdicts is None:
        try:
            data = json.loads(VERDICT_PATH.read_text(encoding="utf-8"))
            _verdicts = data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            _verdicts = {}
    return _verdicts


def get_verdict(item: dict) -> str:
    """'ok' | 'warn' | 'gagal' | '' kalau belum pernah diuji."""
    if not item.get("target"):
        return ""
    return _load().get(_key(item), "")


def set_verdict(item: dict, status: str) -> None:
    data = _load()
    data[_key(item)] = status
    try:
        tmp = VERDICT_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(VERDICT_PATH)       # atomic, agar catatan tidak korup
    except OSError:
        pass                            # gagal menyimpan bukan alasan menggagalkan uji


# ---------- verifikasi ----------

def verify_launch(item: dict, known_appids=None,
                  timeout: float = 6.0, poll: float = 0.25) -> tuple[str, str]:
    """Jalankan item lalu periksa apakah muncul jendela baru.

    Mengembalikan ('ok'|'warn'|'gagal', pesan). Hasilnya dicatat ke penyimpanan.

    'warn' adalah heuristik, bukan vonis: aplikasi yang lambat, yang berjalan di tray
    tanpa jendela, atau yang sudah terbuka sebelumnya juga menghasilkan 'warn'.
    """
    sebelum = set(_visible_windows())

    ok, msg = run_item(item, known_appids)
    if not ok:
        set_verdict(item, "gagal")
        return "gagal", msg

    batas = time.monotonic() + timeout
    while time.monotonic() < batas:
        time.sleep(poll)
        sesudah = _visible_windows()
        baru = [judul for hwnd, judul in sesudah.items() if hwnd not in sebelum]
        if baru:
            set_verdict(item, "ok")
            return "ok", f"jendela baru terdeteksi: {baru[0][:60]}"

    set_verdict(item, "warn")
    return "warn", (
        f"tidak ada jendela baru dalam {timeout:.0f} detik.\n\n"
        "Kemungkinan item ini tidak berfungsi — tapi bisa juga aplikasinya lambat, "
        "berjalan di system tray tanpa jendela, atau sudah terbuka sebelumnya."
    )