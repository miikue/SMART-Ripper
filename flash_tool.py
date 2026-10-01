#!/usr/bin/env python3
"""
SMART-Ripper Flash Tool - High-Reliability Firmware Writer & Bootloader Repair
Performs paced sector writing to prevent UART FIFO overruns on Beken BK7231N/BK7231T devices.
"""

import argparse
import sys
import time
from binascii import crc32

import serial
import serial.tools.list_ports
from bk7231tools.serial import BK7231Serial
from bk7231tools.serial.base.packets import BkFlashWrite4KCmnd
from bk7231tools.serial.cmd_ll_flash import EraseSize


def find_serial_port() -> str:
    """Auto-detects the ESP32 serial bridge port."""
    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        dev = p.device.lower()
        desc = p.description.lower()
        if "usbmodem" in dev or "wchusb" in dev or "usb" in desc or "uart" in desc:
            return p.device
    return None


def write_paced(s: BK7231Serial, data: bytes, chunk_size: int = 128, delay_s: float = 0.010) -> None:
    """
    Transmits data in small chunks with a calibrated delay to avoid UART FIFO buffer overruns.
    """
    for i in range(0, len(data), chunk_size):
        chunk = data[i : i + chunk_size]
        s.serial.write(chunk)
        s.serial.flush()
        time.sleep(delay_s)


def write_sector_4k(s: BK7231Serial, sector_addr: int, data: bytes) -> bool:
    """Erases and writes a single 4KB sector with pacing, verifying the written content."""
    s.flash_erase_block(sector_addr, EraseSize.SECTOR_4K)
    cmd = BkFlashWrite4KCmnd(sector_addr, data)
    write_paced(s, s.encode(cmd), chunk_size=128, delay_s=0.010)
    s.read(until=b"\x04\x0e\xff\x01\xe0\xfc\xf4")
    s.read(8)
    
    verified = s.flash_read_bytes(sector_addr, 4096)
    return verified == data


def main():
    parser = argparse.ArgumentParser(
        description="SMART-Ripper: Paced flash programmer and bootloader integrity verifier for BK7231."
    )
    parser.add_argument(
        "-p", "--port", type=str, default=None, help="Serial port of ESP32 bridge (auto-detected if omitted)"
    )
    parser.add_argument(
        "-b", "--baud", type=int, default=115200, help="UART baud rate (default: 115200)"
    )
    parser.add_argument(
        "-f",
        "--firmware",
        type=str,
        default="OpenBK7231N_QIO_1.18.315.bin",
        help="Path to binary firmware image (default: OpenBK7231N_QIO_1.18.315.bin)",
    )
    parser.add_argument(
        "--full-write",
        action="store_true",
        help="Write the complete firmware image sector-by-sector (default: checks and repairs bootloader)",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Perform read-only verification of flash sectors and full image CRC",
    )

    args = parser.parse_args()

    port = args.port or find_serial_port()
    if not port:
        print("[ERROR] No serial bridge port detected. Ensure ESP32 is connected via USB.")
        sys.exit(1)

    print("=" * 65)
    print("SMART-Ripper Flash Tool")
    print(f"Port: {port} | Baud: {args.baud} | Image: {args.firmware}")
    print("=" * 65)

    try:
        with open(args.firmware, "rb") as f:
            fw_data = f.read()
    except FileNotFoundError:
        print(f"[ERROR] Firmware file '{args.firmware}' not found.")
        sys.exit(1)

    s = BK7231Serial(port, args.baud)
    try:
        s.connect()
    except Exception as e:
        print(f"[ERROR] Failed to establish link with target module: {e}")
        sys.exit(1)

    s.boot_protection_bypass = False
    s.flash_unprotect()
    print("[INFO] Connection established and flash write protection disabled.")

    total_sectors = (len(fw_data) + 4095) // 4096

    if args.full_write:
        print(f"[INFO] Writing {total_sectors} sectors (4KB each) with pacing...")
        start_time = time.time()
        for i in range(total_sectors):
            addr = i * 4096
            chunk = fw_data[addr : addr + 4096]
            if len(chunk) < 4096:
                chunk += b"\xff" * (4096 - len(chunk))
            
            pct = (i + 1) / total_sectors * 100.0
            print(f"\r  -> Writing sector [{i + 1}/{total_sectors}] 0x{addr:06X} ({pct:.1f}%)...", end="", flush=True)
            if not write_sector_4k(s, addr, chunk):
                print(f"\n[ERROR] Verification failed at sector 0x{addr:06X}.")
                s.close()
                sys.exit(1)
        
        elapsed = time.time() - start_time
        print(f"\n[INFO] Write completed in {elapsed:.1f}s.")

    else:
        print("[INFO] Inspecting bootloader partition (0x000000 - 0x011000)...")
        repaired = 0
        for addr in range(0x0, 0x11000, 0x1000):
            expected = fw_data[addr : addr + 4096]
            actual = s.flash_read_bytes(addr, 4096)
            if actual != expected:
                diffs = sum(1 for a, b in zip(expected, actual) if a != b)
                print(f"[WARN] Sector 0x{addr:06X} mismatch ({diffs} bytes differing).")
                if not args.check_only:
                    print(f"[INFO] Repairing sector 0x{addr:06X}...")
                    if write_sector_4k(s, addr, expected):
                        print(f"[OK] Sector 0x{addr:06X} successfully restored and verified.")
                        repaired += 1
                    else:
                        print(f"[ERROR] Sector 0x{addr:06X} write verification failed.")
            else:
                print(f"[OK] Sector 0x{addr:06X} intact.")

        if repaired > 0:
            print(f"[INFO] Restored {repaired} sector(s).")

    print("\n[INFO] Running full hardware CRC32 check across 0x000000 - 0x{:06X}...".format(len(fw_data)))
    expected_crc = crc32(fw_data)
    chip_crc = s.read_flash_range_crc(0x0, len(fw_data))
    print(f"  -> Expected CRC32: 0x{expected_crc:08X}")
    print(f"  -> Hardware CRC32: 0x{chip_crc:08X}")

    s.close()

    if expected_crc == chip_crc:
        print("[SUCCESS] Firmware verified with 100% bitwise parity.")
        print("-" * 65)
        print("To run the application:")
        print("1. Disconnect the CEN wire from ESP32 Pin 2.")
        print("2. The module's internal pull-up will drive CEN high and boot OpenBeken.")
        print("3. Connect to the 'OpenBK7231N_xxxxxx' Wi-Fi access point.")
        print("-" * 65)
    else:
        print("[ERROR] CRC32 mismatch detected. Flash image integrity compromised.")
        sys.exit(1)


if __name__ == "__main__":
    main()
