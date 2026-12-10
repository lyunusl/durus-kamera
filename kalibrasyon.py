"""Lamba ve hareket kalibrasyonu: kameradan birkaç saniyelik görüntü alır, motorun kendi ölçümüyle (durus_motor.lamba,
durus_motor.hareket) düzeyleri hesaplar ve kamera ayarına yazar. Panelde çalışır; Studio gerekmez.

Lamba kalibrasyonu: kullanıcı o anda yanan lambaları işaretler; işaretli lambaların "yanık", öbürlerinin "sönük" düzeyi
kaydedilir. Yanıp sönen lamba için yanık düzey en parlak çeyrekten alınır.
Hareket kalibrasyonu ("boştayken kalibre et"): makine dururken alınan görüntüden her hareket bölgesinin eşiği.
Video dosyasında `an` saniyesinden başlanır (dosyada lambaların istenen durumda olduğu an seçilir).
"""
from __future__ import annotations

import time

import kamera
import kurallar  # noqa: F401  (motoru içe aktarılabilir yapar)
from durus_motor import hareket, lamba

SURE_SN = 5.0


def kareler(ayar: dict, sifre: str | None, sure_sn: float = SURE_SN, an: float = 0.0, dur=None) -> list[tuple[float, object]]:
    """Kaynaktan `sure_sn` saniyelik kare: [(zaman sn, kare)]. Dosyada zaman videonun zamanıdır, canlıda duvar saati."""
    import cv2

    src, goster = kamera.kaynak(ayar, sifre)
    print("Görüntü alınıyor:", goster, flush=True)
    cap = kamera.ac(src)
    if not cap.isOpened():
        raise SystemExit("Kameraya bağlanılamadı. Önce “Bağlantıyı dene” ile kontrol edin.")
    out = []
    try:
        dosya = (ayar.get("kamera") or {}).get("tur") == "dosya"
        if dosya:
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            fps = fps if 1 <= fps <= 120 else 25.0
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(max(0.0, an) * fps))
            n = 0
            while n < sure_sn * fps:
                ok, fr = cap.read()
                if not ok:
                    break
                out.append((an + n / fps, fr))
                n += 1
        else:
            t0 = time.monotonic()
            while time.monotonic() - t0 < sure_sn + 10 and (not out or out[-1][0] < sure_sn):
                if dur is not None and dur.is_set():
                    break
                ok, fr = cap.read()
                if ok and fr is not None:
                    out.append((time.monotonic() - t0, fr))
    finally:
        cap.release()
    if len(out) < 3:
        raise SystemExit("Kameradan yeterli görüntü gelmedi.")
    print(f"{len(out)} kare alındı ({out[-1][0] - out[0][0]:.1f} sn).", flush=True)
    return out


def lambalar(ayar: dict, yanik_idler: list[str], kare_listesi) -> dict:
    """Lamba düzeylerini ölçer ve ayara yazar (ayar yerinde değişir). Dönüş: {id: {"v", "s", "yanik"}}."""
    tanimlar = [lm for lm in ayar.get("lambalar") or [] if len(lm.get("poly") or []) >= 3]
    if not tanimlar:
        raise SystemExit("Önce görüntü üzerinde en az bir lamba çizin.")
    ornek = lamba.kalibrasyon_ornekleri([fr for _, fr in kare_listesi], tanimlar)
    sonuc = {}
    for lm in tanimlar:
        yanik = lm.get("id") in yanik_idler
        duzey = lamba.kalibre_et(ornek.get(lm.get("id")) or [], yanik)
        if duzey is None:
            continue
        kal = dict(lm.get("kal") or {})
        kal["acik" if yanik else "kapali"] = duzey
        lm["kal"] = kal
        sonuc[lm.get("id")] = {**duzey, "yanik": yanik}
        print(f"  {lm.get('ad') or lm.get('id')}: {'yanık' if yanik else 'sönük'} parlaklık {duzey['v']:.0f}, doygunluk {duzey['s']:.0f}", flush=True)
    return sonuc


def hareket_bolgeleri(ayar: dict, kare_listesi) -> dict:
    """Boştaki hareket puanlarından eşik hesaplar ve ayara yazar. Dönüş: {id: {"ort", "std", "esik", "n"}}."""
    tanimlar = [hb for hb in ayar.get("hareket") or [] if len(hb.get("poly") or []) >= 3]
    if not tanimlar:
        raise SystemExit("Önce görüntü üzerinde en az bir hareket bölgesi çizin.")
    puanlar = hareket.kalibrasyon_puanlari(kare_listesi, tanimlar)
    sonuc = {}
    for hb in tanimlar:
        p = puanlar.get(hb.get("id")) or []
        if len(p) < 3:
            continue
        kal = hareket.esik_hesapla(p)
        hb["kal"] = kal
        sonuc[hb.get("id")] = kal
        print(f"  {hb.get('ad') or hb.get('id')}: boşta ortalama {kal['ort']:.2f}, eşik {kal['esik']:.2f}", flush=True)
    return sonuc
