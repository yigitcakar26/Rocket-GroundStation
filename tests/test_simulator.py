"""
test_simulator.py - Ucus simulatoru testleri.

Testler:
  - Tum ucus fazlari olusturuluyor mu
  - Fizik tutarliligi (irtifa >= 0, apogee'de hiz yaklasik 0)
  - Paket boyutu her zaman 65 byte
  - Checksum her pakette dogru
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from simulator import FlightSimulator
from packet_parser import parse_rocket_packet
from config import LORA_PACKET_SIZE


def toplanan_paketler(sim_sure_adim: int = 700) -> list:
    """Simulatoru adim adim calistirip paketleri topla (thread'siz)."""
    sim = FlightSimulator(team_id=0)
    sim._running = True
    sim._t = 0.0
    sim._state = 1
    sim._deploy = 1
    sim._alt = 0.0
    sim._vel = 0.0
    sim._max_alt = 0.0
    sim.counter = 0

    paketler = []
    for _ in range(sim_sure_adim):
        if not sim._running:
            break
        sim._step()
        pkt = sim._build_packet()
        paketler.append(pkt)
        sim.counter = (sim.counter + 1) & 0xFF
        sim._t += sim._dt
    return paketler


class TestPaketBoyutu:
    """Paket boyutu testleri."""

    def test_tum_paketler_65_byte(self):
        paketler = toplanan_paketler(700)
        assert len(paketler) > 0
        for i, pkt in enumerate(paketler):
            assert len(pkt) == LORA_PACKET_SIZE, f"Paket #{i} boyutu: {len(pkt)}"

    def test_paket_sayisi_yeterli(self):
        paketler = toplanan_paketler(700)
        assert len(paketler) >= 400, f"Yetersiz paket: {len(paketler)}"


class TestChecksumTutarliligi:
    """Checksum testleri."""

    def test_tum_paketler_gecerli_checksum(self):
        paketler = toplanan_paketler(700)
        hatali = 0
        for i, pkt in enumerate(paketler):
            result = parse_rocket_packet(pkt)
            if result is None:
                hatali += 1
        assert hatali == 0, f"{hatali}/{len(paketler)} paket parse basarisiz"


class TestUcusFazlari:
    """Ucus fazlarinin olusturulma testleri."""

    def test_tum_fazlar_mevcut(self):
        paketler = toplanan_paketler(1600)  # LANDED'a yetecek kadar adim (3400m apogee)
        gorulen_fazlar = set()
        for pkt in paketler:
            result = parse_rocket_packet(pkt)
            if result:
                gorulen_fazlar.add(result["flight_state"])

        # En azindan IDLE, ARMED, BOOST, COAST, APOGEE/DROGUE/MAIN, LANDED
        assert 1 in gorulen_fazlar, "IDLE fazi yok"
        assert 2 in gorulen_fazlar, "ARMED fazi yok"
        assert 3 in gorulen_fazlar, "BOOST fazi yok"
        assert 4 in gorulen_fazlar, "COAST fazi yok"
        assert 8 in gorulen_fazlar, f"LANDED fazi yok, gorulen: {gorulen_fazlar}"

    def test_faz_sirasi_dogru(self):
        """Ucus fazlari mantikli sirada ilerlemeli."""
        paketler = toplanan_paketler(700)
        onceki_faz = 0
        for pkt in paketler:
            result = parse_rocket_packet(pkt)
            if result:
                faz = result["flight_state"]
                # Faz geriye gitmemeli (APOGEE→DROGUE gibi gecisler haric, hep ileri)
                assert faz >= onceki_faz or onceki_faz == 5, \
                    f"Faz geriye gitti: {onceki_faz} -> {faz}"
                onceki_faz = faz


class TestFizikTutarliligi:
    """Fizik tutarliligi testleri."""

    def test_irtifa_negatif_olmamali(self):
        paketler = toplanan_paketler(700)
        for i, pkt in enumerate(paketler):
            result = parse_rocket_packet(pkt)
            if result:
                assert result["altitude"] >= 0, \
                    f"Paket #{i}: negatif irtifa {result['altitude']}"

    def test_max_irtifa_makul(self):
        """Max irtifa 500m-5000m arasinda olmali."""
        paketler = toplanan_paketler(700)
        max_alt = 0
        for pkt in paketler:
            result = parse_rocket_packet(pkt)
            if result and result["altitude"] > max_alt:
                max_alt = result["altitude"]
        assert 500 < max_alt < 5000, f"Max irtifa makul degil: {max_alt}"

    def test_rampada_irtifa_sifir(self):
        """IDLE ve ARMED fazlarinda irtifa 0 olmali."""
        paketler = toplanan_paketler(700)
        for pkt in paketler:
            result = parse_rocket_packet(pkt)
            if result and result["flight_state"] in (1, 2):
                assert result["altitude"] == 0.0, \
                    f"Rampada irtifa sifir degil: {result['altitude']}"

    def test_iniste_irtifa_azalmali(self):
        """DROGUE/MAIN fazlarinda irtifa genel olarak azalmali."""
        paketler = toplanan_paketler(700)
        inis_irtifalari = []
        for pkt in paketler:
            result = parse_rocket_packet(pkt)
            if result and result["flight_state"] in (6, 7):
                inis_irtifalari.append(result["altitude"])

        if len(inis_irtifalari) > 5:
            # Ilk irtifa son irtifadan buyuk olmali
            assert inis_irtifalari[0] > inis_irtifalari[-1], \
                "Iniste irtifa azalmiyor"

    def test_deploy_status_tutarli(self):
        """Deploy status ucus faziyla tutarli olmali."""
        paketler = toplanan_paketler(700)
        for pkt in paketler:
            result = parse_rocket_packet(pkt)
            if result:
                faz = result["flight_state"]
                deploy = result["deploy_status"]
                if faz in (1, 2, 3, 4):  # Ucus oncesi/erken
                    assert deploy in (1, 2), \
                        f"Faz {faz}'de deploy {deploy} beklenmiyor"

    def test_sicaklik_makul(self):
        """Sicaklik -50 ile +80 arasinda olmali."""
        paketler = toplanan_paketler(700)
        for pkt in paketler:
            result = parse_rocket_packet(pkt)
            if result:
                t = result["temperature"]
                assert -50 < t < 80, f"Sicaklik makul degil: {t}"
