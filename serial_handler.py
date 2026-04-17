"""
serial_handler.py - Thread-safe seri port yonetim modulu.

Gorevler:
- LoRa alici portlarindan 65-byte paket okuma (header sync)
- HYI portuna 78-byte paket yazma
- Otomatik reconnect
- Queue tabanli veri iletimi
"""

import time
import threading
import logging
from queue import Queue, Full
from typing import Optional

import serial

from config import (
    LORA_PACKET_SIZE,
    LORA_HEADER,
    LORA_BAUD,
    LORA_BYTESIZE,
    LORA_STOPBITS,
    LORA_TIMEOUT,
    HYI_BAUD,
    HYI_BYTESIZE,
    HYI_STOPBITS,
    HYI_TIMEOUT,
    SERIAL_RECONNECT_DELAY,
    SERIAL_MAX_RECONNECT,
)

logger = logging.getLogger(__name__)


class SerialHandler:
    """
    Seri port yonetici sinifi.

    Okuma (LoRa) veya yazma (HYI) modunda calisir.
    Thread-safe queue ile ana programa veri iletir.
    """

    def __init__(
        self,
        port: str,
        baud: int = LORA_BAUD,
        bytesize: int = LORA_BYTESIZE,
        parity: str = "N",
        stopbits: int = LORA_STOPBITS,
        timeout: float = LORA_TIMEOUT,
        name: str = "SerialHandler",
    ):
        self.port = port
        self.baud = baud
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self.timeout = timeout
        self.name = name

        self._ser: Optional[serial.Serial] = None
        self._lock = threading.Lock()
        self._connected = False
        self._reconnect_count = 0

    # ----- Baglanti Yonetimi -----

    def open(self) -> bool:
        """Seri portu ac. Basari durumunda True doner."""
        with self._lock:
            if self._connected:
                return True
            try:
                self._ser = serial.Serial(
                    port=self.port,
                    baudrate=self.baud,
                    bytesize=self.bytesize,
                    parity=self.parity,
                    stopbits=self.stopbits,
                    timeout=self.timeout,
                )
                self._connected = True
                self._reconnect_count = 0
                logger.info("[%s] Port acildi: %s @ %d baud", self.name, self.port, self.baud)
                return True
            except serial.SerialException as e:
                logger.error("[%s] Port acilamadi: %s - %s", self.name, self.port, e)
                self._connected = False
                return False

    def close(self) -> None:
        """Seri portu kapat."""
        with self._lock:
            if self._ser and self._ser.is_open:
                try:
                    self._ser.close()
                except Exception:
                    pass
            self._connected = False
            logger.info("[%s] Port kapatildi: %s", self.name, self.port)

    def is_connected(self) -> bool:
        """Port acik mi?"""
        with self._lock:
            return self._connected and self._ser is not None and self._ser.is_open

    def reconnect(self) -> bool:
        """Portu kapatip tekrar ac."""
        self.close()

        if SERIAL_MAX_RECONNECT > 0 and self._reconnect_count >= SERIAL_MAX_RECONNECT:
            logger.error("[%s] Maksimum reconnect sayisina ulasildi (%d)", self.name, SERIAL_MAX_RECONNECT)
            return False

        self._reconnect_count += 1
        logger.info("[%s] Reconnect denemesi #%d ...", self.name, self._reconnect_count)
        time.sleep(SERIAL_RECONNECT_DELAY)
        return self.open()

    # ----- Okuma (LoRa Downlink) -----

    def read_packet(self, packet_size: int = LORA_PACKET_SIZE, header: bytes = LORA_HEADER) -> Optional[bytes]:
        """
        Seri porttan header-sync ile sabit boyutlu paket okur.

        Islem:
        1. Byte byte oku, header'i ara
        2. Header bulunca kalan byte'lari oku
        3. Tam paketi dondur

        Donus
        -----
        bytes veya None
            Tam paket verisi veya timeout/hata durumunda None.
        """
        if not self.is_connected():
            return None

        header_len = len(header)
        buf = bytearray()

        try:
            # Header arama: byte byte oku
            while True:
                b = self._ser.read(1)
                if len(b) == 0:
                    # Timeout - veri yok
                    return None

                buf.append(b[0])

                # Buffer'i header uzunlugunda tut
                if len(buf) > header_len:
                    buf.pop(0)

                # Header eslesti mi?
                if bytes(buf) == header:
                    break

            # Header bulundu, kalan byte'lari oku
            remaining = packet_size - header_len
            data = self._ser.read(remaining)

            if len(data) != remaining:
                logger.warning("[%s] Eksik paket: %d/%d byte", self.name, len(data), remaining)
                return None

            # Tam paket: header + data
            full_packet = header + bytes(data)
            return full_packet

        except serial.SerialException as e:
            logger.error("[%s] Okuma hatasi: %s", self.name, e)
            self._connected = False
            return None
        except Exception as e:
            logger.error("[%s] Beklenmeyen okuma hatasi: %s", self.name, e)
            return None

    # ----- Yazma (HYI) -----

    def write(self, data: bytes) -> bool:
        """
        Seri porta veri yaz.

        Donus
        -----
        bool
            Basari durumunda True.
        """
        if not self.is_connected():
            return False

        try:
            with self._lock:
                written = self._ser.write(data)
                self._ser.flush()
            if written != len(data):
                logger.warning("[%s] Eksik yazma: %d/%d byte", self.name, written, len(data))
                return False
            return True
        except serial.SerialException as e:
            logger.error("[%s] Yazma hatasi: %s", self.name, e)
            self._connected = False
            return False
        except Exception as e:
            logger.error("[%s] Beklenmeyen yazma hatasi: %s", self.name, e)
            return False

    # ----- Bilgi -----

    def __repr__(self) -> str:
        status = "CONNECTED" if self.is_connected() else "DISCONNECTED"
        return f"<SerialHandler '{self.name}' port={self.port} baud={self.baud} [{status}]>"


