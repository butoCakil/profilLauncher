from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

COLOR_OK = QColor("#4ade80")
COLOR_WARN = QColor("#fbbf24")
COLOR_CRIT = QColor("#f87171")
COLOR_TRACK = QColor(255, 255, 255, 38)
COLOR_DOWN = QColor("#60a5fa")
COLOR_UP = QColor("#f472b6")


def level_color(pct: float, invert: bool = False) -> QColor:
    """invert=True untuk metrik yang tinggi = baik, misal baterai."""
    if invert:
        if pct <= 15:
            return COLOR_CRIT
        if pct <= 35:
            return COLOR_WARN
        return COLOR_OK
    if pct >= 90:
        return COLOR_CRIT
    if pct >= 70:
        return COLOR_WARN
    return COLOR_OK


class PercentBar(QWidget):
    """Bar horizontal 0-100%, warnanya mengikuti tingkat pemakaian."""

    def __init__(self, width: int = 44, height: int = 9, invert: bool = False,
                 parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(width, height)
        self._value = None
        self._invert = invert           # baterai: rendah = merah, tinggi = hijau

    def set_value(self, pct: float | None) -> None:
        self._value = pct
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        track = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        radius = track.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(COLOR_TRACK)
        p.drawRoundedRect(track, radius, radius)

        if self._value is None:
            return

        frac = max(0.0, min(1.0, self._value / 100.0))
        if frac <= 0:
            return

        # lebar minimal setinggi bar, supaya nilai kecil tidak jadi bentuk gepeng
        w = max(track.height(), track.width() * frac)
        p.setBrush(level_color(self._value, self._invert))
        p.drawRoundedRect(QRectF(track.left(), track.top(), w, track.height()), radius, radius)


class Sparkline(QWidget):
    """Grafik garis ringkas. Data dipasok dari luar agar riwayat tidak hilang saat mode berganti."""

    def __init__(self, width: int = 62, height: int = 16, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(width, height)
        self._series = []          # list of (values, QColor)
        self._fixed_max = None

    def set_series(self, series: list, fixed_max: float | None = None) -> None:
        self._series = series
        self._fixed_max = fixed_max
        self.update()

    def paintEvent(self, event) -> None:
        if not self._series:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        if self._fixed_max is not None:
            top = self._fixed_max
        else:
            top = max((max(v) for v, _ in self._series if v), default=0.0)
        top = max(top, 1.0)        # cegah pembagian nol saat semua nilai 0

        w = self.width() - 1
        h = self.height() - 2

        for values, color in self._series:
            if len(values) < 2:
                continue
            step = w / (len(values) - 1)
            path = QPainterPath()
            for i, v in enumerate(values):
                y = 1 + h - (max(0.0, min(v, top)) / top) * h
                point = QPointF(i * step, y)
                if i == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
            pen = QPen(color, 1.3)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPath(path)