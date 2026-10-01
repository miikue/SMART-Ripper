#!/usr/bin/env python3
"""
SMART-Ripper: Automated 2MB flash readout, storage dissection, and pinout extractor for Tuya BK7231 devices.
Leverages the ESP32-C6 intelligent bridge for automatic bootloader capture via the CEN line.
"""

import argparse
import json
import os
import subprocess
import sys
import time

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    print("[ERROR] Package 'pyserial' is required. Run: pip install -r requirements.txt")
    sys.exit(1)


def find_esp_port() -> str:
    """Attempts to auto-detect the serial port of the ESP32 bridge."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None

    preferred_keywords = ["USB", "Serial", "UART", "JTAG", "Espressif", "CP210", "CH34", "usbmodem"]
    for p in ports:
        dev_lower = p.device.lower()
        if "bluetooth" in dev_lower or "debug-console" in dev_lower:
            continue
        desc = f"{p.device} {p.description} {p.hwid}".lower()
        if any(kw.lower() in desc for kw in preferred_keywords):
            return p.device

    for p in ports:
        dev_lower = p.device.lower()
        if "bluetooth" not in dev_lower and "debug-console" not in dev_lower:
            return p.device

    return None


def list_all_ports():
    """Prints all detected serial ports for diagnostic purposes."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        print("  (No serial ports detected)")
        return
    for p in ports:
        print(f"  - {p.device}: {p.description} [{p.hwid}]")


def check_dependencies():
    """Verifies that bk7231tools is installed."""
    try:
        import bk7231tools  # noqa: F401
    except ImportError:
        print("[ERROR] Package 'bk7231tools' is required. Run: pip install -r requirements.txt")
        sys.exit(1)


def verify_esp_bridge(port: str, baud: int = 115200) -> bool:
    """Verifies the presence and responsiveness of the SMART-Ripper ESP32 bridge."""
    print(f"[INFO] Probing ESP32 bridge on {port}...")
    try:
        with serial.Serial(port, baud, timeout=1.0) as ser:
            ser.dtr = False
            ser.rts = False
            time.sleep(0.5)
            ser.reset_input_buffer()
            ser.reset_output_buffer()

            for _ in range(3):
                ser.write(b"PING\n")
                ser.flush()
                time.sleep(0.2)
                response = ser.readline().decode("utf-8", errors="ignore").strip()
                if "SMART-RIPPER" in response:
                    print(f"[OK] ESP32 Smart Bridge is online and ready (Pin 2 reset control active).")
                    return True

            print(f"[WARN] Bridge did not return handshake signature. Proceeding with direct pass-through.")
            return False
    except Exception as e:
        print(f"[WARN] Bridge probe encountered an error ({e}). Continuing...")
        return False


def run_dump(port: str, baud: int, output_file: str, debug: bool = False) -> bool:
    """Executes full 2MB flash readout from the target BK7231 chip."""
    print("=" * 65)
    print("SMART-Ripper: Reading Flash Memory")
    print(f"Port: {port} | Baud: {baud} | Output: {output_file}")
    print("=" * 65)

    command = [
        sys.executable,
        "-m",
        "bk7231tools",
        "read_flash",
        "-d",
        port,
        "-b",
        str(baud),
    ]
    if debug:
        command.append("--debug")
    command.append(output_file)

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        for line in process.stdout:
            print(line, end="")

        process.wait()

        if process.returncode == 0 and os.path.exists(output_file):
            size_mb = os.path.getsize(output_file) / (1024 * 1024)
            print("-" * 65)
            print(f"[SUCCESS] Flash readout complete: {output_file} ({size_mb:.2f} MB)")
            print("-" * 65)
            return True
        else:
            print("\n[ERROR] Flash readout failed.")
            print("Troubleshooting steps:")
            print("  1. Verify CEN line connection to ESP32 GPIO 2.")
            print("  2. Verify UART cross-connections (ESP32 GPIO 21 TX -> Target RX1, GPIO 20 RX <- Target TX1).")
            print("  3. Verify common GND and 3.3V logic supply.")
            return False

    except Exception as e:
        print(f"[ERROR] Execution failed: {e}")
        return False


