# 🌐 Yerel Yapay Zeka EPUB Çevirmeni (Local AI EPUB Translator)

**Ollama** (Qwen3 8B veya uyumlu herhangi bir yerel LLM) kullanarak tamamen yerel ve gizlilik dostu EPUB çevirisi yapın.  
Ücretli API anahtarlarına veya bulut servislerine bağımlılık yok. Çeviri kalitesi ve biçimlendirme koruması ön plandadır.

---

## 🚀 Hızlı Başlangıç

### 1. Ön Koşullar

1. **Python:** Bilgisayarınızda Python 3.12 veya üzeri kurulu olmalıdır.
2. **Ollama:** Ollama'nın kurulu ve çalışır durumda olduğundan emin olun. [Ollama resmi web sitesinden](https://ollama.com) indirebilirsiniz.
3. **Model:** Çeviri için önerilen Qwen3 8B modelini indirin:
   ```bash
   ollama pull qwen3:8b
   ```

### 2. Kurulum

Proje dizinine gidin ve gerekli bağımlılıkları yükleyin:

```bash
# Sadece gerekli paketleri yüklemek için:
pip install -r requirements.txt

# Veya geliştirici moduyla (test kütüphaneleri dahil) kurmak için:
pip install -e ".[dev]"
```

### 3. Windows Kullanıcıları İçin Önemli Not (UTF-8 Ayarı)

Windows terminalinde (CMD veya PowerShell), CLI üzerindeki emoji ve Unicode karakterlerin düzgün görüntülenmesi ve hata oluşmaması için kodlamayı UTF-8 olarak ayarlamanız gerekir.

* **PowerShell kullananlar için:**
  ```powershell
  $env:PYTHONIOENCODING="utf-8"
  ```
* **CMD (Komut İstemi) kullananlar için:**
  ```cmd
  set PYTHONIOENCODING=utf-8
  ```

### 4. İlk Kitabınızı Çevirin

```bash
python -m src.cli.main translate kitap.epub --target tr
```
*(Eğer paket kurulumunu tamamladıysanız, doğrudan `translate-book translate kitap.epub --target tr` komutunu da kullanabilirsiniz.)*

---

## ✨ Özellikler

* **%100 Yerel ve Güvenli:** Verileriniz asla bilgisayarınızın dışına çıkmaz. Çeviriler Ollama aracılığıyla tamamen yerel olarak yapılır.
* **EPUB Biçimlendirmesini Korur:** HTML etiketleri, CSS stilleri, resimler, içindekiler (TOC) ve kitap yapısı aynen korunur.
* **Kaldığı Yerden Devam Etme (Resume):** Çeviri işlemi yarıda kesilirse (elektrik kesintisi, manuel durdurma vb.), SQLite veritabanı sayesinde kaldığı yeri hatırlar ve sıfırdan başlamak yerine sadece kalan kısımları çevirir.
* **Terimler Sözlüğü (Glossary) Desteği:** Karakter isimleri, özel mekan adları ve terimlerin çeviri boyunca tutarlı şekilde çevrilmesini sağlar.
* **Paralel Çalışma:** Performansı artırmak için Ollama modeline paralel istekler (3-5 arası işçi/worker) gönderir.
* **Kalite Güvencesi (Quality Checker):** Çevrilen HTML bloklarının geçerliliğini denetler ve çeviri oranlarını (aşırı kısalma veya uzama durumlarını) kontrol eder.
* **Gelişmiş CLI Arayüzü:** Rich kütüphanesi ile zenginleştirilmiş ilerleme çubukları, durum özetleri ve renkli çıktılar sunar.

---

## 🛠 CLI Komut Rehberi

Ana komut yapısı şöyledir:
```bash
python -m src.cli.main [SEÇENEKLER] KOMUT [ARGÜMANLAR]...
```

### 1. Kitap Çevirme (`translate`)

Bir EPUB dosyasını çevirmek için kullanılır.

```bash
python -m src.cli.main translate [SEÇENEKLER] EPUB_PATH
```

**Seçenekler:**
* `-t, --target TEXT`: Hedef dil kodu (örn: `tr`, `de`, `es`). *[Varsayılan: config/default.yaml içindeki değer, yoksa en]*
* `-l, --language TEXT`: İngilizce olarak hedef dil adı (örn: `Turkish`, `German`). *[Varsayılan: config/default.yaml içindeki değer, yoksa English]*
* `-m, --model TEXT`: Ollama üzerinde çalıştırılacak modelin adı. *[Varsayılan: config/default.yaml içindeki değer, yoksa qwen3:8b]*
* `-w, --workers INTEGER`: Paralel olarak çalışacak çevirici sayısı. *[Varsayılan: config/default.yaml içindeki değer, yoksa 3]*
* `-o, --output PATH`: Çevrilen kitabın kaydedileceği çıktı klasörü. *[Varsayılan: output/]*
* `--db PATH`: İlerleme durumunu kaydedecek SQLite veritabanı dosyası. *[Varsayılan: temp/translation.db]*
* `-c, --config TEXT`: Özel yapılandırma YAML dosyasının yolu.
* `-r, --resume`: Yarıda kalmış bir çeviriyi kaldığı yerden devam ettirir.
* `-v, --verbose`: Hata ayıklama (debug) günlüklerini terminale yazdırır.

**Örnekler:**
```bash
# Standart çeviri (Özel dil belirtilmezse default.yaml içindeki hedef dile göre çevirir)
python -m src.cli.main translate roman.epub

# Türkçe'ye çeviri (Komut satırından parametre belirterek)
python -m src.cli.main translate roman.epub --target tr --language Turkish

# Qwen3 8B yerine farklı bir model ve 5 işçi kullanarak çeviri yapma
python -m src.cli.main translate roman.epub --target tr --model qwen3:8b --workers 5

# Yarıda kalan çeviriyi devam ettirme
python -m src.cli.main translate roman.epub --target tr --resume
```

