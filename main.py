"""
main.py - TEKNOFEST 2026 Yer Istasyonu ana uygulamasi.

Gorevler:
1. Roket ve payload LoRa alicilarindan telemetri oku
2. Parse edilen veriyi dashboard'da goster
3. HYI paketlerini hakem yer istasyonuna gonder (5 Hz)
4. Tum veriyi CSV'ye logla

Kullanim:
    python main.py --rocket-port COM3 --hyi-port COM5 --team-id 42
    python main.py --no-gui  (GUI olmadan calis)
    python main.py --simulate  (donanim olmadan simulasyon modu)
"""

import argparse
import logging
import signal
import sys
import time
import threading
from queue import Queue

from config import (
    TEAM_ID,
    ROCKET_PORT,
    PAYLOAD_PORT,
    HYI_PORT,
    LORA_BAUD,
    HYI_BAUD,
    HYI_SEND_INTERVAL,
)
from serial_handler import LoRaReader, HYIWriter
from packet_parser import parse_rocket_packet
from hyi_formatter import build_hyi_packet
from data_logger import DataLogger
from dashboard import Dashboard
from simulator import FlightSimulator

# Logging ayarlari
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("GroundStation")


class GroundStation:
    """TEKNOFEST 2026 Yer Istasyonu ana sinifi."""

    def __init__(
        self,
        rocket_port: str = ROCKET_PORT,
        payload_port: str = PAYLOAD_PORT,
        hyi_port: str = HYI_PORT,
        team_id: int = TEAM_ID,
        use_gui: bool = True,
        simulate: bool = False,
    ):
        self.team_id = team_id
        self.use_gui = use_gui
        self.simulate = simulate

        # En son alinan veriler
        self.rocket_data = {}
        self.payload_data = {}
        self.ramp_altitude = 0.0
        self.max_altitude = 0.0  # Yer istasyonunda takip edilen max irtifa
        self.hyi_counter = 0

        # Thread-safe queue: LoRa okuyucular → ana islem
        self.packet_queue: Queue = Queue(maxsize=1000)

        # Simulator (donanim olmadan test icin)
        self._simulator: FlightSimulator = None

        if not simulate:
            # Seri port handler'lari
            self.rocket_reader = LoRaReader(
                port=rocket_port, queue=self.packet_queue,
                name="RocketLoRa", baud=LORA_BAUD,
            )
            self.payload_reader = LoRaReader(
                port=payload_port, queue=self.packet_queue,
                name="PayloadLoRa", baud=LORA_BAUD,
            )
            self.hyi_writer = HYIWriter(port=hyi_port, name="HYI", baud=HYI_BAUD)
        else:
            self.rocket_reader = None
            self.payload_reader = None
            self.hyi_writer = None

        # Veri logger
        self.data_logger = DataLogger(log_dir="logs")

        # Dashboard
        self.dashboard = Dashboard()

        # Kontrol
        self._running = False
        self._hyi_thread = None
        self._process_thread = None

    def start(self):
        """Yer istasyonunu baslat."""
        mode = "SIMULASYON" if self.simulate else "CANLI"
        logger.info("=== TEKNOFEST 2026 Yer Istasyonu Baslatiliyor [%s] ===", mode)
        logger.info("Team ID: %d", self.team_id)
        self._running = True

        if self.simulate:
            # Simulator modu: seri port yerine sahte veri uret
            self._simulator = FlightSimulator(team_id=self.team_id)
            self._simulator.on_packet = lambda pkt: self.packet_queue.put_nowait(
                ("RocketLoRa", pkt)
            )
            self._simulator.start()
            logger.info("Ucus simulatoru baslatildi (donanim gereksiz)")
        else:
            # Seri portlari ac (hata olursa bile devam et)
            self.rocket_reader.start()
            self.payload_reader.start()
            self.hyi_writer.open()

        # CSV kayit baslat
        filepath = self.data_logger.start()
        logger.info("CSV log: %s", filepath)

        # Dashboard callback'leri ayarla
        self.dashboard.on_connect = self._handle_connect
        self.dashboard.on_calibrate = self._handle_calibrate
        self.dashboard.on_record_toggle = self._handle_record_toggle
        self.dashboard.set_recording(True, filepath)

        # Paket isleme thread'i
        self._process_thread = threading.Thread(
            target=self._process_loop, daemon=True, name="PacketProcessor"
        )
        self._process_thread.start()

        # HYI gonderim thread'i (simulasyonda calisir ama gonderemez)
        self._hyi_thread = threading.Thread(
            target=self._hyi_send_loop, daemon=True, name="HYISender"
        )
        self._hyi_thread.start()

        logger.info("Tum thread'ler baslatildi")

        # Dashboard (ana thread'de calisir - bloklar)
        if self.use_gui:
            self.dashboard.setup()
            self.dashboard.run()
        else:
            logger.info("GUI devre disi, Ctrl+C ile cikis yapin")
            try:
                while self._running:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass

        self.stop()

    def stop(self):
        """Yer istasyonunu durdur."""
        if not self._running:
            return
        self._running = False
        logger.info("Kapatiliyor...")

        if self._simulator:
            self._simulator.stop()
            logger.info("Max irtifa (sim): %.1f m", self._simulator._max_alt)
        if self.rocket_reader:
            self.rocket_reader.stop()
        if self.payload_reader:
            self.payload_reader.stop()
        if self.hyi_writer:
            self.hyi_writer.close()
        self.data_logger.stop()

        logger.info("=== Yer Istasyonu Kapatildi ===")
        logger.info("Toplam CSV satiri: %d", self.data_logger.row_count)

    # ---- Paket Isleme ----

    def _process_loop(self):
        """
        Queue'dan gelen paketleri isle.
        Parse et → dashboard'a aktar → CSV'ye logla.
        """
        while self._running:
            try:
                source, raw = self.packet_queue.get(timeout=0.5)
            except Exception:
                continue

            parsed = parse_rocket_packet(raw)
            if parsed is None:
                continue

            if source == "RocketLoRa":
                # Max irtifa takibi (LoRa paketinde yok, yer istasyonunda hesaplaniyor)
                alt = parsed.get("altitude", 0.0)
                if alt > self.max_altitude:
                    self.max_altitude = alt
                parsed["max_altitude"] = self.max_altitude

                self.rocket_data = parsed
                self.dashboard.update_data(parsed, source="ROCKET")
                self.data_logger.log_data(parsed, source="ROCKET")

                # Baglanti durumu guncelle
                if self.simulate:
                    self.dashboard.set_connection_status(
                        rocket=True, payload=False, hyi=False,
                    )
                else:
                    self.dashboard.set_connection_status(
                        rocket=self.rocket_reader.handler.is_connected(),
                        payload=self.payload_reader.handler.is_connected(),
                        hyi=self.hyi_writer.is_connected(),
                    )

            elif source == "PayloadLoRa":
                self.payload_data = parsed
                self.data_logger.log_data(parsed, source="PAYLOAD")

    # ---- HYI Gonderim ----

    def _hyi_send_loop(self):
        """HYI paketlerini 5 Hz (200ms aralik) gonder."""
        while self._running:
            hyi_connected = self.hyi_writer.is_connected() if self.hyi_writer else False

            if self.rocket_data:
                # Rampa referansli irtifa
                adjusted_rocket = self.rocket_data.copy()
                raw_alt = adjusted_rocket.get("altitude", 0.0)
                adjusted_rocket["altitude"] = raw_alt - self.ramp_altitude

                # HYI paketi olustur
                packet = build_hyi_packet(
                    rocket_data=adjusted_rocket,
                    payload_data=self.payload_data if self.payload_data else None,
                    team_id=self.team_id,
                    counter=self.hyi_counter,
                )

                if hyi_connected:
                    # Gercek HYI cihazina gonder
                    if self.hyi_writer.send(packet):
                        self.hyi_counter = (self.hyi_counter + 1) & 0xFF
                        self.dashboard.set_hyi_count(self.hyi_writer.packets_sent)
                        # HYI detay bilgilerini guncelle (5a)
                        self.dashboard.set_hyi_details(
                            last_send_time=time.time(),
                        )
                elif self.simulate:
                    # Simulasyonda HYI paketi olusturuldu (gonderilemiyor ama sayac artiyor)
                    self.hyi_counter = (self.hyi_counter + 1) & 0xFF

            time.sleep(HYI_SEND_INTERVAL)

    # ---- Kontrol Callback'leri ----

    def _handle_connect(self):
        """Baglan/Kes butonu."""
        logger.info("Baglan/Kes tetiklendi")
        if self.simulate:
            logger.info("Simulasyon modunda - seri port yok")
            return
        if self.rocket_reader and not self.rocket_reader.is_running():
            self.rocket_reader.start()
        if self.hyi_writer and not self.hyi_writer.is_connected():
            self.hyi_writer.open()

    def _handle_calibrate(self):
        """Rampa kalibrasyonu: mevcut irtifayi sifir olarak ayarla."""
        if self.rocket_data:
            self.ramp_altitude = self.rocket_data.get("altitude", 0.0)
            logger.info("Rampa kalibrasyonu: %.2f m", self.ramp_altitude)
            # GPS rampa konumunu dashboard'a bildir (5d)
            lat = self.rocket_data.get("gps_latitude", 0.0)
            lon = self.rocket_data.get("gps_longitude", 0.0)
            if lat != 0.0 and lon != 0.0:
                self.dashboard.set_ramp_position(lat, lon)
                logger.info("Rampa GPS: %.6f, %.6f", lat, lon)
        else:
            logger.warning("Kalibrasyon: Henuz veri yok")

    def _handle_record_toggle(self):
        """Kayit baslat/durdur."""
        if self.data_logger._running:
            self.data_logger.stop()
            self.dashboard.set_recording(False)
            logger.info("Kayit durduruldu")
        else:
            filepath = self.data_logger.start()
            self.dashboard.set_recording(True, filepath)
            logger.info("Kayit baslatildi: %s", filepath)


