"""AugeLab Studio'daki motorun bıraktığı kayıtları (veri/kuyruk/*.json) veritabanına alır.

Kayıt türleri:
  parca   durum parçası: açılışta "bit" boş, kapanışta dolu; aynı `kimlik` ile gelir
  olcum   30 sn'lik özet (durum süreleri, lamba ve hareket düzeyleri, o anki parça)
  cevrim  deneysel çevrim sayacının bir çevrimi
  nabiz   sahne çalışıyor (son kayıt anını ve o anki durumu yeniler)
  hata    Studio'daki analiz çalışmıyor (lisans, model)
  bitti   akış bitti
"""
from __future__ import annotations

import json
import threading
import time

import depo
import yollar

KLASOR = yollar.VERI / "kuyruk"
# Koşuya göre ayrı tutulur: aynı kamerada önceki koşudan geç gelen bir kayıt, güncel koşunun kaydının üstüne yazılmaz.
BITENLER: dict[str, dict[str, float]] = {}  # kamera → {koşu numarası: akışının bittiği an}
SON_KAYIT: dict[str, float] = {}            # kamera → son kayıt alınan an
HATALAR: dict[str, dict[str, str]] = {}     # kamera → {koşu numarası: neden}: Studio'daki analiz çalışmıyor
CANLI: dict[str, dict] = {}                 # kamera → son ölçüm (lamba ve hareket düzeyleri; kalibrasyon ekranı için)
_KILIT = threading.Lock()


def _parca(k: dict, ornek: bool) -> dict | None:
    """Parçayı ekler ya da kapatır. Yeni açılan parçayı (durum değişimi) döndürür."""
    var = depo.sor("SELECT id FROM parca WHERE kimlik = ?", k["kimlik"])
    if var:
        depo.yaz("UPDATE parca SET bit = ?, sure_sn = ?, neden = COALESCE(?, neden), ipucu = COALESCE(?, ipucu), kare = COALESCE(?, kare) "
                 "WHERE id = ?", k.get("bit"), float(k.get("sure") or 0), k.get("neden"), k.get("ipucu"), k.get("kare"), var[0]["id"])
        return None
    kayit = {"kimlik": k["kimlik"], "kamera": k["kamera"], "kamera_ad": k.get("kamera_ad") or k["kamera"], "durum": k["durum"],
             "neden": k.get("neden"), "ipucu": k.get("ipucu"), "bas": k["bas"], "bit": k.get("bit"), "sure_sn": float(k.get("sure") or 0),
             "kare": k.get("kare"), "ornek": int(ornek), "kosu": k.get("kosu")}
    # aynı kamerada hâlâ açık görünen eski parça (sahne kapanış kaydı bırakamadıysa) bu parçanın başında kapanır
    depo.yaz("UPDATE parca SET bit = ?, sure_sn = MAX(0, (julianday(?) - julianday(bas)) * 86400) WHERE kamera = ? AND bit IS NULL AND bas <= ?",
             kayit["bas"], kayit["bas"], kayit["kamera"], kayit["bas"])
    kayit["id"] = depo.ekle("parca", kayit)
    return kayit if kayit["bit"] is None else None


