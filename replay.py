"""
replay.py - CSV log dosyasi tekrar oynatma araci.

Ucus sonrasi analiz icin CSV log dosyasini okur ve konsola/dashboard'a besler.

Ozellikler:
  - Gercek hiz veya hizlandirilmis oynatma (--speed)
  - Ucus fazlarini renkli gosterme
  - Max irtifa, max ivme, ucus suresi otomatik hesaplama
  - Ucus ozeti raporu

Kullanim:
    python3 replay.py logs/flight_20260315_143052.csv
    python3 replay.py logs/flight_20260315_143052.csv --speed 5
    python3 replay.py logs/flight_20260315_143052.csv --summary
"""

import csv
import sys
import os
import time
import argparse
import math
from typing import List, Dict, Any, Optional

# GroundStation modullerini import et
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import FLIGHT_STATES, DEPLOY_STATES


# ANSI renk kodlari (terminal ciktisi icin)
class Colors:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    RED     = "\033[91m"
    GREEN   = "\033[92m"
    YELLOW  = "\033[93m"
    BLUE    = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN    = "\033[96m"
    WHITE   = "\033[97m"

# Ucus fazlarina gore renk
STATE_COLORS = {
    0: Colors.WHITE,     # INIT
    1: Colors.CYAN,      # IDLE
    2: Colors.YELLOW,    # ARMED
    3: Colors.RED,       # BOOST
    4: Colors.MAGENTA,   # COAST
    5: Colors.GREEN,     # APOGEE
    6: Colors.BLUE,      # DROGUE_DESCENT
    7: Colors.BLUE,      # MAIN_DESCENT
    8: Colors.GREEN,     # LANDED
    9: Colors.RED,       # ERROR
    10: Colors.WHITE,    # TEST
}


