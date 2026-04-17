# Yer Istasyonu - Kurulum ve Calistirma Rehberi

**TEKNOFEST 2026 Roket Yarismasi - A Grubu**
**Platform: macOS**

---

## Icindekiler

1. [Proje Nedir?](#1-proje-nedir)
2. [Dosya Yapisi ve Aciklamalari](#2-dosya-yapisi-ve-aciklamalari)
3. [Gereksinimler](#3-gereksinimler)
4. [Kurulum](#4-kurulum)
5. [Calistirma Modlari](#5-calistirma-modlari)
6. [Adim Adim Test Rehberi](#6-adim-adim-test-rehberi)
7. [Gercek Donanim ile Calistirma](#7-gercek-donanim-ile-calistirma)
8. [Sik Sorulan Sorular](#8-sik-sorulan-sorular)
9. [Sorun Giderme](#9-sorun-giderme)

---

## 1. Proje Nedir?

Yer istasyonu, roketten gelen telemetri verilerini alip islemeye yarayan bir Python uygulamasidir.

### Veri Akisi

```
ROKET (havada)
    │
    │ LoRa 868 MHz (kablosuz, 65-byte paket)
    ▼
LoRa ALICI KART (USB ile Mac'e bagli)
    │
    │ USB Seri Port (9600 baud)
    ▼
YER ISTASYONU (bu yazilim)
    │
    ├──► DASHBOARD: Canli grafikler (irtifa, ivme, gyro)
    ├──► CSV LOG: Tum veri kaydi (flight_YYYYMMDD_HHMMSS.csv)
    │
    │ USB Seri Port (19200 baud)
    ▼
HAKEM YER ISTASYONU (HYI)
    (Yarismada hakemler bu veriyi goruyor)
```

### Ne Yapar?

1. **Roket LoRa Alicisi**: 65-byte binary telemetri paketlerini okur
2. **Parse**: Paketi ayristirir → irtifa, GPS, ivme, gyro, sicaklik vb.
3. **Dashboard**: Dear PyGui ile canli grafik gosterir
4. **CSV Log**: Her paketi zaman damgasiyla dosyaya yazar
5. **HYI Gonderim**: 78-byte formatta hakem sistemine iletir (5 Hz)

### Simulasyon Modu

Donanim (LoRa alici, roket) olmadan da calisabilir!
`--simulate` flagi ile sahte ucus verisi uretir:
- IDLE → ARMED → BOOST → COAST → APOGEE → DROGUE → MAIN → LANDED
- Gercekci fizik: ivme, irtifa, GPS sapmalari
- HYI paketi de olusturulur (gonderilmez, cihaz yok)

---

## 2. Dosya Yapisi ve Aciklamalari

```
GroundStation/
│
├── main.py              ← ANA DOSYA: Uygulamayi buradan baslatirsin
├── config.py            ← Ayarlar: port isimleri, hizlar, sabitler
├── simulator.py         ← Ucus simulatoru (donanim gereksiz test)
├── serial_handler.py    ← Seri port okuma/yazma (LoRa + HYI)
├── packet_parser.py     ← 65-byte LoRa paketini parse eder
├── hyi_formatter.py     ← 78-byte HYI paketi olusturur
├── data_logger.py       ← CSV dosyasina veri yazar
├── dashboard.py         ← Dear PyGui canli grafik arayuzu
├── requirements.txt     ← Python paket bagimliliklari
│
├── logs/                ← (Otomatik olusur) CSV log dosyalari
│   └── flight_20260226_143052.csv
│
└── __pycache__/         ← (Otomatik olusur) Python bytecode cache
    └── *.pyc dosyalari
```

### Her Dosya Ne Yapar?

#### `main.py` - Ana Uygulama
- Tum parcalari bir araya getirir
- 5 thread baslatir:
  1. **RocketLoRa**: Roket LoRa alicisindan paket okur
  2. **PayloadLoRa**: Payload LoRa alicisindan paket okur
  3. **PacketProcessor**: Gelen paketleri parse edip dashboard'a ve CSV'ye yonlendirir
  4. **HYISender**: 200ms aralikla HYI paketi olusturup hakem cihazina gonderir
  5. **Dashboard**: Ana thread'de canli grafik gosterir

#### `config.py` - Yapilandirma
- `TEAM_ID`: Takim numarasi (yarisma komitesi atayacak, simdilik 0)
- `ROCKET_PORT`: Roket LoRa alicisinin seri portu
- `HYI_PORT`: HYI cihazinin seri portu
- `LORA_BAUD`: LoRa seri hizi (9600)
- `HYI_BAUD`: HYI seri hizi (19200)
- Ucus durumlari sozlugu (INIT, IDLE, ARMED, BOOST...)
- Grafik ayarlari (FPS, gecmis suresi)

#### `simulator.py` - Ucus Simulatoru
- Gercek roket olmadan test icin sahte veri uretir
- 5 Hz (200ms) hizda 65-byte LoRa paketi olusturur
- Fizik modeli: yercekim, motor itmesi, parasut suruklemesi
- Ucus fazlari: IDLE(3s) → ARMED(3s) → BOOST(3s) → COAST → APOGEE → DROGUE → MAIN → LANDED
- Bagimsiz olarak da calistirilabilir

#### `serial_handler.py` - Seri Port Yonetimi
- `SerialHandler`: Temel seri port ac/kapat/oku/yaz
- `LoRaReader`: Ayri thread'de LoRa paket okuyucu (header sync ile)
- `HYIWriter`: HYI cihazina paket gonderici
- Otomatik reconnect ozelligi

#### `packet_parser.py` - Paket Cozucu
- 65-byte LoRa paketini Python dict'e cevirir
- Header (BB CC) ve trailer (0D 0A) kontrolu
- XOR checksum dogrulama
- 14 float deger: irtifa, GPS, ivme, gyro, aci, sicaklik, nem, strain

#### `hyi_formatter.py` - HYI Formatlayici
- Hakem yer istasyonuna gonderilecek 78-byte paketi olusturur
- Header: FF FF 54 52
- 16 float + body angle + deploy status
- Checksum: sum(byte5..byte75) % 256
- Dogrulama ve decode fonksiyonlari da var

#### `data_logger.py` - CSV Kaydedici
- Her telemetri paketini CSV dosyasina yazar
- Dosya adi: `flight_YYYYMMDD_HHMMSS.csv`
- Thread-safe queue tabanli (veri kaybi yok)
- Otomatik flush (her 10 satirda bir)

#### `dashboard.py` - Canli Grafik Paneli
- Dear PyGui kutuphanesi ile GPU hizlandirmali arayuz
- 3 canli grafik: Irtifa, Ivme (X/Y/Z), Gyro (X/Y/Z)
- Sol panel: Ucus durumu, sensor degerleri, GPS, kontrol butonlari
- 10 Hz yenileme hizi

#### `requirements.txt` - Bagimliliklar
```
pyserial>=3.5      → Seri port haberlesme
dearpygui>=1.11    → GUI grafik kutuphanesi
```

#### `__pycache__/` - Python Bytecode Cache
- **Biz olusturmadik**, Python otomatik olusturur
- Python bir `.py` dosyasini `import` ettiginde, derlenmis halini (`.pyc`) buraya kaydeder
- Sonraki calistirmada daha hizli yukler
- Silinse bile tekrar calistirinca kendisi olusturur
- `.gitignore`'a eklenmeli (sürüm kontrolüne dahil edilmemeli)

---

## 3. Gereksinimler

### Python
- **Python 3.10+** gerekli (sende Python 3.14.3 yuklu ✅)
- Kontrol: `python3 --version`

### Python Paketleri
| Paket | Aciklama | Boyut |
|-------|----------|-------|
| `pyserial` | Seri port haberlesme (USB LoRa/HYI) | ~200 KB |
| `dearpygui` | GPU hizlandirmali grafik arayuzu | ~15 MB |

### Donanim (Simulasyon icin GEREKLI DEGIL)
Simulasyon modunda hic donanima ihtiyac yok.
Gercek kullanim icin:
- 2x LoRa alici kart (STM32F407 + E22-900T22D)
- 1x HYI baglanti kablosu (USB-Serial)
- USB hub (3 port gerekiyor)

---

## 4. Kurulum

### Adim 1: Terminal Ac

Mac'te Terminal uygulamasini ac:
- Spotlight: `Cmd + Space` → "Terminal" yaz → Enter
- Veya: Finder → Applications → Utilities → Terminal

### Adim 2: Proje Dizinine Git

```bash
cd path/to/Rocket-GroundStation
```

### Adim 3: Python Paketlerini Yukle

```bash
pip3 install -r requirements.txt
```

Basarili cikti soyle olmali:
```
Successfully installed pyserial-3.5 dearpygui-2.2
```

> **Not**: Eger `pip3` bulunamazsa `python3 -m pip install -r requirements.txt` dene.

### Adim 4: Kurulumu Dogrula

```bash
python3 -c "import serial; import dearpygui; print('Kurulum basarili!')"
```

`Kurulum basarili!` yazisini gormelisin.

---

## 5. Calistirma Modlari

### Mod 1: Simulasyon + GUI (Tavsiye Edilen Ilk Test)

```bash
cd path/to/Rocket-GroundStation
python3 main.py --simulate
```

**Ne olur:**
- Ucus simulatoru baslar (donanim yok)
- Dear PyGui penceresi acilir
- Canli grafikler guncellenir (irtifa, ivme, gyro)
- Sol panelde ucus durumu degisir: IDLE → ARMED → BOOST → ...
- ~2 dakika sonra LANDED olur ve simulasyon durur
- `logs/` klasorune CSV dosyasi yazilir
- Kapatmak icin pencereyi kapat veya terminalde `Ctrl+C`

### Mod 2: Simulasyon + GUI Yok (Terminal Testi)

```bash
cd path/to/Rocket-GroundStation
python3 main.py --simulate --no-gui
```

**Ne olur:**
- GUI penceresi acilmaz
- Terminalde log mesajlari gorursun
- CSV dosyasi yine olusur
- `Ctrl+C` ile kapat

### Mod 3: Bagimsiz Simulator (Detayli Cikti)

```bash
cd path/to/Rocket-GroundStation
python3 simulator.py
```

**Ne olur:**
- Her paket terminalde yazilir (paket numarasi, durum, irtifa, ivme)
- ~2 dakika sonra biter
- Ornek cikti:
```
[#  0] IDLE             | Alt:     0.0 m | GPS:     0.0 m | Az: -1.00g | Angle:   5.0 | Acilmadi
[# 15] ARMED            | Alt:     0.0 m | GPS:    -2.8 m | Az: -1.00g | Angle:   5.0 | Acilmadi
[# 30] BOOST            | Alt:    30.4 m | GPS:    28.3 m | Az: +4.59g | Angle:   6.2 | Acilmadi
[# 65] COAST            | Alt:   950.2 m | GPS:   952.8 m | Az: -1.00g | Angle:  35.0 | Acilmadi
[# 95] APOGEE           | Alt:  1131.5 m | GPS:  1129.1 m | Az: +0.00g | Angle:  60.0 | Drogue Acildi
```

### Mod 4: Gercek Donanim (Ileride)

```bash
cd path/to/Rocket-GroundStation
python3 main.py --rocket-port /dev/cu.usbserial-XXXX --hyi-port /dev/cu.usbserial-ZZZZ --team-id 42
```

---

## 6. Adim Adim Test Rehberi

Asagidaki adimlari SIRAYLA takip et:

### Test 1: Paket Parser Modulu

```bash
cd path/to/Rocket-GroundStation
python3 packet_parser.py
```

**Beklenen cikti:**
```
Test paketi: 65 byte
Hex: bbcc002a...
Parse basarili:
  team_id: 0
  packet_counter: 42
  altitude: 250.3
  ...
```

✅ "Parse basarili" goruyorsan → paket cozucu calisiyor.

### Test 2: HYI Formatlayici

```bash
python3 hyi_formatter.py
```

**Beklenen cikti:**
```
HYI paketi: 78 byte
Hex: ffff5452...
Dogrulama: GECERLI
Decode basarili:
  team_id: 42
  baro_altitude: 250.3
  ...
```

✅ "GECERLI" goruyorsan → HYI paketi dogru olusturuluyor.

### Test 3: CSV Logger

```bash
python3 data_logger.py
```

**Beklenen cikti:**
```
Log dosyasi: /tmp/rocket_logs_test/flight_YYYYMMDD_HHMMSS.csv
Toplam satir: 25
```

✅ 25 satir yazildiysa → CSV loglama calisiyor.
Dosyayi kontrol etmek icin:
```bash
cat /tmp/rocket_logs_test/flight_*.csv | head -3
```

### Test 4: Bagimsiz Simulator

```bash
python3 simulator.py
```

~2 dakika bekle. Tum ucus fazlarini gormelisin.
`Ctrl+C` ile erken durdurabilirsin.

✅ "Simulasyon bitti. Max irtifa: ~1131 m" goruyorsan → simulator calisiyor.

### Test 5: Tam Simulasyon (GUI Olmadan)

```bash
python3 main.py --simulate --no-gui
```

~2 dakika bekle veya `Ctrl+C` ile durdur.

✅ Log mesajlarinda hata yoksa → tam pipeline calisiyor.
`logs/` klasorunde CSV dosyasi olustugunu kontrol et:
```bash
ls -la logs/
```

### Test 6: Tam Simulasyon (GUI ile) - SON TEST

```bash
python3 main.py --simulate
```

Dear PyGui penceresi acilacak:
- Sol panelde ucus durumu, sensor degerleri gorunecek
- Sag panelde 3 canli grafik guncellenecek
- ~2 dakika sonra LANDED olup duracak

✅ Pencere acilip grafikler guncelleniyorsa → HER SEY CALISIYOR!

---

## 7. Gercek Donanim ile Calistirma

> Bu bolum donanim elindeyken kullanilacak.

### Adim 1: USB Cihazlarini Bagla

Mac'e USB ile bagla:
- LoRa alici kart 1 (Roket)
- LoRa alici kart 2 (Payload) - varsa
- HYI baglanti kablosu

### Adim 2: Port Isimlerini Bul

```bash
ls /dev/cu.usb*
```

Ornek cikti:
```
/dev/cu.usbserial-1420
/dev/cu.usbserial-1430
/dev/cu.usbserial-1440
```

Hangi portun hangi cihaz oldugunu bulmak icin:
1. Tek tek bagla ve `ls /dev/cu.usb*` calistir
2. Yeni eklenen port = o cihaz

### Adim 3: config.py'yi Guncelle

```python
# config.py icinde:
ROCKET_PORT = "/dev/cu.usbserial-1420"   # Roket LoRa alici
PAYLOAD_PORT = "/dev/cu.usbserial-1430"  # Payload LoRa alici
HYI_PORT = "/dev/cu.usbserial-1440"      # HYI cihazi
```

Veya komut satirindan:
```bash
python3 main.py --rocket-port /dev/cu.usbserial-1420 --hyi-port /dev/cu.usbserial-1440
```

### Adim 4: Team ID

Yarisma komitesi takim numarasini atayinca:
```python
# config.py icinde:
TEAM_ID = 42  # Atanan numara
```

Veya:
```bash
python3 main.py --team-id 42
```

### Adim 5: Calistir

```bash
python3 main.py --rocket-port /dev/cu.usbserial-1420 --hyi-port /dev/cu.usbserial-1440 --team-id 42
```

---

## 8. Sik Sorulan Sorular

### `__pycache__` nedir? Biz mi olusturduk?

**Hayir**, Python otomatik olusturur. Her `import` isleminde Python, `.py` dosyasini bytecode'a (`.pyc`) derler ve `__pycache__/` icine kaydeder. Sonraki calistirmada tekrar derlemek yerine cache'ten okur → daha hizli baslar.

Silebilirsin, bir sey olmaz:
```bash
rm -rf __pycache__
```
Tekrar `python3 main.py` calistirinca kendisi olusturur.

### `logs/` klasoru nerede?

Ilk calistirmada otomatik olusur:
```
GroundStation/logs/flight_20260226_143052.csv
```

### GUI acilmadi, ne yapayim?

Muhtemelen `dearpygui` yuklenemedi. Kontrol et:
```bash
python3 -c "import dearpygui; print('OK')"
```

Hata aliyorsan:
```bash
pip3 install dearpygui
```

Hala olmazsa `--no-gui` ile calistir (GUI olmadan da kullanilabilir).

### Seri port acilmadi, "Permission denied" hatasi

macOS'te seri port erisimi icin:
```bash
sudo chmod 666 /dev/cu.usbserial-XXXX
```

Veya kullaniciyi `dialout` grubuna ekle (Linux icin, macOS'te genellikle gerekmez).

### Simulasyonda HYI gonderiliyor mu?

HYI paketi **olusturuluyor** ama **gonderilmiyor** (cihaz yok). Terminal loglarinda:
```
Simulasyon modunda - seri port yok
```
Bu normal. Gercek HYI cihazi baglaninca otomatik gonderir.

### Hangi Python versiyonu gerekli?

Python 3.10 ve uzeri. Sende Python 3.14.3 var, sorunsuz calisir.

### Birden fazla terminal acmam gerekiyor mu?

Hayir. Tek terminal, tek komut yeterli. Uygulama icerisinde 5 thread otomatik calisir.

---

## 9. Sorun Giderme

### Genel Hata Kontrol Listesi

| Sorun | Cozum |
|-------|-------|
| `ModuleNotFoundError: No module named 'serial'` | `pip3 install pyserial` |
| `ModuleNotFoundError: No module named 'dearpygui'` | `pip3 install dearpygui` |
| `ModuleNotFoundError: No module named 'config'` | Yanlis dizindesin. `cd` ile `GroundStation/` dizinine gec |
| `FileNotFoundError: ... requirements.txt` | Yanlis dizindesin. Dogru dizin: `GroundStation/` |
| GUI acilmadi | `pip3 install dearpygui` veya `--no-gui` kullan |
| `Permission denied` seri port | `sudo chmod 666 /dev/cu.usbserial-XXXX` |
| Port bulunamadi | `ls /dev/cu.usb*` ile portlari kontrol et |
| CSV dosyasi olusmuyor | `logs/` klasoru icin yazma izni var mi? |
| `Ctrl+C` calismadi | Pencereyi kapat (GUI modunda) |

### Log Seviyesini Artirma

Daha detayli log icin `main.py`'nin basindaki `level`'i degistir:
```python
logging.basicConfig(level=logging.DEBUG, ...)
```

### Temiz Baslangic

```bash
cd path/to/Rocket-GroundStation
rm -rf __pycache__ logs/
python3 main.py --simulate
```

---

## Hizli Referans

```bash
# Dizine gec
cd path/to/Rocket-GroundStation

# Paketleri yukle (sadece 1 kez)
pip3 install -r requirements.txt

# Simulasyon testi (GUI ile)
python3 main.py --simulate

# Simulasyon testi (GUI olmadan)
python3 main.py --simulate --no-gui

# Bagimsiz simulator
python3 simulator.py

# Modul testleri
python3 packet_parser.py
python3 hyi_formatter.py
python3 data_logger.py

# Gercek donanim
python3 main.py --rocket-port /dev/cu.usbserial-XXXX --hyi-port /dev/cu.usbserial-ZZZZ --team-id 42
```