class LoRaReader:
    """
    Ayri thread'de LoRa paket okuyucu.

    Okunan paketleri Queue'ya koyar.
    """

    def __init__(
        self,
        port: str,
        queue: Queue,
        name: str = "LoRaReader",
        baud: int = LORA_BAUD,
    ):
        self.handler = SerialHandler(
            port=port,
            baud=baud,
            bytesize=LORA_BYTESIZE,
            parity="N",
            stopbits=LORA_STOPBITS,
            timeout=LORA_TIMEOUT,
            name=name,
        )
        self.queue = queue
        self.name = name
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> bool:
        """Okuma thread'ini baslat."""
        if not self.handler.open():
            logger.warning("[%s] Port acilamadi, thread baslatilmiyor", self.name)
            # Thread'i yine de baslat, reconnect denesin
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name=self.name)
        self._thread.start()
        logger.info("[%s] Okuma thread'i baslatildi", self.name)
        return True

    def stop(self) -> None:
        """Okuma thread'ini durdur."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self.handler.close()
        logger.info("[%s] Okuma thread'i durduruldu", self.name)

    def is_running(self) -> bool:
        return self._running

    def _run(self) -> None:
        """Okuma dongusu (thread icerisinde calisir)."""
        while self._running:
            if not self.handler.is_connected():
                if not self.handler.reconnect():
                    time.sleep(SERIAL_RECONNECT_DELAY)
                    continue

            packet = self.handler.read_packet()
            if packet is not None:
                try:
                    self.queue.put_nowait((self.name, packet))
                except Full:
                    logger.warning("[%s] Queue dolu, paket atildi", self.name)


class HYIWriter:
    """
    HYI paket yazici.

    Thread-safe write metodu sunar; gonderim main loop'tan cagirilir.
    """

    def __init__(
        self,
        port: str,
        name: str = "HYIWriter",
        baud: int = HYI_BAUD,
    ):
        self.handler = SerialHandler(
            port=port,
            baud=baud,
            bytesize=HYI_BYTESIZE,
            parity="N",
            stopbits=HYI_STOPBITS,
            timeout=HYI_TIMEOUT,
            name=name,
        )
        self.name = name
        self.packets_sent: int = 0

    def open(self) -> bool:
        return self.handler.open()

    def close(self) -> None:
        self.handler.close()

    def is_connected(self) -> bool:
        return self.handler.is_connected()

    def send(self, packet: bytes) -> bool:
        """HYI paketi gonder."""
        ok = self.handler.write(packet)
        if ok:
            self.packets_sent += 1
        return ok
