#!/usr/bin/env python3
"""
SMART-Ripper: Automatizovaná záloha a extrakce originálního firmwaru z Tuya CB3S (BK7231N).
Využívá ESP32-C6 jako inteligentní Serial Bridge s automatickým řízením bootloader resetu přes pin CEN.
"""

import argparse
import os
import subprocess
import sys
import time

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    print("[-] Chybí knihovna 'pyserial'. Nainstalujte ji příkazem: pip install -r requirements.txt")
    sys.exit(1)


def find_esp_port():
    """Pokusí se automaticky najít sériový port ESP32."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None

    # Hledáme porty typické pro ESP32 (USB JTAG/serial, CP210x, CH34x, usbmodem)
    preferred_keywords = ["USB", "Serial", "UART", "JTAG", "Espressif", "CP210", "CH34"]
    for p in ports:
        desc = f"{p.device} {p.description} {p.hwid}".lower()
        if any(kw.lower() in desc for kw in preferred_keywords):
            if "bluetooth" not in desc:
                return p.device

    for p in ports:
        if "bluetooth" not in p.device.lower():
            return p.device

    return ports[0].device if ports else None


def list_all_ports():
    """Vypíše všechny detekované porty pro diagnostiku."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        print("  (Žádné sériové porty nebyly nalezeny)")
        return
    for p in ports:
        print(f"  - {p.device}: {p.description} [{p.hwid}]")


def check_dependencies():
    """Zkontroluje, zda je nainstalován balíček bk7231tools."""
    try:
        import bk7231tools  # noqa: F401
    except ImportError:
        print("[-] Knihovna 'bk7231tools' není nainstalována!")
        print("    Spusťte: pip install -r requirements.txt")
        sys.exit(1)


def verify_esp_bridge(port: str, baud: int = 115200) -> bool:
    """Ověří přítomnost a připravenost SMART-Ripper ESP bridge přes PING dotaz."""
    print(f"[*] Testuji spojení s ESP32 bridge na portu {port}...")
    try:
        with serial.Serial(port, baud, timeout=1.0) as ser:
            ser.reset_input_buffer()
            ser.reset_output_buffer()
            time.sleep(0.1)

            # Pošleme PING dotaz
            ser.write(b"PING\n")
            ser.flush()

            response = ser.readline().decode("utf-8", errors="ignore").strip()
            if "SMART-RIPPER" in response:
                print(f"[+] Ověřeno! ESP32-C6 Smart Bridge je online a připraven.")
                print(f"[+] Automatické řízení resetu (CEN pin) je aktivní.")
                return True
            else:
                print(f"[!] Bridge neodpověděl na PING (odpověď: '{response}').")
                print("    Použije se obecný přenos bez potvrzení.")
                return False
    except Exception as e:
        print(f"[!] Varování: Nepodařilo se otestovat bridge ({e}). Pokračuji...")
        return False


def run_dump(port: str, baud: int, output_file: str) -> bool:
    """Spustí vyčtení flash paměti čipu BK7231N."""
    print("\n" + "=" * 65)
    print(f"[*] Zahajuji automatický dump 2MB flash paměti")
    print(f"[*] Port: {port} | Rychlost: {baud} baud | Výstup: {output_file}")
    print("=" * 65)
    print("[*] Není potřeba žádný manuální zásah!")
    print("[*] ESP32-C6 automaticky probudí CB3S modul do bootloaderu.")
    print("-" * 65 + "\n")

    command = [
        sys.executable,
        "-m",
        "bk7231tools",
        "read_flash",
        "-d",
        port,
        "-b",
        str(baud),
        output_file,
    ]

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
            print("\n" + "=" * 65)
            print(f"[+] HOTOVO! Firmware byl úspěšně stažen a uložen.")
            print(f"[+] Soubor: {output_file} ({size_mb:.2f} MB)")
            print("=" * 65)
            return True
        else:
            print("\n" + "=" * 65)
            print("[-] Vyčítání se nezdařilo.")
            print("[-] Tipy pro řešení:")
            print("    1. Zkontrolujte propojení pinu CEN z CB3S na GPIO 18 ESP32-C6.")
            print("    2. Zkontrolujte křížené zapojení (GPIO 16 -> TXD1, GPIO 17 -> RXD1).")
            print("    3. Zkontrolujte společnou GND.")
            print("=" * 65)
            return False

    except Exception as e:
        print(f"[-] Došlo k chybě: {e}")
        return False


def run_dissect(dump_file: str):
    """Provede analýzu staženého dumpu a vypíše konfiguraci Tuya pinů."""
    if not os.path.exists(dump_file):
        print(f"[-] Soubor {dump_file} neexistuje, nelze analyzovat.")
        return

    print("\n" + "=" * 65)
    print(f"[*] Analyzuji původní konfiguraci pinů a schéma ze souboru: {dump_file}")
    print("=" * 65 + "\n")

    command = [
        sys.executable,
        "-m",
        "bk7231tools",
        "dissect",
        dump_file,
    ]

    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as e:
        print(f"[-] Analýza selhala s chybou: {e}")
    except Exception as e:
        print(f"[-] Došlo k chybě: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="SMART-Ripper: Plně automatizovaný dump a analýza firmwaru z Tuya CB3S přes ESP32 bridge"
    )
    parser.add_argument(
        "-p",
        "--port",
        type=str,
        default=None,
        help="Sériový port ESP32 (např. COM3 nebo /dev/cu.usbmodem...)",
    )
    parser.add_argument(
        "-b",
        "--baud",
        type=int,
        default=115200,
        help="Baudrate komunikace (výchozí: 115200)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default="tuya_original_dump.bin",
        help="Cílový binární soubor (výchozí: tuya_original_dump.bin)",
    )
    parser.add_argument(
        "--no-ping",
        action="store_true",
        help="Přeskočit úvodní PING test ESP bridge",
    )
    parser.add_argument(
        "--test-bridge",
        action="store_true",
        help="Pouze otestovat spojení s ESP32 bridge a ukončit",
    )
    parser.add_argument(
        "--dissect-only",
        action="store_true",
        help="Pouze analyzovat existující dump bez stahování z čipu",
    )
    parser.add_argument(
        "--no-dissect",
        action="store_true",
        help="Po stažení nespouštět automatickou analýzu pinů",
    )
    parser.add_argument(
        "--list-ports",
        action="store_true",
        help="Vypíše všechny dostupné sériové porty a ukončí se",
    )

    args = parser.parse_args()

    if args.list_ports:
        print("[*] Nalezené sériové porty v systému:")
        list_all_ports()
        return

    check_dependencies()

    if args.dissect_only:
        run_dissect(args.output)
        return

    port = args.port
    if not port:
        port = find_esp_port()
        if not port:
            print("[-] Nepodařilo se automaticky detekovat sériový port ESP32.")
            print("[*] Dostupné porty:")
            list_all_ports()
            print("\nZadejte port ručně parametrem: python dump_firmware.py -p <PORT>")
            sys.exit(1)
        print(f"[+] Detekován sériový port: {port}")

    if not args.no_ping or args.test_bridge:
        verify_esp_bridge(port, args.baud)
        if args.test_bridge:
            return
        time.sleep(0.3)

    success = run_dump(port=port, baud=args.baud, output_file=args.output)
    if success and not args.no_dissect:
        run_dissect(args.output)


if __name__ == "__main__":
    main()
