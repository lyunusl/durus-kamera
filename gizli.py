"""Gizli değerler (ör. Telegram bot anahtarı): Windows DPAPI ile bu kullanıcıya şifrelenip veri klasörüne yazılır.

Değer genel.json'a, veritabanına ya da günlüğe yazılmaz. Dosya yalnızca aynı Windows kullanıcısı bu bilgisayarda
açabilir (CryptProtectData, kullanıcı kapsamı). Arayüze yalnızca son dört karakter gösterilir (ipucu()).

  veri/gizli/<ad>.dpapi
"""
from __future__ import annotations

import ctypes
import re
from ctypes import wintypes

import yollar

KLASOR = yollar.VERI / "gizli"
_EK = b"DurusKamera/gizli/1"  # ek entropi: başka programın aynı API ile açması zorlaşsın
_AD = re.compile(r"^[a-z0-9_-]{1,64}$")


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(veri: bytes) -> tuple[_Blob, ctypes.Array]:
    tampon = ctypes.create_string_buffer(veri, len(veri))
    return _Blob(len(veri), ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char))), tampon


def _cagir(islev, veri: bytes) -> bytes:
    giris, _t1 = _blob(veri)
    ek, _t2 = _blob(_EK)
    cikis = _Blob()
    if not islev(ctypes.byref(giris), None, ctypes.byref(ek), None, None, 0x1, ctypes.byref(cikis)):  # UI_FORBIDDEN
        raise OSError("Windows veri koruması (DPAPI) değeri işleyemedi.")
    try:
        return ctypes.string_at(cikis.pbData, cikis.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(cikis.pbData)


def _sifrele(veri: bytes) -> bytes:
    return _cagir(ctypes.windll.crypt32.CryptProtectData, veri)


def _coz(veri: bytes) -> bytes:
    return _cagir(ctypes.windll.crypt32.CryptUnprotectData, veri)


def _yol(ad: str):
    if not _AD.match(ad):
        raise ValueError("gizli değer adı geçersiz")
    return KLASOR / f"{ad}.dpapi"


def sakla(ad: str, deger: str) -> None:
    KLASOR.mkdir(parents=True, exist_ok=True)
    yol = _yol(ad)
    gecici = yol.with_suffix(".yeni")
    gecici.write_bytes(_sifrele(deger.encode("utf-8")))
    gecici.replace(yol)


def oku(ad: str) -> str | None:
    try:
        return _coz(_yol(ad).read_bytes()).decode("utf-8")
    except (OSError, ValueError):
        return None


def sil(ad: str) -> None:
    try:
        _yol(ad).unlink()
    except (OSError, ValueError):
        pass


def adlar() -> list[str]:
    return sorted(p.stem for p in KLASOR.glob("*.dpapi")) if KLASOR.is_dir() else []


def ipucu(deger: str | None) -> str:
    """Arayüzde gösterilecek maske: yalnızca son dört karakter."""
    return f"••••{deger[-4:]}" if deger and len(deger) >= 8 else ("••••" if deger else "")
