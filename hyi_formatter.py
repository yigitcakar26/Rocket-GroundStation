"""
hyi_formatter.py - EK-8 uyumlu 78-byte HYI paket olusturucu.

Yer istasyonu → Hakem Yer Istasyonu arasindaki zorunlu binary protokol.
Paket yapisi:
    Byte 1-4  : Header  (FF FF 54 52)
    Byte 5    : Team ID
    Byte 6    : Packet Counter (0-255 wrapping)
    Byte 7-74 : Data (16x float32 LE + 1x uint8)
    Byte 75   : Deploy Status
    Byte 76   : Checksum = sum(byte5..byte75) % 256
    Byte 77-78: Trailer (0D 0A)
"""

import struct
from typing import Dict, Any, Optional, Tuple, List

from config import HYI_PACKET_SIZE, HYI_HEADER, HYI_TRAILER


def build_hyi_packet(
    rocket_data: Optional[Dict[str, Any]],
    payload_data: Optional[Dict[str, Any]],
    team_id: int,
    counter: int,
) -> bytes:
    """
    78-byte HYI paketi olusturur (EK-8 zorunlu format).

    Parametreler
    ----------
    rocket_data : dict veya None
        Roket telemetri verisi (parse_rocket_packet ciktisi).
        None ise tum degerler sifir gonderilir.
    payload_data : dict veya None
        Payload telemetri verisi. None ise payload alanlari sifir.
    team_id : int
        Takim numarasi (0-255).
    counter : int
        Paket sayaci (0-255, otomatik wrapping).

    Donus
    -----
    bytes
        78-byte HYI paketi.
    """
    counter = counter & 0xFF  # 0-255 wrapping

    # Roket verileri (yoksa sifir)
    r = rocket_data or {}
    baro_alt    = r.get("altitude", 0.0)
    r_gps_alt   = r.get("gps_altitude", 0.0)
    r_lat       = r.get("gps_latitude", 0.0)
    r_lon       = r.get("gps_longitude", 0.0)
    gyro_x      = r.get("gyro_x", 0.0)
    gyro_y      = r.get("gyro_y", 0.0)
    gyro_z      = r.get("gyro_z", 0.0)
    accel_x     = r.get("accel_x", 0.0)
    accel_y     = r.get("accel_y", 0.0)
    accel_z     = r.get("accel_z", 0.0)
    body_angle  = r.get("body_angle", 0.0)
    deploy_st   = r.get("deploy_status", 1)

    # Payload verileri (yoksa sifir)
    p = payload_data or {}
    p_gps_alt = p.get("gps_altitude", 0.0)
    p_lat     = p.get("gps_latitude", 0.0)
    p_lon     = p.get("gps_longitude", 0.0)

    # Stage verileri (A grubu icin kullanilmiyor, sifir gonder)
    stage_gps_alt = 0.0
    stage_lat     = 0.0
    stage_lon     = 0.0

    # --- Binary paket olustur ---
    # Header (4 byte)
    pkt = bytearray(HYI_HEADER)

    # Team ID + Counter (2 byte)
    pkt += struct.pack("<BB", team_id, counter)

    # 16 x float32 LE (64 byte)
    pkt += struct.pack(
        "<16f",
        baro_alt,       # Byte 7-10
        r_gps_alt,      # Byte 11-14
        r_lat,          # Byte 15-18
        r_lon,          # Byte 19-22
        p_gps_alt,      # Byte 23-26
        p_lat,          # Byte 27-30
        p_lon,          # Byte 31-34
        stage_gps_alt,  # Byte 35-38
        stage_lat,      # Byte 39-42
        stage_lon,      # Byte 43-46
        gyro_x,         # Byte 47-50
        gyro_y,         # Byte 51-54
        gyro_z,         # Byte 55-58
        accel_x,        # Byte 59-62
        accel_y,        # Byte 63-66
        accel_z,        # Byte 67-70
    )

    # Body Angle (4 byte float32 LE) → Byte 71-74
    pkt += struct.pack("<f", body_angle)

    # Deploy Status (1 byte) → Byte 75
    pkt += struct.pack("<B", deploy_st)

    # --- Checksum ---
    # sum(byte5 .. byte75) % 256
    # pkt[4] = team_id (byte 5, 0-indexed: 4)
    # pkt[74] = deploy_status (byte 75, 0-indexed: 74)
    checksum = sum(pkt[4:75]) % 256
    pkt += struct.pack("<B", checksum)

    # Trailer (2 byte)
    pkt += HYI_TRAILER

    assert len(pkt) == HYI_PACKET_SIZE, f"HYI paket boyutu hatali: {len(pkt)}"
    return bytes(pkt)


