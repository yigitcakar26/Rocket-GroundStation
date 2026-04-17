"""
test_hyi_formatter.py - HYI 78-byte paket testleri.

Testler:
  - build + verify donus yolculugu
  - Tum alanlar dogru offsette
  - Checksum sum%256 dogru
  - None/bos veri girisi → sifir doldurma
  - deploy_status 1-4 arasi kontrol
  - decode dogrulamasi
"""

import sys
import os
import struct

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from hyi_formatter import build_hyi_packet, verify_hyi_packet, decode_hyi_packet
from config import HYI_PACKET_SIZE, HYI_HEADER, HYI_TRAILER


# Ornek roket verisi
ORNEK_ROKET = {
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

ORNEK_PAYLOAD = {
    "gps_altitude": 120.0,
    "gps_latitude": 39.924500,
    "gps_longitude": 32.837100,
}


class TestBuildVerify:
    """Build + verify donus yolculugu testleri."""

    def test_basit_build_verify(self):
        pkt = build_hyi_packet(ORNEK_ROKET, ORNEK_PAYLOAD, team_id=42, counter=7)
        ok, errs = verify_hyi_packet(pkt)
        assert ok is True, f"Dogrulama hatasi: {errs}"
        assert len(errs) == 0

    def test_paket_boyutu_78(self):
        pkt = build_hyi_packet(ORNEK_ROKET, ORNEK_PAYLOAD, team_id=0, counter=0)
        assert len(pkt) == HYI_PACKET_SIZE

    def test_header_dogru(self):
        pkt = build_hyi_packet(ORNEK_ROKET, None, team_id=1, counter=0)
        assert pkt[0:4] == HYI_HEADER

    def test_trailer_dogru(self):
        pkt = build_hyi_packet(ORNEK_ROKET, None, team_id=1, counter=0)
        assert pkt[76:78] == HYI_TRAILER

    def test_team_id_dogru(self):
        pkt = build_hyi_packet(ORNEK_ROKET, None, team_id=99, counter=0)
        assert pkt[4] == 99

    def test_counter_dogru(self):
        pkt = build_hyi_packet(ORNEK_ROKET, None, team_id=0, counter=42)
        assert pkt[5] == 42

    def test_counter_wrapping(self):
        pkt = build_hyi_packet(ORNEK_ROKET, None, team_id=0, counter=300)
        assert pkt[5] == (300 & 0xFF)  # 44

    def test_checksum_dogru(self):
        pkt = build_hyi_packet(ORNEK_ROKET, ORNEK_PAYLOAD, team_id=42, counter=7)
        computed = sum(pkt[4:75]) % 256
        assert pkt[75] == computed


class TestNoneVeBosVeri:
    """None ve bos veri girisi testleri."""

    def test_roket_none(self):
        pkt = build_hyi_packet(None, None, team_id=0, counter=0)
        ok, errs = verify_hyi_packet(pkt)
        assert ok is True, f"None veri hatasi: {errs}"
        assert len(pkt) == HYI_PACKET_SIZE

    def test_payload_none(self):
        pkt = build_hyi_packet(ORNEK_ROKET, None, team_id=0, counter=0)
        ok, errs = verify_hyi_packet(pkt)
        assert ok is True

    def test_bos_dict(self):
        pkt = build_hyi_packet({}, {}, team_id=0, counter=0)
        ok, errs = verify_hyi_packet(pkt)
        assert ok is True
        assert len(pkt) == HYI_PACKET_SIZE

    def test_none_deploy_varsayilan_1(self):
        pkt = build_hyi_packet(None, None, team_id=0, counter=0)
        assert pkt[74] == 1  # deploy_status varsayilan = 1


class TestDeployStatus:
    """Deploy status 1-4 arasi kontrol testleri."""

    def test_deploy_1(self):
        data = {"deploy_status": 1}
        pkt = build_hyi_packet(data, None, team_id=0, counter=0)
        ok, _ = verify_hyi_packet(pkt)
        assert ok is True
        assert pkt[74] == 1

    def test_deploy_2(self):
        data = {"deploy_status": 2}
        pkt = build_hyi_packet(data, None, team_id=0, counter=0)
        ok, _ = verify_hyi_packet(pkt)
        assert ok is True
        assert pkt[74] == 2

    def test_deploy_3(self):
        data = {"deploy_status": 3}
        pkt = build_hyi_packet(data, None, team_id=0, counter=0)
        ok, _ = verify_hyi_packet(pkt)
        assert ok is True

    def test_deploy_4(self):
        data = {"deploy_status": 4}
        pkt = build_hyi_packet(data, None, team_id=0, counter=0)
        ok, _ = verify_hyi_packet(pkt)
        assert ok is True

    def test_deploy_0_hatali(self):
        data = {"deploy_status": 0}
        pkt = build_hyi_packet(data, None, team_id=0, counter=0)
        ok, errs = verify_hyi_packet(pkt)
        assert ok is False
        assert any("Deploy status" in e for e in errs)

    def test_deploy_5_hatali(self):
        data = {"deploy_status": 5}
        pkt = build_hyi_packet(data, None, team_id=0, counter=0)
        ok, errs = verify_hyi_packet(pkt)
        assert ok is False


class TestDecode:
    """Decode fonksiyonu testleri."""

    def test_decode_basarili(self):
        pkt = build_hyi_packet(ORNEK_ROKET, ORNEK_PAYLOAD, team_id=42, counter=7)
        decoded = decode_hyi_packet(pkt)
        assert decoded is not None
        assert decoded["team_id"] == 42
        assert decoded["counter"] == 7
        assert abs(decoded["baro_altitude"] - 250.3) < 0.1
        assert abs(decoded["rocket_gps_alt"] - 255.1) < 0.1
        assert abs(decoded["rocket_lat"] - 39.925018) < 0.001
        assert decoded["deploy_status"] == 1

    def test_decode_payload_alanlari(self):
        pkt = build_hyi_packet(ORNEK_ROKET, ORNEK_PAYLOAD, team_id=0, counter=0)
        decoded = decode_hyi_packet(pkt)
        assert decoded is not None
        assert abs(decoded["payload_gps_alt"] - 120.0) < 0.1
        assert abs(decoded["payload_lat"] - 39.924500) < 0.001

    def test_decode_bozuk_paket(self):
        pkt = b"\x00" * 78
        decoded = decode_hyi_packet(pkt)
        assert decoded is None

    def test_decode_body_angle(self):
        data = {**ORNEK_ROKET, "body_angle": 45.7}
        pkt = build_hyi_packet(data, None, team_id=0, counter=0)
        decoded = decode_hyi_packet(pkt)
        assert decoded is not None
        assert abs(decoded["body_angle"] - 45.7) < 0.1


class TestVerifyHatalari:
    """Verify fonksiyonunun hatalari yakaladigi testler."""

    def test_yanlis_boyut(self):
        ok, errs = verify_hyi_packet(b"\x00" * 50)
        assert ok is False
        assert any("Boyut" in e for e in errs)

    def test_yanlis_header(self):
        pkt = bytearray(build_hyi_packet(ORNEK_ROKET, None, team_id=0, counter=0))
        pkt[0] = 0x00
        ok, errs = verify_hyi_packet(bytes(pkt))
        assert ok is False
        assert any("Header" in e for e in errs)

    def test_yanlis_trailer(self):
        pkt = bytearray(build_hyi_packet(ORNEK_ROKET, None, team_id=0, counter=0))
        pkt[76] = 0xFF
        ok, errs = verify_hyi_packet(bytes(pkt))
        assert ok is False
        assert any("Trailer" in e for e in errs)

    def test_yanlis_checksum(self):
        pkt = bytearray(build_hyi_packet(ORNEK_ROKET, None, team_id=0, counter=0))
        pkt[75] ^= 0xFF
        ok, errs = verify_hyi_packet(bytes(pkt))
        assert ok is False
        assert any("Checksum" in e for e in errs)

    def test_supheli_team_id(self):
        pkt = build_hyi_packet(ORNEK_ROKET, None, team_id=250, counter=0)
        ok, errs = verify_hyi_packet(pkt)
        assert ok is False
        assert any("Team ID" in e for e in errs)
