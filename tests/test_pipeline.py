"""
test_pipeline.py - Uctan uca pipeline testi.

Simulator → parse → HYI build → verify → hepsi 0 hata
Tam ucus profili boyunca tum pipeline'in tutarli calistigini dogrular.
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from simulator import FlightSimulator
from packet_parser import parse_rocket_packet
from hyi_formatter import build_hyi_packet, verify_hyi_packet
from config import LORA_PACKET_SIZE, HYI_PACKET_SIZE, TEAM_ID


def tam_ucus_pipeline(adim_sayisi: int = 700) -> dict:
    """
    Tam ucus profili boyunca pipeline calistir.
    Donus: istatistik dict'i
    """
    sim = FlightSimulator(team_id=TEAM_ID)
    sim._running = True
    sim._t = 0.0
    sim._state = 1
    sim._deploy = 1
    sim._alt = 0.0
    sim._vel = 0.0
    sim._max_alt = 0.0
    sim.counter = 0

    stats = {
        "toplam_paket": 0,
        "parse_basarili": 0,
        "parse_hatali": 0,
        "hyi_build_basarili": 0,
        "hyi_verify_basarili": 0,
        "hyi_verify_hatali": 0,
        "lora_boyut_hatasi": 0,
        "hyi_boyut_hatasi": 0,
    }

    hyi_counter = 0

    for _ in range(adim_sayisi):
        if not sim._running:
            break

        sim._step()
        lora_pkt = sim._build_packet()
        stats["toplam_paket"] += 1

        # 1. LoRa boyut kontrolu
        if len(lora_pkt) != LORA_PACKET_SIZE:
            stats["lora_boyut_hatasi"] += 1
            continue

        # 2. Parse
        parsed = parse_rocket_packet(lora_pkt)
        if parsed is None:
            stats["parse_hatali"] += 1
            sim.counter = (sim.counter + 1) & 0xFF
            sim._t += sim._dt
            continue
        stats["parse_basarili"] += 1

        # 3. HYI build
        hyi_pkt = build_hyi_packet(parsed, None, team_id=TEAM_ID, counter=hyi_counter)
        stats["hyi_build_basarili"] += 1
        hyi_counter = (hyi_counter + 1) & 0xFF

        # 4. HYI boyut kontrolu
        if len(hyi_pkt) != HYI_PACKET_SIZE:
            stats["hyi_boyut_hatasi"] += 1
            continue

        # 5. HYI verify
        ok, errs = verify_hyi_packet(hyi_pkt)
        if ok:
            stats["hyi_verify_basarili"] += 1
        else:
            stats["hyi_verify_hatali"] += 1

        sim.counter = (sim.counter + 1) & 0xFF
        sim._t += sim._dt

    return stats


class TestTamPipeline:
    """Uctan uca pipeline testleri."""

    def test_450_paket_sifir_hata(self):
        stats = tam_ucus_pipeline(700)

        assert stats["toplam_paket"] >= 400, \
            f"Yetersiz paket: {stats['toplam_paket']}"
        assert stats["parse_hatali"] == 0, \
            f"Parse hatasi: {stats['parse_hatali']}"
        assert stats["lora_boyut_hatasi"] == 0, \
            f"LoRa boyut hatasi: {stats['lora_boyut_hatasi']}"
        assert stats["hyi_boyut_hatasi"] == 0, \
            f"HYI boyut hatasi: {stats['hyi_boyut_hatasi']}"
        assert stats["hyi_verify_hatali"] == 0, \
            f"HYI verify hatasi: {stats['hyi_verify_hatali']}"

    def test_parse_ve_hyi_esit(self):
        stats = tam_ucus_pipeline(700)
        assert stats["parse_basarili"] == stats["hyi_build_basarili"]
        assert stats["hyi_build_basarili"] == stats["hyi_verify_basarili"]

    def test_pipeline_100_paket(self):
        """Kisa pipeline testi (hizli)."""
        stats = tam_ucus_pipeline(100)
        assert stats["parse_hatali"] == 0
        assert stats["hyi_verify_hatali"] == 0

    def test_pipeline_veri_akisi(self):
        """Pipeline boyunca veri kaybi olmamali."""
        stats = tam_ucus_pipeline(700)
        toplam = stats["toplam_paket"]
        basarili = stats["parse_basarili"]
        # Tum paketler basarili parse edilmeli
        assert basarili == toplam, \
            f"Veri kaybi: {toplam - basarili}/{toplam} paket kayip"
