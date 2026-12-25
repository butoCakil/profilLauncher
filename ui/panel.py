from PySide6.QtCore import (
    QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
    QPushButton, QScrollArea, QStyle, QStyleOption, QVBoxLayout, QWidget,
)

from core import clipboard, secrets, tracker
from ui.icons import icon_for

BUKA_MS = 190           # laci ditarik keluar
TUTUP_MS = 150          # didorong masuk, sedikit lebih cepat
RAIL_MS = 190           # rel ikut maju bersama laci
RAIL_W = 26             # lebar rel saat widget vertikal
TAB_W_H = 62            # lebar satu tab saat widget horizontal
MIN_TINGGI = 200        # tinggi panel terendah pada mode vertikal
LEBAR_BILAH = 0.75      # lebar panel = sekian bagian lebar bilah, ditengahkan
LEBAR_BILAH_MIN = 300
LEBAR_BILAH_MAX = 620
H_MIN_BILAH = 120       # mode horizontal: tinggi mengikuti isi, dalam batas ini
H_MAX_BILAH = 440

# warna aksen tab dan laci, berputar
TAB_COLORS = ("#4ade80", "#60a5fa", "#fbbf24", "#f472b6", "#a78bfa", "#2dd4bf")

PIN_LEPAS = "📌"        # jarum miring — panel masih bisa menutup sendiri
PIN_TANCAP = "📍"       # jarum tegak — panel ditahan tetap terbuka


def alpha(opacity_pct: int) -> int:
    """Rumus yang sama dengan widget, supaya transparansinya persis sama."""
    return round(max(0, min(100, opacity_pct)) * 255 / 100)


def rail_style(pct: int, sisi: str) -> str:
    bg = alpha(pct)
    tepi = round(bg * 28 / 255)
    dalam = "left" if sisi == "kanan" else "right"
    luar = "right" if sisi == "kanan" else "left"
    return f"""
#rail {{
    background: rgba(24, 24, 27, {bg});
    border: 1px solid rgba(255, 255, 255, {tepi});
    border-{dalam}: none;
    border-top-{luar}-radius: 8px;
    border-bottom-{luar}-radius: 8px;
}}
"""


