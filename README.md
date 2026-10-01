# SMART-Ripper

**SMART-Ripper** is an automated hardware and software bridge designed for reverse engineering, firmware extraction, storage decryption, and custom firmware flashing (OpenBeken / ESPHome) on devices powered by **Beken BK7231N / BK7231T** microcontrollers (such as Tuya **CB3S, CB2S, WB2S, and WB3S** modules).

The system addresses the common physical and protocol constraints encountered when programming Tuya devices:
* **Autonomous Reset Sequencing:** The ESP32 controller actively manages the CEN line and power supply, synchronizing resets with initial UART handshake frames to enter the bootloader reliably.
* **Paced Flash Transmission:** Regulated packet pacing eliminates USB CDC to UART FIFO buffer overflow at 115200 baud, ensuring zero-byte-drop 4KB sector writes.
* **Automated Tuya Storage Dissection:** Extracts and decrypts proprietary Tuya flash partitions (`user_param_key`, `gw_bi`, etc.) from raw 2MB dumps, mapping GPIO assignments and generating ready-to-use OpenBeken templates.
* **Bootloader Integrity Verification:** Automatically inspects and reconstructs Sector 0 (bootloader vector table) and computes full-image hardware CRC32 checksums before releasing the device to boot.

---

## Hardware Architecture & Wiring

An **ESP32-C6 DevKitC-1** board (using native USB CDC) serves as the controller bridge:

```text
       ESP32-C6 DevKit                                 Target Module (e.g., CB3S)
   +-----------------------------+               +---------------------------------+
   | Left Header:                |               |                                 |
   | - 3.3V                      | ------------> | Pin 8  (3V3 / VCC)              |
   | - GND                       | ------------> | Pin 9  (GND)                    |
   |                             |               |                                 |
   | Right Header:               |               |                                 |
   | - Pin 2  (GPIO 2, Reset)    | ------------> | Pin 1  (CEN / Reset)            |
   | - Pin 21 (GPIO 21, ESP TX)  | ------------> | Pin 15 (RX1 / P10 Beken)        |
   | - Pin 20 (GPIO 20, ESP RX)  | <------------ | Pin 16 (TX1 / P11 Beken)        |
   +-----------------------------+               +---------------------------------+
```

> [!CAUTION]
> **Safety Warning:**
> * The target device **must remain disconnected from AC mains (100–240 V) at all times during disassembly, soldering, and flashing.**
> * Logic levels and 3.3 V power are supplied exclusively by the ESP32 board.

---

## Project Structure

```text
SMART-Ripper/
├── devices/                     # Device database and verified profiles
│   └── Evolveo_vypinac/         # EVOLVEO Smart Switch ACS-TS-DS (2-gang)
│       ├── README.md            # Hardware documentation and wiring guide
│       ├── openbeken_template.json # Ready-to-import pinout template
│       └── *.jpg                # High-resolution PCB and wiring reference photos
├── src/
│   └── main.cpp                 # ESP32-C6 bridge firmware (PlatformIO)
├── dump_firmware.py             # Automated 2MB flash readout and Tuya storage parser
├── flash_tool.py                # Flash utility with paced writing and bootloader repair
├── openbeken_template.json      # Generated OpenBeken pinout template
├── platformio.ini               # PlatformIO build configuration for ESP32-C6
└── requirements.txt             # Python dependencies (bk7231tools, pyserial, pycryptodome)
```

---

## Getting Started

### 1. Environment Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Flashing the ESP32-C6 Bridge
Build and upload the bridge firmware via PlatformIO:
```bash
pio run -t upload
```

### 3. Firmware Readout & Pinout Reverse Engineering
Connect the target module according to the wiring diagram and execute:
```bash
.venv/bin/python dump_firmware.py
```
The automated script will:
1. Detect the ESP32 serial interface.
2. Trigger the hardware reset sequence to capture the ROM bootloader.
3. Read out the full 2MB flash memory to `tuya_original_dump.bin`.
4. Decrypt the internal Tuya storage partition and generate `openbeken_template.json` containing exact GPIO roles for relays, buttons, and status LEDs.

### 4. Flashing OpenBeken
Place the target OpenBeken binary (`OpenBK7231N_QIO_1.18.315.bin`) in the workspace and execute:
```bash
.venv/bin/python flash_tool.py
```
The utility will:
* Verify Sector 0 (bootloader) integrity and repair any corrupted sectors.
* Flash application blocks using paced transmissions (128-byte chunks, 10 ms delays) to prevent FIFO overflow.
* Run a full-chip hardware CRC32 check to confirm 100% bitwise parity.

### 5. Initial Boot and Provisioning
1. Disconnect the wire from Pin 2 (CEN) on the ESP32. The target module's internal pull-up will bring CEN high and boot OpenBeken.
2. Connect to the temporary Wi-Fi access point: `OpenBK7231N_xxxxxx`.
3. Navigate to `http://192.168.4.1`, configure home Wi-Fi credentials, and save.
4. Access the module at its assigned LAN IP and import `openbeken_template.json` under **Config** -> **Import Template**.

---

## Supported Devices

Verified device teardowns, pinouts, and templates are documented in the [devices/](devices/) directory:
* **[EVOLVEO Smart Switch ACS-TS-DS (2-Gang Wall Switch)](devices/Evolveo_vypinac/README.md)** – PCB revision `SW-EB30 V1.0`, Tuya CB3S, pinout map, and Home Assistant integration.
