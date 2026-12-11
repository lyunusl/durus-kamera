# Duruş Kamera

Duruş Kamera, PLC'si olmayan eski makinelerin çalışıp çalışmadığını kameradan okur. Işık kulesinin lambalarına, makinenin hareketli parçasına ve operatörün yerine bakar; her makinenin durumunu, duruşlarını ve kullanılabilirliğini bir panelde toplar.

Bilgi ve kayıt aracıdır. **Emniyet devresi, acil durdurma ya da makine kumandası olarak kullanılamaz.**

<!-- TODO ekran görüntüsü: Kontrol Odası (makine karoları). -->
<!-- TODO ekran görüntüsü: Raporlar (zaman çizelgesi, Pareto, OEE). -->

## Neler yapar?

- **Durum:** her makine için ÇALIŞIYOR, BEKLİYOR, ARIZA, DURUYOR, KAPALI ya da BİLİNMİYOR. Yeni durum 5 saniye sürmeden geçilmez.
- **Lambalar:** ışık kulesindeki her lambanın üstüne bir bölge çizilir, rengi seçilir ve tek tıkla kalibre edilir. Yanıp sönen lamba 1,5 saniye içinde yandıysa yanık sayılır.
- **Hareket:** dönen ya da gidip gelen parçanın bölgesinde kare farkı ölçülür. Eşik, makine boştayken yapılan kalibrasyondan gelir ya da elle verilir.
- **Operatör:** operatör bölgesinde kişi varsa ve makine hareketsizse durum BEKLİYOR olur. Kaydedilen karelerde kişiler bulanıklaştırılır.
- **Duruşlar:** 2 dakikadan uzun duruşlar (kamera ayarında değişir) listelenir ve tek tıkla nedenlendirilir: Malzeme bekleme, Ayar/setup, Arıza, Mola, Operatör yok, Planlı bakım, Diğer. Liste düzenlenebilir.
- **Raporlar:** zaman çizelgesi, kullanılabilirlik, duruş toplamları, Pareto, OEE ve Excel. Kullanılabilirlik kameradan ölçülür; performans girilen ideal çevrim süresine, kalite girilen adetlere dayanır ve raporda öyle işaretlenir.
- **Vardiya planı:** haftanın her günü için vardiyalar ve molalar. Planlı süre molalar düşülerek hesaplanır; vardiya dışında makine KAPALI sayılır.
- **Telefona duruş uyarısı:** makine ARIZA ya da DURUYOR durumunda 2 dakika kalınca (ayarlanır) Telegram'a "TORNA-3 durdu · ARIZA ışığı · 14:22", yeniden çalışınca "TORNA-3 tekrar çalışıyor · 12 dk durdu" gider. Aynı uyarı e-posta, webhook ve Slack / Teams ile de gönderilebilir. Bot anahtarı Windows'un veri korumasıyla (DPAPI) şifrelenip saklanır; ayar dosyasına ve günlüğe yazılmaz, ekranda yalnızca son dört karakteri görünür. Yalnızca canlı izlenen kameralar için çalışır.
- **Çıkışlar:** durum değiştiğinde ve istenirse belirli aralıklarla özet olarak Modbus TCP, OPC UA, MQTT, webhook, Slack / Teams, e-posta ya da Telegram.
- **Kameralar:** IP kamera ya da kayıt cihazı (RTSP, ONVIF), HTTP akışı ve video dosyası.

Durumun öncelik kuralları tek bir yerde, `motor/durus_motor/durum.py` içindeki `ham_durum` işlevinde yazılıdır.

## Nasıl çalışır?

Görüntüyü bilgisayardaki **AugeLab Studio** arka planda işler; Studio penceresi açılmaz. Panel `http://127.0.0.1:8850` adresinde açılır. Analiz için arayüzsüz kullanıma izin veren etkin bir AugeLab Studio lisansı gerekir.

## Kurulum

[Sürümler](https://github.com/lyunusl/durus-kamera/releases) sayfasındaki `DurusKamera-Kurulum-0.1.0.exe` dosyasını indirip çalıştırın. Sihirbaz adım adım:

1. Eksikse Microsoft Visual C++ çalışma kitaplığını ve AugeLab Studio'yu indirip kurar.
2. AugeLab hesabınızdaki lisans kodunu ister.
3. Kişi modelini (korumalı paket, yaklaşık 38 MB) indirir ve özetini doğrular.
4. Duruş Kamera'yı açar.

Windows 10/11 x64 gerekir.

## Durum

Bu ilk sürümdür (0.1.0). Ne sınandığı, ne sınanmadığı [docs/durum.md](docs/durum.md) dosyasındadır. Kısaca:

- Motor sentetik bir videoyla ve birim sınamalarıyla sınandı. Gerçek bir makinede, gerçek bir ışık kulesinde denenmedi.
- Çevrim sayacı deneyseldir.

## Kaynak koddan geliştirme

Python 3.12 ve Windows x64 üzerinde:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install --target motor\deps --no-deps onnxruntime==1.31.1
.venv\Scripts\python uygulama.py
```

Kişi modeli depoda yoktur. Ultralytics'in COCO YOLO11 ağırlığından ayrı bir ortamda üretilir (`egitim/model_disari.py`) ve `motor/modeller/durus-kisi.onnx` olarak konur. Model yoksa lamba ve hareket çalışır, operatör bölgesi çalışmaz.

Studio'nun çalıştırdığı hazır sahne (`kurulum/sahne/durus-kamera.augerun`) de depoda yoktur. Açık bir AugeLab Studio ile bir kez üretilir: `.venv\Scripts\python kurulum\sablon.py`.

Sınamalar `egitim` klasöründedir ve Studio olmadan çalışır:

```powershell
.venv\Scripts\python -m pip install -r requirements-gelistirme.txt
.venv\Scripts\python egitim\sentetik_video.py
.venv\Scripts\python egitim\dene_birim.py
.venv\Scripts\python egitim\dene_durum.py
```

EXE ve kurulum dosyası `kurulum\derle.cmd` ile PyInstaller ve Inno Setup kullanılarak üretilir.

## Lisans

Kod GNU AGPL-3.0 lisanslıdır. AugeLab Studio ayrı lisanslı bir üründür. [Lisans](LICENSE) · [Atıflar](ATIFLAR.md)
