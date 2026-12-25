import base64
import ctypes
import hashlib
import hmac
import json
import os
from ctypes import wintypes

from .paths import data_dir

crypt32 = ctypes.windll.crypt32
kernel32 = ctypes.windll.kernel32

CRYPTPROTECT_UI_FORBIDDEN = 0x01
SECRETS_PATH = data_dir() / "secrets.json"

# Entropi tambahan: mengikat ciphertext ke aplikasi ini, sehingga program lain
# yang berjalan sebagai pengguna yang sama tidak bisa mendekripsi begitu saja.
# Ini lapisan tipis, bukan perlindungan sungguhan — nilainya ada di kode.
ENTROPY = b"ProfileLauncher.secrets.v1"


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _to_blob(data: bytes):
    """Buffer harus tetap direferensikan selama blob dipakai."""
    buf = ctypes.create_string_buffer(data, len(data))
    blob = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    return blob, buf


def _from_blob(blob: DATA_BLOB) -> bytes:
    hasil = ctypes.string_at(blob.pbData, blob.cbData)
    kernel32.LocalFree(blob.pbData)
    return hasil


def encrypt(teks: str) -> str:
    """Enkripsi dengan DPAPI, terikat akun Windows. Hasilnya base64."""
    masuk, _buf1 = _to_blob(teks.encode("utf-8"))
    ent, _buf2 = _to_blob(ENTROPY)
    keluar = DATA_BLOB()

    ok = crypt32.CryptProtectData(
        ctypes.byref(masuk), None, ctypes.byref(ent),
        None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(keluar),
    )
    if not ok:
        raise OSError(f"CryptProtectData gagal (kode {ctypes.GetLastError()})")

    return base64.b64encode(_from_blob(keluar)).decode("ascii")


def decrypt(sandi: str) -> str:
    """Kebalikan encrypt. Gagal kalau dijalankan di akun atau mesin berbeda."""
    masuk, _buf1 = _to_blob(base64.b64decode(sandi))
    ent, _buf2 = _to_blob(ENTROPY)
    keluar = DATA_BLOB()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(masuk), None, ctypes.byref(ent),
        None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(keluar),
    )
    if not ok:
        raise OSError(f"CryptUnprotectData gagal (kode {ctypes.GetLastError()})")

    return _from_blob(keluar).decode("utf-8")


# ---------- penyimpanan ----------

def load() -> dict:
    """Struktur: {"drawers": [{"name": str, "items": [{"title": str, "value": <terenkripsi>}]}]}"""
    try:
        data = json.loads(SECRETS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"drawers": []}
    return data if isinstance(data, dict) else {"drawers": []}


def save(data: dict) -> None:
    tmp = SECRETS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(SECRETS_PATH)       # atomic: cegah berkas korup kalau mati listrik


def reveal(item: dict) -> tuple[bool, str]:
    """Ambil nilai asli sebuah entri. (berhasil, nilai_atau_pesan_error)"""
    sandi = item.get("value", "")
    if not sandi:
        return True, ""             # entri baru yang belum diisi, bukan kegagalan
    try:
        return True, decrypt(sandi)
    except Exception as e:
        return False, f"gagal mendekripsi: {e}"


# ---------- kunci tampilan ----------
#
# PIN ini HANYA mengunci antarmuka, bukan datanya. Nilainya tetap dibuka DPAPI
# untuk akun Windows ini, jadi siapa pun yang bisa membaca secrets.json dan
# menjalankan Python di akun yang sama tetap bisa membukanya. Gunanya menahan
# orang yang menemukan laptop sedang menyala, bukan menahan serangan teknis.
# PIN lupa? Hapus bagian "lock" di secrets.json, datanya tidak terpengaruh.

PBKDF2_ROUNDS = 200_000


def _hash_pin(pin: str, salt: bytes) -> str:
    sidik = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return base64.b64encode(sidik).decode("ascii")


def _lock_info() -> dict:
    info = load().get("lock")
    return info if isinstance(info, dict) else {}


def has_pin() -> bool:
    info = _lock_info()
    return bool(info.get("salt") and info.get("hash"))


def lock_on() -> bool:
    """True kalau laci dilindungi PIN."""
    return bool(_lock_info().get("on")) and has_pin()


def check_pin(pin: str) -> bool:
    info = _lock_info()
    try:
        salt = base64.b64decode(info.get("salt", ""))
    except Exception:
        return False
    simpan = info.get("hash", "")
    if not salt or not simpan:
        return False
    # compare_digest: hindari kebocoran lewat lama waktu perbandingan
    return hmac.compare_digest(_hash_pin(pin, salt), simpan)


def set_pin(pin: str) -> None:
    data = load()
    salt = os.urandom(16)
    data["lock"] = {
        "salt": base64.b64encode(salt).decode("ascii"),
        "hash": _hash_pin(pin, salt),
        "on": True,
    }
    save(data)


def clear_pin() -> None:
    data = load()
    data.pop("lock", None)
    save(data)


def bump_use(drawer_name: str, title: str) -> None:
    """Catat pemakaian entri, agar yang sering dipakai naik ke atas di panel.

    Hanya hitungan, bukan isi — jadi tidak perlu dienkripsi.
    """
    data = load()
    for d in data.get("drawers", []):
        if d.get("name") != drawer_name:
            continue
        for it in d.get("items", []):
            if it.get("title") == title:
                it["uses"] = int(it.get("uses", 0)) + 1
                try:
                    save(data)
                except OSError:
                    pass        # gagal mencatat bukan alasan menggagalkan salinan
                return