import ctypes
import os
import subprocess
import time
from pathlib import Path
from .scanner import load_known_appids

DETACHED_PROCESS = 0x00000008
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NEW_PROCESS_GROUP = 0x00000200

_QUIET = {
    "stdin": subprocess.DEVNULL,
    "stdout": subprocess.DEVNULL,
    "stderr": subprocess.DEVNULL,
}


def _run_exe(target: str, args: str, cwd: str | None, console: bool) -> None:
    cmdline = f'"{target}"' + (f" {args}" if args else "")
    if console:
        # aplikasi console (powershell, cmd): beri jendela console sendiri
        subprocess.Popen(
            cmdline,
            cwd=cwd or None,
            close_fds=True,
            creationflags=CREATE_NEW_CONSOLE | CREATE_NEW_PROCESS_GROUP,
        )
    else:
        # aplikasi GUI: buang stdout/stderr supaya log-nya tidak bocor ke launcher
        subprocess.Popen(
            cmdline,
            cwd=cwd or None,
            close_fds=True,
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
            **_QUIET,
        )


def _run_exe_admin(target: str, args: str, cwd: str | None) -> None:
    # ShellExecuteW dengan verb "runas" -> memicu prompt UAC
    rc = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", target, args or None, cwd or None, 1
    )
    if rc <= 32:
        raise OSError(f"ShellExecuteW gagal (kode {rc})")


def _run_appid(appid: str) -> None:
    # Berlaku untuk UWP/Store, ProgID, maupun AppID auto-generated.
    # Catatan: cara ini TIDAK mendukung argumen maupun working directory.
    subprocess.Popen(
        ["explorer.exe", f"shell:AppsFolder\\{appid}"],
        close_fds=True,
        creationflags=DETACHED_PROCESS,
        **_QUIET,
    )


def run_item(item: dict, known_appids: set[str] | None = None) -> tuple[bool, str]:
    itype = item.get("type", "exe")
    target = item.get("target", "")
    args = item.get("args", "")
    cwd = item.get("cwd", "")

    if not target:
        return False, "target kosong"

    try:
        if itype == "url":
            os.startfile(target)

        elif itype in ("file", "lnk"):
            if not Path(target).exists():
                return False, f"tidak ditemukan: {target}"
            # shortcut mendukung argumen dan folder kerja; file dokumen tidak
            if itype == "lnk" and (args or cwd):
                os.startfile(target, arguments=args, cwd=cwd or None)
            else:
                os.startfile(target)

        elif itype == "appid":
            if args:
                return False, "tipe 'appid' tidak mendukung argumen; pakai tipe 'exe' atau 'lnk'"
            if known_appids is not None and target not in known_appids:
                return False, "AppID tidak terdaftar di sistem (jalankan --scan untuk memperbarui)"
            _run_appid(target)

        elif itype == "exe":
            if not Path(target).exists():
                return False, f"tidak ditemukan: {target}"
            if item.get("admin"):
                _run_exe_admin(target, args, cwd)
            else:
                _run_exe(target, args, cwd, bool(item.get("console", False)))

        else:
            return False, f"tipe tidak dikenal: {itype}"

        return True, "ok"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def run_profile(profile: dict, on_event=None) -> list[dict]:
    """Jalankan semua item berurutan. on_event(dict) dipanggil tiap item."""
    results = []
    items = profile.get("items", [])
    known = load_known_appids()

    for idx, item in enumerate(items):
        ok, msg = run_item(item, known)
        rec = {"index": idx, "target": item.get("target", ""), "ok": ok, "message": msg}
        results.append(rec)
        if on_event:
            on_event(rec)

        delay = float(item.get("delay", 0) or 0)
        if delay > 0 and idx < len(items) - 1:
            time.sleep(delay)

    return results