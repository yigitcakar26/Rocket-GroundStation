"""
dashboard.py - Dear PyGui ile canli gosterge paneli.

TEKNOFEST 2026 Roket Yarismasi - Yer Istasyonu Dashboard

Ozellikler:
- Canli irtifa, ivme, jiroskop grafikleri (son 60 saniye)
- Ucus durumu, parasut durumu gostergeleri
- GPS koordinat bilgisi + konum gecmisi + rampadan uzaklik
- HYI gonderim durumu detayli panel
- Alarm sistemi (veri kaybi, yuksek irtifa, sesli uyari)
- Ucus ozeti paneli (max hiz, ucus suresi, apogee zamani, inis hizi)
"""

import math
import time
import threading
import subprocess
import platform
from collections import deque
from typing import Dict, Any, Optional, Callable

try:
    import dearpygui.dearpygui as dpg
    DPG_AVAILABLE = True
except ImportError:
    DPG_AVAILABLE = False
    print("[UYARI] dearpygui yuklu degil. 'pip install dearpygui' calistirin.")

from config import (
    GRAPH_MAX_POINTS,
    DASHBOARD_FPS,
    FLIGHT_STATES,
    DEPLOY_STATES,
)


# Alarm esik degerleri
ALARM_DATA_LOSS_SEC = 2.0       # 2 saniye veri yoksa alarm
ALARM_ALTITUDE_THRESH = 1500.0  # 1500m uzerinde uyari
ALARM_BEEP_COOLDOWN = 5.0       # Bip sesi arasinda min 5 saniye


