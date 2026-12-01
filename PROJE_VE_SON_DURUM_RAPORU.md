# UYAP Dosya Maskeleme (YPro) — Komple Proje ve Son Durum Raporu

**Tarih:** 2026-12-01  
**Sürüm:** `v1.5.6` (Build `26`, `UYAP Maskeleme.spec`, `bundle/Info.plist`)  
**Durum:** Üretime hazır, testlerden geçmiş, kurulu macOS uygulaması ve masaüstü DMG güncellenmiş.

---

## 1. Projenin Amacı ve Temel İlkeler

**UYAP Maskeleme**, avukatların UYAP / YargıPRO dava klasörlerini yapay zekâ araçlarına vermeden önce **%100 yerel ve çevrimdışı** olarak kişisel verilerden arındıran, taranmış evrakları Apple Vision OCR ile Markdown'a dönüştüren bir macOS masaüstü ve CLI aracıdır.

Değişmez mimari kurallar ([CLAUDE.md](CLAUDE.md) ve [AGENTS.md](AGENTS.md)):
1. **Sıfır Dış Bağımlılık (`Zero-Dependency`):** Çekirdek motor (`uyap_redactor.py`) ve arayüz (`gui.py`) yalnızca Python 3 standart kütüphanesi + macOS yerleşik araçlarıyla (`Vision`, `Cocoa`, `textutil`, `sips`, `fitz`/PyMuPDF + `PIL` standalone pakette gömülü) çalışır.
2. **Orijinale Dokunmama (`Non-Destructive`):** Kaynak dava klasörüne asla yazmaz. İzole çıktı klasörüne (`<Dava Klasörü> (Maskelenmis AI)`) ikili dosya (`.udf`, `.pdf`, `.tif`, `.png`, `.jpg`, `.heic`, `.docx`, `.doc`, `.xlsx`, `.pages`, `.eyp`, `.zip`) veya `_kaynak/` dizini kopyalamaz; yalnızca maskelenmiş `.md` dosyaları, maskelenmiş manifest JSON'ları ve `DAVA_DÖNÜŞÜM_VE_GÜVENLİK_RAPORU.md` üretir.
3. **Tutarlı Numaralı Etiketleme ve Sıfır Disk Eşlemesi:** Aynı gerçek değer klasör genelinde her belgede aynı numaralı etiketi alır (`[TCKN_1]`, `[IBAN_1]`, `[HESAP_1]`, `[TEL_1]`, `[SİCİL_1]`, `[ADRES_1] (İlçe/İl)`, `[HAKİM_1]`, `[DAVACI_1]` ...). Gerçek değer ↔ etiket eşleme tablosu **asla diske/rapora yazılmaz**.
4. **Hukuki Bütünlük:** Tarihler, para tutarları, mahkeme adları, esas/karar numaraları, kanun maddeleri, avukat/vekil/bilirkişi adları, anne/baba tekil adları, kurum/banka adları, Ticaret Sicil numaraları, kurum adresleri ve olay yerleri korunur; maske dışı metin birebir kalır.
5. **Sessiz Atma Yasak:** Okunamayan, şifreli, çok büyük veya desteklenmeyen dosyalar `grand_stats["unprocessed"]` içinde raporlanır.

---

## 2. Depo Yapısı ve Bileşenler

