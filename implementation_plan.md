# Plán implementace: SMART-Ripper (Plně automatizovaná záloha BK7231N / CB3S)

Tento projekt slouží k plně automatizovanému vyčtení (dump) a dekompozici originálního 2MB firmwaru z Tuya modulu CB3S (čip Beken BK7231N) pomocí desky **ESP32-C6** v roli inteligentního serial bridge s řízením napájení / bootloader resetu.

---

## Fáze 1: Hardwarové zapojení (Hands-free režim)

Pro plnou automatizaci propojíme pin **CEN (Pin 1 - Chip Enable / Reset)** modulu CB3S s pinem **GPIO 18** na ESP32-C6. 

> [!NOTE]
> Pin CEN drží při úrovni `LOW` modul CB3S v hlubokém vypnutí (odběr <10 µA). Není potřeba žádný externí tranzistor ani MOSFET – ESP32-C6 může pin CEN řídit přímo.

**Tabulka zapojení:**

| ESP32-C6 | CB3S (Tuya Modul) | Funkce | Popis |
| :--- | :--- | :--- | :--- |
| `GPIO 16` (RX) | `TXD1` (Pin 3) | UART data | Křížené zapojení |
| `GPIO 17` (TX) | `RXD1` (Pin 4) | UART data | Křížené zapojení |
| `GPIO 18` (CEN) | `CEN / RST` (Pin 1) | **Auto-Power / Reset** | **Umožňuje 100% automatický reset do bootloaderu** |
| `GND` | `GND` (Pin 8) | Zem | Společná zem |
| `3.3V` | `VCC / 3.3V` (Pin 7)| Napájení | Stabilní 3.3V z ESP |

> [!WARNING]
> Modul CB3S nesmí být připojen k 230V síti! Napájení je zajištěno výhradně z 3.3V pinu ESP32.

---

## Fáze 2: ESP32-C6 Smart Bridge logika ([src/main.cpp](file:///Users/miikue/Documents/GitHub/SMART-Ripper/src/main.cpp))

Firmware v ESP32-C6 funguje jako autonomní stavový automat:
1. **STANDBY:** Po zapnutí drží `GPIO 18 (CEN)` na `LOW`. CB3S je vypnutý, nehrozí žádné proudové rázy ani nežádoucí boot do Wi-Fi.
2. **HANDSHAKE / SYNC:** Jakmile Python skript ověří spojení nebo `bk7231tools` začne posílat synchronizační sekvence, ESP vyšle přesný resetovací pulz (100 ms `LOW` $\rightarrow$ `HIGH`).
3. **AUTO-RETRY:** Pokud modul neodpoví do 1.2 s, ESP pulz automaticky zopakuje.
4. **STREAMING:** Po detekci odpovědi přepne do plně transparentního obousměrného mostu s 512B buffery.
5. **AUTO-SLEEP:** Po dokončení čtení a 6 sekundách nečinnosti ESP modul opět bezpečně uspí (`CEN = LOW`).

---

## Fáze 3: Použití z počítače

### 1. Instalace závislostí
```bash
pip install -r requirements.txt
```

### 2. Spuštění zálohy (Hands-free)
```bash
python dump_firmware.py
```

Skript:
* Automaticky detekuje USB port ESP32-C6.
* Ověří spojení se Smart Bridge pomocí `PING` dotazu.
* Spustí čtení 2MB flash paměti bez nutnosti cokoliv mačkat nebo odpojovat.
* Po úspěšném stažení automaticky provede `dissect` a vypíše konfiguraci Tuya GPIO pinů.

### Užitečné přepínače:
```bash
# Pouze otestovat spojení a stav Smart Bridge:
python dump_firmware.py --test-bridge

# Ruční volba portu (pokud je připojeno více zařízení):
python dump_firmware.py -p /dev/cu.usbmodem1101

# Pouze analýza již existujícího dumpu:
python dump_firmware.py --dissect-only -o tuya_original_dump.bin
```