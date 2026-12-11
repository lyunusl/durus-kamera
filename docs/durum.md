# Durum

Bu dosya neyin yapıldığını, neyin sınandığını, neyin sınanmadığını ve kalan adımları yazar. Tarih: 11 Aralık 2026.

## Sınamalar

`.venv\Scripts\python egitim\<ad>.py` ile, 11 Aralık 2026'da bu bilgisayarda çalıştırıldı. Hepsi 0 çıkış koduyla bitti.

| Sınama | Sonuç | Ne sınar |
|---|---|---|
| dene_birim | 76/76 | durum makinesi, lamba (yanıp sönme), hareket kalibrasyonu, çevrim sayacı, vardiya, kullanılabilirlik, OEE, etiketleme API'si, Excel |
| dene_durum | geçti | sentetik video, gerçek değerle karşılaştırma: kayıtlı parçalarda %97,83 uyum (1125/1150 adım), sınırlar ≤ 1 sn, çevrim 5/5 |
| dene_ornek | 13/13 | örnek videonun kişi modeliyle analizi; zaman çizelgesi gerçek değere %89,1 uyar (en az %85 istenir) |
| dene_kurulum | 33/33 | kurulum yardımcıları ve .iss (yerel model paketiyle) |
| dene_motor_yerlesimi | 26/26 | motorun Studio'nun marketplace klasörüne yerleşmesi |
| dene_arayuzsuz | 47/47 | Studio'yu arayüzsüz çalıştıran katman (sahte Studio ile) |
| dene_model_lisansi | 3/3 | yayım kipinde düz modelin reddedilmesi |
| dene_cikis | 24/24 | Modbus TCP, MQTT, OPC UA, e-posta, webhook (yerel sunuculara karşı) |
| dene_telegram | 34/34 | Telegram çıkışı ve duruş uyarısı (sahte Bot API sunucusu; gerçek Telegram'a istek gitmez) |
| dene_is_akisi | 30/30 | panel iş akışı |
| dene_coklu_izleme | 83/83 | birden çok kameranın birlikte izlenmesi |
| dene_kamera_kaydi | 24/24 | kamera kaydı ve düzenleme |
| dene_onvif | 56/56 | ONVIF keşfi ve profiller (sahte cihaz) |

## Ölçülen hız

- Durum motoru (lamba + hareket, modelsiz), sentetik video: 3450 kare 15,8 sn, **218 kare/sn**.
- Kişi modeli dahil (YOLO11s, ONNX Runtime CPU, Python içinde): 3450 kare 52,5 sn, **66 kare/sn**.
- AugeLab Studio 4.0.0 içinde arayüzsüz, aynı 115 sn'lik örnek video: geliştirme kopyasında (düz model) 42 sn; derlenen programda (korumalı model, lisans denetimi dahil) 60 sn. İkisi de aynı 9 parçayı yazdı; Studio penceresi açılmadı.

## Derleme

`kurulum\derle.cmd community` (PyInstaller 6.19.0, Inno Setup 6), 11 Aralık 2026. Betik önce geliştirme sınamalarını çalıştırır; hepsi geçti.

- Hazır sahne `kurulum/sahne/durus-kamera.augerun`, açık Studio 4.0.0 ile `kurulum/sablon.py` üzerinden üretildi (depoda yok; exe'nin içinde).
- Korumalı kişi modeli `durus-kisi.onnx.isgm` (37 870 238 bayt, SHA-256 `5ec3cf7b…43b3fe`) kurulumun içinde değil: sihirbaz ya da program ilk açılışta Google Drive'dan indirir ve boyut + SHA-256 ile doğrular. Lisans DLL'i exe'nin içindedir.
- AugeLab Studio kurucusu 11 Aralık 2026'da yenilendi; sabitlenen özet `1b0d460e…0f3ce3` olarak güncellendi. AugeLab kurucuyu her yenilediğinde bu özet (studio_kurulum.py ve DurusKamera.iss) yeniden yazılmalıdır, yoksa Studio indirmesi reddedilir.
- Kullanıcı adı taraması: exe'nin ve kurulum dosyasının ham baytlarında, PyInstaller arşivindeki 1680 girdinin hepsinde bulgu yok (cryptography'nin derlenmiş modülünde yalnızca PyPI derleme sunucusunun `runneradmin` yolu var). Lisans DLL'inin derleme yolları yeniden eşlendi.

## Temiz makinede kurulum (Windows Sandbox)

11 Aralık 2026, Windows 11 Sandbox (Studio ve VC++ yok), sihirbaz bir betikle adım adım yürütüldü, lisans kodu girilmedi.

- Sınanan kurulum dosyası: SHA-256 `6622a6f973305ed170eea5409a1b39f76ec2425367bdbd7b75a31b8bc569d284`. Yayımlanan dosya (`86a387cd8080442fdcef7e5da217fa446fc6318a91707e99061aea6e06aa3d44`) aynı exe'yi taşır; tek fark içindeki ATIFLAR.md'dir.
- VC++ indirildi, imzası doğrulandı ve kuruldu. AugeLab Studio resmî kurucusu indirildi, özeti doğrulandı ve sessizce kuruldu: Studio 4.1.1.
- Kişi modeli Drive'dan indi; boyut ve SHA-256 doğru.
- Kurulum toplam 940 sn sürdü (en çok VC++ ve Studio kurulumu). Panel açıldı, Studio penceresi açılmadı.
- Lisans girilmediği için lisans denetimi "Studio etkinleştirilmemiş" dedi; beklenen sonuç. Studio 4 lisansı Sandbox'ta çalışmadığından lisanslı analiz Studio 4.1.1 ile denenmedi (geliştirici bilgisayarında Studio 4.0.0 ile denendi).

## Deneysel

- Çevrim sayacı: hareket atımlarını sayar; sentetik videoda 5/5 doğru, gerçek makinede denenmedi.
- Operatör bölgesi: sentetik videodaki çizilmiş kişi figürünü YOLO11s kişi olarak bulmuyor. Bu yüzden örnekte 40–60. saniyeler BEKLİYOR yerine DURUYOR okunuyor (zaman çizelgesi uyumu %89,1'in nedeni). Gerçek kişilerle denenmedi.

## Telefona duruş uyarısı (Telegram)

- Makine ARIZA ya da DURUYOR durumunda `gecikme_dk` (varsayılan 2) dakika kalınca bir kez "TORNA-3 durdu · ARIZA ışığı · 14:22", yeniden çalışınca "TORNA-3 tekrar çalışıyor · 12 dk durdu". Duruşun başlangıcı, son ÇALIŞIYOR parçasının bitişidir. Kısa duruşta hiç ileti gitmez.
- Aynı uyarı e-posta, webhook (`"tur": "durus_uyarisi"` JSON), Slack ve Teams çıkışlarından da açılabilir.
- Bot anahtarı Windows DPAPI ile bu kullanıcıya şifrelenip `veri\gizli\telegram-<kimlik>.dpapi` dosyasına yazılır. genel.json'da yalnızca son dört karakterlik ipucu durur; anahtar veritabanına ve günlüğe yazılmaz, hata metinlerinde maskelenir. Ortam değişkeni (`token_degiskeni`) de kullanılabilir.
- Hız sınırı: bir bağlantıdan dakikada en çok 20 ileti, fazlası atlanır. 429'da Telegram'ın söylediği süre (en çok 30 sn), ağ ve 5xx hatalarında 1, 2, 4 sn bekleyip yeniden dener; 400/401/403/404 kalıcı sayılır.
- Yalnızca canlı izlenen kameralar için çalışır; video dosyası analizinde uyarı gitmez. Gönderilenler `veri\uyari-durumu.json` dosyasında tutulur; program yeniden açılınca aynı duruş için ikinci ileti gitmez.
- **Gerçek Telegram ile denenmedi**: yalnızca sahte sunucuya karşı sınandı. Arayüzdeki form ve "Test mesajı gönder" düğmesi tarayıcıda görüldü, gönderilmedi.

## Yapılmayan ya da doğrulanmayan

- Gerçek bir makinede, gerçek ışık kulesinde, gerçek bir IP kamerayla denenmedi. Modbus, MQTT, OPC UA ve e-posta yalnızca yerel sınama sunucularına karşı denendi.
- Telegram uyarısı gerçek bir botla denenmedi.
- Lisanslı uçtan uca deneme yalnızca geliştirici bilgisayarında yapıldı. Studio 4 lisansı Windows Sandbox'ta çalışmaz (makine kimliği disk seri numarasıdır); temiz makinede kurulum yalnızca lisans adımına kadar sınandı (aşağıda).

## Kalan adımlar

1. Gerçek bir makinede lamba ve hareket kalibrasyonu; ışık kulesi olmayan makinede hareket eşiği (tanıtım klibinde ayna dönüşü varsayılan eşiğin altında kaldı).
2. Gerçek bir Telegram botuyla duruş uyarısı.
3. Operatör bölgesinin gerçek kişilerle denenmesi.