def run_dissect(dump_file: str, output_template: str = "openbeken_template.json"):
    """Dissects the raw flash dump, extracts Tuya storage keys, and generates an OpenBeken template."""
    if not os.path.exists(dump_file):
        print(f"[ERROR] Specified file '{dump_file}' does not exist.")
        return

    print("=" * 65)
    print(f"SMART-Ripper: Dissecting Tuya Flash Storage ({dump_file})")
    print("=" * 65)

    out_dir = "extracted_storage"
    command = [
        sys.executable,
        "-m",
        "bk7231tools",
        "dissect_dump",
        "--storage",
        "-O",
        out_dir,
        dump_file,
    ]

    try:
        subprocess.run(command, check=True)
    except Exception as e:
        print(f"[WARN] Storage dissection finished with status: {e}")

    user_param_file = os.path.join(out_dir, f"{os.path.splitext(dump_file)[0]}_user_param_key.json")
    storage_file = os.path.join(out_dir, f"{os.path.splitext(dump_file)[0]}_storage.json")

    params = {}
    if os.path.exists(user_param_file):
        try:
            with open(user_param_file, "r") as f:
                params = json.load(f)
        except Exception:
            pass

    storage = {}
    if os.path.exists(storage_file):
        try:
            with open(storage_file, "r") as f:
                storage = json.load(f)
        except Exception:
            pass

    if params:
        print("\n" + "=" * 65)
        print("Hardware Configuration (Decrypted Tuya Storage)")
        print("=" * 65)
        print(f"Module:         {params.get('module', 'Unknown')}")
        print(f"Channels:       {params.get('ch_num', 'Unknown')}")
        print("-" * 65)
        print("GPIO Mapping:")

        if "rl1_pin" in params:
            print(f"  - Relay 1:    P{params['rl1_pin']} (Active: {'HIGH' if params.get('rl1_lv', 1) == 1 else 'LOW'})")
        if "rl2_pin" in params:
            print(f"  - Relay 2:    P{params['rl2_pin']} (Active: {'HIGH' if params.get('rl2_lv', 1) == 1 else 'LOW'})")
        if "bt1_pin" in params:
            print(f"  - Button 1:   P{params['bt1_pin']} (Active: {'LOW' if params.get('bt1_lv', 0) == 0 else 'HIGH'})")
        if "bt2_pin" in params:
            print(f"  - Button 2:   P{params['bt2_pin']} (Active: {'LOW' if params.get('bt2_lv', 0) == 0 else 'HIGH'})")
        if "led1_pin" in params:
            print(f"  - Status LED 1: P{params['led1_pin']} (Active: {'HIGH' if params.get('led1_lv', 1) == 1 else 'LOW'})")
        if "led2_pin" in params:
            print(f"  - Status LED 2: P{params['led2_pin']} (Active: {'HIGH' if params.get('led2_lv', 1) == 1 else 'LOW'})")
        if "netled_pin" in params:
            print(f"  - Wi-Fi LED:    P{params['netled_pin']} (Active: {'LOW' if params.get('netled_lv', 0) == 0 else 'HIGH'})")

        gw_bi = storage.get("gw_bi", {})
        if gw_bi:
            print("-" * 65)
            print("Tuya Factory Identifiers:")
            print(f"  - UUID:       {gw_bi.get('uuid')}")
            print(f"  - Product Pin:{gw_bi.get('fac_pin')}")

        pins = {}
        if "rl1_pin" in params:
            role = "Rel" if params.get("rl1_lv", 1) == 1 else "Rel_n"
            pins[str(params["rl1_pin"])] = f"{role};1"
        if "rl2_pin" in params:
            role = "Rel" if params.get("rl2_lv", 1) == 1 else "Rel_n"
            pins[str(params["rl2_pin"])] = f"{role};2"
        if "bt1_pin" in params:
            role = "Btn_ImmediateClick" if params.get("bt1_lv", 0) == 0 else "Btn_n"
            pins[str(params["bt1_pin"])] = f"{role};1"
        if "bt2_pin" in params:
            role = "Btn_ImmediateClick" if params.get("bt2_lv", 0) == 0 else "Btn_n"
            pins[str(params["bt2_pin"])] = f"{role};2"
        if "led1_pin" in params:
            role = "LED" if params.get("led1_lv", 1) == 1 else "LED_n"
            pins[str(params["led1_pin"])] = f"{role};1"
        if "led2_pin" in params:
            role = "LED" if params.get("led2_lv", 1) == 1 else "LED_n"
            pins[str(params["led2_pin"])] = f"{role};2"
        if "netled_pin" in params:
            role = "WifiLED_n" if params.get("netled_lv", 0) == 0 else "WifiLED"
            pins[str(params["netled_pin"])] = f"{role};0"

        obk_template = {
            "vendor": "Tuya",
            "bnum": f"{params.get('module', 'CB3S')} 2-Gang Switch",
            "version": "1.0.0",
            "pins": pins,
        }

        try:
            with open(output_template, "w") as tf:
                json.dump(obk_template, tf, indent=2)
            print("-" * 65)
            print(f"[OK] Generated OpenBeken template saved to: {output_template}")
        except Exception as e:
            print(f"[ERROR] Failed to save template: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="SMART-Ripper: Automated flash dumper and reverse engineering tool for Tuya devices."
    )
    parser.add_argument("-p", "--port", type=str, default=None, help="Serial port of ESP32 bridge")
    parser.add_argument("-b", "--baud", type=int, default=115200, help="Baud rate (default: 115200)")
    parser.add_argument("-o", "--output", type=str, default="tuya_original_dump.bin", help="Output dump filename")
    parser.add_argument("--no-ping", action="store_true", help="Skip initial bridge PING handshake check")
    parser.add_argument("--test-bridge", action="store_true", help="Test bridge responsiveness and exit")
    parser.add_argument("--dissect-only", action="store_true", help="Dissect existing dump without reading flash")
    parser.add_argument("--no-dissect", action="store_true", help="Skip automatic dissection after readout")
    parser.add_argument("--list-ports", action="store_true", help="List available serial ports and exit")
    parser.add_argument("--debug", "-d", action="store_true", help="Enable verbose protocol debug output")

    args = parser.parse_args()

    if args.list_ports:
        print("[INFO] Available serial ports:")
        list_all_ports()
        return

    check_dependencies()

    if args.dissect_only:
        run_dissect(args.output)
        return

    port = args.port or find_esp_port()
    if not port:
        print("[ERROR] Could not auto-detect ESP32 serial port.")
        print("[INFO] Available ports:")
        list_all_ports()
        sys.exit(1)

    print(f"[INFO] Using serial bridge port: {port}")

    if not args.no_ping or args.test_bridge:
        verify_esp_bridge(port, args.baud)
        if args.test_bridge:
            return
        time.sleep(0.3)

    success = run_dump(port=port, baud=args.baud, output_file=args.output, debug=args.debug)
    if success and not args.no_dissect:
        run_dissect(args.output)


if __name__ == "__main__":
    main()
