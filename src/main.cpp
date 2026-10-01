#include <Arduino.h>
#include <driver/gpio.h>

/**
 * SMART-Ripper: Autonomous Serial Bridge & Bootloader Synchronizer
 * 
 * Hardware Pin Mapping (ESP32-C6 DevKitC-1):
 * - GPIO 2  (Power / Reset) -> Target CB3S Pin 1 (CEN)
 * - GPIO 21 (UART TX)       -> Target CB3S Pin 15 (RX1 / P10)
 * - GPIO 20 (UART RX)       -> Target CB3S Pin 16 (TX1 / P11)
 * - GND                     -> Target CB3S Pin 9 (GND)
 * 
 * Operational Logic:
 * 1. STATE_IDLE: Holds Pin 2 LOW (target in reset/quiescent state).
 * 2. On receiving the initial byte stream from the host tool (bk7231tools):
 *    Executes a 120 ms low pulse on Pin 2 then releases it HIGH, perfectly
 *    synchronizing the target's ROM bootloader with incoming handshake frames.
 * 3. STATE_CONNECTED: Once the target responds with BkLinkCheckResp, the bridge
 *    locks into transparent pass-through mode until transmission is complete.
 */

#define TXD_PIN 21
#define RXD_PIN 20
#define POWER_PIN 2
#define BAUD_RATE 115200

#define BUFFER_SIZE 4096
static uint8_t buffer[BUFFER_SIZE];

enum BridgeState {
    STATE_IDLE,        // Target in reset, awaiting host commands
    STATE_CONNECTING,  // Reset triggered, bootloader handshake in progress
    STATE_CONNECTED    // Active link established, transparent pass-through
};

static BridgeState state = STATE_IDLE;
static unsigned long lastResetTime = 0;
static unsigned long lastActivityTime = 0;
static int retryCount = 0;

void powerOff() {
    digitalWrite(POWER_PIN, LOW);
}

void powerOn() {
    digitalWrite(POWER_PIN, HIGH);
}

void triggerReset() {
    powerOff();
    delay(120);
    powerOn();
    lastResetTime = millis();
}

void setup() {
    // Configure reset/power pin with maximum drive current
    pinMode(POWER_PIN, OUTPUT);
    gpio_set_drive_capability((gpio_num_t)POWER_PIN, GPIO_DRIVE_CAP_3);
    powerOff();

    // Native USB CDC port to host PC
    Serial.begin(BAUD_RATE);

    // UART1 interface to target module with enlarged 16KB buffers to prevent overrun
    Serial1.setRxBufferSize(16384);
    Serial1.setTxBufferSize(16384);
    Serial1.begin(BAUD_RATE, SERIAL_8N1, RXD_PIN, TXD_PIN);

    state = STATE_IDLE;
}

void loop() {
    unsigned long now = millis();

    // Forward data from host PC to target module
    int bytesFromPC = Serial.available();
    if (bytesFromPC > 0) {
        lastActivityTime = now;

        if (state == STATE_IDLE) {
            // Check for diagnostic bridge PING
            if (Serial.peek() == 'P') {
                String cmd = Serial.readStringUntil('\n');
                cmd.trim();
                if (cmd == "PING") {
                    Serial.println("PONG SMART-RIPPER READY");
                    return;
                }
            }

            // Initiate reset sequence synchronized with incoming flash tool packets
            triggerReset();
            state = STATE_CONNECTING;
            retryCount = 0;
        }

        int toRead = (bytesFromPC < BUFFER_SIZE) ? bytesFromPC : BUFFER_SIZE;
        int readBytes = Serial.readBytes((char*)buffer, toRead);
        if (readBytes > 0) {
            Serial1.write(buffer, readBytes);
        }
    }

    // Forward data from target module back to host PC
    int bytesFromTarget = Serial1.available();
    if (bytesFromTarget > 0) {
        lastActivityTime = now;

        // Lock connection state upon receiving any target response
        if (state == STATE_CONNECTING) {
            state = STATE_CONNECTED;
        }

        int toRead = (bytesFromTarget < BUFFER_SIZE) ? bytesFromTarget : BUFFER_SIZE;
        int readBytes = Serial1.readBytes((char*)buffer, toRead);
        if (readBytes > 0) {
            Serial.write(buffer, readBytes);
        }
    }

    // Handshake retry logic
    if (state == STATE_CONNECTING) {
        if (now - lastResetTime > 700) {
            if (retryCount < 8 && (now - lastActivityTime < 1500)) {
                retryCount++;
                triggerReset();
            } else if (retryCount >= 8) {
                state = STATE_CONNECTED;
            }
        }
    } else if (state == STATE_CONNECTED) {
        // Return to low-power idle state after 6 seconds of bus inactivity
        if (now - lastActivityTime > 6000) {
            powerOff();
            state = STATE_IDLE;
        }
    }
}