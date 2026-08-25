import threading
import webbrowser
from collections import deque

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox, QStyle,
    QStyleOption, QVBoxLayout, QWidget,
)

from core import tracker
from core.config import load_config, save_config
from core.monitors import Monitors, fmt_rate
from core.runner import run_profile
from core.shortcut import is_autostart_enabled, set_autostart
from core.speedtest import DOWNLOAD_URL, SpeedResult, is_available, run_speedtest
from ui.editor import ProfileEditor
from ui.gauges import COLOR_DOWN, COLOR_UP, PercentBar, Sparkline, level_color
from ui.icons import icon_for

FAST_MS = 1000          # CPU, RAM, jaringan, baterai
SLOW_MS = 5000          # drive (I/O lebih mahal, tidak perlu sesering itu)
HISTORY = 60            # titik riwayat untuk grafik (~60 detik)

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


def build_style(opacity_pct: int) -> str:
    """Alpha latar disetel di sini, bukan lewat setWindowOpacity, supaya teks tetap tajam."""
    bg = round(max(0, min(100, opacity_pct)) * 255 / 100)
    border = round(bg * 28 / 255)          # garis tepi ikut memudar bersama latar
    key = "#d4d4d8" if opacity_pct < 50 else "#a1a1aa"
    return f"""
#root {{
    background: rgba(24, 24, 27, {bg});
    border: 1px solid rgba(255, 255, 255, {border});
    border-radius: 8px;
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

        self._apply_window_flags()
        self.setStyleSheet(build_style(self.opacity))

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
        self.btn_profile = QLabel("☰")
        self.btn_profile.setObjectName("btn")
        self.btn_profile.setCursor(Qt.PointingHandCursor)
        self.btn_profile.setToolTip("Daftar profil")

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

        lay.addWidget(self.btn_profile)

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
        head.addWidget(self.btn_profile)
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

        if self.btn_profile.geometry().contains(pos):
            self._show_profile_menu()
            return

        if event.button() == Qt.LeftButton and not self.locked:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None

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

        menu.addSeparator()
        quit_act = QAction("Keluar", menu)
        quit_act.triggered.connect(self.close)
        menu.addAction(quit_act)

        menu.exec(event.globalPos())

    def _show_profile_menu(self) -> None:
        self.cfg = load_config()
        profiles = self.cfg.get("profiles", [])

        menu = QMenu(self)
        if not profiles:
            act = QAction("(belum ada profil)", menu)
            act.setEnabled(False)
            menu.addAction(act)
        else:
            for p in profiles:
                items = p.get("items", [])
                act = QAction(f"{p.get('name', '?')}  ({len(items)} item)", menu)
                # ikon item pertama dipakai sebagai penanda profil
                if items:
                    act.setIcon(icon_for(items[0], 24))
                act.triggered.connect(lambda checked=False, prof=p: self.runner.start(prof))
                menu.addAction(act)

        # hanya profil yang jendelanya masih hidup dalam sesi ini yang bisa ditutup
        aktif = tracker.tracked_profiles()
        if aktif:
            menu.addSeparator()
            tutup = menu.addMenu("Tutup profil")
            tutup.setEnabled(not self.closer.busy)
            for nama, jumlah in aktif:
                act = QAction(f"{nama}  ({jumlah} jendela)", tutup)
                act.triggered.connect(lambda checked=False, n=nama: self._close_profile(n))
                tutup.addAction(act)

        menu.exec(self.mapToGlobal(self.btn_profile.geometry().bottomLeft()))

    def _close_profile(self, nama: str) -> None:
        if not self.closer.start(nama):
            self._show_status("sedang menutup profil lain…")

    def _rebuild(self) -> None:
        self._build()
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
        self.setStyleSheet(build_style(pct))
        # stylesheet baru tidak otomatis diterapkan ke widget yang sudah dipoles
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
        self._save_widget_cfg()

    def _toggle_on_top(self, checked: bool) -> None:
        self.on_top = checked
        pos = self.pos()                # setWindowFlags menyembunyikan & mereset posisi
        self._apply_window_flags()
        self.move(pos)
        self.show()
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
        dlg = ProfileEditor(self)
        dlg.exec()
        self.cfg = load_config()

    def _save_widget_cfg(self) -> None:
        self.cfg = load_config()
        self.cfg["widget"] = {
            "metrics": self.metrics,
            "locked": self.locked,
            "on_top": self.on_top,
            "view": self.view,
            "orient": self.orient,
            "opacity": self.opacity,
            "pos": [self.x(), self.y()],
        }
        save_config(self.cfg)

    def closeEvent(self, event) -> None:
        self._save_widget_cfg()
        super().closeEvent(event)