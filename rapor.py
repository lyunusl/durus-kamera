"""Veritabanından ekranlar için özetler: Kontrol Odası, Duruşlar, Raporlar (zaman çizelgesi, kullanılabilirlik, Pareto,
OEE) ve Excel.

Hesaplar (hepsi vardiya planındaki planlı süre içinde; molalar planlı süreye girmez):
  planlı süre        vardiyalar − molalar (plan boşsa bütün süre)
  izlenen süre       planlı sürenin durum bilgisi olan kısmı (kamera izlenmediyse ya da görüntü yoksa girmez)
  kullanılabilirlik  ÇALIŞIYOR süresi / izlenen süre                                   (ölçülen)
  performans         ideal çevrim süresi × çevrim sayısı / ÇALIŞIYOR süresi          (çevrim sayısı ölçülen ama deneysel,
                                                                                       ideal çevrim süresi girilen)
  kalite             (toplam − hatalı) / toplam; toplam girilmediyse çevrim sayısı      (girilen)
  OEE                kullanılabilirlik × performans × kalite (üçü de varsa)
Duruş: ÇALIŞIYOR dışındaki bir durumda (BİLİNMİYOR ve vardiya dışı KAPALI hariç) en az `durus_en_az_sn` geçen parça.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from collections import defaultdict
from pathlib import Path

import depo
import kurallar
import yollar
from durus_motor import vardiya

DURUS_DISI = ("CALISIYOR", "BILINMIYOR")
ETIKETSIZ = "Etiketsiz"


def _z(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def _iso(z: dt.datetime) -> str:
    return z.replace(microsecond=0).isoformat()


def aralik(q: dict) -> tuple[dt.datetime, dt.datetime]:
    """İstekten zaman aralığı [bas, bit): bas/bit (YYYY-AA-GG, bit dahil) ya da son `gun` gün (bugün dahil, şu ana kadar)."""
    simdi = dt.datetime.now().replace(microsecond=0)
    if q.get("bas") and q.get("bit"):
        bas = dt.datetime.fromisoformat(str(q["bas"])[:10])
        bit = dt.datetime.fromisoformat(str(q["bit"])[:10]) + dt.timedelta(days=1)
        return bas, min(bit, max(simdi, bas))
    try:
        gun = max(1, min(730, int(q.get("gun", 1))))
    except (TypeError, ValueError):
        gun = 1
    bas = (simdi - dt.timedelta(days=gun - 1)).replace(hour=0, minute=0, second=0)
    return bas, simdi


def plan() -> dict:
    return depo.genel().get("vardiya_plani") or {"gunler": {}}


def kamera_ayari(kod: str) -> dict:
    try:
        return json.loads((yollar.AYAR / f"{kod}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def parcalar(bas: dt.datetime, bit: dt.datetime, kamera: str | None = None) -> list[dict]:
    """[bas, bit) ile kesişen parçalar (eskiden yeniye)."""
    sql = "SELECT * FROM parca WHERE bas < ? AND (bit IS NULL OR bit > ?)"
    p: list = [_iso(bit), _iso(bas)]
    if kamera:
        sql += " AND kamera = ?"
        p.append(kamera)
    return depo.sor(sql + " ORDER BY bas, id", *p)


def _son(p: dict, simdi: dt.datetime) -> dt.datetime:
    """Parçanın bitişi; sürüyorsa şimdi."""
    return _z(p["bit"]) if p.get("bit") else max(simdi, _z(p["bas"]))


def _kesisim(a0, a1, b0, b1) -> float:
    return max(0.0, (min(a1, b1) - max(a0, b0)).total_seconds())


def _planli(bas, bit, vardiya_adi: str | None = None):
    araliklar = vardiya.araliklar(plan(), bas, bit)
    if vardiya_adi:
        araliklar = [a for a in araliklar if a[2] == vardiya_adi]
    return araliklar


def durus_mu(p: dict) -> bool:
    return p["durum"] not in DURUS_DISI and not (p["durum"] == "KAPALI" and p.get("neden") == "vardiya_disi")


def makine_ozeti(kod: str, bas: dt.datetime, bit: dt.datetime, vardiya_adi: str | None = None, ps: list[dict] | None = None) -> dict:
    """Bir makinenin [bas, bit) içindeki planlı süre özeti (kullanılabilirlik, duruşlar, OEE)."""
    simdi = dt.datetime.now()
    ayar = kamera_ayari(kod)
    p_ = kurallar.ayarlar(ayar)
    en_az = float(p_["durus_en_az_sn"])
    planli = _planli(bas, bit, vardiya_adi)
    ps = parcalar(bas, bit, kod) if ps is None else ps
    sureler: dict[str, float] = defaultdict(float)
    etiketler: dict[str, dict] = defaultdict(lambda: {"sn": 0.0, "n": 0})
    duruslar = []
    for p in ps:
        pb, pe = _z(p["bas"]), _son(p, simdi)
        icinde = sum(_kesisim(pb, pe, a, b) for a, b, _ in planli)
        sureler[p["durum"]] += icinde
        toplam = (pe - pb).total_seconds()
        if durus_mu(p) and toplam >= en_az and icinde > 0:
            duruslar.append({**p, "sure_sn": round(toplam, 1), "planli_sn": round(icinde, 1), "suruyor": not p.get("bit")})
            e = etiketler[p.get("etiket") or ETIKETSIZ]
            e["sn"] += icinde
            e["n"] += 1
    planli_sn = sum((b - a).total_seconds() for a, b, _ in planli)
    izlenen = sum(v for k, v in sureler.items() if k != "BILINMIYOR")
    calisma = sureler.get("CALISIYOR", 0.0)
    a = calisma / izlenen if izlenen > 0 else None
    # çevrimler (deneysel) ve performans
    cevrim = 0
    if p_["cevrim"] and planli:
        for c in depo.sor("SELECT zaman FROM cevrim WHERE kamera = ? AND zaman >= ? AND zaman < ?", kod, _iso(bas), _iso(bit)):
            z = _z(c["zaman"])
            cevrim += any(x <= z < y for x, y, _ in planli)
    ideal = (ayar.get("uretim") or {}).get("ideal_cevrim_sn")
    perf = None
    if ideal and p_["cevrim"] and calisma > 0:
        perf = float(ideal) * cevrim / calisma
    # kalite (elle girilen)
    kal = depo.sor("SELECT SUM(toplam) AS toplam, SUM(hatali) AS hatali, COUNT(*) AS n FROM kalite WHERE kamera = ? AND tarih >= ? AND tarih <= ?"
                   + (" AND vardiya = ?" if vardiya_adi else ""), kod, bas.date().isoformat(),
                   (bit - dt.timedelta(microseconds=1)).date().isoformat(), *([vardiya_adi] if vardiya_adi else []))[0]
    kalite = None
    toplam_adet = kal["toplam"] if kal["toplam"] else (cevrim if p_["cevrim"] else None)
    if kal["n"] and toplam_adet:
        kalite = max(0.0, (toplam_adet - (kal["hatali"] or 0)) / toplam_adet)
    oee = a * perf * kalite if None not in (a, perf, kalite) else None
    return {
        "kod": kod, "ad": ayar.get("ad", kod), "planli_sn": round(planli_sn), "izlenen_sn": round(izlenen),
        "kapsam": round(izlenen / planli_sn, 4) if planli_sn else None,
        "sureler": {k: round(v) for k, v in sureler.items()}, "calisma_sn": round(calisma),
        "kullanilabilirlik": None if a is None else round(a, 4),
        "durus_sayisi": len(duruslar), "durus_sn": round(sum(d["planli_sn"] for d in duruslar)),
        "etiketsiz": sum(1 for d in duruslar if not d.get("etiket")),
        "cevrim": cevrim if p_["cevrim"] else None,
        "cevrim_saat": round(cevrim / (calisma / 3600), 1) if p_["cevrim"] and calisma >= 60 else None,
        "ideal_cevrim_sn": ideal, "performans": None if perf is None else round(perf, 4),
        "kalite": None if kalite is None else round(kalite, 4), "kalite_girdi": {"toplam": kal["toplam"], "hatali": kal["hatali"]} if kal["n"] else None,
        "oee": None if oee is None else round(oee, 4),
        "kaynak": {"kullanilabilirlik": "olculen", "performans": "olculen+girilen", "kalite": "girilen"},
        "pareto": pareto_sirala(etiketler),
        "duruslar": duruslar,
    }


def pareto_sirala(etiketler: dict) -> list[dict]:
    out = sorted(({"etiket": k, "sn": round(v["sn"]), "n": v["n"]} for k, v in etiketler.items()), key=lambda x: -x["sn"])
    toplam = sum(x["sn"] for x in out) or 1
    birikim = 0
    for x in out:
        birikim += x["sn"]
        x["oran"] = round(x["sn"] / toplam, 4)
        x["birikim"] = round(birikim / toplam, 4)
    return out


def kamera_kodlari() -> list[str]:
    return sorted(y.stem for y in yollar.AYAR.glob("*.json") if not y.stem.startswith("_"))


def kameralar() -> list[dict]:
    """Ayar dosyası olan kameralar, şu anki durumları ve bugünkü kullanılabilirlik (Kontrol Odası)."""
    import kuyruk

    out = []
    simdi = dt.datetime.now()
    bugun = simdi.replace(hour=0, minute=0, second=0, microsecond=0)
    pl = plan()
    for kod in kamera_kodlari():
        a = kamera_ayari(kod)
        if not a:
            continue
        son = depo.sor("SELECT * FROM parca WHERE kamera = ? ORDER BY bas DESC, id DESC LIMIT 1", kod)
        son = son[0] if son else None
        kare = yollar.AYAR / f"_kare_{kod}.jpg"
        son_kare = yollar.CIKTI / kod / "son_kare.jpg"
        canli = time.time() - kuyruk.SON_KAYIT.get(kod, 0.0) < 30
        durum = son["durum"] if son else None
        sure = None
        if son:
            sure = ((_z(son["bit"]) if son["bit"] else simdi) - _z(son["bas"])).total_seconds()
        if canli and not vardiya.vardiyada(pl, simdi):
            durum = "KAPALI"
        oz = makine_ozeti(kod, bugun, simdi)
        out.append({
            "kod": kod, "ad": a.get("ad", kod), "tur": (a.get("kamera") or {}).get("tur", "rtsp"),
            "lamba": len(a.get("lambalar") or []), "hareket": len(a.get("hareket") or []),
            "operator": bool(len(((a.get("operator") or {}).get("poly")) or []) >= 3),
            "kalibre": _kalibre_mi(a),
            "durum": durum, "neden": son.get("ipucu") if son else None, "sure_sn": round(sure) if sure is not None else None,
            "acik": bool(son and not son["bit"]), "canli": canli, "son_veri": (son["bit"] or son["bas"]) if son else None,
            "bugun": {k: oz[k] for k in ("kullanilabilirlik", "durus_sayisi", "durus_sn", "calisma_sn", "planli_sn", "izlenen_sn", "etiketsiz")},
            "son_kare": f"/cikti/{kod}/son_kare.jpg?t={son_kare.stat().st_mtime_ns // 1_000_000}" if son_kare.exists() else None,
            "ayar_karesi": f"/ayar/{kare.name}?t={int(kare.stat().st_mtime)}" if kare.exists() else None,
            "ornek": kod in yollar.ORNEK_ADLARI,
        })
    return out


def _kalibre_mi(a: dict) -> dict:
    lm = a.get("lambalar") or []
    hb = a.get("hareket") or []
    return {"lamba": all((x.get("kal") or {}).get("kapali") for x in lm) if lm else None,
            "hareket": all(x.get("esik") not in (None, "") or (x.get("kal") or {}).get("esik") is not None for x in hb) if hb else None}


def duruslar(q: dict) -> dict:
    """Duruş listesi (yeniden eskiye) ve neden etiketleri."""
    bas, bit = aralik(q)
    kodlar = [q["kamera"]] if q.get("kamera") else kamera_kodlari()
    hepsi = []
    for kod in kodlar:
        oz = makine_ozeti(kod, bas, bit, q.get("vardiya") or None)
        hepsi += oz["duruslar"]
    if q.get("etiketsiz"):
        hepsi = [d for d in hepsi if not d.get("etiket")]
    hepsi.sort(key=lambda d: d["bas"], reverse=True)
    return {"bas": _iso(bas), "bit": _iso(bit), "duruslar": hepsi[: int(q.get("sinir") or 500)], "nedenler": depo.genel()["nedenler"]}


def zaman_cizelgesi(kod: str, gun: dt.date) -> dict:
    """Bir günün zaman çizelgesi: parçalar (gün sınırında kesilmiş) ve planlı aralıklar."""
    bas = dt.datetime.combine(gun, dt.time())
    bit = bas + dt.timedelta(days=1)
    simdi = dt.datetime.now()
    out = []
    for p in parcalar(bas, min(bit, max(simdi, bas)), kod):
        pb, pe = max(_z(p["bas"]), bas), min(_son(p, simdi), bit)
        if pe > pb:
            out.append({"durum": p["durum"], "bas": _iso(pb), "bit": _iso(pe), "ipucu": p.get("ipucu"), "etiket": p.get("etiket"), "id": p["id"]})
    return {"gun": gun.isoformat(), "parcalar": out, "planli": [{"bas": _iso(a), "bit": _iso(b), "ad": ad} for a, b, ad in vardiya.araliklar(plan(), bas, bit)]}


def rapor(q: dict) -> dict:
    """Makine başına özet + gün başına zaman çizelgesi + toplam Pareto."""
    bas, bit = aralik(q)
    kodlar = [q["kamera"]] if q.get("kamera") else kamera_kodlari()
    makineler = [makine_ozeti(k, bas, bit, q.get("vardiya") or None) for k in kodlar]
    tum: dict[str, dict] = defaultdict(lambda: {"sn": 0.0, "n": 0})
    for m in makineler:
        for x in m["pareto"]:
            tum[x["etiket"]]["sn"] += x["sn"]
            tum[x["etiket"]]["n"] += x["n"]
        m.pop("duruslar")
    gunler = []
    g = bas.date()
    while g <= (bit - dt.timedelta(seconds=1)).date() and len(gunler) < 31:
        gunler.append(g)
        g += dt.timedelta(days=1)
    cizelgeler = {k: [zaman_cizelgesi(k, g) for g in gunler] for k in kodlar} if len(gunler) <= 7 else {}
    vardiya_adlari = sorted({v.get("ad") for gl in (plan().get("gunler") or {}).values() for v in gl or [] if v.get("ad")})
    return {"tesis": depo.genel().get("tesis"), "bas": _iso(bas), "bit": _iso(bit), "makineler": makineler, "pareto": pareto_sirala(tum),
            "cizelgeler": cizelgeler, "vardiyalar": vardiya_adlari}


def etiketle(idler: list[int], etiket: str | None, notu: str | None = None) -> int:
    """Duruşlara neden etiketi verir (None: etiketi kaldırır). Etiket genel ayardaki listede olmalı."""
    if etiket is not None and etiket not in depo.genel()["nedenler"]:
        raise SystemExit("Bu neden listede yok. Önce Ayarlar'da nedenler listesine ekleyin.")
    n = 0
    for i in idler:
        n += 1 if depo.sor("SELECT id FROM parca WHERE id = ?", int(i)) else 0
        depo.yaz("UPDATE parca SET etiket = ?, etiket_notu = COALESCE(?, etiket_notu), etiket_zamani = ? WHERE id = ?",
                 etiket, (str(notu)[:500] if notu is not None else None), depo.simdi(), int(i))
    return n


def kalite_yaz(kod: str, tarih: str, vardiya_adi: str, toplam, hatali) -> None:
    dt.date.fromisoformat(tarih)
    toplam = None if toplam in (None, "") else max(0, int(toplam))
    hatali = max(0, int(hatali or 0))
    if toplam is not None and hatali > toplam:
        raise SystemExit("Hatalı adet toplamdan büyük olamaz.")
    depo.yaz("INSERT INTO kalite (kamera, tarih, vardiya, toplam, hatali, zaman) VALUES (?, ?, ?, ?, ?, ?) "
             "ON CONFLICT(kamera, tarih, vardiya) DO UPDATE SET toplam = excluded.toplam, hatali = excluded.hatali, zaman = excluded.zaman",
             kod, tarih, vardiya_adi or "", toplam, hatali, depo.simdi())


def _yuzde(x) -> str:
    return "" if x is None else f"%{100 * x:.1f}"


def excel(q: dict | None = None) -> Path:
    """Raporu cikti/rapor.xlsx olarak yazar (varsayılan son 7 gün)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    q = dict(q or {})
    q.setdefault("gun", 7)
    r = rapor(q)
    d = duruslar(q)
    kitap = Workbook()
    s = kitap.active
    s.title = "Özet"
    s.append(["Tesis", r["tesis"]])
    s.append(["Dönem", f"{r['bas'].replace('T', ' ')} – {r['bit'].replace('T', ' ')}"])
    s.append(["Ölçülen: kullanılabilirlik, duruşlar, çevrim sayısı (deneysel). Girilen: ideal çevrim süresi, toplam ve hatalı adet."])
    s.append([])
    s.append(["Makine", "Planlı (saat)", "İzlenen (saat)", "Çalışma (saat)", "Kullanılabilirlik (ölçülen)", "Duruş sayısı", "Duruş (dk)",
              "Etiketsiz duruş", "Çevrim (deneysel)", "Çevrim/saat", "İdeal çevrim sn (girilen)", "Performans", "Kalite (girilen)", "OEE"])
    baslik_satiri = s.max_row
    for m in r["makineler"]:
        s.append([m["ad"], round(m["planli_sn"] / 3600, 2), round(m["izlenen_sn"] / 3600, 2), round(m["calisma_sn"] / 3600, 2),
                  _yuzde(m["kullanilabilirlik"]), m["durus_sayisi"], round(m["durus_sn"] / 60, 1), m["etiketsiz"], m["cevrim"], m["cevrim_saat"],
                  m["ideal_cevrim_sn"], _yuzde(m["performans"]), _yuzde(m["kalite"]), _yuzde(m["oee"])])
    for h in s[baslik_satiri]:
        h.font = Font(bold=True)
    s = kitap.create_sheet("Duruşlar")
    s.append(["Makine", "Başlangıç", "Bitiş", "Süre (dk)", "Durum", "Motorun ipucu", "Neden (etiket)", "Not"])
    for x in d["duruslar"]:
        s.append([x["kamera_ad"], x["bas"].replace("T", " "), (x["bit"] or "sürüyor").replace("T", " "), round(x["sure_sn"] / 60, 1),
                  kurallar.DURUMLAR.get(x["durum"], {}).get("ad", x["durum"]), x.get("ipucu"), x.get("etiket"), x.get("etiket_notu")])
    s = kitap.create_sheet("Pareto")
    s.append(["Neden", "Duruş (dk)", "Adet", "Oran", "Birikimli"])
    for x in r["pareto"]:
        s.append([x["etiket"], round(x["sn"] / 60, 1), x["n"], _yuzde(x["oran"]), _yuzde(x["birikim"])])
    s = kitap.create_sheet("Parçalar")
    s.append(["Makine", "Durum", "Başlangıç", "Bitiş", "Süre (sn)", "İpucu", "Etiket"])
    bas, bit = aralik(q)
    for p in parcalar(bas, bit):
        s.append([p["kamera_ad"], kurallar.DURUMLAR.get(p["durum"], {}).get("ad", p["durum"]), p["bas"].replace("T", " "),
                  (p["bit"] or "").replace("T", " "), p["sure_sn"], p.get("ipucu"), p.get("etiket")])
    for s in kitap.worksheets:
        if s.title != "Özet":
            for h in s[1]:
                h.font = Font(bold=True)
        for sutun in s.columns:
            s.column_dimensions[sutun[0].column_letter].width = min(40, max(10, max(len(str(h.value or "")) for h in sutun[-50:]) + 2))
    yollar.CIKTI.mkdir(parents=True, exist_ok=True)
    hedef = yollar.CIKTI / "rapor.xlsx"
    kitap.save(hedef)
    return hedef