# ============================================================================
# Ana giris noktasi
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="TEKNOFEST 2026 Yer Istasyonu",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--rocket-port", default=ROCKET_PORT,
        help="Roket LoRa alici seri portu",
    )
    parser.add_argument(
        "--payload-port", default=PAYLOAD_PORT,
        help="Payload LoRa alici seri portu",
    )
    parser.add_argument(
        "--hyi-port", default=HYI_PORT,
        help="HYI cihazi seri portu",
    )
    parser.add_argument(
        "--team-id", type=int, default=TEAM_ID,
        help="Takim ID numarasi (0-255)",
    )
    parser.add_argument(
        "--no-gui", action="store_true",
        help="GUI olmadan calistir (sadece loglama)",
    )
    parser.add_argument(
        "--simulate", action="store_true",
        help="Simulasyon modu: donanim olmadan sahte ucus verisi uret",
    )

    args = parser.parse_args()

    # Graceful shutdown
    gs = GroundStation(
        rocket_port=args.rocket_port,
        payload_port=args.payload_port,
        hyi_port=args.hyi_port,
        team_id=args.team_id,
        use_gui=not args.no_gui,
        simulate=args.simulate,
    )

    def signal_handler(sig, frame):
        logger.info("Ctrl+C algilandi, kapatiliyor...")
        gs.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)

    gs.start()


if __name__ == "__main__":
    main()
