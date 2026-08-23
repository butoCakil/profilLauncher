import ctypes
from ctypes import POINTER, byref, c_void_p, wintypes
from pathlib import Path, PureWindowsPath
from urllib.parse import urlparse

from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QStyle

SIIGBF_RESIZETOFIT = 0x00000000
SIIGBF_ICONONLY = 0x00000004
BI_RGB = 0
DIB_RGB_COLORS = 0
RPC_E_CHANGED_MODE = 0x80010106

ole32 = ctypes.windll.ole32
shell32 = ctypes.windll.shell32
gdi32 = ctypes.windll.gdi32
user32 = ctypes.windll.user32

_cache: dict[tuple[str, int], QIcon] = {}
_com_ready = False


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8),
    ]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wintypes.LONG), ("bmWidth", wintypes.LONG),
        ("bmHeight", wintypes.LONG), ("bmWidthBytes", wintypes.LONG),
        ("bmPlanes", wintypes.WORD), ("bmBitsPixel", wintypes.WORD),
        ("bmBits", c_void_p),
    ]


def _guid(s: str) -> GUID:
    g = GUID()
    ole32.CLSIDFromString(ctypes.c_wchar_p("{" + s + "}"), byref(g))
    return g


IID_ISIIF = _guid("BCC18B79-BA16-442F-80C4-8A59C30C463B")   # IShellItemImageFactory

shell32.SHCreateItemFromParsingName.argtypes = [
    ctypes.c_wchar_p, c_void_p, POINTER(GUID), POINTER(c_void_p)
]
shell32.SHCreateItemFromParsingName.restype = ctypes.HRESULT


def _ensure_com() -> None:
    global _com_ready
    if _com_ready:
        return
    hr = ole32.CoInitialize(None)
    # RPC_E_CHANGED_MODE = COM sudah diinisialisasi Qt dengan mode berbeda; tidak masalah
    if hr < 0 and (hr & 0xFFFFFFFF) != RPC_E_CHANGED_MODE:
        raise OSError(f"CoInitialize gagal, HRESULT=0x{hr & 0xFFFFFFFF:08X}")
    _com_ready = True


def _shell_image(parsing_name: str, size: int) -> QImage:
    _ensure_com()

    ppv = c_void_p()
    hr = shell32.SHCreateItemFromParsingName(
        parsing_name, None, byref(IID_ISIIF), byref(ppv)
    )
    if hr != 0 or not ppv:
        raise OSError(f"SHCreateItemFromParsingName gagal, 0x{hr & 0xFFFFFFFF:08X}")

    # panggil vtable manual: slot 2 = Release, slot 3 = GetImage
    vtbl = ctypes.cast(ppv, POINTER(POINTER(c_void_p))).contents
    GetImage = ctypes.WINFUNCTYPE(
        ctypes.HRESULT, c_void_p, SIZE, ctypes.c_int, POINTER(wintypes.HBITMAP)
    )(vtbl[3])
    Release = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vtbl[2])

    hbmp = wintypes.HBITMAP()
    try:
        hr = GetImage(
            ppv, SIZE(size, size), SIIGBF_RESIZETOFIT | SIIGBF_ICONONLY, byref(hbmp)
        )
    finally:
        Release(ppv)

    if hr != 0 or not hbmp:
        raise OSError(f"GetImage gagal, 0x{hr & 0xFFFFFFFF:08X}")

    try:
        bm = BITMAP()
        gdi32.GetObjectW(hbmp, ctypes.sizeof(BITMAP), byref(bm))
        w, h = bm.bmWidth, bm.bmHeight

        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = -h              # negatif = baris atas ke bawah
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        bi.bmiHeader.biCompression = BI_RGB

        buf = ctypes.create_string_buffer(w * h * 4)
        hdc = user32.GetDC(None)
        try:
            if gdi32.GetDIBits(hdc, hbmp, 0, h, buf, byref(bi), DIB_RGB_COLORS) == 0:
                raise OSError("GetDIBits gagal")
        finally:
            user32.ReleaseDC(None, hdc)

        # shell mengembalikan BGRA premultiplied
        img = QImage(bytes(buf), w, h, w * 4, QImage.Format_ARGB32_Premultiplied)
        return img.copy()                       # lepas dari buffer sementara
    finally:
        gdi32.DeleteObject(hbmp)


def _fallback(kind: str) -> QIcon:
    style = QApplication.style()
    pilihan = {
        "url": QStyle.StandardPixmap.SP_DriveNetIcon,
        "folder": QStyle.StandardPixmap.SP_DirIcon,
    }
    return style.standardIcon(pilihan.get(kind, QStyle.StandardPixmap.SP_FileIcon))


def parsing_name_for(item: dict) -> str | None:
    """Nama yang dikenali shell untuk item profil, atau None kalau tidak ada."""
    itype = item.get("type", "")
    target = item.get("target", "")
    if not target:
        return None
    if itype == "appid":
        return f"shell:AppsFolder\\{target}"
    if itype in ("exe", "lnk", "file"):
        # QFileDialog mengembalikan path dengan garis miring depan;
        # SHCreateItemFromParsingName menuntut separator Windows
        return str(PureWindowsPath(target))
    return None                                 # url tidak punya shell item


def icon_for(item: dict, size: int = 32) -> QIcon:
    """Ikon untuk satu item profil atau satu launcher hasil scan. Selalu mengembalikan QIcon."""
    name = parsing_name_for(item)
    if name is None:
        kind = "url" if item.get("type") == "url" else "file"
        return _fallback(kind)

    key = (name.casefold(), size)
    cached = _cache.get(key)
    if cached is not None:
        return cached

    try:
        icon = QIcon(QPixmap.fromImage(_shell_image(name, size)))
    except Exception:
        # target hilang, akses ditolak, atau shell tidak punya ikon untuknya
        icon = _fallback("folder" if Path(name).is_dir() else "file")

    _cache[key] = icon
    return icon


def display_name(item: dict) -> str:
    """Nama tampilan: yang tersimpan di profil, atau diturunkan dari target."""
    saved = (item.get("name") or "").strip()
    if saved:
        return saved

    itype = item.get("type", "")
    target = item.get("target", "")
    if itype == "url":
        host = urlparse(target).netloc
        return host or target
    if itype == "appid":
        return target.split("!")[0].split("_")[0] or target
    if not target:
        return "(kosong)"
    p = Path(target)
    return p.stem if p.suffix else p.name or target