---

### 2. Çeviri Durumunu Sorgulama (`status`)

Bir kitabın çeviri sürecini, tamamlanan ve kalan bölüm/parça sayılarını gösterir.

```bash
python -m src.cli.main status EPUB_PATH [SEÇENEKLER]
```

**Seçenekler:**
* `--db PATH`: İlerleme durumunun okunduğu veritabanı dosyasının yolu. *[Varsayılan: temp/translation.db]*

**Örnek:**
```bash
python -m src.cli.main status roman.epub
```

---

### 3. Sözlük Yönetimi (`glossary`)

Karakter adları veya özel terimlerin çeviri esnasında değiştirilmeden kalmasını veya belirlenen karşılığa göre çevrilmesini sağlamak için kullanılır.

#### Terim Ekleme (`add`):
```bash
python -m src.cli.main glossary add [SEÇENEKLER] KAYNAK_TERİM HEDEF_TERİM
```
* **KAYNAK_TERİM:** Orijinal kitaptaki kelime (örn. `Harry`).
* **HEDEF_TERİM:** Hedef dildeki karşılığı (örn. `Harry` veya `Can`).
* `--category TEXT`: Terim türü (`character`, `place`, `term`, `general`). *[Varsayılan: general]*
* `--db PATH`: Sözlüğün kaydedileceği veritabanı.

**Örnek:**
```bash
python -m src.cli.main glossary add "Wand" "Asa" --category term
python -m src.cli.main glossary add "Hogwarts" "Hogwarts" --category place
```

#### Terimleri Listeleme (`list`):
```bash
python -m src.cli.main glossary list [SEÇENEKLER]
```
Sözlükteki tüm kayıtları bir tablo halinde listeler.

#### Terim Silme (`remove`):
```bash
python -m src.cli.main glossary remove KAYNAK_TERİM [SEÇENEKLER]
```

**Örnek:**
```bash
python -m src.cli.main glossary remove "Wand"
```

---

## ⚙️ Yapılandırma Dosyası (`config/default.yaml`)

Programın varsayılan davranışlarını `config/default.yaml` dosyasını düzenleyerek değiştirebilirsiniz:

```yaml
ollama:
  base_url: "http://localhost:11434"  # Ollama servisinin adresi
  model: "qwen3:8b"                  # Kullanılacak varsayılan LLM modeli
  timeout: 300                       # İstek başına zaman aşımı süresi (saniye)
  temperature: 0.3                   # Yaratıcılık oranı (düşük değerler daha tutarlı çeviri sağlar)
  top_p: 0.9                         # Olasılık filtresi

translation:
  target_language: "English"         # Varsayılan hedef dilin adı
  target_lang_code: "en"             # Varsayılan hedef dilin kodu
  chunk_min_tokens: 1500             # Minimum parça boyutu (token cinsinden)
  chunk_max_tokens: 3000             # Maksimum parça boyutu (token cinsinden)
  max_retries: 3                     # Hata durumunda yeniden deneme sayısı
  retry_delay: 5                     # Yeniden denemeler arası bekleme süresi (saniye)
  workers: 3                         # Paralel işçi sayısı

storage:
  db_path: "temp/translation.db"     # Çeviri veritabanı yolu
  output_dir: "output"               # Çıktı EPUB dosyalarının kaydedileceği yer
  temp_dir: "temp"                   # Geçici dosyaların tutulacağı yer

quality:
  validate_html: true                # HTML yapısını ve etiketlerini doğrula
  check_completeness: true           # Eksik çevrilmiş yer olup olmadığını kontrol et
  min_translation_ratio: 0.5         # Çeviri uzunluğu / Orijinal uzunluk min oranı
  max_translation_ratio: 3.0         # Çeviri uzunluğu / Orijinal uzunluk max oranı
```

---

## 🏗 Mimari Akış Şeması

```
EPUB Dosyası → Ayrıştırıcı (Parser) → Metin Ayıklayıcı (Extractor) → Parçalayıcı (Chunker)
                                                                             │
Translated EPUB ← Oluşturucu (Builder) ← QA Kontrolü ← Çeviri Motoru (Ollama + Sözlük)
```

1. **Ayrıştırıcı (Parser):** EPUB dosyasını okur, içindeki bölümleri (XHTML) ve meta verileri ayıklar.
2. **Metin Ayıklayıcı (Extractor):** Bölüm XHTML dosyalarındaki metin düğümlerini (text nodes) HTML etiketlerinden temizlemeden, yapıyı koruyacak şekilde tespit eder.
3. **Parçalayıcı (Chunker):** Metin düğümlerini token sınırlarına göre mantıklı parçalara (chunk) ayırır.
4. **Çeviri Motoru:** Oluşturulan parçaları sözlük kurallarıyla besleyerek Ollama modeline paralel olarak gönderir. SQLite veritabanına anlık durumları kaydeder.
5. **QA Kontrolü:** Modelden gelen çıktıların HTML yapısını bozmamasını ve eksiksiz olmasını denetler.
6. **Oluşturucu (Builder):** Çevrilen metinleri orijinal EPUB şablonunun içine yerleştirerek yeni EPUB'ı oluşturur.

---

## 🧪 Testlerin Çalıştırılması

Tüm test senaryolarını çalıştırmak için terminalden şu komutu yürütebilirsiniz:

```bash
python -m pytest tests/ -v
```
