import ctypes
import socket
import time
from dataclasses import dataclass, field

import psutil

DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3
DRIVE_REMOTE = 4
DRIVE_CDROM = 5

_TYPE_LABEL = {
    DRIVE_REMOVABLE: "removable",
    DRIVE_FIXED: "fixed",
    DRIVE_REMOTE: "network",
    DRIVE_CDROM: "cdrom",
}


def _drive_letters() -> list[str]:
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [f"{chr(65 + i)}:\\" for i in range(26) if mask & (1 << i)]


def _volume_label(root: str) -> str:
    buf = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        ctypes.c_wchar_p(root), buf, 261, None, None, None, None, 0
    )
    return buf.value if ok else ""


@dataclass
class NetSample:
    """Throughput sesaat, dihitung dari selisih counter."""
    up_bps: float = 0.0
    down_bps: float = 0.0


class Monitors:
    """Sumber data monitoring. Panggil sample() secara berkala dari satu tempat saja."""

    def __init__(self) -> None:
        self._cpu_primed = False
        self._net_prev = None          # (waktu, bytes_sent, bytes_recv)

    # ---------- CPU & RAM ----------

    def cpu_percent(self) -> float:
        """Panggilan pertama mengembalikan 0.0 (belum ada pembanding)."""
        value = psutil.cpu_percent(interval=None)
        if not self._cpu_primed:
            self._cpu_primed = True
            return 0.0
        return value

    def cpu_per_core(self) -> list[float]:
        return psutil.cpu_percent(interval=None, percpu=True)

    def memory(self) -> dict:
        m = psutil.virtual_memory()
        return {"total": m.total, "used": m.used, "available": m.available, "percent": m.percent}

    # ---------- Penyimpanan ----------

    def drives(self) -> list[dict]:
        """Semua drive terpasang beserta jenisnya. Drive tanpa media dilewati."""
        get_type = ctypes.windll.kernel32.GetDriveTypeW
        out = []
        for root in _drive_letters():
            dtype = get_type(ctypes.c_wchar_p(root))
            if dtype in (0, 1):                     # unknown / no root dir
                continue
            info = {
                "root": root,
                "kind": _TYPE_LABEL.get(dtype, str(dtype)),
                "label": "",
                "total": None, "used": None, "free": None, "percent": None,
                "ready": False,
            }
            try:
                usage = psutil.disk_usage(root)     # gagal kalau drive kosong (CD/card reader)
            except OSError:
                out.append(info)
                continue
            info.update({
                "label": _volume_label(root),
                "total": usage.total, "used": usage.used,
                "free": usage.free, "percent": usage.percent,
                "ready": True,
            })
            out.append(info)
        return out

    def removable_drives(self) -> list[dict]:
        return [d for d in self.drives() if d["kind"] == "removable" and d["ready"]]

    # ---------- Baterai ----------

    def battery(self) -> dict | None:
        """None kalau perangkat tidak punya baterai."""
        b = psutil.sensors_battery()
        if b is None:
            return None
        secs = b.secsleft
        if secs in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) or secs < 0:
            secs = None
        return {"percent": b.percent, "plugged": b.power_plugged, "secsleft": secs}

    # ---------- Jaringan ----------

    def net_throughput(self) -> NetSample:
        """Byte per detik sejak panggilan sebelumnya. Panggilan pertama = 0."""
        now = time.perf_counter()
        io = psutil.net_io_counters()
        cur = (now, io.bytes_sent, io.bytes_recv)

        if self._net_prev is None:
            self._net_prev = cur
            return NetSample()

        dt = now - self._net_prev[0]
        if dt <= 0:
            return NetSample()

        up = max(0, cur[1] - self._net_prev[1]) / dt      # counter bisa reset -> jangan negatif
        down = max(0, cur[2] - self._net_prev[2]) / dt
        self._net_prev = cur
        return NetSample(up_bps=up, down_bps=down)

    def net_online(self, host: str = "8.8.8.8", port: int = 53, timeout: float = 1.0) -> bool:
        """Cek konektivitas via TCP, bukan ping (ICMP sering diblokir firewall)."""
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False


# ---------- Bantuan format ----------

def fmt_bytes(n: float | None, suffix: str = "B") -> str:
    if n is None:
        return "-"
    for unit in ("", "K", "M", "G", "T"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}{suffix}"
        n /= 1024
    return f"{n:.1f} P{suffix}"


def fmt_rate(bps: float) -> str:
    return fmt_bytes(bps) + "/s"


def fmt_secs(secs: int | None) -> str:
    if secs is None:
        return "-"
    h, rem = divmod(secs, 3600)
    return f"{h}j {rem // 60}m"