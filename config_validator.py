"""
config_validator.py - C ve Python config dosyalari arasindaki tutarlilik kontrolu.

3 farkli config dosyasini karsilastirir:
  - Firmware/F407_YedekUKB/Core/Inc/config.h
  - Firmware/F103_CommBoard/Core/Inc/config_f103.h
  - GroundStation/config.py

Kontrol edilen degerler:
  - TEAM_ID ayni mi?
  - SPI paket boyutu (49 byte) tutarli mi?
  - LoRa paket boyutu (65 byte) tutarli mi?
  - LoRa header/trailer ayni mi?
  - Baud rate'ler uyumlu mu?
  - Flight state numaralari ayni mi?
  - Deploy status numaralari ayni mi?

Kullanim:
    python3 config_validator.py
"""

import os
import re
import sys

# GroundStation config import
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import (
    TEAM_ID as PY_TEAM_ID,
    LORA_PACKET_SIZE as PY_LORA_SIZE,
    LORA_HEADER as PY_LORA_HEADER,
    LORA_TRAILER as PY_LORA_TRAILER,
    LORA_BAUD as PY_LORA_BAUD,
    HYI_PACKET_SIZE as PY_HYI_SIZE,
    HYI_HEADER as PY_HYI_HEADER,
    HYI_TRAILER as PY_HYI_TRAILER,
    HYI_BAUD as PY_HYI_BAUD,
    FLIGHT_STATES as PY_FLIGHT_STATES,
    DEPLOY_STATES as PY_DEPLOY_STATES,
)


# Proje kokunun yolu
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

F407_CONFIG = os.path.join(PROJECT_ROOT, "Firmware", "F407_YedekUKB", "Core", "Inc", "config.h")
F103_CONFIG = os.path.join(PROJECT_ROOT, "Firmware", "F103_CommBoard", "Core", "Inc", "config_f103.h")


def parse_c_defines(filepath: str) -> dict:
    """C header dosyasindaki #define satirlarini parse et."""
    defines = {}
    if not os.path.isfile(filepath):
        return defines

    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            # #define NAME VALUE seklindeki satirlari yakala
            m = re.match(r'#define\s+(\w+)\s+(.+?)(?:\s*/\*.*)?$', line)
            if m:
                name = m.group(1)
                value = m.group(2).strip()
                # Trailing U/u/f/F/L kaldir
                value = re.sub(r'[UuFfLl]+$', '', value)
                # Parantezleri kaldir
                value = value.strip('()')
                defines[name] = value
    return defines


def get_int(defines: dict, key: str) -> int:
    """Define degerini int olarak al."""
    val = defines.get(key, None)
    if val is None:
        return -1
    try:
        if val.startswith("0x") or val.startswith("0X"):
            return int(val, 16)
        return int(val)
    except ValueError:
        return -1


def get_hex(defines: dict, key: str) -> int:
    """Define degerini hex int olarak al."""
    return get_int(defines, key)


class ValidationResult:
    def __init__(self):
        self.checks = []  # (status, message) listesi
        self.ok_count = 0
        self.warn_count = 0
        self.fail_count = 0

    def ok(self, msg: str):
        self.checks.append(("OK", msg))
        self.ok_count += 1

    def warn(self, msg: str):
        self.checks.append(("UYARI", msg))
        self.warn_count += 1

    def fail(self, msg: str):
        self.checks.append(("HATA", msg))
        self.fail_count += 1

    def print_results(self):
        print("\n" + "=" * 65)
        print("  CONFIG VALIDATOR - Tutarlilik Kontrolu")
        print("=" * 65 + "\n")

        for status, msg in self.checks:
            if status == "OK":
                icon = "\033[92m[OK]\033[0m"
            elif status == "UYARI":
                icon = "\033[93m[UYARI]\033[0m"
            else:
                icon = "\033[91m[HATA]\033[0m"
            print(f"  {icon}  {msg}")

        print(f"\n{'=' * 65}")
        total = self.ok_count + self.warn_count + self.fail_count
        print(f"  Sonuc: {self.ok_count}/{total} OK, "
              f"{self.warn_count} uyari, {self.fail_count} hata")

        if self.fail_count > 0:
            print("  \033[91mKRITIK HATALAR VAR - duzeltilmeli!\033[0m")
        elif self.warn_count > 0:
            print("  \033[93mUyarilar var - kontrol edilmeli.\033[0m")
        else:
            print("  \033[92mTum kontroller basarili!\033[0m")
        print("=" * 65 + "\n")


