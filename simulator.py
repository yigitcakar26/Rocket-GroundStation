"""
simulator.py - Roket ucusu simulatoru.

Gercek donanim olmadan yer istasyonunu test etmek icin
sahte telemetri verisi uretir. Ucus profilini simule eder:
  IDLE → ARMED → BOOST → COAST → APOGEE → DROGUE → MAIN → LANDED

Kullanim:
    python simulator.py --port COM3 --team-id 42
    (Belirtilen porta LoRa downlink paketi gonderir)

    Veya dahili olarak main.py --simulate ile cagirilir.
"""

import time
import math
import struct
import threading
import logging
from typing import Optional, Callable
from collections import deque

from config import (
    LORA_PACKET_SIZE,
    LORA_HEADER,
    LORA_TRAILER,
    TEAM_ID,
)

logger = logging.getLogger(__name__)


class FlightSimulator:
    """
    Roket ucus profili simulatoru.

    Gercekci irtifa, ivme, gyro, GPS verileri uretir.
    5 Hz (200ms) hizda paket olusturur.
    """

    def __init__(self, team_id: int = TEAM_ID):
        self.team_id = team_id
        self.counter = 0
        self._running = False
        self._thread: Optional[threading.Thread] = None

        # Callback: her yeni paket icin cagirilir
        self.on_packet: Optional[Callable[[bytes], None]] = None

        # Ucus parametreleri
        self._t = 0.0            # Simülasyon zamani (saniye)
        self._dt = 0.2           # Adim suresi (200ms = 5 Hz)
        self._state = 1          # IDLE
        self._deploy = 1         # Acilmadi

        # Ucus verileri
        self._alt = 0.0
        self._vel = 0.0          # Dikey hiz (m/s)
        self._max_alt = 0.0
        self._lat = 39.925018
        self._lon = 32.836956
        self._gps_alt = 0.0
        self._temp = 22.0

        # Ucus fizik sabiti (OTR: 3395m apogee, 600m main deploy)
        self._thrust_accel = 35.1    # m/s^2 (~3.6g) → ~3395m apogee

        # Ucus fazlari zamanlari (saniye)
        self._arm_time = 3.0
        self._launch_time = 6.0
        self._burnout_time = 12.5    # 6.5 saniye motor yanmasi (OTR: t=6.5s burnout)
        self._apogee_time = 36.0     # ~23 saniye coast → 3395m apogee
        self._main_alt = 600.0       # 600m'de main parasut (OTR degeri)
        self._land_time = 160.0      # ~125 saniyede inis

    def start(self):
        """Simulasyonu baslat."""
        self._running = True
        self._t = 0.0
        self._state = 1
        self._deploy = 1
        self._alt = 0.0
        self._vel = 0.0
        self._max_alt = 0.0
        self.counter = 0

        self._thread = threading.Thread(
            target=self._run, daemon=True, name="FlightSimulator"
        )
        self._thread.start()
        logger.info("Ucus simulasyonu baslatildi")

    def stop(self):
        """Simulasyonu durdur."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        logger.info("Ucus simulasyonu durduruldu (t=%.1f s)", self._t)

    def _run(self):
        """Simulasyon dongusu."""
        while self._running:
            self._step()
            packet = self._build_packet()

            if self.on_packet:
                self.on_packet(packet)

            self.counter = (self.counter + 1) & 0xFF
            self._t += self._dt
            time.sleep(self._dt)

    def _step(self):
        """Bir zaman adimi ilerlet - fizik hesapla."""
        t = self._t
        g = 9.81

        # Durum gecisleri
        if t < self._arm_time:
            self._state = 1  # IDLE
            self._alt = 0.0
            self._vel = 0.0
        elif t < self._launch_time:
            self._state = 2  # ARMED
            self._alt = 0.0
            self._vel = 0.0
        elif t < self._burnout_time:
            self._state = 3  # BOOST
            dt = t - self._launch_time
            self._vel = self._thrust_accel * dt
            self._alt = 0.5 * self._thrust_accel * dt * dt
        elif t < self._apogee_time:
            self._state = 4  # COAST
            dt_boost = self._burnout_time - self._launch_time
            v0 = self._thrust_accel * dt_boost  # burnout hizi
            alt0 = 0.5 * self._thrust_accel * dt_boost * dt_boost

            dt_coast = t - self._burnout_time
            self._vel = v0 - g * dt_coast
            self._alt = alt0 + v0 * dt_coast - 0.5 * g * dt_coast * dt_coast

            if self._vel <= 0:
                self._state = 5  # APOGEE
                self._deploy = 2  # Drogue acildi
        elif self._alt > self._main_alt:
            self._state = 6  # DROGUE_DESCENT
            self._deploy = 2
            # Drogue ile yavas inis (~15 m/s)
            self._vel = -15.0
            self._alt += self._vel * self._dt
        elif self._alt > 5.0:
            self._state = 7  # MAIN_DESCENT
            self._deploy = 4  # Ikisi acildi
            # Main parasut ile yavas inis (~7 m/s)
            self._vel = -7.0
            self._alt += self._vel * self._dt
        else:
            self._state = 8  # LANDED
            self._alt = 0.0
            self._vel = 0.0
            # 10 saniye sonra dur
            if t > self._land_time + 10:
                self._running = False

        # Max irtifa guncelle
        if self._alt > self._max_alt:
            self._max_alt = self._alt

        # Alt sifirin altina dusmesin
        if self._alt < 0:
            self._alt = 0.0

        # GPS: hafif sapma ekle
        self._gps_alt = self._alt + (math.sin(t * 0.5) * 3.0)
        self._lat = 39.925018 + (math.sin(t * 0.1) * 0.0002)
        self._lon = 32.836956 + (math.cos(t * 0.1) * 0.0002)

        # Sicaklik: yukseldikce duser
        self._temp = 22.0 - (self._alt / 200.0)

    def _get_accel(self):
        """Mevcut ivme degerlerini dondur (g)."""
        t = self._t
        if self._state == 3:  # BOOST
            az = self._thrust_accel / 9.81  # ~3.2g
        elif self._state == 5:  # APOGEE
            az = 0.0
        elif self._state in (6, 7):  # Descent
            az = -1.0
        elif self._state == 8:  # LANDED
            az = -1.0
        else:
            az = -1.0  # Rampada

        # Hafif gurultu
        ax = math.sin(t * 3.0) * 0.05
        ay = math.cos(t * 2.7) * 0.05
        return ax, ay, az

    def _get_gyro(self):
        """Mevcut gyro degerlerini dondur (dps)."""
        t = self._t
        if self._state in (3, 4):  # Ucus sirasinda hafif donus
            gx = math.sin(t * 1.5) * 5.0
            gy = math.cos(t * 1.8) * 3.0
            gz = math.sin(t * 0.5) * 1.0
        else:
            gx = math.sin(t * 0.3) * 0.5
            gy = math.cos(t * 0.4) * 0.5
            gz = 0.1
        return gx, gy, gz

    def _get_angle(self):
        """Govde acisi (0-180 derece)."""
        if self._state in (1, 2):
            return 5.0   # Rampada (~dikey)
        elif self._state == 3:
            return 5.0 + self._t * 0.5  # Yavas sapma
        elif self._state in (4, 5):
            return 15.0 + (self._t - self._burnout_time) * 2.0  # Coast'ta acilma
        else:
            return 90.0 + math.sin(self._t) * 20.0  # Inis sirasinda sallanim

    def _build_packet(self) -> bytes:
        """65-byte LoRa downlink paketi olustur."""
        ax, ay, az = self._get_accel()
        gx, gy, gz = self._get_gyro()
        angle = self._get_angle()

        # Pack: header(2s) + team(B) + counter(B) + 14f + deploy(B) + state(B)
        payload = struct.pack(
            "<2sBB14fBB",
            LORA_HEADER,
            self.team_id,
            self.counter,
            self._alt,        # altitude
            self._gps_alt,    # gps_altitude
            self._lat,        # latitude
            self._lon,        # longitude
            ax, ay, az,       # accel
            gx, gy, gz,       # gyro
            angle,            # body_angle
            self._temp,       # temperature
            45.0,             # humidity
            1.65,             # strain
            self._deploy,     # deploy_status
            self._state,      # flight_state
        )

        # XOR checksum: payload[2:62]
        cs = 0
        for b in payload[2:62]:
            cs ^= b

        packet = payload + struct.pack("<B2s", cs, LORA_TRAILER)
        return packet


# ---------------------------------------------------------------------------
# Bagimsiz calistirma: seri porta paket gonder
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    parser = argparse.ArgumentParser(description="Roket ucusu simulatoru")
    parser.add_argument("--port", default=None, help="Seri port (yoksa stdout)")
    parser.add_argument("--team-id", type=int, default=TEAM_ID)
    args = parser.parse_args()

    sim = FlightSimulator(team_id=args.team_id)

    if args.port:
        import serial
        ser = serial.Serial(args.port, 9600)
        def send_to_port(pkt):
            ser.write(pkt)
        sim.on_packet = send_to_port
    else:
        from packet_parser import parse_rocket_packet
        from config import FLIGHT_STATES, DEPLOY_STATES

        def print_packet(pkt):
            parsed = parse_rocket_packet(pkt)
            if parsed:
                st = FLIGHT_STATES.get(parsed["flight_state"], "?")
                dp = DEPLOY_STATES.get(parsed["deploy_status"], "?")
                print(
                    f"[#{parsed['packet_counter']:3d}] "
                    f"{st:16s} | "
                    f"Alt: {parsed['altitude']:7.1f} m | "
                    f"GPS: {parsed['gps_altitude']:7.1f} m | "
                    f"Az: {parsed['accel_z']:+6.2f}g | "
                    f"Angle: {parsed['body_angle']:5.1f} | "
                    f"{dp}"
                )
        sim.on_packet = print_packet

    try:
        sim.start()
        while sim._running:
            time.sleep(0.5)
        time.sleep(2)
        sim.stop()
    except KeyboardInterrupt:
        sim.stop()

    print(f"\nSimulasyon bitti. Max irtifa: {sim._max_alt:.1f} m")