def al() -> list[dict]:
    """Kuyruktaki kayıtları sırayla içeri alır. Dönüş: yeni açılan parçalar (durum değişimleri; çıkışlara iletilir)."""
    yeni: list[dict] = []
    if not KLASOR.is_dir():
        return yeni
    ornekler = set(yollar.ORNEK_ADLARI)
    with _KILIT:
        for dosya in sorted(KLASOR.glob("*.json")):
            try:
                k = json.loads(dosya.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue  # yazımı sürüyor olabilir; bir sonraki turda
            try:
                kamera = k.get("kamera", "")
                SON_KAYIT[kamera] = time.time()
                tur = k.get("tur")
                if tur == "parca":
                    p = _parca(k, kamera in ornekler)
                    if p is not None:
                        yeni.append(p)
                elif tur == "olcum":
                    depo.ekle("olcum", {
                        "kamera": kamera, "zaman": k["zaman"], "durum": k.get("durum"), "sureler": k.get("sureler") or {},
                        "cevrim": int(k.get("cevrim") or 0), "ayrinti": {"lambalar": k.get("lambalar") or [], "hareket": k.get("hareket") or []},
                        "son_kare": k.get("son_kare"), "ornek": int(kamera in ornekler)})
                    CANLI[kamera] = {"an": time.time(), "lambalar": k.get("lambalar") or [], "hareket": k.get("hareket") or []}
                elif tur == "cevrim":
                    depo.ekle("cevrim", {"kamera": kamera, "zaman": k["zaman"], "sure_sn": float(k.get("sure") or 0), "ornek": int(kamera in ornekler)})
                elif tur == "nabiz":
                    CANLI.setdefault(kamera, {})["nabiz"] = time.time()
                elif tur == "bitti":
                    BITENLER.setdefault(kamera, {})[str(k.get("kosu") or "")] = time.time()
                elif tur == "hata":
                    HATALAR.setdefault(kamera, {})[str(k.get("kosu") or "")] = str(k.get("metin") or "bilinmiyor")
            except (KeyError, TypeError, ValueError):
                import sys
                import traceback

                traceback.print_exc(file=sys.__stderr__)
            finally:
                dosya.unlink(missing_ok=True)
    return yeni


def _kosunun(kayitlar: dict | None, kosu: str):
    """Bu koşunun kaydı: yalnızca numarası tutan kayıt. Başka koşunun ya da numarasız bir kaydın numaralı koşuya sayılması
    engellenir. Koşu numarası verilmediyse (geliştirme komutları) numarasız kayıt, o da yoksa kameranın herhangi bir kaydı sayılır."""
    if not kayitlar:
        return None
    if kosu:
        return kayitlar.get(kosu)
    return kayitlar[""] if "" in kayitlar else next(iter(kayitlar.values()))


def kosu_bitti(kod: str, kosu: str = "") -> bool:
    """Bu koşunun akışı bitti mi ("bitti" kaydı içeri alındı mı)."""
    return _kosunun(BITENLER.get(kod), kosu) is not None


def kosu_hatasi(kod: str, kosu: str = "") -> str | None:
    """Bu koşuda Studio'daki tespitin çalışmadığını bildiren kayıt geldiyse nedeni; önceki koşudan kalan kayıt sayılmaz."""
    return _kosunun(HATALAR.get(kod), kosu)


BOSALMA_SN = 300.0  # bosalsin'in varsayılan bekleme süresi


def _kameranin(ad: str, kod: str) -> bool:
    """Kuyruk dosyası bu kameranın mı. Motor dosyayı <20 haneli zaman>_<kod>_<sıra>.json (yazarken .tmp) adıyla bırakır; kod
    "_" içerebilir. Yalnızca "*_<kod>_*" kalıbına bakılsaydı "ana_giris" kamerasının kayıtları "giris" kamerasına da sayılır,
    biri canlı izlenirken öbürünün kuyruğu hiç boşalmamış görünürdü."""
    govde = ad.rsplit(".", 1)[0]
    return len(govde) > 21 and govde[:20].isdigit() and govde[20] == "_" and govde[21:].rsplit("_", 1)[0] == kod


def bosalsin(kod: str, en_cok: float | None = None, sakin: float = 1.5) -> bool:
    """Bu kameranın kuyruktaki bütün kayıtları içeri alınana kadar bekler. Sahne durdurulduktan sonra çağrılır.

    Boş sayılması için kuyrukta bu kameraya ait dosya (yazımı süren .tmp dahil) `sakin` saniye boyunca hiç bulunmamalı ve
    içeri alma kilidi boşta olmalıdır: içeri alma kilit altında yapılır. `en_cok` saniye (verilmezse
    BOSALMA_SN) dolarsa False döner; çağıran bu durumda temizlik yapmamalıdır (işlenmemiş kayıtlar
    olabilir). Süre monotonik saatle ölçülür ve kilit, kalan süre kadar beklenerek edinilir."""
    son = time.monotonic() + (BOSALMA_SN if en_cok is None else en_cok)
    bos_basi = None
    while True:
        kalan = son - time.monotonic()
        if kalan <= 0 or not _KILIT.acquire(timeout=kalan):
            return False
        try:
            bos = not KLASOR.is_dir() or not any(_kameranin(p.name, kod) for p in KLASOR.glob(f"*_{kod}_*"))
        finally:
            _KILIT.release()
        simdi = time.monotonic()
        if not bos:
            bos_basi = None
        elif bos_basi is None:
            bos_basi = simdi
        elif simdi - bos_basi >= sakin:
            return True
        time.sleep(max(0.0, min(0.2, son - time.monotonic())))


def surekli(dur: threading.Event, yeni_parca=None) -> None:
    """Arka plan döngüsü: kuyruğu saniyede bir boşaltır; `yeni_parca(parçalar)` çıkışları tetikler."""
    while not dur.is_set():
        try:
            yeni = al()
            if yeni and yeni_parca is not None:
                yeni_parca(yeni)
        except Exception:
            import sys
            import traceback

            traceback.print_exc(file=sys.__stderr__)
        dur.wait(1.0)
