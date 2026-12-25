import threading
import webbrowser
from collections import deque

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox, QStyle,
    QStyleOption, QVBoxLayout, QWidget,
)

from core import secrets, tracker
from core.config import load_config, save_config
from core.monitors import Monitors, fmt_rate
from core.runner import run_profile
from core.shortcut import is_autostart_enabled, set_autostart
from core.speedtest import DOWNLOAD_URL, SpeedResult, is_available, run_speedtest
from ui.editor import ProfileEditor
from ui.gauges import COLOR_DOWN, COLOR_UP, PercentBar, Sparkline, level_color
from ui.panel import (
    H_MAX_BILAH, H_MIN_BILAH, LEBAR_BILAH, LEBAR_BILAH_MAX, LEBAR_BILAH_MIN,
    MIN_TINGGI, TAB_COLORS, TAB_W_H, ProfilePanel, SecretsPanel, TabButton,
    TabRail,
)
from ui.secrets_editor import SecretsEditor

FAST_MS = 1000          # CPU, RAM, jaringan, baterai
SLOW_MS = 5000          # drive (I/O lebih mahal, tidak perlu sesering itu)
HISTORY = 60            # titik riwayat untuk grafik (~60 detik)
CLIPBOARD_CLEAR_MS = 30000      # clipboard dibersihkan 30 detik setelah menyalin
AUTOCLOSE_LEVELS = (0, 5, 10, 15, 30, 60)   # 0 = panel tidak menutup sendiri
DEFAULT_AUTOCLOSE = 15
TAB_NAMA = ("Profil", "Clipboard")

METRIC_ORDER = ("cpu", "ram", "net", "battery", "disk", "removable")
METRIC_LABELS = {
    "cpu": "CPU", "ram": "RAM", "net": "Jaringan",
    "battery": "Baterai", "disk": "Disk sistem", "removable": "Drive lepas",
}
SHORT_LABELS = {
    "cpu": "CPU", "ram": "RAM", "net": "NET",
    "battery": "BAT", "disk": "C:", "removable": "USB",
}
DEFAULT_METRICS = {
    "cpu": True, "ram": True, "net": True,
    "battery": True, "disk": True, "removable": True,
}
VIEW_LABELS = {"percent": "Persen", "bar": "Bar", "graph": "Grafik"}
ORIENT_LABELS = {"horizontal": "Horizontal", "vertical": "Vertikal"}
OPACITY_LEVELS = [100, 90, 75, 60, 40, 20]
DEFAULT_OPACITY = 92

# metrik yang punya nilai persen, jadi bisa digambar sebagai bar
BAR_CAPABLE = {"cpu", "ram", "battery", "disk"}
# metrik yang berubah cukup cepat sehingga grafik 60 detik bermakna
GRAPH_CAPABLE = {"cpu", "ram", "net"}
# metrik yang nilai tinggi berarti BAIK — skala warnanya dibalik
INVERTED = {"battery"}

DOWN_HEX = COLOR_DOWN.name()
UP_HEX = COLOR_UP.name()


def build_style(opacity_pct: int, sisi_rel: str = "") -> str:
    """Alpha latar disetel di sini, bukan lewat setWindowOpacity, supaya teks tetap tajam.

    `sisi_rel` menyebut sisi yang ditempeli rel tab; sudut di sana disikukan
    agar rapat tanpa celah, karena lengkungannya sudah ada di tab.
    """
    bg = round(max(0, min(100, opacity_pct)) * 255 / 100)
    border = round(bg * 28 / 255)          # garis tepi ikut memudar bersama latar
    key = "#d4d4d8" if opacity_pct < 50 else "#a1a1aa"
    kiri = "0px" if sisi_rel == "kiri" else "8px"
    kanan = "0px" if sisi_rel == "kanan" else "8px"
    return f"""
#root {{
    background: rgba(24, 24, 27, {bg});
    border: 1px solid rgba(255, 255, 255, {border});
    border-top-left-radius: {kiri};
    border-bottom-left-radius: {kiri};
    border-top-right-radius: {kanan};
    border-bottom-right-radius: {kanan};
}}
QLabel {{ color: #e4e4e7; }}
QLabel#sep {{ color: rgba(255, 255, 255, 45); }}
QLabel#key {{ color: {key}; }}
QLabel#btn {{ color: #e4e4e7; padding: 0 4px; }}
QLabel#btn:hover {{ color: #ffffff; }}
QLabel#warn {{ color: #fbbf24; }}
"""