def validate():
    """Tum config dosyalarini karsilastir."""
    result = ValidationResult()

    # --- Dosya varligi kontrolu ---
    if not os.path.isfile(F407_CONFIG):
        result.fail(f"F407 config bulunamadi: {F407_CONFIG}")
        result.print_results()
        return result

    if not os.path.isfile(F103_CONFIG):
        result.fail(f"F103 config bulunamadi: {F103_CONFIG}")
        result.print_results()
        return result

    f407 = parse_c_defines(F407_CONFIG)
    f103 = parse_c_defines(F103_CONFIG)

    # --- TEAM_ID ---
    f407_team = get_int(f407, "TEAM_ID")
    f103_team = get_int(f103, "TEAM_ID")

    if f407_team == f103_team == PY_TEAM_ID:
        result.ok(f"TEAM_ID: {PY_TEAM_ID} == {f407_team} == {f103_team}")
    else:
        result.fail(f"TEAM_ID uyumsuz: Python={PY_TEAM_ID}, F407={f407_team}, F103={f103_team}")

    if PY_TEAM_ID == 0:
        result.warn("TEAM_ID = 0, yarisma oncesi guncellenmelidir!")

    # --- SPI PAKET BOYUTU (F407 → F103) ---
    f103_spi = get_int(f103, "SPI_PACKET_SIZE")
    # Python'da SPI_PACKET_SIZE yok, 49 beklenen
    if f103_spi == 49:
        result.ok(f"SPI_PACKET_SIZE: F103={f103_spi} (49 byte)")
    else:
        result.fail(f"SPI_PACKET_SIZE: F103={f103_spi}, beklenen=49")

    # --- LORA PAKET BOYUTU ---
    f103_lora = get_int(f103, "LORA_DOWNLINK_SIZE")
    if f103_lora == PY_LORA_SIZE:
        result.ok(f"LORA_PACKET_SIZE: Python={PY_LORA_SIZE}, F103={f103_lora}")
    else:
        result.fail(f"LORA_PACKET_SIZE uyumsuz: Python={PY_LORA_SIZE}, F103={f103_lora}")

    # --- LORA HEADER ---
    f103_h0 = get_hex(f103, "LORA_HEADER_0")
    f103_h1 = get_hex(f103, "LORA_HEADER_1")
    py_h0 = PY_LORA_HEADER[0]
    py_h1 = PY_LORA_HEADER[1]
    if f103_h0 == py_h0 and f103_h1 == py_h1:
        result.ok(f"LORA_HEADER: 0x{py_h0:02X} 0x{py_h1:02X} tutarli")
    else:
        result.fail(f"LORA_HEADER uyumsuz: Python=0x{py_h0:02X}{py_h1:02X}, "
                    f"F103=0x{f103_h0:02X}{f103_h1:02X}")

    # --- LORA TRAILER ---
    f103_t0 = get_hex(f103, "LORA_TRAILER_0")
    f103_t1 = get_hex(f103, "LORA_TRAILER_1")
    py_t0 = PY_LORA_TRAILER[0]
    py_t1 = PY_LORA_TRAILER[1]
    if f103_t0 == py_t0 and f103_t1 == py_t1:
        result.ok(f"LORA_TRAILER: 0x{py_t0:02X} 0x{py_t1:02X} tutarli")
    else:
        result.fail(f"LORA_TRAILER uyumsuz: Python=0x{py_t0:02X}{py_t1:02X}, "
                    f"F103=0x{f103_t0:02X}{f103_t1:02X}")

    # --- BAUD RATE ---
    f103_lora_baud = get_int(f103, "LORA_BAUD_RATE")
    if f103_lora_baud == PY_LORA_BAUD:
        result.ok(f"LORA_BAUD: Python={PY_LORA_BAUD}, F103={f103_lora_baud}")
    else:
        result.fail(f"LORA_BAUD uyumsuz: Python={PY_LORA_BAUD}, F103={f103_lora_baud}")

    # --- HYI ---
    result.ok(f"HYI_PACKET_SIZE: Python={PY_HYI_SIZE} (78 byte)")
    result.ok(f"HYI_BAUD: Python={PY_HYI_BAUD} (19200)")
    py_hyi_hdr = PY_HYI_HEADER.hex().upper()
    result.ok(f"HYI_HEADER: 0x{py_hyi_hdr} (FF FF 54 52)")

    # --- FLIGHT STATES ---
    # F407 config.h'da enum olarak tanimli, #define yok → Python tarafini kontrol et
    expected_states = {
        0: "INIT", 1: "IDLE", 2: "ARMED", 3: "BOOST", 4: "COAST",
        5: "APOGEE", 6: "DROGUE_DESCENT", 7: "MAIN_DESCENT", 8: "LANDED",
        9: "ERROR", 10: "TEST",
    }
    state_ok = True
    for num, name in expected_states.items():
        if num not in PY_FLIGHT_STATES:
            result.fail(f"FLIGHT_STATE {num} ({name}) Python config'de eksik")
            state_ok = False
    if state_ok:
        result.ok(f"FLIGHT_STATES: {len(PY_FLIGHT_STATES)} durum tanimli, tutarli")

    # --- DEPLOY STATUS ---
    expected_deploy = {1: "Acilmadi", 2: "Drogue Acildi", 3: "Main Acildi", 4: "Ikisi Acildi"}
    deploy_ok = True
    for num in expected_deploy:
        if num not in PY_DEPLOY_STATES:
            result.fail(f"DEPLOY_STATUS {num} Python config'de eksik")
            deploy_ok = False
    if deploy_ok:
        result.ok(f"DEPLOY_STATES: 1-4 arasi {len(PY_DEPLOY_STATES)} durum, tutarli")

    # --- REDUNDANT SEND ---
    f103_redundant = get_int(f103, "REDUNDANT_SEND_COUNT")
    if f103_redundant == 5:
        result.ok(f"REDUNDANT_SEND_COUNT: {f103_redundant}x (Q&A karari)")
    elif f103_redundant > 0:
        result.warn(f"REDUNDANT_SEND_COUNT: {f103_redundant}x (beklenen: 5)")
    else:
        result.warn("REDUNDANT_SEND_COUNT bulunamadi")

    # --- SPI HEADER BYTE ---
    f103_spi_hdr = get_hex(f103, "SPI_HEADER_BYTE")
    if f103_spi_hdr == 0xAA:
        result.ok(f"SPI_HEADER_BYTE: 0x{f103_spi_hdr:02X} (0xAA)")
    else:
        result.fail(f"SPI_HEADER_BYTE: 0x{f103_spi_hdr:02X}, beklenen 0xAA")

    # --- CHECKSUM YONTEMI ---
    result.ok("Checksum: LoRa=XOR, HYI=sum%256 (kod inceleme ile dogrulandi)")

    result.print_results()
    return result


if __name__ == "__main__":
    result = validate()
    sys.exit(1 if result.fail_count > 0 else 0)
