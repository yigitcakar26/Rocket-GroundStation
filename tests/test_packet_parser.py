"""
test_packet_parser.py - LoRa 65-byte paket parse testleri.

Testler:
  - Gecerli paket parse → dogru degerler
  - Bozuk header → None
  - Bozuk trailer → None
  - Bozuk checksum → None
  - Eksik/fazla byte → None
  - Sinir degerler (max float, sifir, negatif)
  - 1000 rastgele paket → hepsi tutarli
"""

import sys
import os
import struct
import random

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from packet_parser import parse_rocket_packet, build_test_packet, _xor_checksum
from config import (
    LORA_PACKET_SIZE, LORA_HEADER, LORA_TRAILER,
    LORA_STRUCT_FORMAT, FLIGHT_STATES, DEPLOY_STATES,
)


class TestGecerliPaketParse:
    """Gecerli paketlerin dogru parse edildigi testler."""

    def test_varsayilan_degerler(self):
        pkt = build_test_packet()
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["altitude"] == 150.0
        assert result["gps_altitude"] == 155.0
        assert abs(result["gps_latitude"] - 39.925) < 0.001
        assert abs(result["gps_longitude"] - 32.837) < 0.001
        assert result["deploy_status"] == 1
        assert result["flight_state"] == 1

    def test_ozel_degerler(self):
        pkt = build_test_packet(
            altitude=999.9, gps_alt=1005.0, lat=41.015, lon=28.979,
            accel_z=4.5, temperature=15.0, humidity=60.0,
            deploy=3, state=5, team_id=42, counter=200,
        )
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert abs(result["altitude"] - 999.9) < 0.1
        assert abs(result["gps_altitude"] - 1005.0) < 0.1
        assert abs(result["gps_latitude"] - 41.015) < 0.001
        assert result["deploy_status"] == 3
        assert result["flight_state"] == 5
        assert result["team_id"] == 42
        assert result["packet_counter"] == 200

    def test_paket_boyutu_65(self):
        pkt = build_test_packet()
        assert len(pkt) == LORA_PACKET_SIZE

    def test_flight_state_str(self):
        for state_num, state_str in FLIGHT_STATES.items():
            pkt = build_test_packet(state=state_num)
            result = parse_rocket_packet(pkt)
            assert result is not None
            assert result["flight_state_str"] == state_str

    def test_deploy_status_str(self):
        for dep_num, dep_str in DEPLOY_STATES.items():
            pkt = build_test_packet(deploy=dep_num)
            result = parse_rocket_packet(pkt)
            assert result is not None
            assert result["deploy_status_str"] == dep_str

    def test_counter_wrapping(self):
        pkt = build_test_packet(counter=255)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["packet_counter"] == 255

    def test_team_id_sifir(self):
        pkt = build_test_packet(team_id=0)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["team_id"] == 0

    def test_team_id_max(self):
        pkt = build_test_packet(team_id=255)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["team_id"] == 255

    def test_tum_alanlar_mevcut(self):
        pkt = build_test_packet()
        result = parse_rocket_packet(pkt)
        assert result is not None
        beklenen = [
            "team_id", "packet_counter", "altitude", "gps_altitude",
            "gps_latitude", "gps_longitude", "accel_x", "accel_y", "accel_z",
            "gyro_x", "gyro_y", "gyro_z", "body_angle", "temperature",
            "humidity", "strain_value", "deploy_status", "flight_state",
            "flight_state_str", "deploy_status_str",
        ]
        for alan in beklenen:
            assert alan in result, f"'{alan}' alani eksik"