def load_csv(filepath: str) -> List[Dict[str, Any]]:
    """CSV dosyasini oku ve satirlari dict listesine donustur."""
    rows = []
    with open(filepath, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Sayisal alanlari float/int'e donustur
            parsed = {}
            for key, val in row.items():
                if key == "source":
                    parsed[key] = val
                elif key in ("packet_no", "deploy_status", "flight_state"):
                    try:
                        parsed[key] = int(float(val))
                    except (ValueError, TypeError):
                        parsed[key] = 0
                else:
                    try:
                        parsed[key] = float(val)
                    except (ValueError, TypeError):
                        parsed[key] = val
            rows.append(parsed)
    return rows


def compute_summary(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ucus ozeti hesapla."""
    if not rows:
        return {}

    altitudes = [r.get("altitude", 0.0) for r in rows]
    timestamps = [r.get("timestamp", 0.0) for r in rows]
    accel_z_vals = [r.get("accel_z", 0.0) for r in rows]
    states = [r.get("flight_state", 0) for r in rows]

    max_alt = max(altitudes)
    max_alt_idx = altitudes.index(max_alt)

    # Max toplam ivme
    max_accel = 0.0
    for r in rows:
        ax = r.get("accel_x", 0.0)
        ay = r.get("accel_y", 0.0)
        az = r.get("accel_z", 0.0)
        total = math.sqrt(ax*ax + ay*ay + az*az)
        if total > max_accel:
            max_accel = total

    # Ucus suresi (BOOST'tan LANDED'a)
    boost_time = None
    landed_time = None
    apogee_time = None
    for r in rows:
        st = r.get("flight_state", 0)
        ts = r.get("timestamp", 0.0)
        if st == 3 and boost_time is None:  # BOOST
            boost_time = ts
        if st in (5, 6) and apogee_time is None:  # APOGEE
            apogee_time = ts
        if st == 8 and landed_time is None:  # LANDED
            landed_time = ts

    flight_duration = None
    if boost_time and landed_time:
        flight_duration = landed_time - boost_time

    ascent_duration = None
    if boost_time and apogee_time:
        ascent_duration = apogee_time - boost_time

    # Inis hizi (son 10 veri noktasinin ortalamasi, MAIN_DESCENT fazinda)
    descent_speeds = []
    for i in range(1, len(rows)):
        if rows[i].get("flight_state", 0) == 7:  # MAIN_DESCENT
            dt = rows[i].get("timestamp", 0) - rows[i-1].get("timestamp", 0)
            dalt = rows[i-1].get("altitude", 0) - rows[i].get("altitude", 0)
            if dt > 0:
                descent_speeds.append(dalt / dt)

    avg_descent_speed = 0.0
    if descent_speeds:
        avg_descent_speed = sum(descent_speeds[-10:]) / min(len(descent_speeds), 10)

    # Gorulen fazlar
    seen_states = set(states)

    # Toplam paket
    total_packets = len(rows)
    total_duration = timestamps[-1] - timestamps[0] if len(timestamps) > 1 else 0

    return {
        "total_packets": total_packets,
        "total_duration_s": total_duration,
        "max_altitude_m": max_alt,
        "max_altitude_time": timestamps[max_alt_idx] if max_alt_idx < len(timestamps) else 0,
        "max_accel_g": max_accel,
        "flight_duration_s": flight_duration,
        "ascent_duration_s": ascent_duration,
        "avg_descent_speed_mps": avg_descent_speed,
        "seen_states": seen_states,
        "boost_time": boost_time,
        "apogee_time": apogee_time,
        "landed_time": landed_time,
        "first_timestamp": timestamps[0] if timestamps else 0,
    }


def print_summary(summary: Dict[str, Any]) -> None:
    """Ucus ozeti raporunu yazdir."""
    print(f"\n{Colors.BOLD}{'='*60}")
    print(f"  UCUS OZETI RAPORU")
    print(f"{'='*60}{Colors.RESET}")

    print(f"\n  Toplam paket     : {summary.get('total_packets', 0)}")
    print(f"  Kayit suresi     : {summary.get('total_duration_s', 0):.1f} s")

    max_alt = summary.get('max_altitude_m', 0)
    print(f"\n  {Colors.GREEN}Max irtifa       : {max_alt:.1f} m{Colors.RESET}")

    max_g = summary.get('max_accel_g', 0)
    print(f"  {Colors.RED}Max ivme         : {max_g:.2f} g{Colors.RESET}")

    fd = summary.get('flight_duration_s')
    if fd:
        print(f"  Ucus suresi      : {fd:.1f} s ({fd/60:.1f} dk)")

    ad = summary.get('ascent_duration_s')
    if ad:
        print(f"  Yukselis suresi  : {ad:.1f} s")

    ds = summary.get('avg_descent_speed_mps', 0)
    if ds > 0:
        print(f"  Ort. inis hizi   : {ds:.1f} m/s")

    # Gorulen fazlar
    seen = summary.get('seen_states', set())
    print(f"\n  Gorulen fazlar   :", end="")
    for st in sorted(seen):
        name = FLIGHT_STATES.get(st, f"?{st}")
        color = STATE_COLORS.get(st, Colors.WHITE)
        print(f" {color}{name}{Colors.RESET}", end="")
    print()

    print(f"\n{Colors.BOLD}{'='*60}{Colors.RESET}\n")


def replay_packets(rows: List[Dict[str, Any]], speed: float = 1.0,
                   summary: Optional[Dict[str, Any]] = None) -> None:
    """Paketleri konsola oynat."""
    if not rows:
        print("CSV dosyasi bos!")
        return

    total = len(rows)
    first_ts = rows[0].get("timestamp", 0)
    prev_state = -1

    print(f"\n{Colors.BOLD}Replay basliyor: {total} paket, {speed}x hiz{Colors.RESET}\n")
    print(f"{'No':>4} | {'Faz':<16} | {'Irtifa':>8} | {'GPS Alt':>8} | "
          f"{'Az':>7} | {'Aci':>6} | {'Deploy':<14} | {'T':>5}")
    print("-" * 95)

    try:
        for i, row in enumerate(rows):
            ts = row.get("timestamp", 0)
            state = row.get("flight_state", 0)
            deploy = row.get("deploy_status", 1)
            alt = row.get("altitude", 0.0)
            gps_alt = row.get("gps_altitude", 0.0)
            az = row.get("accel_z", 0.0)
            angle = row.get("body_angle", 0.0)

            state_name = FLIGHT_STATES.get(state, f"?{state}")
            deploy_name = DEPLOY_STATES.get(deploy, f"?{deploy}")
            color = STATE_COLORS.get(state, Colors.WHITE)

            # Faz degisti mi?
            if state != prev_state:
                print(f"{color}{Colors.BOLD}>>> FAZ DEGISIMI: {state_name} <<<{Colors.RESET}")
                prev_state = state

            # Paket bilgisi
            elapsed = ts - first_ts
            pkt_no = row.get("packet_no", i)
            print(f"{pkt_no:>4} | {color}{state_name:<16}{Colors.RESET} | "
                  f"{alt:>8.1f} | {gps_alt:>8.1f} | "
                  f"{az:>+7.2f} | {angle:>6.1f} | "
                  f"{deploy_name:<14} | {elapsed:>5.1f}s")

            # Zamanlama (sonraki paket icin bekle)
            if speed > 0 and i < total - 1:
                next_ts = rows[i + 1].get("timestamp", ts)
                wait = (next_ts - ts) / speed
                if wait > 0:
                    time.sleep(wait)

    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Replay durduruldu (Ctrl+C){Colors.RESET}")

    print(f"\n{Colors.BOLD}Replay tamamlandi.{Colors.RESET}")


def main():
    parser = argparse.ArgumentParser(
        description="TEKNOFEST 2026 - CSV Log Replay Araci"
    )
    parser.add_argument(
        "csv_file",
        help="Oynatilacak CSV log dosyasi yolu"
    )
    parser.add_argument(
        "--speed", type=float, default=1.0,
        help="Oynatma hizi carpani (1=gercek, 5=5x hizli, 0=aninda)"
    )
    parser.add_argument(
        "--summary", action="store_true",
        help="Sadece ucus ozeti goster (oynatma yapma)"
    )
    args = parser.parse_args()

    # Dosya kontrolu
    if not os.path.isfile(args.csv_file):
        print(f"HATA: Dosya bulunamadi: {args.csv_file}")
        sys.exit(1)

    print(f"CSV yukleniyor: {args.csv_file}")
    rows = load_csv(args.csv_file)
    print(f"Yuklendi: {len(rows)} paket")

    if not rows:
        print("Dosya bos veya okunamadi!")
        sys.exit(1)

    # Ozet hesapla
    summary = compute_summary(rows)

    if args.summary:
        # Sadece ozet goster
        print_summary(summary)
    else:
        # Ozet + replay
        print_summary(summary)
        replay_packets(rows, speed=args.speed, summary=summary)
        print()


if __name__ == "__main__":
    main()
