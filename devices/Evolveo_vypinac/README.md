# EVOLVEO Smart Switch (Model: ACS-TS-DS) - 2-Gang Wall Switch

This document provides a technical overview, pinout reference, and installation guide for reverse engineering and flashing the **EVOLVEO Smart Switch ACS-TS-DS** with **OpenBeken** firmware.

---

## 1. Technical Specifications

| Parameter | Specification |
| :--- | :--- |
| **Manufacturer / Importer** | Abacus Electric, s.r.o. / EVOLVEO (Czech Republic) |
| **Model** | **ACS-TS-DS** |
| **Part No. / Lot** | SW-EB20-012/2312 \| Lot: 24-01 |
| **Input Voltage** | AC 100–240 V, 50/60 Hz (Neutral wire required) |
| **Rated Load** | Max. 2× 10 A (resistive load), LED 2× 2 A |
| **PCB Marking** | `SW-EB30 V1.0` (Revision date: 2023-12-13) |
| **Wi-Fi Module** | **Tuya CB3S** (Microcontroller: **Beken BK7231N**, 2 MB Flash) |
| **Original Platform** | Tuya Smart / Smart Life (firmware v1.3.5) |
| **Custom Firmware** | **OpenBeken** (`OpenBK7231N_QIO_1.18.315.bin`) |

### Hardware Photographic Documentation
* [IMG_5795.jpg](IMG_5795.jpg) – Enclosure label and terminal markings (N, L1 OUT, L2 OUT, L IN).
* [IMG_5800.jpg](IMG_5800.jpg) – Tuya CB3S module top shield and serial codes.
* [IMG_6078.jpg](IMG_6078.jpg) – CB3S pin definitions and trace routing.
* [IMG_5798.jpg](IMG_5798.jpg) – Main PCB with tactile switches and SMD LEDs.
* [IMG_6079.jpg](IMG_6079.jpg) – Assembled verification setup wired to the ESP32-C6 bridge.

---

## 2. Pinout & GPIO Mapping

Extracted and decrypted from the factory Tuya flash storage (`user_param_key`):

| MCU Pin | CB3S Pin | OpenBeken Role | Channel | Function Description |
| :---: | :---: | :---: | :---: | :--- |
| **P14** | Pin 12 | `Rel` | **1** | Relay 1 output control (L1 OUT) |
| **P26** | Pin 13 | `Rel` | **2** | Relay 2 output control (L2 OUT) |
| **P7** | Pin 3 | `Btn_ImmediateClick` *(or `Btn`)* | **1** | Push button 1 (left tactile switch SW1) |
| **P10** | Pin 15 (RX1) | `Btn_ImmediateClick` *(or `Btn`)* | **2** | Push button 2 (right tactile switch) |
| **P11** | Pin 16 (TX1) | `LED` | **1** | Channel 1 green status LED (active high, on when relay closed) |
| **P9** | Pin 7 | `LED` | **2** | Channel 2 green status LED (active high, on when relay closed) |
| **P6** | Pin 14 | `WifiLED_n` *(or `None`)* | **0** | Wi-Fi status indicator LED (active low) |
| **CEN** | Pin 1 | *Reset* | – | Hardware chip reset (pull LOW to enter download mode) |
| **3V3** | Pin 8 | *VCC* | – | Logic power supply (+3.3 V) |
| **GND** | Pin 9 | *GND* | – | Common ground |

---

## 3. Flashing Wiring Diagram (ESP32-C6 Bridge)

```text
       ESP32-C6 Bridge                               Tuya CB3S (Wall Switch)
   +-----------------------------+               +-----------------------------+
   | - 3.3V (Left header, pin 2) | ------------> | Pin 8  (3V3 / VCC)          |
   | - GND  (Left header, pin 1) | ------------> | Pin 9  (GND)                |
   | - Pin 2  (Right header, GPIO 2)| ----------> | Pin 1  (CEN / Reset)        |
   | - Pin 21 (Right header, GPIO 21)| ---------> | Pin 15 (RX1 / P10)          |
   | - Pin 20 (Right header, GPIO 20)| <--------- | Pin 16 (TX1 / P11)          |
   +-----------------------------+               +-----------------------------+
```

> [!CAUTION]
> **Safety Warning:**
> Disconnect the switch from AC mains power before opening the enclosure. Power the module strictly from the 3.3 V rail of the ESP32.

---

## 4. OpenBeken Configuration

### JSON Template
File: [openbeken_template.json](openbeken_template.json)

```json
{
  "vendor": "Tuya",
  "bnum": "CB3S 2-Gang Switch",
  "version": "1.0.0",
  "pins": {
    "14": "Rel;1",
    "26": "Rel;2",
    "7": "Btn_ImmediateClick;1",
    "10": "Btn_ImmediateClick;2",
    "11": "LED;1",
    "9": "LED;2",
    "6": "WifiLED_n;0"
  }
}
```

### Direct HTTP Backlog Provisioning
After connecting the switch to your local network, enter the following URL into your browser:

```text
http://<DEVICE_IP>/cm?cmnd=backlog setPinRole 14 Rel; setPinChannel 14 1; setPinRole 26 Rel; setPinChannel 26 2; setPinRole 7 Btn_ImmediateClick; setPinChannel 7 1; setPinRole 10 Btn_ImmediateClick; setPinChannel 10 2; setPinRole 11 LED; setPinChannel 11 1; setPinRole 9 LED; setPinChannel 9 2; setPinRole 6 WifiLED_n; setPinChannel 6 0; setFlag 35 1; restart
```

### Behavioral Tuning
1. **Zero Button Latency:**
   * Using the `Btn_ImmediateClick` role triggers relay toggling immediately on button press, bypassing the ~300 ms multi-click detection window.
2. **LED Backlight Customization:**
   * **Wi-Fi Indicator:** To permanently disable the Wi-Fi status LED, set pin **P6** to **`None`** in the pin configuration.
   * **Button LEDs:** To keep the switches completely dark when off or in general, set pins **P9** and **P11** to **`None`**.

---

## 5. Home Assistant Integration (MQTT)

1. Under OpenBeken's **Config** -> **Configure MQTT**, input your Home Assistant broker IP, port 1883, and user credentials.
2. Trigger discovery publication via HTTP:
   ```text
   http://<DEVICE_IP>/cm?cmnd=ScheduleHADiscovery 1
   ```
3. In Home Assistant, navigate to **Settings** -> **Devices & Services** -> **MQTT**.
4. The device **`obk0D49F6F7`** will appear automatically with two independent switches, signal diagnostic sensors, chip temperature, and uptime metrics.