class TestHataliPaketler:
    """Hatali paketlerin None dondurdugu testler."""

    def test_bos_veri(self):
        assert parse_rocket_packet(b"") is None

    def test_eksik_byte(self):
        pkt = build_test_packet()
        assert parse_rocket_packet(pkt[:64]) is None

    def test_fazla_byte(self):
        pkt = build_test_packet()
        assert parse_rocket_packet(pkt + b"\x00") is None

    def test_bozuk_header(self):
        pkt = bytearray(build_test_packet())
        pkt[0] = 0x00
        pkt[1] = 0x00
        assert parse_rocket_packet(bytes(pkt)) is None

    def test_bozuk_trailer(self):
        pkt = bytearray(build_test_packet())
        pkt[63] = 0xFF
        pkt[64] = 0xFF
        assert parse_rocket_packet(bytes(pkt)) is None

    def test_bozuk_checksum(self):
        pkt = bytearray(build_test_packet())
        pkt[62] ^= 0xFF  # checksum byte'ini boz
        assert parse_rocket_packet(bytes(pkt)) is None

    def test_tek_byte(self):
        assert parse_rocket_packet(b"\xBB") is None

    def test_sadece_header(self):
        assert parse_rocket_packet(LORA_HEADER) is None

    def test_sifir_dolu_65_byte(self):
        assert parse_rocket_packet(b"\x00" * 65) is None

    def test_rastgele_65_byte(self):
        random.seed(42)
        garbage = bytes(random.randint(0, 255) for _ in range(65))
        # Buyuk ihtimalle None (header/checksum tutmaz)
        # Ama tutarsa da sorun yok - onemli olan crash olmamasidir
        result = parse_rocket_packet(garbage)
        # Crash olmadigini dogrula (result None veya dict)
        assert result is None or isinstance(result, dict)


class TestSinirDegerler:
    """Sinir degerleriyle paket testleri."""

    def test_sifir_altitude(self):
        pkt = build_test_packet(altitude=0.0)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["altitude"] == 0.0

    def test_negatif_altitude(self):
        pkt = build_test_packet(altitude=-10.0)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["altitude"] == -10.0

    def test_yuksek_altitude(self):
        pkt = build_test_packet(altitude=50000.0)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert abs(result["altitude"] - 50000.0) < 1.0

    def test_sifir_gps(self):
        pkt = build_test_packet(lat=0.0, lon=0.0, gps_alt=0.0)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["gps_latitude"] == 0.0
        assert result["gps_longitude"] == 0.0

    def test_negatif_koordinat(self):
        pkt = build_test_packet(lat=-33.8688, lon=-151.2093)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert abs(result["gps_latitude"] - (-33.8688)) < 0.001

    def test_negatif_sicaklik(self):
        pkt = build_test_packet(temperature=-40.0)
        result = parse_rocket_packet(pkt)
        assert result is not None
        assert result["temperature"] == -40.0


class TestXorChecksum:
    """XOR checksum fonksiyonu testleri."""

    def test_bos_veri(self):
        assert _xor_checksum(b"") == 0

    def test_tek_byte(self):
        assert _xor_checksum(b"\x42") == 0x42

    def test_ayni_iki_byte(self):
        assert _xor_checksum(b"\xAA\xAA") == 0

    def test_bilinen_deger(self):
        assert _xor_checksum(b"\x01\x02\x03") == (1 ^ 2 ^ 3)


class TestRastgelePaketler:
    """1000 rastgele paket testi."""

    def test_1000_rastgele_paket(self):
        random.seed(123)
        basarili = 0
        for i in range(1000):
            pkt = build_test_packet(
                altitude=random.uniform(-100, 50000),
                gps_alt=random.uniform(-100, 50000),
                lat=random.uniform(-90, 90),
                lon=random.uniform(-180, 180),
                accel_x=random.uniform(-20, 20),
                accel_y=random.uniform(-20, 20),
                accel_z=random.uniform(-20, 20),
                gyro_x=random.uniform(-500, 500),
                gyro_y=random.uniform(-500, 500),
                gyro_z=random.uniform(-500, 500),
                body_angle=random.uniform(0, 180),
                temperature=random.uniform(-40, 80),
                humidity=random.uniform(0, 100),
                strain=random.uniform(0, 3.3),
                deploy=random.randint(1, 4),
                state=random.randint(0, 10),
                team_id=random.randint(0, 255),
                counter=random.randint(0, 255),
            )
            assert len(pkt) == LORA_PACKET_SIZE
            result = parse_rocket_packet(pkt)
            assert result is not None, f"Paket #{i} parse BASARISIZ"
            basarili += 1
        assert basarili == 1000
