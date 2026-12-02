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

## 7. v1.5.7 Final Durumu (2026-12-02)

### 7.1. Durum özeti
- Sürüm **v1.5.7 (Build 27)**; `/Applications/UYAP Maskeleme.app` güncel standalone derleme olarak kuruldu (`codesign --verify --deep --strict` geçti). Masaüstünde `UYAP-Maskeleme.dmg` (47 MB) üretildi ve GitHub Release `v1.5.7` yayınlandı.
- Skill kopyaları (`~/.gemini/config/skills/uyap-pii-redactor/scripts/{uyap_redactor.py,gui.py}`) çalışma kopyasıyla `cmp` ile doğrulandı.
- Testler:
  - `PYTHONDONTWRITEBYTECODE=1 pytest -q --ignore=test_standalone_binary_qa.py` → **706 passed** (`39.04s`)
  - `PYTHONDONTWRITEBYTECODE=1 pytest -q test_standalone_binary_qa.py` → **24 passed** (`6.17s`)
- Yeni test dosyası: `test_v157_sizinti_hiz_arayuz.py` (25 sentetik regresyon testi).

### 7.2. v1.5.7'de yapılanlar (dosya / fonksiyon)
**Sayfa bazlı OCR hızlandırma (%100 bayt-bayt aynı çıktı):**
- `_pdf_pure_scan_page_key` (`doc.xref_stream_raw` + `doc.xref_object` + `_PURE_IMG_CONTENT_RE` boş `BT..ET` kapsamı): farklı PDF kapsayıcılarında paketlenmiş bayt-aynı taranmış sayfalar dosyalar arası tekilleştirilir.
- `_run_parallel_ocr_batch` + `_ocr_pdf_chunk_worker` / `_ocr_tiff_chunk_worker`: çok sayfalı PDF ve çok kareli TIFF'ler 4'er sayfa/karelik parçalara bölünerek (`ProcessPoolExecutor`, dev >2M pt² sayfalar tekli yüksek öncelikli) paralel işlenir.
- Bayt-aynı arşiv tekilleştirme (`archive_sha_cache` + `seen_text_paths`): aynı `.7z`/`.zip`/`.eyp` arşivi tek kez açılıp ayrıştırılır.
- Bellek-içi `NSData` PNG (`_vision_ocr_png_bytes`, `_pil_to_png_bytes`) ve tek-geçişli 4b/4c son işleme (`flag_low_quality_ocr(..., _out_md_paths, _out_ocr_docs)`, sınıf sabiti `_MD_LINK_RE`).
- `UyapRedactor._group_identical_files` + `_rebase_ocr_header`, `_ocr_token_distance_cf` / `_OCR_TOKDIST_CACHE`, `_cached_rx`, `MaskRegistry.known_values` önbelleği.
- **Reddedilen (geri alındı):** Çözünürlük düşürme, Vision `Fast` tanıma, `.md` türevli PDF'leri atlama ve `CGImage` piksel yolu (2 PDF kopyasında 1 bayt fark oluşturduğu için geri alındı).
- **Sessiz mod** (`sessiz_mod=True` varsayılan; GUI'de `chk_sessiz_mod`, CLI'de `--hizli` ile kapatılır): OCR 2 işçi + `_ocr_worker_init` (`os.nice(10)` + macOS `utility` QoS).

**Sayfa bazlı ilerleme ve arayüz:**
- `export_isolated_clean_folder` ön taramada sayfa bazlı `ocr_pages_done` / `ocr_pages_total` / `ocr_eta_seconds` ve `_format_eta_tr` ile kalan süre tahmini üretir.
- `gui.py`: `GlassProgressBar` ön tarama boyunca sayfa bazlı ilerler; log kutusuna yalnız %10'luk dilimlerde `👁️ [ÖN TARAMA]` satırı yazılır. `GlassStatCard._set_val_opts`, `GlassStatusPill` ve `_apply_ui_updates` yerleşim/bellek döngüsü düzeltildi.

**Sızıntı ve kapsam:**
- Gruplu TCKN (`_TCKN_GROUPED_RE`), yapışık/ayrık IBAN (`_IBAN_CHECKSUM_RE`), sonda `/` olan telefon, bozuk MRZ (`_MRZ_CHEVRON_LINE_RE`).
- `.7z` arşivleri (`_extract_7z_safely` / `/usr/bin/tar`) ve 7z imzalı `.udf` (`_is_7z_file`) desteği; EYP paket yapı dosyaları işlenemeyen listesine yazılmaz.

### 7.3. Burdur referans davası doğrulama özeti (anonim)
- **Hız (hızlı mod, `sessiz_mod=False`):**
  - Önceki baseline (`v1.5.7` başlangıç): **477,10 sn** (~7 dk 57 sn, şarjda)
  - Tur 2b (sayfa tekilleştirme + `xref_stream_raw` + parçalı paralellik + arşiv tekilleştirme): **299,54 sn** (~4 dk 59 sn, şarjda, **-%37,2**)
  - Final (`NSData` PNG + tek geçişli 4b): **326,81 sn** (pil modunda; aynı tur `UYAP_DISABLE_NSDATA=1` referansıyla **323,87 sn**, bayt-bayt **2.853 / 2.853 dosya `0` fark**).
- **Kapsam & Sayaçlar:** `md=3124`, `ocr=1249`, `office=374`, `archive=22`, `7z çıktısı=946 .md`, `total_masks=49.339` (`114` kişi).
- **`audit_output.py` (`ad_gorunumu="etiket"`):** TCKN (bitişik/kaynak/OCR) = `0`, IBAN (ham/kaynak/çok-satırlı) = `0`, Cep Telefonu = `0`, Kişi Ad-Soyadı = `0`, İkili dosya = `0`, Eşleme sızıntısı = `0`, Tarih/Esas/Tutar/Kanun korunumu = **`%100.00`**.
- **İleriki adres iyileştirmesi için gözlem (çıktı korunumu nedeniyle v1.5.7'de dokunulmadı):** Yeni açılan 7z `.xlsx` tablolarında `NO:.. D:.. MAH. .. CAD./SOK.` ters sırası (2 benzersiz satır × 22 kopya = 44), 1 adet `kurum`/`kisi` bağlam farkı (`**ADRES .. :**`) ve 104 `addr_prefix` (102'si satır sonu `\n[ADRES_n]`) saptandı; sonraki minor sürümde ele alınabilir.
