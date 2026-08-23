import os
import subprocess
import sys
from pathlib import Path

from .paths import program_dir

CREATE_NO_WINDOW = 0x08000000

_PS_TEMPLATE = r"""
$ErrorActionPreference = 'Stop'
$sh = New-Object -ComObject WScript.Shell
$lnk = $sh.CreateShortcut({lnk_path})
$lnk.TargetPath = {target}
$lnk.Arguments = {args}
$lnk.WorkingDirectory = {workdir}
$lnk.Description = {desc}
$lnk.IconLocation = {icon}
$lnk.Save()
Write-Output 'OK'
"""


def _ps_quote(text: str) -> str:
    """Kutip untuk PowerShell: single-quote, dan gandakan apostrof di dalamnya."""
    return "'" + str(text).replace("'", "''") + "'"


def desktop_dir() -> Path:
    return Path.home() / "Desktop"


def launcher_command() -> tuple[str, str]:
    """(target, argumen-awal) sesuai apakah aplikasi sedang beku atau berjalan dari sumber."""
    if getattr(sys, "frozen", False):
        return str(Path(sys.executable).resolve()), ""

    # dari sumber: pakai pythonw.exe supaya tidak memunculkan jendela console
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else Path(sys.executable))
    return exe, f'"{program_dir() / "app.py"}"'


def create_profile_shortcut(profile_name: str, folder: Path | None = None) -> tuple[bool, str]:
    folder = folder or desktop_dir()
    if not folder.exists():
        return False, f"folder tidak ditemukan: {folder}"

    # karakter yang tidak boleh ada di nama file Windows
    safe = "".join(c for c in profile_name if c not in '<>:"/\\|?*').strip()
    if not safe:
        return False, "nama profil tidak bisa dijadikan nama file"

    lnk_path = folder / f"{safe}.lnk"
    target, base_args = launcher_command()
    args = f'{base_args} --profile "{profile_name}"'.strip()

    script = _PS_TEMPLATE.format(
        lnk_path=_ps_quote(lnk_path),
        target=_ps_quote(target),
        args=_ps_quote(args),
        workdir=_ps_quote(program_dir()),
        desc=_ps_quote(f"Jalankan profil {profile_name}"),
        icon=_ps_quote(f"{target},0"),
    )

    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"{type(e).__name__}: {e}"

    if b"OK" not in proc.stdout:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return False, err[:200] or "PowerShell gagal tanpa pesan"

    return True, str(lnk_path)

def startup_dir() -> Path:
    base = os.environ.get("APPDATA", "")
    return Path(base) / r"Microsoft\Windows\Start Menu\Programs\Startup"


def startup_shortcut_path() -> Path:
    return startup_dir() / "Profile Launcher.lnk"


def is_autostart_enabled() -> bool:
    return startup_shortcut_path().exists()


def set_autostart(enabled: bool) -> tuple[bool, str]:
    lnk = startup_shortcut_path()

    if not enabled:
        try:
            lnk.unlink(missing_ok=True)
            return True, "autostart dimatikan"
        except OSError as e:
            return False, f"{type(e).__name__}: {e}"

    folder = startup_dir()
    if not folder.exists():
        return False, f"folder Startup tidak ditemukan: {folder}"

    target, base_args = launcher_command()
    script = _PS_TEMPLATE.format(
        lnk_path=_ps_quote(lnk),
        target=_ps_quote(target),
        args=_ps_quote(base_args),      # tanpa --profile: membuka widget
        workdir=_ps_quote(program_dir()),
        desc=_ps_quote("Profile Launcher + widget monitoring"),
        icon=_ps_quote(f"{target},0"),
    )

    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"{type(e).__name__}: {e}"

    if b"OK" not in proc.stdout:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return False, err[:200] or "PowerShell gagal tanpa pesan"

    return True, str(lnk)