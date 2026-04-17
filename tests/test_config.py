"""
test_config.py - Konfigurasyon tutarlilik testleri.

Testler:
  - LORA_STRUCT_FORMAT ile LORA_PACKET_SIZE uyumlu
  - HYI paket boyutu dogru
  - Tum sabitler makul aralikta
  - Flight state ve deploy state tanimlari tam
"""

import sys
import os
import struct

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from config import (
    TEAM_ID,
    LORA_PACKET_SIZE, LORA_HEADER, LORA_TRAILER, LORA_STRUCT_FORMAT,
    HYI_PACKET_SIZE, HYI_HEADER, HYI_TRAILER,
    LORA_BAUD, HYI_BAUD,
    HYI_SEND_INTERVAL, DASHBOARD_FPS, LOG_FLUSH_INTERVAL,
    GRAPH_HISTORY_SEC, GRAPH_MAX_POINTS,
    FLIGHT_STATES, DEPLOY_STATES,
    SERIAL_RECONNECT_DELAY, SERIAL_MAX_RECONNECT,
)


class TestLoraConfig:
    """LoRa konfigürasyon testleri."""

    def test_struct_format_boyut_uyumu(self):
        """LORA_STRUCT_FORMAT'in hesapladigi boyut = LORA_PACKET_SIZE olmali."""
        hesaplanan = struct.calcsize(LORA_STRUCT_FORMAT)
        assert hesaplanan == LORA_PACKET_SIZE, \
            f"Format boyutu ({hesaplanan}) != LORA_PACKET_SIZE ({LORA_PACKET_SIZE})"

    def test_lora_paket_boyutu_65(self):
        assert LORA_PACKET_SIZE == 65

    def test_lora_header_2_byte(self):
        assert len(LORA_HEADER) == 2

    def test_lora_trailer_2_byte(self):
        assert len(LORA_TRAILER) == 2

    def test_lora_baud_makul(self):
        assert LORA_BAUD in (4800, 9600, 19200, 38400, 57600, 115200)


class TestHyiConfig:
    """HYI konfigürasyon testleri."""

    def test_hyi_paket_boyutu_78(self):
        assert HYI_PACKET_SIZE == 78

    def test_hyi_header_4_byte(self):
        assert len(HYI_HEADER) == 4

    def test_hyi_header_ff_ff_54_52(self):
        assert HYI_HEADER == bytes([0xFF, 0xFF, 0x54, 0x52])

    def test_hyi_trailer_0d_0a(self):
        assert HYI_TRAILER == bytes([0x0D, 0x0A])

    def test_hyi_baud_19200(self):
        assert HYI_BAUD == 19200

    def test_hyi_interval_pozitif(self):
        assert HYI_SEND_INTERVAL > 0


class TestFlightStates:
    """Ucus durumu tanimlari testleri."""

    def test_init_mevcut(self):
        assert 0 in FLIGHT_STATES
        assert FLIGHT_STATES[0] == "INIT"

    def test_idle_mevcut(self):
        assert 1 in FLIGHT_STATES
        assert FLIGHT_STATES[1] == "IDLE"

    def test_armed_mevcut(self):
        assert 2 in FLIGHT_STATES

    def test_boost_mevcut(self):
        assert 3 in FLIGHT_STATES

    def test_apogee_mevcut(self):
        assert 5 in FLIGHT_STATES

    def test_landed_mevcut(self):
        assert 8 in FLIGHT_STATES

    def test_error_mevcut(self):
        assert 9 in FLIGHT_STATES

    def test_en_az_8_durum(self):
        assert len(FLIGHT_STATES) >= 8

    def test_deploy_1_4_tam(self):
        for i in range(1, 5):
            assert i in DEPLOY_STATES, f"Deploy state {i} eksik"

    def test_deploy_4_adet(self):
        assert len(DEPLOY_STATES) == 4


class TestZamanlama:
    """Zamanlama sabitleri testleri."""

    def test_dashboard_fps_pozitif(self):
        assert DASHBOARD_FPS > 0

    def test_log_flush_pozitif(self):
        assert LOG_FLUSH_INTERVAL > 0

    def test_graph_history_pozitif(self):
        assert GRAPH_HISTORY_SEC > 0

    def test_graph_max_points_tutarli(self):
        assert GRAPH_MAX_POINTS == GRAPH_HISTORY_SEC * DASHBOARD_FPS

    def test_reconnect_delay_pozitif(self):
        assert SERIAL_RECONNECT_DELAY > 0


class TestTeamId:
    """Team ID testleri."""

    def test_team_id_aralikta(self):
        assert 0 <= TEAM_ID <= 255

    def test_team_id_varsayilan_sifir(self):
        # Yarisma komitesi atayacak, su an 0 olmali
        assert TEAM_ID == 0