class Dashboard:
    """
    Dear PyGui tabanli canli gosterge paneli.

    Kullanim:
        dash = Dashboard()
        dash.setup()
        dash.run()  # Ana thread'de calisir (bloklar)
    """

    def __init__(self):
        # Veri gecmisleri (grafikler icin)
        self.time_data = deque(maxlen=GRAPH_MAX_POINTS)
        self.alt_data = deque(maxlen=GRAPH_MAX_POINTS)
        self.accel_x_data = deque(maxlen=GRAPH_MAX_POINTS)
        self.accel_y_data = deque(maxlen=GRAPH_MAX_POINTS)
        self.accel_z_data = deque(maxlen=GRAPH_MAX_POINTS)
        self.gyro_x_data = deque(maxlen=GRAPH_MAX_POINTS)
        self.gyro_y_data = deque(maxlen=GRAPH_MAX_POINTS)
        self.gyro_z_data = deque(maxlen=GRAPH_MAX_POINTS)

        # Son alinan veriler
        self._latest: Dict[str, Any] = {}
        self._lock = threading.Lock()
        self._start_time = time.time()

        # Durum
        self._rocket_connected = False
        self._payload_connected = False
        self._hyi_connected = False
        self._hyi_packets_sent = 0
        self._rocket_packets_recv = 0
        self._recording = False
        self._log_filepath = ""

        # --- 5a: HYI Durum Detaylari ---
        self._hyi_last_send_time = 0.0
        self._hyi_checksum_errors = 0

        # --- 5b: Alarm Sistemi ---
        self._last_packet_time = 0.0
        self._first_packet_received = False
        self._alarm_data_loss = False
        self._alarm_altitude = False
        self._alarm_beep_cooldown = 0.0

        # --- 5c: Ucus Ozeti ---
        self._max_speed = 0.0
        self._flight_start_time = None   # BOOST fazina gecis
        self._apogee_time = None         # APOGEE fazina gecis
        self._landed_time = None         # LANDED fazina gecis
        self._prev_altitude = 0.0
        self._prev_packet_time = 0.0
        self._descent_speeds = deque(maxlen=20)
        self._current_speed = 0.0
        self._prev_flight_state = -1

        # --- 5d: GPS Gelistirme ---
        self._gps_history: deque = deque(maxlen=10)
        self._ramp_lat = 0.0
        self._ramp_lon = 0.0
        self._ramp_position_set = False

        # Callback'ler (main.py'den atanacak)
        self.on_connect: Optional[Callable] = None
        self.on_disconnect: Optional[Callable] = None
        self.on_calibrate: Optional[Callable] = None
        self.on_record_toggle: Optional[Callable] = None

    def setup(self):
        """Dear PyGui pencere ve widget'larini olustur."""
        if not DPG_AVAILABLE:
            return

        dpg.create_context()
        dpg.create_viewport(
            title="TEKNOFEST 2026 - Yer Istasyonu",
            width=1400,
            height=850,
            min_width=900,
            min_height=650,
        )

        with dpg.window(tag="main_window"):
            # ---- UST BAR ----
            with dpg.group(horizontal=True):
                dpg.add_text("TEKNOFEST 2026 - YER ISTASYONU", color=(0, 200, 255))
                dpg.add_spacer(width=30)
                dpg.add_text("Roket:", color=(180, 180, 180))
                dpg.add_text("BAGLI DEGIL", tag="rocket_status", color=(255, 80, 80))
                dpg.add_spacer(width=15)
                dpg.add_text("HYI:", color=(180, 180, 180))
                dpg.add_text("BAGLI DEGIL", tag="hyi_status", color=(255, 80, 80))
                dpg.add_spacer(width=15)
                dpg.add_text("Paket:", color=(180, 180, 180))
                dpg.add_text("0", tag="packet_count")
                dpg.add_spacer(width=30)
                # Alarm gostergeleri
                dpg.add_text("", tag="alarm_data_loss", color=(255, 50, 50))
                dpg.add_spacer(width=10)
                dpg.add_text("", tag="alarm_altitude", color=(255, 200, 0))

            dpg.add_separator()

            # ---- ANA ICERIK ----
            with dpg.group(horizontal=True):

                # SOL PANEL: Ucus Durumu + Sensor + Ozet + GPS + HYI + Kontrol
                with dpg.child_window(width=340, height=-1):

                    # --- UCUS DURUMU ---
                    dpg.add_text("UCUS DURUMU", color=(0, 200, 255))
                    dpg.add_separator()

                    dpg.add_text("Durum:", color=(180, 180, 180))
                    dpg.add_text("INIT", tag="flight_state", color=(255, 255, 0))
                    dpg.add_spacer(height=3)

                    dpg.add_text("Parasut:", color=(180, 180, 180))
                    dpg.add_text("Acilmadi", tag="deploy_status", color=(100, 255, 100))
                    dpg.add_spacer(height=8)

                    # --- SENSOR VERILERI ---
                    dpg.add_separator()
                    dpg.add_text("SENSOR VERILERI", color=(0, 200, 255))
                    dpg.add_separator()

                    _labels = [
                        ("Irtifa (m):", "val_altitude"),
                        ("Max Irtifa (m):", "val_max_alt"),
                        ("GPS Irtifa (m):", "val_gps_alt"),
                        ("Ivme X (g):", "val_accel_x"),
                        ("Ivme Y (g):", "val_accel_y"),
                        ("Ivme Z (g):", "val_accel_z"),
                        ("Gyro X (dps):", "val_gyro_x"),
                        ("Gyro Y (dps):", "val_gyro_y"),
                        ("Gyro Z (dps):", "val_gyro_z"),
                        ("Aci (deg):", "val_angle"),
                        ("Sicaklik (C):", "val_temp"),
                        ("Nem (%):", "val_humidity"),
                        ("Strain (V):", "val_strain"),
                    ]
                    for label, tag in _labels:
                        with dpg.group(horizontal=True):
                            dpg.add_text(label, color=(180, 180, 180))
                            dpg.add_text("---", tag=tag)

                    dpg.add_spacer(height=8)

                    # --- GPS (5d: Iyilestirilmis) ---
                    dpg.add_separator()
                    dpg.add_text("GPS KONUM", color=(0, 200, 255))
                    dpg.add_separator()

                    with dpg.group(horizontal=True):
                        dpg.add_text("Enlem:", color=(180, 180, 180))
                        dpg.add_text("---", tag="val_lat")
                    with dpg.group(horizontal=True):
                        dpg.add_text("Boylam:", color=(180, 180, 180))
                        dpg.add_text("---", tag="val_lon")
                    with dpg.group(horizontal=True):
                        dpg.add_text("Rampadan:", color=(180, 180, 180))
                        dpg.add_text("---", tag="val_ramp_dist")
                    with dpg.group(horizontal=True):
                        dpg.add_text("GPS Nokta:", color=(180, 180, 180))
                        dpg.add_text("0", tag="val_gps_count")

                    dpg.add_spacer(height=8)

                    # --- UCUS OZETI (5c) ---
                    dpg.add_separator()
                    dpg.add_text("UCUS OZETI", color=(0, 200, 255))
                    dpg.add_separator()

                    _summary_labels = [
                        ("Max Hiz (m/s):", "val_max_speed"),
                        ("Anlik Hiz (m/s):", "val_cur_speed"),
                        ("Ucus Suresi:", "val_flight_dur"),
                        ("Apogee Zamani:", "val_apogee_time"),
                        ("Inis Hizi (m/s):", "val_descent_speed"),
                    ]
                    for label, tag in _summary_labels:
                        with dpg.group(horizontal=True):
                            dpg.add_text(label, color=(180, 180, 180))
                            dpg.add_text("---", tag=tag)

                    dpg.add_spacer(height=8)

                    # --- HYI DURUMU (5a) ---
                    dpg.add_separator()
                    dpg.add_text("HYI DURUMU", color=(0, 200, 255))
                    dpg.add_separator()

                    _hyi_labels = [
                        ("Gonderilen:", "val_hyi_sent"),
                        ("Son Gonderim:", "val_hyi_last_time"),
                        ("Checksum Hata:", "val_hyi_chk_err"),
                        ("Baglanti:", "val_hyi_conn"),
                    ]
                    for label, tag in _hyi_labels:
                        with dpg.group(horizontal=True):
                            dpg.add_text(label, color=(180, 180, 180))
                            dpg.add_text("---", tag=tag)

                    dpg.add_spacer(height=8)

                    # --- KONTROL ---
                    dpg.add_separator()
                    dpg.add_text("KONTROL", color=(0, 200, 255))
                    dpg.add_separator()

                    dpg.add_button(
                        label="Baglan",
                        tag="btn_connect",
                        width=-1,
                        callback=self._on_connect_click,
                    )
                    dpg.add_button(
                        label="Rampa Kalibrasyonu",
                        tag="btn_calibrate",
                        width=-1,
                        callback=self._on_calibrate_click,
                    )
                    dpg.add_button(
                        label="Kayit Baslat",
                        tag="btn_record",
                        width=-1,
                        callback=self._on_record_click,
                    )

                    dpg.add_spacer(height=3)
                    dpg.add_text("", tag="log_filepath", color=(120, 120, 120))

                # SAG PANEL: Grafikler
                with dpg.child_window(width=-1, height=-1):
                    dpg.add_text("IRTIFA GRAFIGI", color=(0, 200, 255))

                    with dpg.plot(
                        label="Irtifa",
                        height=220,
                        width=-1,
                        tag="plot_altitude",
                    ):
                        dpg.add_plot_axis(dpg.mvXAxis, label="Zaman (s)", tag="alt_x_axis")
                        with dpg.plot_axis(dpg.mvYAxis, label="Irtifa (m)", tag="alt_y_axis"):
                            dpg.add_line_series(
                                [], [], label="Baro Alt", tag="series_altitude",
                                parent="alt_y_axis",
                            )

                    dpg.add_spacer(height=5)
                    dpg.add_text("IVME GRAFIGI", color=(0, 200, 255))

                    with dpg.plot(
                        label="Ivme",
                        height=200,
                        width=-1,
                        tag="plot_accel",
                    ):
                        dpg.add_plot_axis(dpg.mvXAxis, label="Zaman (s)", tag="acc_x_axis")
                        with dpg.plot_axis(dpg.mvYAxis, label="Ivme (g)", tag="acc_y_axis"):
                            dpg.add_line_series([], [], label="X", tag="series_acc_x", parent="acc_y_axis")
                            dpg.add_line_series([], [], label="Y", tag="series_acc_y", parent="acc_y_axis")
                            dpg.add_line_series([], [], label="Z", tag="series_acc_z", parent="acc_y_axis")

                    dpg.add_spacer(height=5)
                    dpg.add_text("JIROSKOP GRAFIGI", color=(0, 200, 255))

                    with dpg.plot(
                        label="Jiroskop",
                        height=200,
                        width=-1,
                        tag="plot_gyro",
                    ):
                        dpg.add_plot_axis(dpg.mvXAxis, label="Zaman (s)", tag="gyr_x_axis")
                        with dpg.plot_axis(dpg.mvYAxis, label="Gyro (dps)", tag="gyr_y_axis"):
                            dpg.add_line_series([], [], label="X", tag="series_gyr_x", parent="gyr_y_axis")
                            dpg.add_line_series([], [], label="Y", tag="series_gyr_y", parent="gyr_y_axis")
                            dpg.add_line_series([], [], label="Z", tag="series_gyr_z", parent="gyr_y_axis")

        dpg.set_primary_window("main_window", True)
        dpg.setup_dearpygui()

    def run(self):
        """Dashboard ana dongusunu baslat (bloklar)."""
        if not DPG_AVAILABLE:
            print("[Dashboard] dearpygui yuklu degil, GUI baslatilmiyor.")
            # GUI olmadan sonsuz bekle
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                return

        dpg.show_viewport()

        frame_interval = 1.0 / DASHBOARD_FPS

        while dpg.is_dearpygui_running():
            self._update_ui()
            dpg.render_dearpygui_frame()
            time.sleep(frame_interval)

        dpg.destroy_context()

    def update_data(self, data: Dict[str, Any], source: str = "ROCKET"):
        """
        Yeni telemetri verisini dashboard'a aktar.
        Thread-safe (herhangi bir thread'den cagirilabilir).
        """
        with self._lock:
            if source == "ROCKET":
                self._latest = data.copy()
                self._rocket_packets_recv += 1

                now = time.time()
                self._last_packet_time = now
                self._first_packet_received = True

                # Grafik veri gecmisi
                t = now - self._start_time
                self.time_data.append(t)
                self.alt_data.append(data.get("altitude", 0.0))
                self.accel_x_data.append(data.get("accel_x", 0.0))
                self.accel_y_data.append(data.get("accel_y", 0.0))
                self.accel_z_data.append(data.get("accel_z", 0.0))
                self.gyro_x_data.append(data.get("gyro_x", 0.0))
                self.gyro_y_data.append(data.get("gyro_y", 0.0))
                self.gyro_z_data.append(data.get("gyro_z", 0.0))

                # --- 5c: Hiz hesaplama ---
                alt = data.get("altitude", 0.0)
                if self._prev_packet_time > 0:
                    dt = t - self._prev_packet_time
                    if dt > 0.01:
                        speed = (alt - self._prev_altitude) / dt
                        self._current_speed = speed
                        abs_speed = abs(speed)
                        if abs_speed > self._max_speed:
                            self._max_speed = abs_speed

                        # Inis hizi takibi (MAIN_DESCENT fazinda)
                        state = data.get("flight_state", 0)
                        if state == 7:  # MAIN_DESCENT
                            self._descent_speeds.append(abs(speed))

                self._prev_altitude = alt
                self._prev_packet_time = t

                # --- 5c: Ucus zamanlama ---
                state = data.get("flight_state", 0)
                if state != self._prev_flight_state:
                    if state == 3 and self._flight_start_time is None:
                        self._flight_start_time = now
                    elif state == 5 and self._apogee_time is None:
                        self._apogee_time = now
                    elif state == 8 and self._landed_time is None:
                        self._landed_time = now
                    self._prev_flight_state = state

                # --- 5d: GPS gecmisi ---
                lat = data.get("gps_latitude", 0.0)
                lon = data.get("gps_longitude", 0.0)
                if lat != 0.0 and lon != 0.0:
                    # Son noktayla farkli mi kontrol et (gereksiz tekrar ekleme)
                    if (not self._gps_history or
                            self._gps_history[-1] != (lat, lon)):
                        self._gps_history.append((lat, lon))

    def set_connection_status(self, rocket: bool, payload: bool, hyi: bool):
        """Baglanti durumlarini guncelle."""
        self._rocket_connected = rocket
        self._payload_connected = payload
        self._hyi_connected = hyi

    def set_hyi_count(self, count: int):
        """HYI gonderilen paket sayisi."""
        self._hyi_packets_sent = count

    def set_hyi_details(self, last_send_time: float = 0.0, checksum_errors: int = 0):
        """HYI detay bilgilerini guncelle (5a)."""
        if last_send_time > 0:
            self._hyi_last_send_time = last_send_time
        self._hyi_checksum_errors = checksum_errors

    def set_ramp_position(self, lat: float, lon: float):
        """Rampa GPS konumunu ayarla (5d - kalibrasyon sirasinda cagrilir)."""
        if lat != 0.0 and lon != 0.0:
            self._ramp_lat = lat
            self._ramp_lon = lon
            self._ramp_position_set = True

    def set_recording(self, recording: bool, filepath: str = ""):
        """Kayit durumunu guncelle."""
        self._recording = recording
        self._log_filepath = filepath

    # ---- Private: UI Guncelleme ----

    def _update_ui(self):
        """Tum UI elementlerini guncelle (her frame)."""
        if not DPG_AVAILABLE:
            return

        with self._lock:
            d = self._latest.copy() if self._latest else {}
            t_list = list(self.time_data)
            alt_list = list(self.alt_data)
            ax_list = list(self.accel_x_data)
            ay_list = list(self.accel_y_data)
            az_list = list(self.accel_z_data)
            gx_list = list(self.gyro_x_data)
            gy_list = list(self.gyro_y_data)
            gz_list = list(self.gyro_z_data)

        # Baglanti durumu
        if self._rocket_connected:
            dpg.set_value("rocket_status", "BAGLI")
            dpg.configure_item("rocket_status", color=(0, 255, 0))
        else:
            dpg.set_value("rocket_status", "BAGLI DEGIL")
            dpg.configure_item("rocket_status", color=(255, 80, 80))

        if self._hyi_connected:
            dpg.set_value("hyi_status", "GONDERILIYOR")
            dpg.configure_item("hyi_status", color=(0, 255, 0))
        else:
            dpg.set_value("hyi_status", "BAGLI DEGIL")
            dpg.configure_item("hyi_status", color=(255, 80, 80))

        dpg.set_value("packet_count", str(self._rocket_packets_recv))

        # --- 5b: Alarm kontrolu ---
        self._check_alarms(d)

        if not d:
            return

        # Ucus durumu
        state = d.get("flight_state", 0)
        state_str = FLIGHT_STATES.get(state, f"?({state})")
        dpg.set_value("flight_state", state_str)

        state_colors = {
            0: (180, 180, 180),  # INIT
            1: (200, 200, 200),  # IDLE
            2: (255, 255, 0),    # ARMED
            3: (255, 100, 0),    # BOOST
            4: (0, 200, 255),    # COAST
            5: (255, 0, 255),    # APOGEE
            6: (0, 255, 100),    # DROGUE
            7: (0, 255, 0),      # MAIN
            8: (100, 255, 100),  # LANDED
            9: (255, 0, 0),      # ERROR
        }
        dpg.configure_item("flight_state", color=state_colors.get(state, (255, 255, 255)))

        # Deploy durumu
        deploy = d.get("deploy_status", 1)
        deploy_str = DEPLOY_STATES.get(deploy, f"?({deploy})")
        dpg.set_value("deploy_status", deploy_str)

        # Sensor degerleri
        dpg.set_value("val_altitude", f"{d.get('altitude', 0):.1f}")
        dpg.set_value("val_max_alt", f"{d.get('max_altitude', 0):.1f}")
        dpg.set_value("val_gps_alt", f"{d.get('gps_altitude', 0):.1f}")
        dpg.set_value("val_accel_x", f"{d.get('accel_x', 0):.3f}")
        dpg.set_value("val_accel_y", f"{d.get('accel_y', 0):.3f}")
        dpg.set_value("val_accel_z", f"{d.get('accel_z', 0):.3f}")
        dpg.set_value("val_gyro_x", f"{d.get('gyro_x', 0):.2f}")
        dpg.set_value("val_gyro_y", f"{d.get('gyro_y', 0):.2f}")
        dpg.set_value("val_gyro_z", f"{d.get('gyro_z', 0):.2f}")
        dpg.set_value("val_angle", f"{d.get('body_angle', 0):.1f}")
        dpg.set_value("val_temp", f"{d.get('temperature', 0):.1f}")
        dpg.set_value("val_humidity", f"{d.get('humidity', 0):.1f}")
        dpg.set_value("val_strain", f"{d.get('strain_value', 0):.3f}")

        # --- 5d: GPS (iyilestirilmis) ---
        lat = d.get("gps_latitude", 0.0)
        lon = d.get("gps_longitude", 0.0)
        dpg.set_value("val_lat", f"{lat:.6f}" if lat != 0 else "---")
        dpg.set_value("val_lon", f"{lon:.6f}" if lon != 0 else "---")

        # Rampadan uzaklik
        if self._ramp_position_set and lat != 0.0 and lon != 0.0:
            dist = self._calc_distance(self._ramp_lat, self._ramp_lon, lat, lon)
            dpg.set_value("val_ramp_dist", f"{dist:.0f} m")
        else:
            dpg.set_value("val_ramp_dist", "---")

        # GPS nokta sayisi
        dpg.set_value("val_gps_count", str(len(self._gps_history)))

        # --- 5c: Ucus ozeti ---
        dpg.set_value("val_max_speed", f"{self._max_speed:.1f}")
        dpg.set_value("val_cur_speed", f"{self._current_speed:+.1f}")

        # Ucus suresi
        if self._flight_start_time is not None:
            if self._landed_time is not None:
                dur = self._landed_time - self._flight_start_time
            else:
                dur = time.time() - self._flight_start_time
            minutes = int(dur) // 60
            seconds = dur - minutes * 60
            dpg.set_value("val_flight_dur", f"{minutes}:{seconds:04.1f}")
        else:
            dpg.set_value("val_flight_dur", "---")

        # Apogee zamani
        if self._apogee_time is not None and self._flight_start_time is not None:
            at = self._apogee_time - self._flight_start_time
            dpg.set_value("val_apogee_time", f"T+{at:.1f}s")
        else:
            dpg.set_value("val_apogee_time", "---")

        # Inis hizi
        if self._descent_speeds:
            avg_ds = sum(self._descent_speeds) / len(self._descent_speeds)
            dpg.set_value("val_descent_speed", f"{avg_ds:.1f}")
        else:
            dpg.set_value("val_descent_speed", "---")

        # --- 5a: HYI durumu ---
        dpg.set_value("val_hyi_sent", f"{self._hyi_packets_sent} paket")

        if self._hyi_last_send_time > 0:
            elapsed = time.time() - self._hyi_last_send_time
            if elapsed < 1.0:
                dpg.set_value("val_hyi_last_time", "az once")
            else:
                dpg.set_value("val_hyi_last_time", f"{elapsed:.0f}s once")
        else:
            dpg.set_value("val_hyi_last_time", "---")

        dpg.set_value("val_hyi_chk_err", str(self._hyi_checksum_errors))

        if self._hyi_connected:
            dpg.set_value("val_hyi_conn", "AKTIF")
            dpg.configure_item("val_hyi_conn", color=(0, 255, 0))
        else:
            dpg.set_value("val_hyi_conn", "YOK")
            dpg.configure_item("val_hyi_conn", color=(255, 80, 80))

        # Kayit durumu
        if self._recording:
            dpg.configure_item("btn_record", label="Kayit Durdur")
            dpg.set_value("log_filepath", self._log_filepath)
        else:
            dpg.configure_item("btn_record", label="Kayit Baslat")
            dpg.set_value("log_filepath", "")

        # Grafik guncelleme
        if len(t_list) > 1:
            dpg.set_value("series_altitude", [t_list, alt_list])
            dpg.set_value("series_acc_x", [t_list, ax_list])
            dpg.set_value("series_acc_y", [t_list, ay_list])
            dpg.set_value("series_acc_z", [t_list, az_list])
            dpg.set_value("series_gyr_x", [t_list, gx_list])
            dpg.set_value("series_gyr_y", [t_list, gy_list])
            dpg.set_value("series_gyr_z", [t_list, gz_list])

            # Eksen otomatik olcekleme
            dpg.fit_axis_data("alt_x_axis")
            dpg.fit_axis_data("alt_y_axis")
            dpg.fit_axis_data("acc_x_axis")
            dpg.fit_axis_data("acc_y_axis")
            dpg.fit_axis_data("gyr_x_axis")
            dpg.fit_axis_data("gyr_y_axis")

    # ---- 5b: Alarm Sistemi ----

    def _check_alarms(self, data: Dict[str, Any]):
        """Alarm kosullarini kontrol et ve gostergeleri guncelle."""
        now = time.time()

        # Veri kaybi alarmi
        if self._first_packet_received and (now - self._last_packet_time) > ALARM_DATA_LOSS_SEC:
            self._alarm_data_loss = True
            dpg.set_value("alarm_data_loss", "[!] VERI KAYBI")
            # Yanip sonme efekti (her saniye renk degistir)
            if int(now * 2) % 2 == 0:
                dpg.configure_item("alarm_data_loss", color=(255, 50, 50))
            else:
                dpg.configure_item("alarm_data_loss", color=(180, 0, 0))
            self._play_alarm_sound()
        else:
            self._alarm_data_loss = False
            dpg.set_value("alarm_data_loss", "")

        # Yuksek irtifa alarmi
        alt = data.get("altitude", 0.0) if data else 0.0
        if alt > ALARM_ALTITUDE_THRESH:
            self._alarm_altitude = True
            dpg.set_value("alarm_altitude", f"[!] YUKSEK IRTIFA ({alt:.0f}m)")
        else:
            self._alarm_altitude = False
            dpg.set_value("alarm_altitude", "")

    def _play_alarm_sound(self):
        """Sesli alarm bip sesi cal (cooldown ile)."""
        now = time.time()
        if now - self._alarm_beep_cooldown < ALARM_BEEP_COOLDOWN:
            return
        self._alarm_beep_cooldown = now
        try:
            if platform.system() == "Darwin":
                subprocess.Popen(
                    ["afplay", "/System/Library/Sounds/Basso.aiff"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            else:
                print('\a', end='', flush=True)
        except Exception:
            pass

    # ---- 5d: GPS Yardimci ----

    @staticmethod
    def _calc_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Iki GPS noktasi arasindaki mesafeyi hesapla (metre).

        Equirectangular yaklasim - kisa mesafeler icin yeterli dogruluk.
        """
        R = 6371000.0  # Dunya yaricapi (metre)
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2.0))
        return R * math.sqrt(dlat * dlat + dlon * dlon)

    # ---- Buton Callback'leri ----

    def _on_connect_click(self, sender, app_data):
        if self.on_connect:
            self.on_connect()

    def _on_calibrate_click(self, sender, app_data):
        if self.on_calibrate:
            self.on_calibrate()

    def _on_record_click(self, sender, app_data):
        if self.on_record_toggle:
            self.on_record_toggle()
