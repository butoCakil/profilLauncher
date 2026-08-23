import os
import sys
from pathlib import Path

APP_FOLDER = "ProfileLauncher"

# berkas yang dulu disimpan di samping .exe dan perlu dipindahkan
LEGACY_FILES = ("profiles.json", "appid_cache.json")


def program_dir() -> Path:
    """Folder tempat program berada. Read-only di bawah MSIX, jangan ditulisi.

    Saat dibekukan PyInstaller, __file__ menunjuk ke folder ekstraksi sementara,
    jadi yang benar adalah folder tempat .exe berada.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Folder data pengguna. Dibuat kalau belum ada."""
    base = os.environ.get("LOCALAPPDATA")
    folder = Path(base) / APP_FOLDER if base else Path.home() / f".{APP_FOLDER.lower()}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def migrate_legacy_data() -> list[str]:
    """Pindahkan data dari folder program ke folder data. Aman dipanggil berulang."""
    src_dir = program_dir()
    dst_dir = data_dir()

    if src_dir.resolve() == dst_dir.resolve():
        return []

    dipindah = []
    for nama in LEGACY_FILES:
        src = src_dir / nama
        dst = dst_dir / nama
        if not src.exists() or dst.exists():
            continue                    # tidak ada, atau sudah ada yang lebih baru
        try:
            dst.write_bytes(src.read_bytes())
            src.unlink()
            dipindah.append(nama)
        except OSError:
            pass                        # folder program read-only: biarkan saja
    return dipindah