class ProfileRunner(QObject):
    """Menjalankan profil di thread terpisah supaya jeda antar-item tidak membekukan UI."""
    done = Signal(str)

    def start(self, profile: dict) -> None:
        nama = profile.get("name", "?")

        def work():
            sebelum = tracker.snapshot()
            results = run_profile(profile)
            failed = sum(1 for r in results if not r["ok"])

            # catat jendela baru agar bisa ditutup lewat menu nanti
            tracker.capture(nama, sebelum)

            if failed:
                msg = f"{nama}: {failed} dari {len(results)} gagal"
            else:
                msg = f"{nama}: {len(results)} item dibuka"
            self.done.emit(msg)

        threading.Thread(target=work, daemon=True).start()


class ProfileCloser(QObject):
    """Menutup jendela profil di thread terpisah — menunggu tiap jendela bisa lama."""
    progress = Signal(str)
    done = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.busy = False

    def start(self, profile_name: str) -> bool:
        if self.busy:
            return False
        self.busy = True

        def work():
            tertutup, gagal = tracker.close_profile(
                profile_name, on_event=lambda judul: self.progress.emit(judul)
            )
            self.busy = False
            if gagal:
                msg = f"{profile_name}: {tertutup} ditutup, {len(gagal)} tersisa"
            else:
                msg = f"{profile_name}: {tertutup} jendela ditutup"
            self.done.emit(msg)

        threading.Thread(target=work, daemon=True).start()
        return True


class SpeedtestRunner(QObject):
    """Speedtest butuh 15-30 detik, jadi wajib di luar thread UI."""
    done = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.busy = False

    def start(self) -> bool:
        if self.busy:
            return False
        self.busy = True

        def work():
            result = run_speedtest()
            self.busy = False
            self.done.emit(result)

        threading.Thread(target=work, daemon=True).start()
        return True


class FloatingWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("root")

        self.mon = Monitors()
        self.cfg = load_config()
        wcfg = self.cfg.get("widget", {})
        self.metrics = {**DEFAULT_METRICS, **wcfg.get("metrics", {})}
        self.locked = bool(wcfg.get("locked", False))
        self.on_top = bool(wcfg.get("on_top", True))
        self.view = wcfg.get("view", "percent")
        if self.view not in VIEW_LABELS:
            self.view = "percent"
        self.orient = wcfg.get("orient", "horizontal")
        if self.orient not in ORIENT_LABELS:
            self.orient = "horizontal"
        try:
            self.opacity = int(wcfg.get("opacity", DEFAULT_OPACITY))
        except (TypeError, ValueError):
            self.opacity = DEFAULT_OPACITY
        self.opacity = max(0, min(100, self.opacity))
        try:
            self.autoclose = int(wcfg.get("panel_autoclose", DEFAULT_AUTOCLOSE))
        except (TypeError, ValueError):
            self.autoclose = DEFAULT_AUTOCLOSE

        # panel dibuat saat pertama dipakai, lalu dipakai ulang agar status pin bertahan
        self._profile_panel: ProfilePanel | None = None
        self._secrets_panel: SecretsPanel | None = None
        self._tab_aktif = -1            # -1 = tidak ada panel terbuka

        # rel tab menempel di tepi widget, menggantikan tombol ☰ dan 🔑.
        # berinduk ke widget supaya urutan tumpukannya ikut, bukan jendela lepas
        self.rail = TabRail(self)
        self.rail.set_opacity(self.opacity)
        self.rail.set_tabs(list(TAB_NAMA))
        self.rail.dipilih.connect(self._pilih_tab)

        self._sisi_rel = ""         # sisi yang ditempeli rel; kosong saat horizontal
        self._apply_window_flags()
        self.setStyleSheet(build_style(self.opacity, self._sisi_rel))

        # riwayat disimpan di sini, bukan di komponen grafik,
        # supaya tidak hilang saat mode tampilan diganti
        self.history = {
            k: deque([0.0] * HISTORY, maxlen=HISTORY)
            for k in ("cpu", "ram", "net_down", "net_up")
        }

        self._drag_offset = None
        self._status_ticks = 0
        self._drives = []
        self.speed_result: SpeedResult | None = None

        self.runner = ProfileRunner()
        self.runner.done.connect(self._show_status)

        self.closer = ProfileCloser()
        self.closer.progress.connect(
            lambda judul: self._show_status(f"menutup: {judul[:40]}…", seconds=999)
        )
        self.closer.done.connect(lambda msg: self._show_status(msg, seconds=8))

        self.speedtester = SpeedtestRunner()
        self.speedtester.done.connect(self._on_speedtest_done)

        self._build()
        self._restore_position(wcfg)
        self._sync_rail()
        self.rail.show()

        # priming: panggilan pertama CPU dan jaringan selalu 0
        self.mon.cpu_percent()
        self.mon.net_throughput()
        self._refresh_slow()

        self.fast = QTimer(self)
        self.fast.timeout.connect(self._refresh_fast)
        self.fast.start(FAST_MS)

        self.slow = QTimer(self)
        self.slow.timeout.connect(self._refresh_slow)
        self.slow.start(SLOW_MS)

    def _apply_window_flags(self) -> None:
        flags = Qt.FramelessWindowHint | Qt.Tool
        if self.on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    # ---------- penyusunan UI ----------

    def _visual_for(self, key: str) -> str:
        """Bentuk yang benar-benar dipakai untuk satu metrik pada mode saat ini."""
        if self.view == "graph":
            if key in GRAPH_CAPABLE:
                return "graph"
            return "bar" if key in BAR_CAPABLE else "text"
        if self.view == "bar":
            return "bar" if key in BAR_CAPABLE else "text"
        return "text"

    def _purge(self, layout) -> None:
        """Kosongkan layout secara rekursif.

        Item yang berupa layout bersarang mengembalikan None dari item.widget(),
        sehingga widget di dalamnya luput kalau tidak ditelusuri — gejalanya label
        lama tetap tampil dan bertumpuk dengan yang baru.
        """
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                # simpan ke variabel lokal: setParent(None) memindahkan kepemilikan
                # ke Python, dan tanpa referensi ini objeknya langsung dibuang GC
                w.setParent(None)
                w.deleteLater()
                continue
            anak = item.layout()
            if anak is not None:
                self._purge(anak)
                anak.deleteLater()

    def _clear_layout(self) -> None:
        old = self.layout()
        if old is None:
            return
        self._purge(old)
        # deleteLater() tidak melepas layout sampai event loop berputar;
        # memindahkannya ke widget sementara melepasnya seketika
        QWidget().setLayout(old)

    def _mono(self) -> QFont:
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(9)
        return f

    def _make_buttons(self) -> None:
        # ☰ dan 🔑 digantikan tab: di rel tepi kanan (vertikal), atau
        # menyatu di dalam bilah itu sendiri (horizontal)
        self._tab_bilah = []
        self.btn_close = QLabel("✕")
        self.btn_close.setObjectName("btn")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setToolTip("Tutup")

    def _make_status(self) -> None:
        self.status = QLabel("")
        self.status.setObjectName("warn")
        self.status.setFont(self._mono())

    def _build(self) -> None:
        self._clear_layout()
        self.values = {}
        self.bars = {}
        self.sparks = {}
        self.net_down = None
        self.net_up = None

        self._make_buttons()
        self._make_status()

        if self.orient == "vertical":
            self._build_vertical()
        else:
            self._build_horizontal()

        self._apply_speed_tooltip()
        self.adjustSize()

    def _build_horizontal(self) -> None:
        mono = self._mono()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 5, 10, 5)
        lay.setSpacing(8)

        first = True
        for key in METRIC_ORDER:
            if not self.metrics.get(key):
                continue
            if not first:
                sep = QLabel("│")
                sep.setObjectName("sep")
                lay.addWidget(sep)
            first = False

            name = QLabel(SHORT_LABELS[key])
            name.setObjectName("key")
            name.setFont(mono)
            lay.addWidget(name)

            visual = self._visual_for(key)
            if visual == "bar":
                bar = PercentBar(invert=key in INVERTED)
                lay.addWidget(bar)
                self.bars[key] = bar
            elif visual == "graph":
                spark = Sparkline(width=78 if key == "net" else 62)
                lay.addWidget(spark)
                self.sparks[key] = spark

            if key == "net":
                # dua label terpisah dengan panah berwarna sama seperti grafik,
                # masing-masing lebar tetap supaya widget tidak bergoyang
                lebar = QFontMetrics(mono).horizontalAdvance("↓ 999.9 KB/s")
                for arah in ("down", "up"):
                    lbl = QLabel("—")
                    lbl.setFont(mono)
                    lbl.setFixedWidth(lebar)
                    lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    lay.addWidget(lbl)
                    setattr(self, f"net_{arah}", lbl)
                continue

            val = QLabel("—")
            val.setFont(mono)
            if key in BAR_CAPABLE:
                # lebar tetap: cegah pergeseran saat 4% -> 12% -> 100%
                val.setFixedWidth(val.fontMetrics().horizontalAdvance("100%⚡"))
                val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lay.addWidget(val)
            self.values[key] = val

        lay.addWidget(self.status)
        lay.addStretch(1)

        # tab menyatu di dalam bilah, bukan rel terpisah yang mencuat ke samping
        for i, nama in enumerate(TAB_NAMA):
            b = TabButton(i, nama, TAB_COLORS[i % len(TAB_COLORS)], self)
            b.tegak = False
            b.setFixedWidth(TAB_W_H)
            b.dipilih.connect(self._pilih_tab)
            lay.addWidget(b)
            self._tab_bilah.append(b)

        lay.addWidget(self.btn_close)

    def _build_vertical(self) -> None:
        """Tiap metrik satu baris: label kiri, nilai kanan.
        Bar atau grafik diletakkan di baris tersendiri di bawahnya."""
        mono = self._mono()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 6, 10, 6)
        outer.setSpacing(4)

        # baris tombol di atas
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addStretch(1)
        head.addWidget(self.btn_close)
        outer.addLayout(head)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)          # kolom nilai mengisi sisa lebar

        lebar_net = QFontMetrics(mono).horizontalAdvance("↓ 999.9 KB/s")
        baris = 0
        first = True

        for key in METRIC_ORDER:
            if not self.metrics.get(key):
                continue

            if not first:
                # QFrame, bukan label berisi karakter: hanya ini yang bisa meregang
                garis = QFrame()
                garis.setFrameShape(QFrame.HLine)
                garis.setFixedHeight(1)
                garis.setStyleSheet("background: rgba(255,255,255,38); border: none;")
                grid.addWidget(garis, baris, 0, 1, 2)
                baris += 1
            first = False

            name = QLabel(SHORT_LABELS[key])
            name.setObjectName("key")
            name.setFont(mono)
            grid.addWidget(name, baris, 0, Qt.AlignLeft | Qt.AlignVCenter)

            if key == "net":
                # unduh dan unggah jadi dua baris terpisah
                for arah in ("down", "up"):
                    lbl = QLabel("—")
                    lbl.setFont(mono)
                    lbl.setMinimumWidth(lebar_net)
                    lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    grid.addWidget(lbl, baris, 1, Qt.AlignRight | Qt.AlignVCenter)
                    setattr(self, f"net_{arah}", lbl)
                    baris += 1
            else:
                val = QLabel("—")
                val.setFont(mono)
                val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                grid.addWidget(val, baris, 1, Qt.AlignRight | Qt.AlignVCenter)
                self.values[key] = val
                baris += 1

            visual = self._visual_for(key)
            if visual == "bar":
                bar = PercentBar(width=140, invert=key in INVERTED)
                grid.addWidget(bar, baris, 0, 1, 2)
                self.bars[key] = bar
                baris += 1
            elif visual == "graph":
                spark = Sparkline(width=140, height=22)
                grid.addWidget(spark, baris, 0, 1, 2)
                self.sparks[key] = spark
                baris += 1

        outer.addLayout(grid)

        self.status.setWordWrap(True)
        outer.addWidget(self.status)

    def _restore_position(self, wcfg: dict) -> None:
        pos = wcfg.get("pos")
        if isinstance(pos, list) and len(pos) == 2:
            self.move(int(pos[0]), int(pos[1]))
        else:
            screen = self.screen().availableGeometry()
            self.move(screen.center().x() - self.width() // 2, screen.top() + 12)

    # ---------- pembaruan data ----------

    def _set_pct(self, key: str, pct: float | None, text: str) -> None:
        if key in self.values:
            self.values[key].setText(text)
        if key in self.bars:
            self.bars[key].set_value(pct)

    def _refresh_fast(self) -> None:
        # riwayat selalu dicatat, apa pun mode tampilannya,
        # supaya grafik langsung terisi begitu mode diganti
        cpu = self.mon.cpu_percent()
        mem = self.mon.memory()
        net = self.mon.net_throughput()

        self.history["cpu"].append(cpu)
        self.history["ram"].append(mem["percent"])
        self.history["net_down"].append(net.down_bps)
        self.history["net_up"].append(net.up_bps)

        if "cpu" in self.values:
            self._set_pct("cpu", cpu, f"{cpu:.0f}%")
            if "cpu" in self.sparks:
                self.sparks["cpu"].set_series(
                    [(list(self.history["cpu"]), level_color(cpu))], fixed_max=100.0
                )

        if "ram" in self.values:
            self._set_pct("ram", mem["percent"], f"{mem['percent']:.0f}%")
            if "ram" in self.sparks:
                self.sparks["ram"].set_series(
                    [(list(self.history["ram"]), level_color(mem["percent"]))],
                    fixed_max=100.0,
                )

        if self.net_down is not None:
            self.net_down.setText(
                f'<span style="color:{DOWN_HEX}">↓</span> {fmt_rate(net.down_bps)}'
            )
            self.net_up.setText(
                f'<span style="color:{UP_HEX}">↑</span> {fmt_rate(net.up_bps)}'
            )
            if "net" in self.sparks:
                # skala otomatis: jaringan tidak punya batas atas tetap
                self.sparks["net"].set_series([
                    (list(self.history["net_down"]), COLOR_DOWN),
                    (list(self.history["net_up"]), COLOR_UP),
                ])

        if "battery" in self.values:
            b = self.mon.battery()
            if b is None:
                self._set_pct("battery", None, "n/a")
            else:
                mark = "⚡" if b["plugged"] else ""
                self._set_pct("battery", b["percent"], f"{b['percent']:.0f}%{mark}")

        if self._status_ticks:
            self._status_ticks -= 1
            if self._status_ticks == 0:
                self.status.setText("")
                self.adjustSize()

    def _refresh_slow(self) -> None:
        self._drives = self.mon.drives()

        if "disk" in self.values:
            sysdrv = next((d for d in self._drives
                           if d["root"].upper().startswith("C") and d["ready"]), None)
            if sysdrv:
                self._set_pct("disk", sysdrv["percent"], f"{sysdrv['percent']:.0f}%")
            else:
                self._set_pct("disk", None, "—")

        if "removable" in self.values:
            rem = [d for d in self._drives if d["kind"] == "removable" and d["ready"]]
            if not rem:
                self.values["removable"].setText("—")
                self.values["removable"].setToolTip("")
            else:
                self.values["removable"].setText(
                    " ".join(f"{d['root'][0]}:{d['percent']:.0f}%" for d in rem)
                )
                self.values["removable"].setToolTip(
                    "\n".join(f"{d['root']} {d['label'] or '(tanpa label)'}" for d in rem)
                )
        self.adjustSize()

    def _show_status(self, text: str, seconds: int = 5) -> None:
        self.status.setText(text)
        self._status_ticks = seconds
        self.adjustSize()

    # ---------- speedtest ----------

    def _run_speedtest(self) -> None:
        if not self.speedtester.start():
            self._show_status("speedtest sedang berjalan…")
            return
        # 999 tick: status ditahan sampai hasilnya datang, bukan hilang sendiri
        self._show_status("speedtest berjalan…", seconds=999)

    def _on_speedtest_done(self, result: SpeedResult) -> None:
        self.speed_result = result
        self._apply_speed_tooltip()
        self._show_status(result.short(), seconds=20)

    def _apply_speed_tooltip(self) -> None:
        if self.net_down is None:
            return
        if self.speed_result is None:
            teks = "Klik kanan → Jalankan speedtest untuk mengukur bandwidth"
        else:
            teks = self.speed_result.detail()
        self.net_down.setToolTip(teks)
        self.net_up.setToolTip(teks)

    # ---------- penggambaran ----------

    def paintEvent(self, event) -> None:
        # QWidget polos tidak menggambar background dari stylesheet;
        # tanpa ini latar dan border #root tidak muncul sama sekali.
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, opt, painter, self)

    # ---------- interaksi ----------

    def mousePressEvent(self, event) -> None:
        pos = event.position().toPoint()

        if self.btn_close.geometry().contains(pos):
            self.close()
            return

        if event.button() == Qt.LeftButton and not self.locked:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None

    def _tata_rail(self) -> None:
        """Rel dan panel yang terbuka selalu menempel pada posisi widget saat ini."""
        rail = getattr(self, "rail", None)
        if rail is None:
            return

        if self.orient == "vertical":
            rail.tata(self, self._lebar_panel_aktif(), self._geser_rel())
            rail.show()
            self._pakai_gaya(rail.sisi)
        else:
            rail.hide()         # tabnya sudah ada di dalam bilah
            self._pakai_gaya("")

        for p in (self._profile_panel, self._secrets_panel):
            if p is not None and p.isVisible():
                p.pindah(self._kotak_panel(p))

    def _pakai_gaya(self, sisi_rel: str) -> None:
        """Pasang ulang gaya hanya kalau sisi rel berubah — setStyleSheet
        memicu resize, jadi memanggilnya setiap kali akan berputar."""
        if sisi_rel == self._sisi_rel:
            return
        self._sisi_rel = sisi_rel
        self.setStyleSheet(build_style(self.opacity, sisi_rel))
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _geser_rel(self) -> int:
        """Sejauh apa rel maju: selebar laci kalau sedang terbuka."""
        if self.orient != "vertical" or self._tab_aktif < 0:
            return 0
        panel = self._profile_panel if self._tab_aktif == 0 else self._secrets_panel
        if panel is None or not panel.isVisible():
            return 0
        return panel.lebar_dasar

    def _lebar_panel_aktif(self) -> int:
        if self._tab_aktif == 0 and self._profile_panel is not None:
            return self._profile_panel.lebar_dasar
        if self._tab_aktif > 0 and self._secrets_panel is not None:
            return self._secrets_panel.lebar_dasar
        return 268      # perkiraan saat belum ada panel; dipakai untuk memilih sisi

    def _kotak_panel(self, panel) -> tuple:
        """(x, y, lebar, tinggi, sisi) tempat panel digambar untuk orientasi ini."""
        if self.orient == "vertical":
            lebar = panel.lebar_dasar
            tinggi = max(self.height(), MIN_TINGGI)
            if self.rail.pilih_sisi(self, lebar) == "kanan":
                return self.x() + self.width(), self.y(), lebar, tinggi, "kanan"
            return self.x() - lebar, self.y(), lebar, tinggi, "kiri"

        layar = self.screen().availableGeometry()

        lebar = int(self.width() * LEBAR_BILAH)
        lebar = max(LEBAR_BILAH_MIN, min(lebar, LEBAR_BILAH_MAX))

        # tinggi mengikuti isi, tidak dipaksa setinggi layar
        tinggi = max(H_MIN_BILAH, min(panel.ukur(lebar), H_MAX_BILAH))

        # ditengahkan terhadap bilah, lalu ditahan agar tidak keluar layar
        x = self.x() + (self.width() - lebar) // 2
        x = max(layar.left() + 4, min(x, layar.right() - lebar - 4))

        # turun ke bawah bilah; naik ke atas kalau bawah layar tidak cukup
        bawah = self.y() + self.height()
        if bawah + tinggi <= layar.bottom():
            return x, bawah, lebar, tinggi, "bawah"

        atas = self.y() - tinggi
        if atas >= layar.top():
            return x, atas, lebar, tinggi, "atas"

        # kedua arah mepet: pilih sisi yang lebih lapang dan potong tingginya
        ruang_bawah = layar.bottom() - bawah
        ruang_atas = self.y() - layar.top()
        if ruang_bawah >= ruang_atas:
            return x, bawah, lebar, max(ruang_bawah, 120), "bawah"
        return x, layar.top(), lebar, max(ruang_atas, 120), "atas"

    def moveEvent(self, event) -> None:
        self._tata_rail()
        super().moveEvent(event)

    def resizeEvent(self, event) -> None:
        # tinggi rel dan panel mengikuti tinggi widget
        self._tata_rail()
        super().resizeEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)

        for key, label in METRIC_LABELS.items():
            act = QAction(label, menu, checkable=True)
            act.setChecked(bool(self.metrics.get(key)))
            act.triggered.connect(lambda checked, k=key: self._toggle_metric(k, checked))
            menu.addAction(act)

        menu.addSeparator()

        orient_menu = menu.addMenu("Orientasi")
        orient_group = QActionGroup(orient_menu)
        orient_group.setExclusive(True)
        for mode, label in ORIENT_LABELS.items():
            act = QAction(label, orient_menu, checkable=True)
            act.setChecked(self.orient == mode)
            act.triggered.connect(lambda checked, m=mode: self._set_orient(m))
            orient_group.addAction(act)
            orient_menu.addAction(act)

        view_menu = menu.addMenu("Tampilan")
        view_group = QActionGroup(view_menu)
        view_group.setExclusive(True)
        for mode, label in VIEW_LABELS.items():
            act = QAction(label, view_menu, checkable=True)
            act.setChecked(self.view == mode)
            act.triggered.connect(lambda checked, m=mode: self._set_view(m))
            view_group.addAction(act)
            view_menu.addAction(act)

        opa_menu = menu.addMenu("Transparansi")
        opa_group = QActionGroup(opa_menu)
        opa_group.setExclusive(True)
        for pct in OPACITY_LEVELS:
            label = f"{pct}%" + (" (padat)" if pct == 100 else "")
            act = QAction(label, opa_menu, checkable=True)
            act.setChecked(self.opacity == pct)
            act.triggered.connect(lambda checked, p=pct: self._set_opacity(p))
            opa_group.addAction(act)
            opa_menu.addAction(act)

        menu.addSeparator()

        if is_available():
            speed_act = QAction("Jalankan speedtest", menu)
            speed_act.setEnabled(not self.speedtester.busy)
            speed_act.triggered.connect(self._run_speedtest)
            menu.addAction(speed_act)
        else:
            # Speedtest CLI tidak disertakan dalam pemasangan karena batasan lisensi Ookla
            dl_act = QAction("Unduh Speedtest CLI…", menu)
            dl_act.triggered.connect(lambda: webbrowser.open(DOWNLOAD_URL))
            menu.addAction(dl_act)

        if self.speed_result is not None and self.speed_result.ok and self.speed_result.url:
            open_act = QAction("Buka hasil speedtest terakhir", menu)
            open_act.triggered.connect(lambda: webbrowser.open(self.speed_result.url))
            menu.addAction(open_act)

        menu.addSeparator()

        top_act = QAction("Selalu di atas", menu, checkable=True)
        top_act.setChecked(self.on_top)
        top_act.triggered.connect(self._toggle_on_top)
        menu.addAction(top_act)

        lock = QAction("Kunci posisi", menu, checkable=True)
        lock.setChecked(self.locked)
        lock.triggered.connect(self._toggle_lock)
        menu.addAction(lock)

        auto = QAction("Jalan otomatis saat Windows menyala", menu, checkable=True)
        auto.setChecked(is_autostart_enabled())
        auto.triggered.connect(self._toggle_autostart)
        menu.addAction(auto)

        edit_act = QAction("Editor profil…", menu)
        edit_act.triggered.connect(self._open_editor)
        menu.addAction(edit_act)

        laci_act = QAction("Editor laci…", menu)
        laci_act.triggered.connect(self._open_secrets_editor)
        menu.addAction(laci_act)

        kunci_menu = menu.addMenu("Kunci laci")
        pin_act = QAction(
            "Ubah PIN…" if secrets.has_pin() else "Atur PIN…", kunci_menu
        )
        pin_act.triggered.connect(lambda: self._panel_laci().atur_pin())
        kunci_menu.addAction(pin_act)

        hapus_act = QAction("Hapus PIN…", kunci_menu)
        hapus_act.setEnabled(secrets.has_pin())
        hapus_act.triggered.connect(lambda: self._panel_laci().hapus_pin())
        kunci_menu.addAction(hapus_act)


        tutup_menu = menu.addMenu("Panel menutup sendiri")
        tutup_group = QActionGroup(tutup_menu)
        tutup_group.setExclusive(True)
        for detik in AUTOCLOSE_LEVELS:
            label = "Tidak otomatis" if detik == 0 else f"{detik} detik"
            act = QAction(label, tutup_menu, checkable=True)
            act.setChecked(self.autoclose == detik)
            act.triggered.connect(lambda checked, d=detik: self._set_autoclose(d))
            tutup_group.addAction(act)
            tutup_menu.addAction(act)

        menu.addSeparator()
        quit_act = QAction("Keluar", menu)
        quit_act.triggered.connect(self.close)
        menu.addAction(quit_act)

        menu.exec(event.globalPos())

    # ---------- panel ----------

    def _panel_profil(self) -> ProfilePanel:
        if self._profile_panel is None:
            p = ProfilePanel(self)
            p.run_requested.connect(self.runner.start)
            p.close_requested.connect(self._close_profile)
            p.status.connect(self._show_status)
            p.tertutup.connect(self._panel_lepas)
            p.tambah_diminta.connect(lambda: self._editor_profil(tambah=True))
            p.atur_diminta.connect(lambda: self._editor_profil(tambah=False))
            self._profile_panel = p
        self._profile_panel.autoclose_s = self.autoclose
        self._profile_panel.set_opacity(self.opacity)
        self._profile_panel.set_on_top(self.on_top)
        return self._profile_panel

    def _panel_laci(self) -> SecretsPanel:
        if self._secrets_panel is None:
            p = SecretsPanel(self)
            p.status.connect(self._show_status)
            p.tertutup.connect(self._panel_lepas)
            p.tambah_diminta.connect(lambda: self._open_secrets_editor(tambah=True))
            p.atur_diminta.connect(lambda: self._open_secrets_editor(tambah=False))
            p.clear_ms = CLIPBOARD_CLEAR_MS
            self._secrets_panel = p
        self._secrets_panel.autoclose_s = self.autoclose
        self._secrets_panel.set_opacity(self.opacity)
        self._secrets_panel.set_on_top(self.on_top)
        return self._secrets_panel

    def _tandai_tab(self, idx: int) -> None:
        """Tab aktif ditandai di rel maupun di bilah — hanya satu yang tampak."""
        self.rail.set_aktif(idx)
        for b in self._tab_bilah:
            b.set_aktif(b.idx == idx)

    def _sync_rail(self) -> None:
        self.rail.set_on_top(self.on_top)
        self._tandai_tab(self._tab_aktif)
        self._tata_rail()

    def _sembunyikan_panel(self) -> None:
        """Hanya satu panel terbuka sekali waktu, supaya tidak saling menimpa."""
        for p in (self._profile_panel, self._secrets_panel):
            if p is not None and p.isVisible():
                p.tutup()

    def _panel_lepas(self) -> None:
        """Panel menutup sendiri (waktu habis atau tombol ✕) — tab ikut padam."""
        if self._profile_panel is not None and self._profile_panel.isVisible():
            return
        if self._secrets_panel is not None and self._secrets_panel.isVisible():
            return
        self._tab_aktif = -1
        self._tandai_tab(-1)
        if self.orient == "vertical":
            self.rail.tata(self, self._lebar_panel_aktif(), 0, animasi=True)

    def _pilih_tab(self, idx: int) -> None:
        if idx == self._tab_aktif:          # klik tab yang sama = tutup
            self._sembunyikan_panel()
            return

        if idx == 0:
            panel = self._panel_profil()
            self.cfg = load_config()
            panel.reload(self.cfg.get("profiles", []))
        else:
            panel = self._panel_laci()
            if not panel.buka_kunci():
                return
            panel.muat()

        # pindah antar-laci memakai panel yang sama; hanya panel lain yang ditutup,
        # kalau tidak isinya berkedip tersembunyi lalu muncul lagi
        for lain in (self._profile_panel, self._secrets_panel):
            if lain is not None and lain is not panel and lain.isVisible():
                lain.hide()

        self._tab_aktif = idx
        self._tandai_tab(idx)
        panel.tampilkan(self._kotak_panel(panel))
        if self.orient == "vertical":
            # rel ikut tertarik keluar, seperti gagang yang menempel di laci
            self.rail.tata(self, panel.lebar_dasar, panel.lebar_dasar, animasi=True)

    def _close_profile(self, nama: str) -> None:
        if not self.closer.start(nama):
            self._show_status("sedang menutup profil lain…")

    def _open_secrets_editor(self, tambah: bool = False) -> None:
        dlg = SecretsEditor(self)
        if self._secrets_panel is not None:
            dlg.buka_di(self._secrets_panel.laci_aktif, tambah)
        elif tambah:
            QTimer.singleShot(0, dlg._add_item)

        if dlg.exec() and self._secrets_panel is not None:
            # nama laci bisa bertambah, berubah atau hilang — keping disusun ulang
            self._secrets_panel.muat()

    def _rebuild(self) -> None:
        # ganti orientasi berarti tempat panel berubah total — tutup dulu,
        # lalu susun ulang tab di tempatnya yang baru
        self._sembunyikan_panel()
        self._tab_aktif = -1
        self._build()
        self._sync_rail()
        self._refresh_slow()
        self._refresh_fast()

    def _toggle_metric(self, key: str, checked: bool) -> None:
        self.metrics[key] = checked
        self._save_widget_cfg()
        self._rebuild()

    def _set_view(self, mode: str) -> None:
        self.view = mode
        self._save_widget_cfg()
        self._rebuild()

    def _set_orient(self, mode: str) -> None:
        self.orient = mode
        self._save_widget_cfg()
        self._rebuild()

    def _set_opacity(self, pct: int) -> None:
        self.opacity = pct
        self.setStyleSheet(build_style(pct, self._sisi_rel))
        # stylesheet baru tidak otomatis diterapkan ke widget yang sudah dipoles
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

        # rel dan panel memakai rumus alpha yang sama, jadi ikut berubah bersama
        self.rail.set_opacity(pct)
        for p in (self._profile_panel, self._secrets_panel):
            if p is not None:
                p.set_opacity(pct)

        self._save_widget_cfg()

    def _toggle_on_top(self, checked: bool) -> None:
        self.on_top = checked
        pos = self.pos()                # setWindowFlags menyembunyikan & mereset posisi
        self._apply_window_flags()
        self.move(pos)
        self.show()

        # rel dan panel ikut, kalau tidak keduanya tertinggal mengambang di atas
        self.rail.set_on_top(checked)
        for p in (self._profile_panel, self._secrets_panel):
            if p is not None:
                p.set_on_top(checked)
        self._tata_rail()

        self._save_widget_cfg()

    def _toggle_lock(self, checked: bool) -> None:
        self.locked = checked
        self._save_widget_cfg()

    def _toggle_autostart(self, checked: bool) -> None:
        ok, info = set_autostart(checked)
        if ok:
            self._show_status("autostart aktif" if checked else "autostart mati")
        else:
            QMessageBox.warning(self, "Gagal mengubah autostart", info)

    def _open_editor(self) -> None:
        self._editor_profil(tambah=False)

    def _editor_profil(self, tambah: bool) -> None:
        dlg = ProfileEditor(self)
        if tambah:
            # dijalankan setelah dialog tampil, memakai validasi nama milik editor
            QTimer.singleShot(0, dlg._add_profile)
        dlg.exec()
        self.cfg = load_config()
        if self._profile_panel is not None and self._profile_panel.isVisible():
            self._profile_panel.reload(self.cfg.get("profiles", []))

    def _save_widget_cfg(self) -> None:
        self.cfg = load_config()
        self.cfg["widget"] = {
            "metrics": self.metrics,
            "locked": self.locked,
            "on_top": self.on_top,
            "view": self.view,
            "orient": self.orient,
            "opacity": self.opacity,
            "panel_autoclose": self.autoclose,
            "pos": [self.x(), self.y()],
        }
        save_config(self.cfg)

    def _set_autoclose(self, detik: int) -> None:
        self.autoclose = detik
        for p in (self._profile_panel, self._secrets_panel):
            if p is not None:
                p.autoclose_s = detik
        self._save_widget_cfg()

    def closeEvent(self, event) -> None:
        for p in (self._profile_panel, self._secrets_panel):
            if p is not None:
                p.close()
        self.rail.close()       # jendela terpisah: tidak ikut tertutup sendiri
        self._save_widget_cfg()
        super().closeEvent(event)