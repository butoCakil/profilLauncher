import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .paths import program_dir

CREATE_NO_WINDOW = 0x08000000
APP_DIR = program_dir()
DOWNLOAD_URL = "https://www.speedtest.net/apps/cli"

# hasil pencarian di-cache: _is_ookla() menjalankan subprocess,
# terlalu mahal untuk dipanggil tiap kali menu dibuka
_binary: Path | None = None
_binary_checked = False


@dataclass
class SpeedResult:
    ok: bool
    down_mbps: float = 0.0
    up_mbps: float = 0.0
    ping_ms: float = 0.0
    jitter_ms: float = 0.0
    packet_loss: float | None = None
    isp: str = ""
    server: str = ""
    url: str = ""
    error: str = ""
    binary_missing: bool = False

    def short(self) -> str:
        if self.binary_missing:
            return "Speedtest CLI belum terpasang"
        if not self.ok:
            return f"speedtest gagal: {self.error}"
        return f"↓{self.down_mbps:.1f} ↑{self.up_mbps:.1f} Mbps · {self.ping_ms:.0f} ms"

    def detail(self) -> str:
        if self.binary_missing:
            return (
                "Fitur speedtest memerlukan Speedtest CLI dari Ookla, yang tidak "
                "disertakan dalam pemasangan karena batasan lisensi.\n\n"
                "Klik kanan → Unduh Speedtest CLI untuk memasangnya."
            )
        if not self.ok:
            return self.error
        lines = [
            f"Download : {self.down_mbps:.2f} Mbps",
            f"Upload   : {self.up_mbps:.2f} Mbps",
            f"Ping     : {self.ping_ms:.1f} ms (jitter {self.jitter_ms:.1f} ms)",
        ]
        if self.packet_loss is not None:
            lines.append(f"Packet loss: {self.packet_loss:.1f}%")
        if self.isp:
            lines.append(f"ISP      : {self.isp}")
        if self.server:
            lines.append(f"Server   : {self.server}")
        return "\n".join(lines)


def _is_ookla(path: Path) -> bool:
    """Bedakan binary Ookla dari speedtest.exe bawaan pip yang bernama sama."""
    try:
        p = subprocess.run(
            [str(path), "--version"],
            capture_output=True, timeout=20, creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    out = (p.stdout + p.stderr).decode("utf-8", errors="replace")
    return "Ookla" in out


def find_binary(refresh: bool = False) -> Path | None:
    """Prioritaskan speedtest.exe di folder aplikasi, baru cari di PATH. Hasilnya di-cache."""
    global _binary, _binary_checked

    if _binary_checked and not refresh:
        return _binary

    hasil = None
    kandidat = [APP_DIR / "speedtest.exe"]
    dari_path = shutil.which("speedtest")
    if dari_path:
        kandidat.append(Path(dari_path))

    for c in kandidat:
        if c.exists() and _is_ookla(c):
            hasil = c
            break

    _binary = hasil
    _binary_checked = True
    return hasil


def is_available() -> bool:
    return find_binary() is not None


def run_speedtest(timeout: float = 180.0) -> SpeedResult:
    binary = find_binary(refresh=True)      # mungkin baru dipasang sejak pengecekan terakhir
    if binary is None:
        return SpeedResult(
            False,
            binary_missing=True,
            error="Speedtest CLI (Ookla) belum terpasang",
        )

    try:
        proc = subprocess.run(
            [str(binary), "--format=json", "--accept-license", "--accept-gdpr"],
            capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return SpeedResult(False, error=f"tidak selesai dalam {timeout:.0f} detik")
    except OSError as e:
        return SpeedResult(False, error=f"{type(e).__name__}: {e}")

    raw = proc.stdout.decode("utf-8", errors="replace").strip()
    if not raw:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return SpeedResult(False, error=err[:200] or "tidak ada keluaran")

    # run pertama mencetak teks lisensi sebelum JSON, jadi ambil baris JSON terakhir
    line = next((l for l in reversed(raw.splitlines()) if l.lstrip().startswith("{")), "")
    if not line:
        return SpeedResult(False, error="keluaran tidak memuat JSON")

    try:
        data = json.loads(line)
    except json.JSONDecodeError as e:
        return SpeedResult(False, error=f"JSON tidak valid: {e}")

    if data.get("type") == "error":
        return SpeedResult(False, error=str(data.get("message", "error tanpa pesan"))[:200])
    if data.get("type") != "result":
        return SpeedResult(False, error=f"tipe keluaran tak terduga: {data.get('type')}")

    dl = data.get("download", {})
    ul = data.get("upload", {})
    ping = data.get("ping", {})
    srv = data.get("server", {})

    # 'bandwidth' dalam byte per detik -> ubah ke megabit per detik
    down = float(dl.get("bandwidth", 0)) * 8 / 1e6
    up = float(ul.get("bandwidth", 0)) * 8 / 1e6

    loss = data.get("packetLoss")
    server_name = ", ".join(x for x in (srv.get("name"), srv.get("location")) if x)

    return SpeedResult(
        ok=True,
        down_mbps=down,
        up_mbps=up,
        ping_ms=float(ping.get("latency", 0)),
        jitter_ms=float(ping.get("jitter", 0)),
        packet_loss=float(loss) if isinstance(loss, (int, float)) else None,
        isp=str(data.get("isp", "")),
        server=server_name,
        url=str(data.get("result", {}).get("url", "")),
    )