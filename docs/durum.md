# Durum

Bu dosya neyin yapıldığını, neyin sınandığını, neyin sınanmadığını ve kalan adımları yazar. Tarih: 11 Aralık 2026.

## Commitler

| Commit | Konu |
|---|---|
| 4906bca | Yangın Kamera tabanı alındı |
| 4bf8528 | Adlar Duruş Kamera'ya çevrildi, Sürü Kamera iyileştirmeleri alındı |
| e789c48 | Duruş motoru: lamba, hareket, operatör ve durum makinesi |
| 467857f | Panel: durum parçaları, duruşlar, raporlar, OEE ve çıkışlar |
| 2df37d6 | Arayüz: Kontrol Odası, duruşlar, raporlar ve vardiya planı |
| 8b3eae4 | Studio blokları: Duruş Video, Duruş Algılama, Duruş Durum |
| 3f7bebd | Kurulum: yeni AppId, sayfa sırası, önizleme derlemesi ve simge |
| 03308f7 | Belgeler ve kalan adlar: README, ATIFLAR, açıklamalar |
| 3bc0aeb | Telefona duruş uyarısı: Telegram çıkışı |
| (son) | Durum belgesi; derlemeden pip başlatıcıları tamamen çıkarıldı |

## Sınamalar

`.venv\Scripts\python egitim\<ad>.py` ile, 11 Aralık 2026'da bu bilgisayarda çalıştırıldı. Hepsi 0 çıkış koduyla bitti.

| Sınama | Sonuç | Ne sınar |
|---|---|---|
| dene_birim | 76/76 | durum makinesi, lamba (yanıp sönme), hareket kalibrasyonu, çevrim sayacı, vardiya, kullanılabilirlik, OEE, etiketleme API'si, Excel |
| dene_durum | geçti | sentetik video, gerçek değerle karşılaştırma: kayıtlı parçalarda %97,83 uyum (1125/1150 adım), sınırlar ≤ 1 sn, çevrim 5/5 |
| dene_ornek | 13/13 | örnek videonun kişi modeliyle analizi; zaman çizelgesi gerçek değere %89,1 uyar (en az %85 istenir) |
| dene_kurulum | 33 geçti, 1 atlandı | kurulum yardımcıları ve .iss; atlanan: yerel model paketi yok (kurulum/community-modeller) |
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
- AugeLab Studio içinde arayüzsüz hız **ölçülmedi** (aşağıya bakın).

## Derleme

`kurulum\derle.cmd onizleme` (PyInstaller 6.19.0, Inno Setup 6), 11 Aralık 2026. Betik önce geliştirme sınamalarını çalıştırır; hepsi geçti.

| Dosya | Boyut (bayt) | SHA-256 |
|---|---|---|
| `dist\onizleme\DurusKamera.exe` | 157 282 466 | b463c512cd3e5f5254faf760eb4729a25d32213aaf3ccaa94803b6a374e41c80 |
| `dist\kurulum\DurusKamera-Kurulum-0.1.0.exe` | 158 244 717 | 0586204a20dc5a4c826f07c60b811dee0057523ba8dedaa37b05ddeb348351db |

Kullanıcı adı taraması: exe'nin ham baytlarında, PyInstaller arşivindeki 2622 girdinin hepsinde (zlib açılmış, PYZ modülleri dahil) ve kurulum dosyasının ham baytlarında bulgu yok. İlk taramada `motor\depsin\onnxruntime_test.exe` (pip başlatıcısı) derleyen bilgisayarın yolunu taşıyordu; PyInstaller bunu "binaries" listesine aldığı için spec'te o listeden de çıkarıldı. Kurulum dosyasının sıkıştırılmış içeriği ayrıca açılıp taranmadı; içinde exe'den başka yalnızca depodaki LICENSE, ATIFLAR.md ve panel-kapat.ps1 var.

Bu bir **önizleme** derlemesidir: sahne ve model içermez; kurulum sihirbazının model sayfası atlanır.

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

- **Arayüzsüz Studio çalıştırması (`studio run`) yapılamadı.** `.augerun` şablonunu `kurulum/sablon.py`, Studio'nun MCP sunucusuyla üretiyor. Studio'nun MCP portu 8765; bu bilgisayarda o portu SurvAjan (Kamera Sağlık ajanı, sürekli çalışan bir hizmet) tutuyor. Studio MCP açılamadığı için sahne üretilemedi, `studio run` çalıştırılmadı, Studio'da segmentlerin veritabanına yazılması ve hız ölçülmedi. Açılan Studio penceresi kapatıldı.
- `kurulum/sahne/durus-kamera.augerun` yok. Bu yüzden derlenen kurulum dosyası **önizleme** kipindedir: içinde ne sahne ne model var; kurulan program açılır, panel çalışır, analiz korumalı model paketi gelene kadar reddedilir.
- Korumalı (community) model paketi üretilmedi; anahtarlar ve paketleyici başka bir çalışmanın elinde.
- `MODEL_SHA256` ve `MODEL_DRIVE_KIMLIGI` hâlâ TODO; model Drive'a yüklenmedi.
- Gerçek bir makinede, gerçek ışık kulesinde, gerçek bir IP kamerayla denenmedi. Modbus, MQTT, OPC UA ve e-posta yalnızca yerel sınama sunucularına karşı denendi.
- Kurulum dosyası Windows Sandbox'ta ya da temiz bir bilgisayarda kurulup denenmedi.

## Kalan adımlar

1. Studio'nun MCP portunu boş bir porta alın (Studio Ayarlar → MCP) ya da 8765'i boşaltın. Studio açıkken:
   `set DURUS_STUDIO_MCP=http://127.0.0.1:<port>/mcp` ve `.venv\Scripts\python kurulum\sablon.py`. Bu `kurulum/sahne/durus-kamera.augerun` dosyasını yazar.
2. Örnek videoyla bir kez `"%LOCALAPPDATA%\Programs\AugeLab Studio\Python\python.exe" -m studio run kurulum\sahne\durus-kamera.augerun --json` çalıştırın; parçaların veritabanına düştüğünü, pencere açılmadığını ve süreyi kaydedin.
3. Korumalı model paketini Codex tarafında üretin, `kurulum/community-modeller` altına koyun, `kurulum\derle.cmd community` ile derleyin.
4. Modeli Drive'a yükleyin; `MODEL_SHA256` ve `MODEL_DRIVE_KIMLIGI` değerlerini yazın.
5. Kurulum dosyasını Windows Sandbox'ta baştan sona kurun (VC++ → Studio → hesap → lisans → model → bitiş).
6. Gerçek bir makinede lamba ve hareket kalibrasyonu, gerçek bir Telegram botuyla duruş uyarısı.
