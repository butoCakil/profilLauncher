import argparse
import ctypes
import signal
import sys
from ctypes import wintypes

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from core.config import get_profile, load_config
from core.paths import migrate_legacy_data
from core.runner import run_profile
from ui.widget import FloatingWidget

ERROR_ALREADY_EXISTS = 183
# 'Local\' = lingkup sesi login, cocok untuk aplikasi per-pengguna.
# GUID-nya sama dengan AppId di installer.iss agar mudah ditelusuri.
MUTEX_NAME = r"Local\ProfileLauncher_8F3A1C42-6B7D-4E9A-9C05-2D8E7F1B4A63"

# handle disimpan di lingkup modul: mutex harus tetap hidup selama proses berjalan
_mutex_handle = None


def acquire_single_instance() -> bool:
    """False kalau sudah ada instance widget yang berjalan."""
    global _mutex_handle

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE

    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return True                     # gagal membuat mutex: jangan halangi aplikasi

    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False

    _mutex_handle = handle
    return True


def run_profile_only(app: QApplication, name: str) -> int:
    """Jalankan satu profil tanpa membuka widget, lalu keluar."""
    cfg = load_config()
    profile = get_profile(cfg, name)

    if profile is None:
        tersedia = ", ".join(p.get("name", "?") for p in cfg.get("profiles", [])) or "(kosong)"
        QMessageBox.warning(
            None, "Profil tidak ditemukan",
            f"Profil '{name}' tidak ada.\n\nProfil tersedia: {tersedia}",
        )
        return 1

    results = run_profile(profile)
    failed = [r for r in results if not r["ok"]]

    if failed:
        rincian = "\n".join(f"• {r['target']}\n   {r['message']}" for r in failed)
        QMessageBox.warning(
            None, f"Profil {name}",
            f"{len(failed)} dari {len(results)} item gagal:\n\n{rincian}",
        )
        return 2

    # sukses: keluar diam-diam. Aplikasi yang terbuka sudah jadi buktinya,
    # dan notifikasi tray tidak andal muncul di Windows 11.
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Profile Launcher")
    parser.add_argument("--profile", "-p", help="jalankan profil lalu keluar, tanpa widget")
    ns = parser.parse_args()

    # pindahkan data dari lokasi lama sebelum apa pun membacanya
    migrate_legacy_data()

    app = QApplication(sys.argv)

    # Mode profil sengaja TIDAK dibatasi single instance: shortcut Desktop
    # harus tetap bisa dipakai meski widget sedang berjalan.
    if ns.profile:
        return run_profile_only(app, ns.profile)

    if not acquire_single_instance():
        return 0                        # widget sudah berjalan, keluar diam-diam

    app.setQuitOnLastWindowClosed(True)

    # Qt event loop memblokir penanganan sinyal Python; timer kosong ini
    # memberi interpreter kesempatan memproses Ctrl+C tiap 200 ms.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    sigint_timer = QTimer()
    sigint_timer.start(200)
    sigint_timer.timeout.connect(lambda: None)

    widget = FloatingWidget()
    widget.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())