# Monster RGB Studio (Clevo DCHU)

**Monster** (ör. Abra / Tulpar serileri) ve tek bölge RGB `InsydeDCHU.dll` arayüzünü kullanan uyumlu **Clevo tabanlı** dizüstü bilgisayarlar için sıfır harici bağımlılıkla (yalnızca Python standart kütüphanesi) geliştirilmiş modern, koyu temalı masaüstü RGB klavye kontrol uygulaması.

> *Lightweight, zero-dependency Python/Tkinter desktop RGB controller for Monster & compatible single-zone Clevo DCHU laptops on Windows.*

---

## Özellikler / Features

* **Otomatik Cihaz Modeli Algılama:** Çalıştırıldığı bilgisayarın marka ve model adını Windows BIOS/SMBIOS kaydı üzerinden otomatik okuyup üst başlıkta ve pencere isminde gösterir.
* **Obsidian Studio Koyu Arayüz:** Numpad dahil tam boy klavye canlı RGB önizlemesi ve Windows 11 koyu başlık çubuğu desteği.
* **20 Özenle Seçilmiş Renk:** 5 × 4 ızgarada hızlı seçim (`Parlak Beyaz`, `Kraliyet Mavisi`, `Gece Mavisi`, `Altın`, `Kızıl`, `Kozmik Magenta`, `Orkide Moru` vb.).
* **2B Renk Spektrumu & Kayıtlı Renklerim:** Canlı 2B doygunluk/parlaklık seçici, R/G/B sürgüleri, HEX girişi, sistem renk seçici ve **`+ Rengi Kaydet`** ile kalıcı özel renk kaydetme (kaydedilen renkler doğrudan **Renkler** sekmesindeki **Kayıtlı Renklerim** ızgarasına eklenir).
* **7 Aydınlatma Efekti:**
  * **Sabit Renk**
  * **Nefes Alma**
  * **İki Renk Geçişi**
  * **Süpernova** (`#FFFFFF → #FFD700 → #FF5F00 → #FF1428 → #B90A5F → #800000`)
  * **Nebula Nabzı** (`#191970 → #4169E1 → #DA70D6 → #B90A5F`)
  * **Gökkuşağı**
  * **★ Özel Efekt:** 6 temel animasyon stilinden birini seçip 1–10 arası kendi istediğin özel/hazır renk dizini oluşturma.
* **Windows Sistem Tepsisi (Arka Plan Modu) & Tek Örnek Koruması:** `X` tuşuyla saat yanındaki sistem tepsisine küçülerek efektleri arka planda sürdürür; ikinci kez açıldığında yeni kopya başlatmak yerine mevcut pencereyi öne getirir (`Ctrl+Q` veya tepsi menüsünden **Tamamen Kapat** ile çıkılır).
* **Sıfır Harici Paket:** `pip install` gerektirmez; yalnızca Python 3.10+ (`tkinter`, `ctypes`, `colorsys`, `json`) kullanır.

---

## Donanım Güvenliği / Hardware Safety

* Resmi Monster / Clevo Kontrol Merkezi sürücü köprüsü (`InsydeDCHU.dll`, komut `0x67`) üzerinden çalışır; yönetici izni gerektirmez ve orijinal Kontrol Merkezi dosyalarını değiştirmez.
* Parlaklık donanım düzeyinde fabrika maksimum sınırı olan **`0x00–0xBF` (0–191)** aralığında tutulur; EC çipini zorlamamak için animasyonlar ~15 Hz hızıyla sınırlandırılmıştır.
* **Not:** Tek bölge (single-zone) Clevo RGB donanımlarında tüm tuşlar aynı anda tek renk/efekt kanalından beslenir.

---

## Gereksinimler & Kurulum / Quick Start

1. Windows 10 / 11 üzerinde **Python 3.10+** kurulu olmalıdır (Tkinter dahil).
2. Cihazınızda Monster / Clevo Kontrol Merkezi sürücüsüne ait `InsydeDCHU.dll` bulunmalıdır (`C:\Program Files (x86)\ControlCenter\DCHU\InsydeDCHU.dll`).
3. Başlatmak için:
   * **`Baslat_MonsterRGB.bat`** dosyasına çift tıklayın *(veya)*
   * Komut satırından çalıştırın:
     ```bat
     pythonw MonsterRGB.pyw
     ```
   * Donanıma dokunmadan arayüzü önizlemek için:
     ```bat
     python app.py --dry-run
     ```

---

## Testler / Running Tests

Birim testlerini donanıma yazmadan çalıştırmak için:

```bash
python test_hardware.py --unit
```

Gerçek `InsydeDCHU.dll` bağlantısını doğrulamak için:

```bash
python test_hardware.py --live
```

---

## Yasal Uyarı / Disclaimer

Bu proje bağımsız bir açık kaynak çalışmasıdır; Monster Notebook veya Clevo Co. ile resmi bir bağlantısı yoktur. Lisans: [MIT](LICENSE).
