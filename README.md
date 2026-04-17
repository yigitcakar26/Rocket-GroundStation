# Rocket Ground Station

A real-time ground station application for the **TEKNOFEST 2026 Rocket Competition (Category A)**. Receives telemetry data from rocket and payload via LoRa, displays a live dashboard, and forwards data to the referee ground station (HYI).

## Features

- **Dual LoRa Receiver** – Simultaneous telemetry reception from rocket and payload
- **Live Dashboard** – Real-time altitude, velocity, acceleration, GPS, temperature, and flight state visualization (Dear PyGui)
- **HYI Forwarding** – Automatic 5 Hz packet forwarding to referee station per competition protocol
- **Data Logging** – CSV logging of all telemetry with timestamps
- **Flight Replay** – Replay recorded flights from CSV logs
- **Simulator Mode** – Full flight simulation without hardware for testing
- **Config Validation** – Serial port and configuration verification before launch
- **Auto-Reconnect** – Automatic serial port reconnection on disconnection

## Architecture

```
LoRa Receiver (Rocket)  ──┐
                          ├──> serial_handler ──> packet_parser ──> dashboard
LoRa Receiver (Payload) ──┘         │                  │
                                    │                  ├──> data_logger (CSV)
                                    │                  └──> hyi_formatter ──> HYI Serial Out
                                    └──> config_validator
```

## Project Structure

```
├── main.py              # Application entry point
├── config.py            # Configuration constants (ports, protocols, timing)
├── config_validator.py  # Pre-launch configuration validation
├── serial_handler.py    # Serial port management with auto-reconnect
├── packet_parser.py     # LoRa packet parsing (struct unpacking)
├── hyi_formatter.py     # HYI referee packet formatting
├── dashboard.py         # Real-time GUI dashboard (Dear PyGui)
├── data_logger.py       # CSV telemetry logging
├── replay.py            # Flight replay from CSV logs
├── simulator.py         # Hardware-free flight simulator
├── requirements.txt     # Python dependencies
├── tests/               # Unit tests (pytest)
└── KURULUM_VE_CALISTIRMA.md  # Setup & usage guide (Turkish)
```

## Quick Start

```bash
# Install dependencies
pip3 install -r requirements.txt

# Run with hardware
python3 main.py --rocket-port /dev/ttyUSB0 --hyi-port /dev/ttyUSB2

# Run in simulation mode (no hardware needed)
python3 main.py --simulate

# Run tests
python3 -m pytest tests/
```

## Tech Stack

- Python
- Dear PyGui (dashboard GUI)
- PySerial (serial communication)
- pytest (testing)

## Competition Protocol

- **Downlink:** 65-byte LoRa packets from rocket/payload at configurable rate
- **HYI Uplink:** 78-byte packets to referee station at 5 Hz
- **Data:** Altitude, velocity, acceleration (3-axis), GPS, temperature, pressure, battery, flight state, deployment status
