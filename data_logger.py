"""
data_logger.py - CSV loglama modulu.

Telemetri verilerini zaman damgasiyla CSV dosyasina yazar.
Thread-safe, queue tabanli calisan ayri bir logger thread'i icerir.
"""

import csv
import os
import time
import threading
import logging
from datetime import datetime
from queue import Queue, Empty
from typing import Dict, Any, Optional

from config import LOG_FLUSH_INTERVAL

logger = logging.getLogger(__name__)

# CSV sutun basliklarimiz
CSV_COLUMNS = [
    "timestamp",
    "source",
    "packet_no",
    "altitude",
    "gps_altitude",
    "gps_latitude",
    "gps_longitude",
    "accel_x",
    "accel_y",
    "accel_z",
    "gyro_x",
    "gyro_y",
    "gyro_z",
    "body_angle",
    "temperature",
    "humidity",
    "strain_value",
    "deploy_status",
    "flight_state",
]


class DataLogger:
    """
    CSV dosyasina telemetri loglayan sinif.

    Kullanim:
        dl = DataLogger(log_dir="logs")
        dl.start()
        dl.log_data(parsed_dict, source="ROCKET")
        ...
        dl.stop()
    """

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = log_dir
        self._queue: Queue = Queue(maxsize=5000)
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._file = None
        self._writer = None
        self._filepath: Optional[str] = None
        self._row_count = 0

    @property
    def filepath(self) -> Optional[str]:
        """Aktif log dosyasinin tam yolu."""
        return self._filepath

    @property
    def row_count(self) -> int:
        """Yazilan satir sayisi."""
        return self._row_count

    def start(self) -> str:
        """
        Logger'i baslat, yeni CSV dosyasi olustur.

        Donus
        -----
        str
            Olusturulan dosya yolu.
        """
        # Log dizini yoksa olustur
        os.makedirs(self.log_dir, exist_ok=True)

        # Dosya adi: flight_YYYYMMDD_HHMMSS.csv
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._filepath = os.path.join(self.log_dir, f"flight_{ts}.csv")

        # Dosya ac ve baslik yaz
        self._file = open(self._filepath, "w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        self._writer.writeheader()
        self._file.flush()
        self._row_count = 0

        # Logger thread'ini baslat
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="DataLogger")
        self._thread.start()

        logger.info("CSV log baslatildi: %s", self._filepath)
        return self._filepath

    def stop(self) -> None:
        """Logger'i durdur, dosyayi kapat."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

        # Queue'da kalan verileri yaz
        self._flush_queue()

        if self._file and not self._file.closed:
            self._file.flush()
            self._file.close()
            logger.info("CSV log kapatildi: %s (%d satir)", self._filepath, self._row_count)

    def log_data(self, data: Dict[str, Any], source: str = "ROCKET") -> None:
        """
        Parse edilmis telemetri verisini log queue'suna ekle.

        Parametreler
        ----------
        data : dict
            parse_rocket_packet() ciktisi.
        source : str
            Veri kaynagi: "ROCKET" veya "PAYLOAD".
        """
        if not self._running:
            return

        row = {
            "timestamp":     time.time(),
            "source":        source,
            "packet_no":     data.get("packet_counter", 0),
            "altitude":      data.get("altitude", 0.0),
            "gps_altitude":  data.get("gps_altitude", 0.0),
            "gps_latitude":  data.get("gps_latitude", 0.0),
            "gps_longitude": data.get("gps_longitude", 0.0),
            "accel_x":       data.get("accel_x", 0.0),
            "accel_y":       data.get("accel_y", 0.0),
            "accel_z":       data.get("accel_z", 0.0),
            "gyro_x":        data.get("gyro_x", 0.0),
            "gyro_y":        data.get("gyro_y", 0.0),
            "gyro_z":        data.get("gyro_z", 0.0),
            "body_angle":    data.get("body_angle", 0.0),
            "temperature":   data.get("temperature", 0.0),
            "humidity":      data.get("humidity", 0.0),
            "strain_value":  data.get("strain_value", 0.0),
            "deploy_status": data.get("deploy_status", 0),
            "flight_state":  data.get("flight_state", 0),
        }

        try:
            self._queue.put_nowait(row)
        except Exception:
            logger.warning("Log queue'su dolu, veri atildi")

    def _run(self) -> None:
        """Logger thread dongusu."""
        while self._running:
            try:
                row = self._queue.get(timeout=0.5)
                self._write_row(row)
            except Empty:
                continue
            except Exception as e:
                logger.error("Logger thread hatasi: %s", e)

    def _write_row(self, row: Dict[str, Any]) -> None:
        """Tek satir yaz, periyodik flush yap."""
        if self._writer is None or self._file is None or self._file.closed:
            return

        try:
            self._writer.writerow(row)
            self._row_count += 1

            # Belirli aralikta flush
            if self._row_count % LOG_FLUSH_INTERVAL == 0:
                self._file.flush()
        except Exception as e:
            logger.error("CSV yazma hatasi: %s", e)

    def _flush_queue(self) -> None:
        """Queue'da kalan tum verileri yaz."""
        while not self._queue.empty():
            try:
                row = self._queue.get_nowait()
                self._write_row(row)
            except Empty:
                break
        if self._file and not self._file.closed:
            self._file.flush()


# ---------------------------------------------------------------------------
# Modul testi
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)

    dl = DataLogger(log_dir="/tmp/rocket_logs_test")
    filepath = dl.start()
    print(f"Log dosyasi: {filepath}")

    # Test verisi yaz
    for i in range(25):
        test_data = {
            "packet_counter": i,
            "altitude": 100.0 + i * 5.0,
            "gps_altitude": 105.0 + i * 5.0,
            "gps_latitude": 39.925 + i * 0.0001,
            "gps_longitude": 32.837 + i * 0.0001,
            "accel_x": 0.01,
            "accel_y": -0.02,
            "accel_z": 9.81,
            "gyro_x": 0.5,
            "gyro_y": -0.3,
            "gyro_z": 0.1,
            "body_angle": 2.0 + i * 0.1,
            "temperature": 22.5,
            "humidity": 45.0,
            "strain_value": 1.65,
            "deploy_status": 1,
            "flight_state": 3 if i > 5 else 2,
        }
        dl.log_data(test_data, source="ROCKET")
        time.sleep(0.05)

    time.sleep(1)
    dl.stop()
    print(f"Toplam satir: {dl.row_count}")