| Dosya / Dizin | Boyut / Satır | Görev |
|---|---:|---|
| `uyap_redactor.py` | 8.925 satır | Çekirdek maskeleme motoru (`MaskRegistry`, `UyapRedactor`, `_SpanIndex`, `_ocr_prescan_worker`, CLI `main()`) |
| `gui.py` | 2.001 satır | "Editorial LegalTech" temalı macOS Tkinter masaüstü arayüzü (`UyapRedactorApp`, `AutoUpdater`, özel widget'lar) |
| `audit_output.py` | 1.348 satır | Sızıntı, fazla maskeleme, tutarlılık, dosya yapısı ve hukuki veri korunumu denetim aracı |
| `UYAP Maskeleme.spec` | 68 satır | PyInstaller `arm64` standalone `.app` paketleme tanımı |
| `build_app.sh` / `build_dmg.sh` | — | Geliştirici paketi (`dist_dev/`) ve imzalı standalone `.app` + `.dmg` derleyicileri |
| `bundle/` | — | `Info.plist`, `app.icns`, `launcher.sh` |
| `test_*.py` (13 dosya) | 705 test | 681 çekirdek/GUI/senaryo/ReDoS/OCR/denetim testi + 24 standalone binary QA testi |
| `README.md`, `CLAUDE.md`, `AGENTS.md` | — | Dokümantasyon ve ajan çalışma kuralları |

---

## 3. Maskeleme Mimarisi (`UyapRedactor`)

### 3.1. Desteklenen Türler ve Metin Çıkarma
- **Düz Metin / Manifest:** `.md`, `.txt`, YargıPRO manifest JSON'ları (`manifest.json`, `dosya.json`, `metadata.json` vb.).
- **Metin Tabanlı Belgeler (`TEXT_DOC_EXTS`):** `.udf` (XML/ZIP), `.doc`/`.docx` (`/usr/bin/textutil` + `.docx` XML yedeği), `.xlsx` (standart kütüphane `zipfile` + `ElementTree` ile Markdown tablo), `.pages` (`Index/Document.iwa` ham Snappy + protobuf ayrıştırıcı).
- **Arşivler (`ARCHIVE_EXTS`):** `.eyp` (iç içe `.zip` desteğiyle) ve `.zip` güvenli geçici dizine açılarak içindeki tüm metin ve OCR belgeleri işlenir.
- **Taranmış Belgeler (`OCR_DOC_EXTS`):**
  - `.pdf`: PyMuPDF (`fitz`) ile dijital metin katmanı okunur; sayfa metni boş/eksik veya `_pdf_text_corruption_metrics` tarafından bozuk tespit edilirse Apple Vision OCR uygulanır ve kalite karşılaştırması yapılır.
  - `.tif`/`.tiff` (çok sayfalı kare desteği, `max_pages=2000`), `.png`, `.jpg`/`.jpeg`, `.heic` (`/usr/bin/sips` dönüştürme desteğiyle).
  - Küçük simge/logo/imza görselleri (`_is_small_image`: alan ≤ 150.000 px veya en küçük kenar < 100 px) otomatik atlanır.

### 3.2. Maskeleme Katmanları (`UyapRedactor.redact_text`)
Metin aşağıdaki sırayla deterministik olarak işlenir:
0. **Normalizasyon:** `normalize_spaces` (NBSP/dar boşluk temizliği) ve `_decode_link_targets` (`%20` vb. URL çözümleme).
1. **Katman 1 — MRZ (`redact_mrz`):** 2 ve 3 satırlı ICAO kimlik/pasaport şeritleri.
2. **Katman 2 — IBAN & Kart (`redact_iban`):** Bitişik, boşluklu, satırlara bölünmüş, OCR bozulmalı TR IBAN'lar; etiketli, Luhn doğrulamalı ve kısmen maskelenmiş banka/kredi kartı numaraları.
3. **Katman 2b — Hesap / Müşteri No (`redact_account`):** Markdown tablo sütunları, bağlamsal ifadeler (`Hesap No`, `Müşteri No`, `... numaralı hesap`), döküm satırları ve klasör genelinde öğrenilen hesap numaraları.
4. **Katman 3 — Kimlik Seri No (`redact_seri_no`):** Yeni çipli ve eski nüfus cüzdanı seri numaraları.
5. **Katman 4 — TCKN / YKN (`redact_tckn`):** Etiketli, algoritmik 11 haneli doğrulamalı, klasördeki bilinen TCKN'ler üzerinden bulanık OCR eşlemeli (`Known TCKN Fuzzy Match`) ve kısmi maskeli TCKN'ler.
6. **Katman 5 — Cep Telefonu (`redact_phone`):** `05xx`, `+90 5xx`, parantezli/boşluklu/tireli biçimler ve bağlam doğrulamalı 10 haneli GSM numaraları (sabit hatlar, vergi/esas/tarih/tutar korunur).
7. **Katman 6 — Sicil No (`redact_sicil`):** Hâkim, savcı, kâtip, mübaşir, kolluk, bilirkişi, baro, SGK sicil numaraları (çok satırlı PDF imza tabloları dahil; Ticaret Sicil ve para/tarih/esas korunur).
8. **Katman 7 — Açık Adres (`redact_address` + `redact_address_safety_net`):** Kişi adreslerini `[ADRES_n] (İlçe/İl)` biçimine çevirir; kurum adreslerini ve olay yerlerini korur.
9. **Katman 8 — Kişi Ad-Soyadları (`redact_names`, `_redact_md_link_targets`, `_redact_file_heading_lines`):** Ön taramada (`collect_persons_from_text`, `collect_persons_from_json`) keşfedilen taraf/tanık ve yargı görevlilerini maskeler; OCR bölümlerinde kontrollü Levenshtein ≤ 1 bulanık eşleme (`_redact_ocr_fuzzy_names`) uygular.

### 3.3. Ad Görünümü ve Yargı Seçenekleri
- `ad_gorunumu`: `"etiket"` (`[DAVACI_1]`), `"bas_harf"` (`Ahmet Y. [DAVACI_1]`), `"acik"` (taraf/tanık adları açık; diğer tüm PII katmanları maskelenmeye devam eder).
- `mask_judicial_names`: Hâkim/savcı/kâtip adlarının maskelenmesini (`[HAKİM_1]`, `[SAVCI_1]`, `[KÂTİP_1]`) taraf görünümünden bağımsız kontrol eder.

### 3.4. Çok Geçişli İhracat Akışı (`export_isolated_clean_folder`)
1. Arşivleri (`.eyp` / `.zip`) güvenli geçici dizine açar.
2. Tüm metin belgelerini (`.md`, `.txt`, `.udf`, `.doc`, `.docx`, `.xlsx`, `.pages`, manifest JSON) okuyup bilinen TCKN havuzunu (`known_tckns`) oluşturur.
3. Ön tarama (`learn` + `registry`) ile hesap/sicil numaralarını ve kişi/yargı görevlilerini keşfeder; tüzel kişi güvenlik ağı (`_prune_corp_candidates`) sonrası kişi listesini dondurur (`freeze_persons`).
4. `.md`/`.txt` belgelerini, taranmış/çıplak belgeleri ve arşiv içi belgeleri deterministik sırayla maskeleyip hedef klasöre yazar.
5. Olası ikili kalıntıları temizler, OCR kalite uyarısı (`flag_low_quality_ocr`) çalıştırır, kopuk Markdown bağlantılarını düzeltir (`rewrite_dropped_links`), `INDEX.md` karakter sayılarını senkronize eder (`sync_index_md`) ve `DAVA_DÖNÜŞÜM_VE_GÜVENLİK_RAPORU.md` raporunu yazar.

---

## 4. Son Yapılan Optimizasyonlar (2026-12-01)

Büyük dava klasörlerinde (1.500+ dosya, yoğun taranmış PDF/TIFF) yaşanan yavaşlığı **doğruluktan ödün vermeden** gidermek için profilleme (`cProfile`, `sample`, gerçek dava karşılaştırması) yapılmış ve aşağıdaki değişiklikler uygulanmıştır:

### 4.1. Tespit Edilen Kök Darboğazlar
1. **Çift/Üçlü Okuma ve Ağır Ön Tarama:** Metin belgeleri TCKN toplama, ön tarama ve asıl maskeleme aşamalarında 3 kez okunup parse ediliyordu; ön tarama aşamasında sadece hesap/sicil öğrenmek için tüm 8 katmanlı `redact_text()` çalıştırılıyordu.
2. **Açık Ad (`acik`) Modunda Gereksiz Kişi Taraması:** Taraf adları açık bırakılıp yalnızca hâkim/savcı/kâtip gizlenirken bile tüm belgelerde taraf/tanık/TCKN/nüfus tablosu kişi keşfi ve tüm korpus üzerinde `_prune_corp_candidates` çalışıyordu.
3. **Sıcak Regex'lerin Tekrar Derlenmesi:** `redact_mrz`, `redact_iban`, `redact_account`, `redact_phone`, `_pdf_text_corruption_metrics` ve `_redact_ocr_fuzzy_names` içindeki onlarca regex her dosya çağrısında yerel olarak `re.compile()` ediliyordu.
4. **Apple Vision Tek-Süreç Seri Kuyruğu (`VNCRImageReaderDetector`):** `sample` profili, `Vision` framework'ünün süreç başına seri bir GCD kuyruğu (`com.apple.VN.detectorSyncTasksQueue.VNCRImageReaderDetector`) kullandığını gösterdi; aynı süreçteki `ThreadPoolExecutor` iş parçacıkları Vision çağrılarında birbirini bekliyordu.
5. **Dev Sayfalı Tarama PDF'lerinde 300 DPI Bellek/Süre Patlaması:** `2480×3507 pt` ölçülü 72 DPI sarılmış taranmış PDF sayfalarında 300 DPI yeniden denemesi **151–155 megapiksel** (`DecompressionBombWarning`) PNG'ler üretip Pillow/Vision süresini şişiriyordu.

### 4.2. Uygulanan Değişiklikler
- **[uyap_redactor.py](uyap_redactor.py):**
  - **Tek-Okuma Paralel Metin Önbelleği (`RAW_TEXT_CACHE_MAX_BYTES = 150 MB`):** `.md`/`.txt`/`.udf`/`.doc`/`.docx`/`.xlsx`/`.pages` okumaları `ThreadPoolExecutor` ile paralel yapılıp tek geçişte `known_tckns` çıkarılır ve bellekte önbelleklenir.
  - **Hafif Ön Tarama (`_learn_accounts_and_sicils`):** Ön taramada tam 8 katmanlı `redact_text` yerine yalnızca `normalize_spaces` → `redact_iban` → `redact_account` → `redact_sicil` çalıştırılır.
  - **Yargı-Odaklı Hızlı Keşif (`judicial_only`):** `ad_gorunumu="acik"` ve `mask_judicial_names=True` iken `collect_persons_from_text(..., judicial_only=True)` erken `_JUDICIAL_PRESENCE_RE` kontrolü yapar ve taraf/tanık prose/kimlik tablosu kurallarını atlar; `keep_only_roles` / `remove_roles` işlemi `_prune_corp_candidates` öncesine alınarak zayıf aday yoksa korpus birleştirmesi atlanır.
  - **Sınıf Sabiti Regex'ler ve Ön Kontroller:** `redact_mrz`, `redact_iban`, `redact_account`, `redact_phone`, `_pdf_text_corruption_metrics` ve `_redact_ocr_fuzzy_names` regex'leri sınıf sabitlerine taşındı; bulanık ad eşleştirmede token uzunluk farkı ön filtresi eklendi (`_ocr_token_distance` öncesi).
  - **Çoklu Süreçli OCR Havuzu (`ProcessPoolExecutor`, en fazla 6 işçi):** Üst düzey `_ocr_prescan_worker` fonksiyonu ile her işçiye ayrı Apple Vision kuyruğu sağlandı. Dosyalar boyuta göre büyükten küçüğe (`os.path.getsize` azalan) kuyruğa verilip sonuçlar `as_completed` ile ilerleme bildirdikten sonra deterministik özgün sırayla işlenir. Mock tespitinde veya `ProcessPoolExecutor` açılamayan ortamlarda otomatik `ThreadPoolExecutor` yedeğine düşer.
  - **Vision Bellek ve Çözünürlük Koruması:** `_vision_ocr_image` içine `objc.autorelease_pool()` eklendi; `_ocr_image_with_retry` içinde `64_000_000` piksel (`64 MP`) tavanı uygulanarak 150 DPI kalitesi korunup yalnızca >64 MP 300 DPI taşmaları sınırlandı.
- **[gui.py](gui.py) ve [uyap_redactor.py](uyap_redactor.py) Giriş Noktaları:**
  - PyInstaller ile paketlenmiş uygulamada çoklu süreçli OCR işçilerinin yeni pencere açmadan çalışması için `if __name__ == "__main__":` bloğuna `multiprocessing.freeze_support()` eklendi.

### 4.3. Denenip Doğruluk İçin Geri Alınan Yaklaşımlar (Önemli Not)
Gerçek büyük dava klasörü testinde iki agresif hızlandırma denenmiş, ancak doğruluk kaybı saptandığı için **bilerek geri alınmıştır**:
1. **`.md` türevi bulunan 1.282 PDF'i ön taramadan tamamen atlamak:** ~298 sn kazandırmasına karşın, bu PDF'lerin içindeki 63 bozuk/resimli sayfada yer alan **2 KÂTİP, 5 SAVCI, 1 TCKN ve 1 HESAP** kaybına yol açtığı görüldüğü için geri alındı.
2. **150 DPI PDF render'ını `2600px` uzun kenarla sınırlamak:** Toplam süreyi 815 sn'ye düşürse de, `2480×3507 pt` boyutlu 22 adet 10 sayfalık tarama PDF'inin 9. sayfasında küçük puntolu **TCKN/Hesap/Sicil (`-22, -22, -22`)** kaçırdığı saptandığı için geri alındı ve yerine `64 MP` tavanı (150 DPI tam korunarak) konuldu.

---

### 4.4. İkinci Hız Turu — Kopya Tekilleştirme ve Önbellekler (2026-12-01)
Gerçek büyük dava (5.281 dosya, 762 MB; 1.959 OCR hedefi) ölçümünde sürenin %84'ü Vision OCR ön taramasıydı ve OCR hedeflerinin **562'si bayt bayt aynı kopyaydı** (aynı evrakın farklı klasörlerdeki kopyaları). Vision aynı girdiye deterministik çıktı verir (15/15 tekrar testi).
- **`_group_identical_files` (SHA-256):** Ön tarama ve 2. adım OCR havuzunda her benzersiz içerik bir kez OCR'lanır; sonuç `_rebase_ocr_header` ile her kopyaya kendi `# <dosya adı>` başlığıyla atanır (başlık beklenen biçimde değilse kopya ayrıca kendisi okunur). Yalnızca gerçek (mock olmayan) süreç havuzu yolunda ve `UYAP_OCR_CACHE_DIR` kapalıyken etkindir.
- **`_ocr_token_distance` önbelleği:** Bulanık OCR ad eşlemesinde aynı (katlanmış belirteç, kanonik belirteç) çifti için Levenshtein DP bir kez hesaplanır; döngü önceden katlanmış belirteçleri kullanır.
- **`_cached_rx` + `MaskRegistry.known_values` önbelleği:** Bilinen hesap/sicil/TCKN kümesinden kurulan regex'ler küme başına bir kez derlenir; `known_values` yeni etiket veya `seed` geldiğinde sıfırlanan önbellekten döner.
- **Reddedilen:** Taramanın doğal çözünürlüğünde OCR (dev 38 MP sayfada 16× hızlı) 25 sayfanın 3'ünde OCR metnini, 2'sinde rakam dizilerini değiştirdiği için uygulanmadı.
- **Sonuç (aynı dava, temiz makine, varsayılan `etiket` modu):** `1.139 sn` (19 dk) → **`473 sn` (7 dk 53 sn)**, ~2,4×. `redact_text` toplamı 152 → 44 sn. Çıktı: 1.907 dosyanın **1.906'sı bayt bayt aynı** (tek fark raporun tarih/klasör satırları); tüm maske sayıları birebir aynı.

## 5. Doğrulama ve Ölçüm Sonuçları

### 5.1. Otomatik Test Paketleri
- **Çekirdek + GUI + Senaryo + OCR + Denetim Testleri:**
  `PYTHONDONTWRITEBYTECODE=1 pytest -q --ignore=test_standalone_binary_qa.py` → **681 passed** (`41.33s`)
- **Standalone PyInstaller Binary QA Testleri:**
  `PYTHONDONTWRITEBYTECODE=1 pytest -q test_standalone_binary_qa.py` → **24 passed** (`6.40s`)

### 5.2. Büyük Gerçek Dava Klasörü Karşılaştırması (Anonim Sayısal Özet)
Test edilen dava klasörü profili (`ad_gorunumu="acik"`, `mask_judicial_names=True`):
- Çıktı: **1.907** maskeli dosya (`677` taranmış ek — `397` PDF / `1.610` sayfa + `274` TIFF / `1.228` kare + `6` görsel; ayrıca `1.282` `.md`-türevli PDF içinde `63` bozuk/resim sayfası OCR'landı; `948` küçük görsel atlandı).
- **Süre:** Önceki tek çekirdekli kurulu sürüm ~52+ dk → `ThreadPool` ara sürümü `1.858 sn` (~31 dk) → **Son `ProcessPoolExecutor` sürümü `1.281,87 sn` (~21 dk 22 sn)**. *(Metin/UDF ağırlıklı davalarda hızlanma 2x–3x daha yüksektir.)*
- **Önceki Çıktı vs. Yeni Çıktı Eşleşmesi:**
  - `1.662` dosya baytı baytına aynı; `233` dosya yalnızca `[KÂTİP_N]` numara sırası farkı; `1` rapor tarih farkı + `1` işlem sonrası önceki çıktıda değiştirilmiş analiz dosyası + `8` `INDEX.md` + `1` küçük OCR metin farkı.
  - Maske sayıları birebir aynı: `TCKN: 3.143 (52)`, `IBAN: 2.395 (75)`, `Hesap: 641 (57)`, `Tel: 1.294 (67)`, `Seri No: 81 (10)`, `MRZ: 38 (11)`, `Sicil: 1.926 (94)`, `Adres: 1.282 (116)`, `Kişi: 1.630 (78 — Hâkim 20, Savcı 31, Kâtip 27)`.
  - `audit_output.py` sonuçları: Tarih, esas/yıl, tutar ve kanun korunumu **%100.00**; çok satırlı yutulma uyarısı `46 → 44`.

### 5.3. Güncel Kurulum ve Dağıtım Durumu
- `/Applications/UYAP Maskeleme.app`: Güncel standalone derleme kurulu (`codesign --verify --deep --strict` geçti, kaynak kodla birebir eşli).
- Masaüstü kurulum imajı: `~/Desktop/UYAP-Maskeleme.dmg` (47 MB).
- Skill betikleri (`~/.gemini/config/skills/uyap-pii-redactor/scripts/{uyap_redactor.py,gui.py}`): Güncel çalışma diziniyle senkronize.
- Çalışma dizini: `dist/`, `dist_dev/`, `build/`, `__pycache__/`, `.pytest_cache/` temizlenmiş durumda.

---

## 6. Olası İleri Hızlandırma Seçenekleri (İsteğe Bağlı)

Doğruluktan taviz vermeden Apple Vision `Accurate` OCR'ın ~20 dakikalık donanım süresini daha da aşağı çekmek istenirse gelecekte şu opsiyonlar değerlendirilebilir:
1. **Arayüzde Opsiyonel "Hızlı OCR (`Fast`)" veya "OCR'sız Sadece Metin" Seçeneği:** Kullanıcının ilk ön incelemede 1 dakikadan kısa sürede çıktı alabilmesi için (varsayılan tam doğruluk modu korunarak).
2. **`.md` Türevli PDF'lerde Yalnızca Bozuk Sayfa Tespiti Sonrası Hedefli OCR:** `pre_ocr_files` içindeki `.md` karşılığı mevcut PDF'ler, yalnızca sayfa içinde bozukluk (`_is_corrupted_pdf_text`) veya eksik metin saptanan sayfaları OCR'layacak şekilde zaten filtrelenmektedir; ancak bu PDF'lerin `.md` kopyası ile PDF sayfa sayılarının karşılaştırılarak sadece farklı/kısa belgelerin açılması ek tasarruf sağlayabilir.
3. **Bellek-İçi `CGImage` / `NSData` İle Vision Çağrısı:** `fitz.Pixmap.tobytes("png")` → `NSData` üzerinden geçici PNG disk yazma/silme adımını kaldırmak küçük I/O tasarrufu sağlayabilir (ancak bu yükün asıl kaynağı PNG I/O değil `VNCRImageReaderDetector` motorudur).

---

## 7. DEVİR NOTU — v1.5.7 (2026-12-02) — Sonraki ajan BURADAN başlasın

> Bu bölüm, işi devralacak yapay zekâ ajanı / geliştirici içindir. Önce `CLAUDE.md` ve `AGENTS.md` değişmez kurallarını okuyun. Gerçek dava verisini terminale/sohbete YAZDIRMAYIN (CLAUDE.md §7).

### 7.1. Durum özeti
- Sürüm **v1.5.7 (Build 27)**; `/Applications/UYAP Maskeleme.app` bu kodla derlenip kuruldu (imza doğrulandı, `Resources/uyap_redactor.py` çalışma kopyasıyla birebir). Skill kopyaları (`~/.gemini/config/skills/uyap-pii-redactor/scripts/`) eşitlendi.
- Testler: `PYTHONDONTWRITEBYTECODE=1 pytest -q --ignore=test_standalone_binary_qa.py` → **700 passed**; `test_standalone_binary_qa.py` → **24 passed** (çalışırken açık UYAP Maskeleme penceresi olmamalı, yoksa `close_via_command_q` testi düşer).
- Yeni test dosyası: `test_v157_sizinti_hiz_arayuz.py` (19 test, yalnızca sentetik veri).

### 7.2. Bu sürümde yapılanlar (dosya / fonksiyon)
**Hız (çıktı birebir aynı; Burdur referans davasında 1.907 dosyanın 1.906'sı bayt-aynı, tek fark rapor tarih satırı):**
- `UyapRedactor._group_identical_files` + `_rebase_ocr_header`: bayt-aynı PDF/TIFF kopyaları bir kez OCR'lanır, sonuç her kopyaya kendi `# <dosya adı>` başlığıyla verilir (ön tarama ve 2. adım havuzu). Vision deterministik (15/15 tekrar testi).
- `_ocr_token_distance_cf` / `_OCR_TOKDIST_CACHE`, `_cached_rx` (`_RX_CACHE`), `MaskRegistry.known_values` önbelleği (`_kv_cache`, `label()`/`seed()` ile sıfırlanır).
- **Sessiz mod** (`export_isolated_clean_folder(..., sessiz_mod=True)` varsayılan; GUI'de `chk_sessiz_mod` / `sessiz_mod_var` varsayılan işaretli; CLI'de `--hizli` ile kapatılır): OCR 2 işçi + `_ocr_worker_init` (os.nice(10) + macOS QoS `utility`). Ölçüm: 60 dosyada 6 işçi/normal 27 sn, 2 işçi/utility 37 sn, 2/background 51 sn, 3/utility 39 sn.

**Arayüz donması / 80 GB bellek (KRİTİK, düzeltildi):** `GlassStatCard._set_val_opts` artık yalnızca değişen seçeneği uygular (son UYGULANAN değerle karşılaştırır; Tk font'u demet ↔ `'{SF Pro Text} 8 bold'` farklı döndürdüğü için eski kod her güncellemede yerleşim tetikliyordu). Uzun değerde `lbl_val` `width=1`. `GlassStatusPill` metni değişmediyse yeniden ayarlanmaz, `width=1`. `_check_queue` → `_apply_ui_updates`: tur başına yalnızca son durum/ilerleme/istatistik uygulanır. Eski sürümde iş bitince GUI "İşleniyor… OCR 1800/3127"de donup %100 CPU ve 80 GB fiziksel bellek tüketiyordu; yeni sürümde iş sonrası %0 CPU / ~157 MB doğrulandı.

**Sızıntı düzeltmeleri (gerçek davada `audit_output.py` ile bulundu):**
- `redact_tckn` 1A-1c `_TCKN_GROUPED_RE`: "V.D.No : 123 456 789 01" — gruplu 11 hane, bilinen TCKN ise her düzende; değilse yalnız 3-3-3-2 + TCKN algoritması.
- `redact_iban` 2A-4 `_IBAN_CHECKSUM_RE` + `_iban_mod97_ok`: önceki sözcüğe yapışık veya "T R" ayrık IBAN, yalnız mod-97 tutarsa.
- `redact_phone`: yalnız SONDAKİ "/" ("Telefon/Fax: 05xx…/") 0/+90 önekli+ayraçlı veya telefon bağlamlı numarada artık engel değil; öndeki "/" (esas no) koruması aynen.
- `redact_mrz` 4. adım `_MRZ_CHEVRON_LINE_RE`: `<<<` içeren OCR'ı bozuk kimlik MRZ satırı (ad-soyad/TCKN parçası içerir) tamamen `[MRZ_n]`.

**Kapsam:** `.7z` arşivleri (`ARCHIVE_EXTS`, `_extract_7z_safely`: macOS yerleşik `/usr/bin/tar` = bsdtar; liste ön denetimi, `..`/mutlak yol/boyut/üye sınırı, sembolik bağ silme) ve 7z imzalı `.udf` (`_is_7z_file`) açılıp maskelenir; çıktı klasör etiketi `(7Z)`. Açılmış EYP klasörlerindeki paket yapı dosyaları (`[Content_Types].xml`, `_rels/`, `.psmdcp`, `PaketOzeti.xml`) artık "işlenemedi" listesine yazılmaz.

### 7.3. AÇIK İŞLER (öncelik sırasıyla)
1. **Burdur referans davasında son sürümle tam doğrulama YAPILMADI.** Sızıntı düzeltmeleri + 7z + sessiz moddan sonra uçtan uca çalıştırma, devir anında app içinde sürüyordu (pil %16, şarjsız). Yapılacak: çıktı klasörünü silip yeniden üret, `python3 audit_output.py "<kaynak>" "<kaynak> (Maskelenmis AI)"` çalıştır. Beklenen: A) bölümünde TCKN/IBAN/telefon = 0 ve 7z içeriği (26 PDF + 17 xlsx; 21 kopya + 1 `.7z.udf`) çıktıda maskeli. `--details` dosyasını YALNIZCA geçici dizine yaz ve sonra sil.
2. **"Maskesiz adres (kişi): 1"** bulgusu incelenmedi (denetim değer olarak "99" gibi kısa bir parça döndürdü, bağlam bulunamadı). Denetim aracının yanlış pozitifi olabilir; doğrula.
3. **İlerleme göstergesi yanıltıcı:** ön tarama "Ön tarama (OCR): 85/2531 belge" diye dosya sayar; dosyalar büyükten küçüğe işlendiği için sayı sürenin %90'ına kadar düşük kalır. Sayfa/bayt bazlı ilerleme + kalan süre tahmini yapılmalı (`export_isolated_clean_folder` içindeki `progress_cb("sync", ...)` çağrıları).
4. **Kullanıcı kararı bekleyen hız seçenekleri:** (A) GUI'de "Hızlı" seçeneği zaten var (sessiz modu kapatmak) — süre ~8,5 dk; (B) **kalıcı OCR önbelleği** (dosya SHA-256 → OCR metni, macOS Anahtar Zinciri anahtarıyla şifreli, uygulama destek dizininde) — aynı dava ikinci kez ~1–2 dk. B, "ham veri diske yazılmaz" ilkesini esnetir; kullanıcı onayı olmadan yapma. (C) Vision `Fast` tanıma ÖNERİLMEZ (TCKN/ad kaçırma riski).
5. **Bilinen hız tabanı:** Burdur davasında ~2.800 gerçekten taranmış sayfa (1.614 PDF sayfası + 1.185 TIFF karesi) var; M2'de tam güçle Vision ≈ 8 dk. Eski sürümlerle kapsam farkı ~%4 (TIFF 60 sayfa sınırı, bozuk katman, PNG). Çözünürlük düşürme denendi: 25 sayfanın 3'ünde OCR metni, 2'sinde rakam dizileri değişti → REDDEDİLDİ. `.md` türevli PDF'leri atlamak: yalnız 63 sayfa kazandırır ve kâtip/savcı kaybı yaptırdığı biliniyor → REDDEDİLDİ.
6. **Kaspersky (`kavd`) çalışma sırasında ~%150 CPU** harcıyor (her okunan/yazılan dosyayı tarıyor). Kullanıcıya dava klasörü ve app için tarama istisnası önerildi; güvenlik ayarı olduğu için kodla değiştirilmemeli.
7. Git: bu çalışma `v1.5.7-hiz-sizinti-arayuz` dalında commit'lendi, push/PR YAPILMADI. GitHub Release (AutoUpdater) için sürüm yayınlanmadı.

### 7.4. Ölçüm/denetim yaparken dikkat (bu oturumda yaşanan hatalar)
- OCR süreç havuzu `spawn` kullanır: ölçüm betiklerini **stdin'den (`python3 - <<EOF`) çalıştırmayın** ve dosyadan çalıştırırken `if __name__ == "__main__":` koruması koyun; aksi halde alt süreçler ana betiği bulamaz ya da tüm işi baştan tekrarlar, sahipsiz kalıp saatlerce CPU yakar. İş sonunda `pgrep -f spawn_main` ile kalıntı süreç kontrol edin.
- Bir çalıştırma sürerken ikinci bir ölçüm başlatmayın (süreler kirlenir).
- Çıktı klasörü doluyken yeniden çalıştırmak 2. adımda OCR'ı atlar → ölçüm öncesi `(Maskelenmis AI)` klasörünü silin.
- Pilde ve özellikle %20 altında macOS işlemciyi kısar; süre ölçümünü şarjda yapın.