def verify_hyi_packet(packet: bytes) -> Tuple[bool, List[str]]:
    """
    HYI paketini dogrular.

    Donus
    -----
    (bool, list[str])
        (gecerli_mi, hata_mesajlari)
    """
    errors: List[str] = []

    # Boyut kontrolu
    if len(packet) != HYI_PACKET_SIZE:
        errors.append(f"Boyut hatali: {len(packet)} byte (beklenen: {HYI_PACKET_SIZE})")
        return False, errors

    # Header kontrolu
    if packet[0:4] != HYI_HEADER:
        errors.append(f"Header hatali: {packet[0:4].hex()} (beklenen: {HYI_HEADER.hex()})")

    # Trailer kontrolu
    if packet[76:78] != HYI_TRAILER:
        errors.append(f"Trailer hatali: {packet[76:78].hex()} (beklenen: {HYI_TRAILER.hex()})")

    # Checksum kontrolu
    computed = sum(packet[4:75]) % 256
    received = packet[75]
    if computed != received:
        errors.append(f"Checksum hatali: hesaplanan={computed:#04x}, alinan={received:#04x}")

    # Team ID araligi
    team_id = packet[4]
    if team_id > 200:
        errors.append(f"Team ID supheli: {team_id}")

    # Deploy status araligi
    deploy = packet[74]
    if deploy < 1 or deploy > 4:
        errors.append(f"Deploy status aralik disi: {deploy} (beklenen: 1-4)")

    is_valid = len(errors) == 0
    return is_valid, errors


def decode_hyi_packet(packet: bytes) -> Optional[Dict[str, Any]]:
    """
    78-byte HYI paketini decode eder (debug amacli).

    Donus
    -----
    dict veya None
    """
    ok, errs = verify_hyi_packet(packet)
    if not ok:
        return None

    team_id = packet[4]
    counter = packet[5]

    floats = struct.unpack("<16f", packet[6:70])
    body_angle = struct.unpack("<f", packet[70:74])[0]
    deploy_status = packet[74]
    checksum = packet[75]

    return {
        "team_id":        team_id,
        "counter":        counter,
        "baro_altitude":  floats[0],
        "rocket_gps_alt": floats[1],
        "rocket_lat":     floats[2],
        "rocket_lon":     floats[3],
        "payload_gps_alt": floats[4],
        "payload_lat":    floats[5],
        "payload_lon":    floats[6],
        "stage_gps_alt":  floats[7],
        "stage_lat":      floats[8],
        "stage_lon":      floats[9],
        "gyro_x":         floats[10],
        "gyro_y":         floats[11],
        "gyro_z":         floats[12],
        "accel_x":        floats[13],
        "accel_y":        floats[14],
        "accel_z":        floats[15],
        "body_angle":     body_angle,
        "deploy_status":  deploy_status,
        "checksum":       checksum,
    }


# ---------------------------------------------------------------------------
# Modul testi
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Test verisi olustur
    test_rocket = {
        "altitude": 250.3,
        "gps_altitude": 255.1,
        "gps_latitude": 39.925018,
        "gps_longitude": 32.836956,
        "accel_x": 0.05,
        "accel_y": -0.02,
        "accel_z": 9.81,
        "gyro_x": 1.2,
        "gyro_y": -0.5,
        "gyro_z": 0.1,
        "body_angle": 3.4,
        "deploy_status": 1,
    }

    test_payload = {
        "gps_altitude": 120.0,
        "gps_latitude": 39.924500,
        "gps_longitude": 32.837100,
    }

    pkt = build_hyi_packet(test_rocket, test_payload, team_id=42, counter=7)
    print(f"HYI paketi: {len(pkt)} byte")
    print(f"Hex: {pkt.hex()}")

    ok, errs = verify_hyi_packet(pkt)
    print(f"Dogrulama: {'GECERLI' if ok else 'HATALI'}")
    if errs:
        for e in errs:
            print(f"  HATA: {e}")

    decoded = decode_hyi_packet(pkt)
    if decoded:
        print("Decode basarili:")
        for k, v in decoded.items():
            print(f"  {k}: {v}")
