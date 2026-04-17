"""
config.py - Yer istasyonu yapilandirma sabitleri.

TEKNOFEST 2026 Roket Yarismasi - A Grubu
Tum sabitler, port ayarlari ve paket tanimlari burada.
"""

from typing import Dict

# ---------------------------------------------------------------------------
# Takim bilgisi
# ---------------------------------------------------------------------------
TEAM_ID: int = 0  # Yarisma komitesi atayacak, ataninca guncelle

# ---------------------------------------------------------------------------
# LoRa downlink paket ozellikleri (Roket/Payload → Yer Istasyonu)
# ---------------------------------------------------------------------------
LORA_PACKET_SIZE: int = 65          # byte
LORA_HEADER: bytes = bytes([0xBB, 0xCC])
LORA_TRAILER: bytes = bytes([0x0D, 0x0A])

# struct format: header(2s) + team_id(B) + counter(B) + 14xfloat(14f)
#                + deploy_status(B) + flight_state(B) + checksum(B) + trailer(2s)
LORA_STRUCT_FORMAT: str = "<2sBB14fBBB2s"

# ---------------------------------------------------------------------------
# HYI paket ozellikleri (Yer Istasyonu → Hakem)
# ---------------------------------------------------------------------------
HYI_PACKET_SIZE: int = 78           # byte
HYI_HEADER: bytes = bytes([0xFF, 0xFF, 0x54, 0x52])
HYI_TRAILER: bytes = bytes([0x0D, 0x0A])

# ---------------------------------------------------------------------------
# Seri port ayarlari - LoRa alicilari
# ---------------------------------------------------------------------------
ROCKET_PORT: str = "/dev/ttyUSB0"   # macOS: /dev/cu.usbserial-XXXX | Win: COM3
PAYLOAD_PORT: str = "/dev/ttyUSB1"  # macOS: /dev/cu.usbserial-YYYY | Win: COM4
LORA_BAUD: int = 9600
LORA_BYTESIZE: int = 8
LORA_PARITY: str = "N"
LORA_STOPBITS: int = 1
LORA_TIMEOUT: float = 0.1          # saniye

# ---------------------------------------------------------------------------
# Seri port ayarlari - HYI
# ---------------------------------------------------------------------------
HYI_PORT: str = "/dev/ttyUSB2"     # macOS: /dev/cu.usbserial-ZZZZ | Win: COM5
HYI_BAUD: int = 19200
HYI_BYTESIZE: int = 8
HYI_PARITY: str = "N"
HYI_STOPBITS: int = 1
HYI_TIMEOUT: float = 0.1           # saniye

# ---------------------------------------------------------------------------
# Zamanlama
# ---------------------------------------------------------------------------
HYI_SEND_INTERVAL: float = 0.2     # 200 ms = 5 Hz
DASHBOARD_FPS: int = 10             # 10 Hz ekran yenileme
LOG_FLUSH_INTERVAL: int = 10        # her 10 satirda bir flush

# ---------------------------------------------------------------------------
# Reconnect
# ---------------------------------------------------------------------------
SERIAL_RECONNECT_DELAY: float = 2.0     # saniye
SERIAL_MAX_RECONNECT: int = 0           # 0 = sinirsiz

# ---------------------------------------------------------------------------
# Grafik ayarlari
# ---------------------------------------------------------------------------
GRAPH_HISTORY_SEC: int = 60             # son 60 saniye veri goster
GRAPH_MAX_POINTS: int = GRAPH_HISTORY_SEC * 10  # 10 Hz'de 600 nokta

# ---------------------------------------------------------------------------
# Ucus durumlari
# ---------------------------------------------------------------------------
FLIGHT_STATES: Dict[int, str] = {
    0:  "INIT",
    1:  "IDLE",
    2:  "ARMED",
    3:  "BOOST",
    4:  "COAST",
    5:  "APOGEE",
    6:  "DROGUE_DESCENT",
    7:  "MAIN_DESCENT",
    8:  "LANDED",
    9:  "ERROR",
    10: "TEST",
}

DEPLOY_STATES: Dict[int, str] = {
    1: "Acilmadi",
    2: "Drogue Acildi",
    3: "Main Acildi",
    4: "Ikisi Acildi",
}
