"""
packet_parser.py - LoRa downlink paket parse modulu.

Roketten gelen 65-byte binary telemetri paketini Python dict'e cevirir.
XOR checksum dogrulama, header/trailer kontrolu yapar.
"""

import struct
from typing import Dict, Optional, Any

from config import (
    LORA_PACKET_SIZE,
    LORA_HEADER,
    LORA_TRAILER,
    LORA_STRUCT_FORMAT,
    FLIGHT_STATES,
    DEPLOY_STATES,
)


def _xor_checksum(data: bytes) -> int:
    """XOR checksum hesapla (header sonrasi, checksum oncesi veriler)."""
    result = 0
    for b in data:
        result ^= b
    return result


def parse_rocket_packet(raw: bytes) -> Optional[Dict[str, Any]]:
    """
    65-byte LoRa downlink paketini parse eder.

    Parametreler
    ----------
    raw : bytes
        Ham 65 byte veri.

    Donus
    -----
    dict veya None
        Basarili ise parse edilmis telemetri sozlugu.
        Hata varsa None doner.
    """
    # --- Boyut kontrolu ---
    if len(raw) != LORA_PACKET_SIZE:
        return None

    # --- struct.unpack ---
    try:
        fields = struct.unpack(LORA_STRUCT_FORMAT, raw)
    except struct.error:
        return None

    header          = fields[0]     # bytes(2)
    team_id         = fields[1]     # uint8
    packet_counter  = fields[2]     # uint8
    altitude        = fields[3]     # float  - baro irtifa (ramp-ref, m)
    gps_altitude    = fields[4]     # float
    gps_latitude    = fields[5]     # float
    gps_longitude   = fields[6]     # float
    accel_x         = fields[7]     # float  (g)
    accel_y         = fields[8]     # float
    accel_z         = fields[9]     # float
    gyro_x          = fields[10]    # float  (dps)
    gyro_y          = fields[11]    # float
    gyro_z          = fields[12]    # float
    body_angle      = fields[13]    # float  (derece)
    temperature     = fields[14]    # float  (C)
    humidity        = fields[15]    # float  (%)
    strain_value    = fields[16]    # float  (V)
    deploy_status   = fields[17]    # uint8
    flight_state    = fields[18]    # uint8
    checksum        = fields[19]    # uint8
    trailer         = fields[20]    # bytes(2)

    # --- Header kontrolu ---
    if header != LORA_HEADER:
        return None

    # --- Trailer kontrolu ---
    if trailer != LORA_TRAILER:
        return None

    # --- Checksum dogrulama ---
    # Checksum: header dahil degil, trailer dahil degil
    # raw[2] (team_id) .. raw[61] (strain_value sonu) + deploy + flight_state = raw[2:62]
    # Aslinda: header(2) + data(60) + checksum(1) + trailer(2) = 65
    # checksum = XOR(raw[2:62])  yani team_id'den flight_state'e kadar
    computed = _xor_checksum(raw[2:62])
    if computed != checksum:
        return None

    # --- Basarili parse ---
    return {
        "team_id":        team_id,
        "packet_counter": packet_counter,
        "altitude":       altitude,
        "gps_altitude":   gps_altitude,
        "gps_latitude":   gps_latitude,
        "gps_longitude":  gps_longitude,
        "accel_x":        accel_x,
        "accel_y":        accel_y,
        "accel_z":        accel_z,
        "gyro_x":         gyro_x,
        "gyro_y":         gyro_y,
        "gyro_z":         gyro_z,
        "body_angle":     body_angle,
        "temperature":    temperature,
        "humidity":       humidity,
        "strain_value":   strain_value,
        "deploy_status":  deploy_status,
        "flight_state":   flight_state,
        "flight_state_str":  FLIGHT_STATES.get(flight_state, f"UNKNOWN({flight_state})"),
        "deploy_status_str": DEPLOY_STATES.get(deploy_status, f"UNKNOWN({deploy_status})"),
    }


def build_test_packet(
    altitude: float = 150.0,
    gps_alt: float = 155.0,
    lat: float = 39.925,
    lon: float = 32.837,
    accel_x: float = 0.0,
    accel_y: float = 0.0,
    accel_z: float = 1.0,
    gyro_x: float = 0.0,
    gyro_y: float = 0.0,
    gyro_z: float = 0.0,
    body_angle: float = 2.5,
    temperature: float = 22.0,
    humidity: float = 45.0,
    strain: float = 1.65,
    deploy: int = 1,
    state: int = 1,
    team_id: int = 0,
    counter: int = 0,
) -> bytes:
    """Test amacli 65-byte LoRa downlink paketi olusturur."""

    # Header + veriler (checksum ve trailer haric) paketle
    payload = struct.pack(
        "<2sBB14fBB",
        LORA_HEADER,
        team_id,
        counter,
        altitude, gps_alt, lat, lon,
        accel_x, accel_y, accel_z,
        gyro_x, gyro_y, gyro_z,
        body_angle, temperature, humidity, strain,
        deploy,
        state,
    )
    # payload = 2 + 1 + 1 + 56 + 1 + 1 = 62 byte

    # Checksum: XOR(payload[2:62]) = XOR(team_id .. flight_state)
    cs = _xor_checksum(payload[2:62])

    packet = payload + struct.pack("<B2s", cs, LORA_TRAILER)
    assert len(packet) == LORA_PACKET_SIZE, f"Paket boyutu hatali: {len(packet)}"
    return packet


# ---------------------------------------------------------------------------
# Modul testi
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    pkt = build_test_packet(altitude=250.3, gps_alt=255.1, counter=42)
    print(f"Test paketi: {len(pkt)} byte")
    print(f"Hex: {pkt.hex()}")

    parsed = parse_rocket_packet(pkt)
    if parsed:
        print("Parse basarili:")
        for k, v in parsed.items():
            print(f"  {k}: {v}")
    else:
        print("Parse HATALI!")