def panel_style(pct: int, sisi: str) -> str:
    bg = alpha(pct)
    tepi = round(bg * 28 / 255)

    if sisi == "bawah":
        bentuk = ("border-top: none;"
                  "border-top-left-radius: 0px; border-top-right-radius: 0px;"
                  "border-bottom-left-radius: 9px; border-bottom-right-radius: 9px;")
    elif sisi == "atas":
        bentuk = ("border-bottom: none;"
                  "border-bottom-left-radius: 0px; border-bottom-right-radius: 0px;"
                  "border-top-left-radius: 9px; border-top-right-radius: 9px;")
    else:
        # mode vertikal: panel terapit widget di dalam dan rel di luar,
        # jadi kedua sisinya rata dan tanpa garis tepi
        bentuk = ("border-left: none; border-right: none;"
                  "border-radius: 0px;")

    return f"""
#panel {{
    background: rgba(24, 24, 27, {bg});
    border: 1px solid rgba(255, 255, 255, {tepi});
    {bentuk}
}}
QLabel {{ color: #e4e4e7; font-size: 11px; }}
QLabel#judul {{ color: #a1a1aa; font-size: 11px; font-weight: 600; }}
QLabel#kosong {{ color: #71717a; font-size: 11px; }}
QLabel#sub {{ color: #71717a; font-size: 10px; }}

QPushButton#alat {{
    color: #a1a1aa; background: transparent; border: none;
    padding: 1px 4px; border-radius: 4px; font-size: 11px;
}}
QPushButton#alat:hover {{ color: #ffffff; background: rgba(255,255,255,24); }}
QPushButton#alat:checked {{ color: #fbbf24; background: rgba(255,255,255,32); }}

QPushButton#baris-aksi {{
    color: #a1a1aa; background: rgba(255,255,255,18); border: none;
    padding: 1px 7px; border-radius: 4px; font-size: 10px;
}}
QPushButton#baris-aksi:hover {{ color: #ffffff; background: rgba(255,255,255,40); }}

QLabel#toast {{
    color: #18181b; background: rgba(250, 204, 21, 240);
    border-radius: 6px; padding: 4px 8px;
    font-size: 10px; font-weight: 600;
}}
QLabel#toast[galat="true"] {{ color: #fee2e2; background: rgba(190, 36, 36, 240); }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,45); border-radius: 3px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""


def flags_untuk(on_top: bool):
    f = Qt.FramelessWindowHint | Qt.Tool
    if on_top:
        f |= Qt.WindowStaysOnTopHint
    return f


class Melayang(QWidget):
    """Dasar jendela mengambang: latar digambar sendiri, urutan tumpukan ikut widget."""

    def __init__(self, nama_obyek: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName(nama_obyek)
        self.setWindowFlags(flags_untuk(True))
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.opacity = 92
        self._on_top = True

    def paintEvent(self, event) -> None:
        # QWidget polos tidak menggambar background dari stylesheet; tanpa ini
        # jendela benar-benar tembus pandang dan hanya isinya yang terlihat.
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, opt, painter, self)

    def _pasang_gaya(self, qss: str) -> None:
        self.setStyleSheet(qss)
        # Qt tidak menerapkan stylesheet baru ke widget yang sudah dipoles —
        # tanpa dua baris ini transparansinya tidak pernah berubah
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def set_on_top(self, on_top: bool) -> None:
        """Ikut pengaturan widget, supaya tidak tertinggal di atas aplikasi lain."""
        if on_top == self._on_top:
            return
        self._on_top = on_top
        tampil = self.isVisible()
        pos = self.pos()
        self.setWindowFlags(flags_untuk(on_top))
        self.move(pos)                  # setWindowFlags mereset posisi
        if tampil:
            self.show()


class TabButton(QWidget):
    """Satu tab di rel. Teks diputar saat rel berdiri, tegak saat rel merebah."""
    dipilih = Signal(int)

    def __init__(self, idx: int, teks: str, warna: str, parent=None) -> None:
        super().__init__(parent)
        self.idx = idx
        self.teks = teks
        self.warna = QColor(warna)
        self.aktif = False
        self.hover = False
        self.sisi = "kanan"
        self.tegak = True
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(28)
        self.setToolTip(teks)

    def set_aktif(self, aktif: bool) -> None:
        if aktif != self.aktif:
            self.aktif = aktif
            self.update()

    def enterEvent(self, event) -> None:
        self.hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.dipilih.emit(self.idx)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()

        if self.aktif:
            latar = QColor(255, 255, 255, 52)
        elif self.hover:
            latar = QColor(255, 255, 255, 34)
        else:
            latar = QColor(255, 255, 255, 16)

        # digambar melebar ke sisi dalam: sudut di sana jatuh ke luar bidang,
        # jadi hanya sisi luar yang terlihat membulat
        if self.tegak:
            lebih = r.adjusted(-7, 0, 0, 0) if self.sisi == "kanan" else r.adjusted(0, 0, 7, 0)
        else:
            lebih = r.adjusted(0, -7, 0, 0)

        p.setPen(Qt.NoPen)
        p.setBrush(latar)
        p.drawRoundedRect(QRectF(lebih), 6, 6)

        if self.aktif:
            # garis aksen tipis di sisi luar — penanda tab yang sedang terbuka
            p.setBrush(self.warna)
            if self.tegak:
                x = r.right() - 2 if self.sisi == "kanan" else r.left()
                p.drawRoundedRect(QRectF(x, r.top() + 4, 3, r.height() - 8), 1.5, 1.5)
            else:
                p.drawRoundedRect(
                    QRectF(r.left() + 4, r.bottom() - 2, r.width() - 8, 3), 1.5, 1.5
                )

        f = p.font()
        f.setPointSizeF(7.5)
        f.setBold(self.aktif)
        p.setFont(f)
        p.setPen(self.warna if self.aktif else QColor("#a1a1aa"))

        if self.tegak:
            muat = QFontMetrics(f).elidedText(self.teks, Qt.ElideRight, r.height() - 10)
            p.translate(r.center())
            p.rotate(90)        # terbaca dari atas ke bawah, seperti punggung buku
            p.drawText(
                QRectF(-r.height() / 2, -r.width() / 2, r.height(), r.width()),
                Qt.AlignCenter, muat,
            )
        else:
            muat = QFontMetrics(f).elidedText(self.teks, Qt.ElideRight, r.width() - 8)
            p.drawText(QRectF(r), Qt.AlignCenter, muat)


class TabRail(Melayang):
    """Rel tab yang menempel di tepi widget — pengganti tombol ☰ dan 🔑."""
    dipilih = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__("rail", parent)
        self.sisi = "kanan"
        self.nama = []
        self._geser = None          # animasi harus disimpan, kalau tidak dibuang GC
        self.tombol = []

        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 4, 0, 4)
        self.grid.setSpacing(3)
        self._pasang_gaya(rail_style(self.opacity, self.sisi))

    def set_opacity(self, pct: int) -> None:
        self.opacity = pct
        self._pasang_gaya(rail_style(pct, self.sisi))

    def set_tabs(self, nama: list) -> None:
        self.nama = list(nama)
        self._susun()

    def _susun(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.tombol = []

        for i in range(8):              # bersihkan peregangan susunan sebelumnya
            self.grid.setRowStretch(i, 0)
            self.grid.setColumnStretch(i, 0)

        for i, n in enumerate(self.nama):
            b = TabButton(i, n, TAB_COLORS[i % len(TAB_COLORS)], self)
            b.sisi = self.sisi
            b.tegak = True
            b.dipilih.connect(self.dipilih)
            self.grid.addWidget(b, i, 0)
            self.grid.setRowStretch(i, 1)
            self.tombol.append(b)

        self.grid.setColumnStretch(0, 1)

    def set_aktif(self, idx: int) -> None:
        for b in self.tombol:
            b.set_aktif(b.idx == idx)

    # ---------- tempat ----------

    def pilih_sisi(self, jangkar: QWidget, lebar_panel: int) -> str:
        """Kanan kalau rel dan panel muat; kalau tidak, pindah ke kiri."""
        layar = jangkar.screen().availableGeometry()
        kanan = jangkar.x() + jangkar.width()
        sisi = "kanan" if kanan + RAIL_W + lebar_panel <= layar.right() else "kiri"

        if sisi != self.sisi:
            self.sisi = sisi
            self._pasang_gaya(rail_style(self.opacity, sisi))
            for b in self.tombol:
                b.sisi = sisi
                b.update()
        return sisi

    def tata(self, jangkar: QWidget, lebar_panel: int, geser: int = 0,
             animasi: bool = False) -> None:
        """Tempel ke tepi widget. `geser` memajukannya sejauh lebar laci yang
        terbuka, supaya rel ikut tertarik keluar bersama lacinya."""
        sisi = self.pilih_sisi(jangkar, lebar_panel)
        if sisi == "kanan":
            x = jangkar.x() + jangkar.width() + geser
        else:
            x = jangkar.x() - RAIL_W - geser

        self.setFixedSize(RAIL_W, max(jangkar.height(), MIN_TINGGI))
        self._ke(x, jangkar.y(), animasi)

    def _ke(self, x: int, y: int, animasi: bool) -> None:
        if self._geser is not None:
            self._geser.stop()
        if not animasi or not self.isVisible() or self.pos() == QPoint(x, y):
            self.move(x, y)
            return
        self._geser = QPropertyAnimation(self, b"pos", self)
        self._geser.setDuration(RAIL_MS)
        self._geser.setStartValue(self.pos())
        self._geser.setEndValue(QPoint(x, y))
        self._geser.setEasingCurve(QEasingCurve.OutCubic)
        self._geser.start()


class Baris(QWidget):
    """Satu baris yang bisa diklik, dengan aksi yang muncul saat kursor di atasnya."""
    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("border-radius: 5px;")
        self._hover = []

    def tambah_hover(self, w: QWidget) -> None:
        w.setVisible(False)
        self._hover.append(w)

    def enterEvent(self, event) -> None:
        self.setStyleSheet("border-radius: 5px; background: rgba(255,255,255,22);")
        for w in self._hover:
            w.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setStyleSheet("border-radius: 5px;")
        for w in self._hover:
            # tombol yang sedang aktif tetap tampil, kalau tidak nilainya terlanjur
            # terlihat sementara tombol untuk menutupnya ikut hilang
            cek = getattr(w, "isChecked", None)
            if callable(cek) and cek():
                continue
            w.setVisible(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class SlidePanel(Melayang):
    """Panel yang keluar dari rel tab."""
    status = Signal(str, int)
    tertutup = Signal()
    tambah_diminta = Signal()
    atur_diminta = Signal()

    def __init__(self, judul: str, lebar: int, parent=None) -> None:
        super().__init__("panel", parent)
        self.lebar_dasar = lebar        # lebar saat menempel di rel tegak
        self._sisi = "kanan"
        self._akhir = QSize(lebar, MIN_TINGGI)
        self._area = None
        self._dalam = None
        self._pasang_gaya(panel_style(self.opacity, self._sisi))

        self.pinned = False
        self._anim = None           # referensi wajib disimpan, kalau tidak dibuang GC

        self._auto = QTimer(self)
        self._auto.setSingleShot(True)
        self._auto.timeout.connect(self.tutup)
        self.autoclose_s = 15

        # Seluruh isi tinggal di wadah berukuran tetap. Jendelanya yang mengembang
        # dan memotong wadah, jadi isinya tidak ikut melar-mengkerut saat animasi —
        # yang terlihat adalah laci ditarik keluar dari balik widget.
        self.wadah = QWidget(self)
        self.luar = QVBoxLayout(self.wadah)
        self.luar.setContentsMargins(8, 6, 8, 8)
        self.luar.setSpacing(5)

        self.kepala = QHBoxLayout()
        self.kepala.setContentsMargins(0, 0, 0, 0)
        self.kepala.setSpacing(2)

        self.lbl_judul = QLabel(judul)
        self.lbl_judul.setObjectName("judul")
        self.kepala.addWidget(self.lbl_judul)
        self.kepala.addStretch(1)

        self.btn_tambah = QPushButton("＋")
        self.btn_tambah.setObjectName("alat")
        self.btn_tambah.setToolTip("Tambah baru")
        self.btn_tambah.clicked.connect(self.tambah_diminta)
        self.kepala.addWidget(self.btn_tambah)

        self.btn_atur = QPushButton("⚙")
        self.btn_atur.setObjectName("alat")
        self.btn_atur.setToolTip("Buka pengaturan")
        self.btn_atur.clicked.connect(self.atur_diminta)
        self.kepala.addWidget(self.btn_atur)

        self.btn_pin = QPushButton(PIN_LEPAS)
        self.btn_pin.setObjectName("alat")
        self.btn_pin.setCheckable(True)
        self.btn_pin.setToolTip("Kunci terbuka — panel tidak menutup sendiri")
        self.btn_pin.toggled.connect(self._set_pin)
        self.kepala.addWidget(self.btn_pin)

        btn_tutup = QPushButton("✕")
        btn_tutup.setObjectName("alat")
        btn_tutup.clicked.connect(self.tutup)
        self.kepala.addWidget(btn_tutup)

        self.luar.addLayout(self.kepala)

        self.isi = QVBoxLayout()
        self.isi.setContentsMargins(0, 0, 0, 0)
        self.isi.setSpacing(3)
        self.luar.addLayout(self.isi, 1)

        # Pesan tampil di dalam laci tempat perbuatannya terjadi, bukan di bilah
        # widget. Diletakkan di luar layout supaya isinya tidak tergeser.
        self.toast = QLabel("", self.wadah)
        self.toast.setObjectName("toast")
        self.toast.setWordWrap(True)
        self.toast.setAlignment(Qt.AlignCenter)
        self.toast.hide()

        self._toast_mati = QTimer(self)
        self._toast_mati.setSingleShot(True)
        self._toast_mati.timeout.connect(self.toast.hide)

    # ---------- tampilan ----------

    def set_opacity(self, pct: int) -> None:
        self.opacity = pct
        self._pasang_gaya(panel_style(pct, self._sisi))

    def _pakai_sisi(self, sisi: str) -> None:
        if sisi != self._sisi:
            self._sisi = sisi
            self._pasang_gaya(panel_style(self.opacity, sisi))

    def _kosongkan_isi(self) -> None:
        self._area = None
        self._dalam = None
        while self.isi.count():
            it = self.isi.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def ukur(self, lebar: int) -> int:
        """Pasang lebar isi, lalu laporkan tinggi alaminya tanpa digulir."""
        self.wadah.setFixedWidth(lebar)
        tinggi = self.luar.sizeHint().height()
        if self._area is not None and self._dalam is not None:
            # area gulir melaporkan tinggi kecil; ganti dengan tinggi isi sebenarnya
            tinggi += max(0, self._dalam.sizeHint().height()
                          - self._area.sizeHint().height())
        return tinggi

    # ---------- perilaku ----------

    def _set_pin(self, terkunci: bool) -> None:
        self.pinned = terkunci
        # jarum miring = lepas, jarum tegak = tertancap; warnanya ikut lewat :checked
        self.btn_pin.setText(PIN_TANCAP if terkunci else PIN_LEPAS)
        self.btn_pin.setToolTip(
            "Tertancap — klik untuk melepas" if terkunci
            else "Kunci terbuka — panel tidak menutup sendiri"
        )
        if terkunci:
            self._auto.stop()
        else:
            self._mulai_auto()

    def _mulai_auto(self) -> None:
        if self.pinned or self.autoclose_s <= 0:
            self._auto.stop()
            return
        self._auto.start(self.autoclose_s * 1000)

    def enterEvent(self, event) -> None:
        self._auto.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._mulai_auto()
        super().leaveEvent(event)

    def gulir(self, dalam: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(dalam)
        self._area = area
        self._dalam = dalam         # dipakai untuk mengukur tinggi alami
        return area

    # ---------- tempat ----------

    def resizeEvent(self, event) -> None:
        if getattr(self, "wadah", None) is None:     # masih dalam pembentukan
            super().resizeEvent(event)
            return
        # wadah ditambatkan pada sisi yang bergerak — sisi luar laci — sehingga
        # isinya tampak keluar dari balik widget, bukan ikut mengkerut
        self.wadah.setFixedSize(self._akhir)
        w, h = self._akhir.width(), self._akhir.height()
        if self._sisi == "kanan":
            self.wadah.move(self.width() - w, 0)
        elif self._sisi == "bawah":
            self.wadah.move(0, self.height() - h)
        else:                       # "kiri" dan "atas" bertambat di titik asal
            self.wadah.move(0, 0)
        self._tata_toast()
        super().resizeEvent(event)

    def pesan(self, teks: str, detik: int = 5, galat: bool = False) -> None:
        self.toast.setText(teks)
        self.toast.setProperty("galat", "true" if galat else "false")
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self._tata_toast()
        self.toast.show()
        self.toast.raise_()
        self._toast_mati.start(max(1, detik) * 1000)

    def _tata_toast(self) -> None:
        if not self.toast.text():
            return
        tepi = 8
        lebar = max(40, self._akhir.width() - 2 * tepi)
        self.toast.setFixedWidth(lebar)
        self.toast.adjustSize()         # tinggi menyesuaikan setelah lebar dikunci
        self.toast.move(tepi, self._akhir.height() - self.toast.height() - tepi)

    def _kotak_tutup(self, g: QRect) -> QRect:
        """Bentuk laci saat tertutup rapat: sepenuhnya masuk ke balik widget."""
        if self._sisi == "kanan":
            return QRect(g.x(), g.y(), 1, g.height())
        if self._sisi == "kiri":
            return QRect(g.right(), g.y(), 1, g.height())
        if self._sisi == "bawah":
            return QRect(g.x(), g.y(), g.width(), 1)
        return QRect(g.x(), g.bottom(), g.width(), 1)

    def _animasi(self, dari: QRect, ke: QRect, ms: int, kurva, lalu=None) -> None:
        if self._anim is not None:
            self._anim.stop()
        self.setGeometry(dari)
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(ms)
        self._anim.setStartValue(dari)
        self._anim.setEndValue(ke)
        self._anim.setEasingCurve(kurva)
        if lalu is not None:
            self._anim.finished.connect(lalu)
        self._anim.start()

    def pindah(self, kotak: tuple) -> None:
        """Pasang ukuran dan letak tanpa animasi — dipakai saat widget digeser."""
        x, y, lebar, tinggi, sisi = kotak
        self._pakai_sisi(sisi)
        self._akhir = QSize(lebar, tinggi)
        self.setGeometry(x, y, lebar, tinggi)

    def tampilkan(self, kotak: tuple) -> None:
        x, y, lebar, tinggi, sisi = kotak
        self._pakai_sisi(sisi)
        self._akhir = QSize(lebar, tinggi)

        penuh = QRect(x, y, lebar, tinggi)
        self.setGeometry(penuh)         # agar _kotak_tutup memakai ukuran akhir
        rapat = self._kotak_tutup(penuh)

        self.show()
        self.raise_()
        self._animasi(rapat, penuh, BUKA_MS, QEasingCurve.OutCubic)
        self._mulai_auto()

    def tutup(self) -> None:
        """Didorong masuk dulu, baru disembunyikan — bukan hilang seketika."""
        if not self.isVisible():
            return
        self._auto.stop()
        penuh = self.geometry()
        self._animasi(penuh, self._kotak_tutup(penuh), TUTUP_MS,
                      QEasingCurve.InCubic, self.hide)

    def hideEvent(self, event) -> None:
        self._auto.stop()
        self.tertutup.emit()
        super().hideEvent(event)


class ProfilePanel(SlidePanel):
    run_requested = Signal(dict)
    close_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__("Profil", 250, parent)

    def reload(self, profiles: list) -> None:
        self._kosongkan_isi()

        if not profiles:
            kosong = QLabel("Belum ada profil.")
            kosong.setObjectName("kosong")
            self.isi.addWidget(kosong)
            self.isi.addStretch(1)
            return

        aktif = dict(tracker.tracked_profiles())

        dalam = QWidget()
        lay = QVBoxLayout(dalam)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(1)

        for p in profiles:
            lay.addWidget(self._baris(p, aktif.get(p.get("name", ""), 0)))

        lay.addStretch(1)
        self.isi.addWidget(self.gulir(dalam))

    def _baris(self, profil: dict, jendela: int) -> QWidget:
        nama = profil.get("name", "?")
        items = profil.get("items", [])

        baris = Baris()
        lay = QHBoxLayout(baris)
        lay.setContentsMargins(5, 3, 5, 3)
        lay.setSpacing(7)

        ikon = QLabel()
        if items:
            ikon.setPixmap(icon_for(items[0], 18).pixmap(QSize(18, 18)))
        ikon.setFixedWidth(20)
        lay.addWidget(ikon)

        teks = QVBoxLayout()
        teks.setContentsMargins(0, 0, 0, 0)
        teks.setSpacing(0)
        teks.addWidget(QLabel(nama))

        ket = QLabel(f"{len(items)} item" + (f" · {jendela} jendela" if jendela else ""))
        ket.setObjectName("sub")
        teks.addWidget(ket)
        lay.addLayout(teks, 1)

        if jendela:
            btn = QPushButton("Tutup")
            btn.setObjectName("baris-aksi")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, n=nama: self.close_requested.emit(n))
            lay.addWidget(btn)

        baris.clicked.connect(lambda prof=profil: self.run_requested.emit(prof))
        return baris


class SecretsPanel(SlidePanel):
    """Satu panel Clipboard; laci dipilih lewat deretan keping di bawah judul."""

    def __init__(self, parent=None) -> None:
        super().__init__("Clipboard", 268, parent)
        self.clear_ms = 30000
        self._timer_bersih = []
        self._unlocked = False      # hanya sesi ini; mati lagi saat aplikasi ditutup
        self.laci_aktif = ""
        self.keping = []

        self.btn_kunci = QPushButton("🔓")
        self.btn_kunci.setObjectName("alat")
        self.btn_kunci.clicked.connect(self._klik_kunci)
        self.kepala.insertWidget(self.kepala.indexOf(self.btn_pin), self.btn_kunci)
        self._perbarui_kunci()

        # deretan keping nama laci, disisipkan antara kepala dan isi
        self.kotak_keping = QWidget()
        self.lay_keping = QGridLayout(self.kotak_keping)
        self.lay_keping.setContentsMargins(0, 0, 0, 2)
        self.lay_keping.setSpacing(4)
        self.luar.insertWidget(1, self.kotak_keping)

    # ---------- kunci tampilan ----------

    def _perbarui_kunci(self) -> None:
        if not secrets.lock_on():
            self.btn_kunci.setText("🔓")
            self.btn_kunci.setToolTip("Laci belum dilindungi PIN — klik untuk mengatur")
        else:
            self.btn_kunci.setText("🔒")
            self.btn_kunci.setToolTip("Kunci laci sekarang")

    def buka_kunci(self) -> bool:
        if self._unlocked or not secrets.lock_on():
            return True

        pin, ok = QInputDialog.getText(
            self, "Laci terkunci", "Masukkan PIN:", QLineEdit.Password
        )
        if not ok:
            return False
        if not secrets.check_pin(pin):
            self.pesan("PIN salah", 6, galat=True)
            return False

        self._unlocked = True
        self._perbarui_kunci()
        return True

    def _klik_kunci(self) -> None:
        if not secrets.lock_on():
            self.atur_pin()
            return
        self._unlocked = False
        self._perbarui_kunci()
        self.tutup()
        self.status.emit("laci dikunci", 5)

    def atur_pin(self) -> bool:
        if secrets.has_pin():
            lama, ok = QInputDialog.getText(
                self, "Ubah PIN", "PIN lama:", QLineEdit.Password
            )
            if not ok:
                return False
            if not secrets.check_pin(lama):
                QMessageBox.warning(self, "PIN salah", "PIN lama tidak cocok.")
                return False

        baru, ok = QInputDialog.getText(
            self, "PIN laci", "PIN baru (minimal 4 karakter):", QLineEdit.Password
        )
        if not ok:
            return False
        if len(baru) < 4:
            QMessageBox.warning(self, "PIN terlalu pendek", "Minimal 4 karakter.")
            return False

        ulang, ok = QInputDialog.getText(
            self, "PIN laci", "Ulangi PIN baru:", QLineEdit.Password
        )
        if not ok:
            return False
        if ulang != baru:
            QMessageBox.warning(self, "Tidak cocok", "Kedua PIN berbeda.")
            return False

        try:
            secrets.set_pin(baru)
        except OSError as e:
            QMessageBox.critical(self, "Gagal menyimpan PIN", str(e))
            return False

        self._unlocked = True
        self._perbarui_kunci()
        QMessageBox.information(
            self, "PIN tersimpan",
            "Laci kini terkunci saat aplikasi dijalankan ulang.\n\n"
            "Catatan: PIN ini mengunci tampilan, bukan datanya. Nilainya tetap "
            "dibuka otomatis untuk akun Windows ini.",
        )
        return True

    def hapus_pin(self) -> bool:
        if not secrets.has_pin():
            QMessageBox.information(self, "Kunci laci", "Belum ada PIN yang dipasang.")
            return False

        pin, ok = QInputDialog.getText(
            self, "Hapus kunci", "Masukkan PIN:", QLineEdit.Password
        )
        if not ok:
            return False
        if not secrets.check_pin(pin):
            QMessageBox.warning(self, "PIN salah", "PIN tidak cocok.")
            return False

        try:
            secrets.clear_pin()
        except OSError as e:
            QMessageBox.critical(self, "Gagal menghapus PIN", str(e))
            return False

        self._unlocked = True
        self._perbarui_kunci()
        self.pesan("kunci laci dihapus", 5)
        return True

    # ---------- isi ----------

    def muat(self, pilih: str = "") -> None:
        """Baca ulang dari berkas, susun keping laci, tampilkan laci terpilih."""
        drawers = secrets.load().get("drawers", [])
        nama = [d.get("name", "?") for d in drawers]

        if pilih not in nama:
            pilih = self.laci_aktif if self.laci_aktif in nama else (nama[0] if nama else "")
        self.laci_aktif = pilih

        self._susun_keping(nama)
        self._susun_isi(drawers, pilih)

    def _susun_keping(self, nama: list) -> None:
        while self.lay_keping.count():
            it = self.lay_keping.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.keping = []

        self.kotak_keping.setVisible(len(nama) > 1)
        if len(nama) <= 1:
            return

        for i, n in enumerate(nama):
            warna = TAB_COLORS[i % len(TAB_COLORS)]
            b = QPushButton(n)
            b.setCheckable(True)
            b.setChecked(n == self.laci_aktif)
            b.setCursor(Qt.PointingHandCursor)
            # warna aksen berbeda per laci, jadi stylesheet dipasang per keping
            b.setStyleSheet(
                "QPushButton { color:#a1a1aa; background:rgba(255,255,255,16);"
                " border:none; padding:2px 8px; border-radius:8px; font-size:10px; }"
                "QPushButton:hover { color:#ffffff; background:rgba(255,255,255,34); }"
                f"QPushButton:checked {{ color:#18181b; background:{warna};"
                " font-weight:600; }"
            )
            b.clicked.connect(lambda _=False, x=n: self.muat(x))
            self.lay_keping.addWidget(b, i // 3, i % 3)
            self.keping.append(b)

    def _susun_isi(self, drawers: list, nama: str) -> None:
        self._kosongkan_isi()

        if not nama:
            kosong = QLabel("Belum ada laci.\nKlik kanan widget → Editor laci…")
            kosong.setObjectName("kosong")
            kosong.setWordWrap(True)
            self.isi.addWidget(kosong)
            self.isi.addStretch(1)
            return

        items = []
        for d in drawers:
            if d.get("name") == nama:
                items = d.get("items", [])
                break

        if not items:
            kosong = QLabel(f"Laci “{nama}” masih kosong.")
            kosong.setObjectName("kosong")
            kosong.setWordWrap(True)
            self.isi.addWidget(kosong)
            self.isi.addStretch(1)
            return

        dalam = QWidget()
        lay = QVBoxLayout(dalam)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(1)

        # yang paling sering dipakai naik ke atas; urutan manual jadi penentu kedua
        urut = sorted(
            enumerate(items),
            key=lambda pair: (-int(pair[1].get("uses", 0)), pair[0]),
        )
        for _, it in urut:
            lay.addWidget(self._baris(nama, it))

        lay.addStretch(1)
        self.isi.addWidget(self.gulir(dalam))

    def _baris(self, laci: str, item: dict) -> QWidget:
        judul = item.get("title") or "(tanpa judul)"

        baris = Baris()
        lay = QHBoxLayout(baris)
        lay.setContentsMargins(5, 3, 5, 3)
        lay.setSpacing(6)

        lbl = QLabel(judul)
        lay.addWidget(lbl, 1)

        pakai = int(item.get("uses", 0))
        if pakai:
            hit = QLabel(str(pakai))
            hit.setObjectName("sub")
            lay.addWidget(hit)
            baris.tambah_hover(hit)

        btn = QPushButton("Lihat")
        btn.setObjectName("baris-aksi")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setCheckable(True)
        btn.toggled.connect(
            lambda tampil, l=lbl, b=btn, it=item, j=judul: self._lihat(tampil, l, b, it, j)
        )
        lay.addWidget(btn)
        baris.tambah_hover(btn)

        baris.clicked.connect(lambda it=item, l=laci: self._salin(l, it))
        return baris

    # ---------- aksi ----------

    def _lihat(self, tampil: bool, lbl: QLabel, btn: QPushButton,
               item: dict, judul: str) -> None:
        if not tampil:
            lbl.setText(judul)
            btn.setText("Lihat")
            return

        ok, nilai = secrets.reveal(item)
        if not ok:
            self.pesan(f"gagal membuka: {judul}", 8, galat=True)
            btn.setChecked(False)
            return

        lbl.setText(nilai)
        btn.setText("Tutup")

    def _salin(self, laci: str, item: dict) -> None:
        judul = item.get("title") or "entri"

        ok, nilai = secrets.reveal(item)
        if not ok:
            self.pesan(f"gagal membuka: {judul}", 8, galat=True)
            return

        disalin, alasan = clipboard.copy_private(nilai)
        if not disalin:
            self.pesan(f"gagal menyalin: {alasan}", 10, galat=True)
            return

        secrets.bump_use(laci, item.get("title", ""))
        item["uses"] = int(item.get("uses", 0)) + 1

        detik = self.clear_ms // 1000
        self.pesan(f"{judul} disalin · bersih {detik}s", 4)

        # hanya dibersihkan kalau isinya masih sama — salinan pengguna tidak diganggu
        t = QTimer(self)
        t.setSingleShot(True)
        t.timeout.connect(lambda n=nilai: clipboard.clear_if_matches(n))
        t.start(self.clear_ms)
        self._timer_bersih.append(t)
