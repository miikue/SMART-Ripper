#include <Arduino.h>

/**
 * SMART-Ripper: ESP32-C6 Smart Serial Bridge pro Tuya CB3S (BK7231N)
 * S plně automatickým řízením napájení / bootloader resetu přes pin CEN.
 * 
 * Zapojení s Tuya CB3S:
 * ESP32-C6 GPIO 16 (RX)  -> CB3S TXD1 (kříženě)
 * ESP32-C6 GPIO 17 (TX)  -> CB3S RXD1 (kříženě)
 * ESP32-C6 GPIO 18 (CEN) -> CB3S CEN (Pin 1 - Reset / Chip Enable)
 * ESP32-C6 GND           -> CB3S GND
 * ESP32-C6 3.3V          -> CB3S 3.3V / VCC
 *
 * Funkce:
 * - V klidovém stavu (STANDBY) drží modul CB3S v resetu/vypnutý (CEN = LOW).
 * - Jakmile Python zahájí komunikaci (bk7231tools začne posílat sync pakety),
 *   ESP automaticky probudí CB3S přesným pulzem na CEN pinu do bootloaderu.
 * - Pokud se nepodaří synchronizovat hned, ESP automaticky opakuje resetovací pulz.
 * - Po dokončení vyčítání a nečinnosti (>6s) modul opět bezpečně vypne.
 */

#define RXD_PIN 16 // Připojit k CB3S TXD1
#define TXD_PIN 17 // Připojit k CB3S RXD1
#define CEN_PIN 18 // Připojit k CB3S CEN (Reset / Chip Enable)
#define BAUD_RATE 115200

#define BUFFER_SIZE 512
static uint8_t buffer[BUFFER_SIZE];

enum BridgeState {
    STATE_STANDBY,     // CB3S vypnutý (CEN LOW), čekáme na aktivitu z PC
    STATE_SYNCING,     // Poslán reset puls, čekáme na první odpověď bootloaderu
    STATE_STREAMING    // Spojení navázáno, probíhá plný přenos flash
};

static BridgeState currentState = STATE_STANDBY;
static unsigned long stateTimer = 0;
static unsigned long lastActivityTime = 0;
static int syncAttempts = 0;

void powerDownTarget() {
    digitalWrite(CEN_PIN, LOW);
}

void powerUpTarget() {
    digitalWrite(CEN_PIN, HIGH);
}

void pulseResetTarget() {
    powerDownTarget();
    delay(100);
    powerUpTarget();
}

void setup() {
    // Inicializace CEN pinu - výchozí stav: cíl je vypnutý (v resetu)
    pinMode(CEN_PIN, OUTPUT);
    powerDownTarget();

    // Inicializace USB CDC sériové linky k PC
    Serial.begin(BAUD_RATE);

    // Inicializace UART1 rozhraní k modulu CB3S
    Serial1.begin(BAUD_RATE, SERIAL_8N1, RXD_PIN, TXD_PIN);

    currentState = STATE_STANDBY;
}

void loop() {
    unsigned long now = millis();

    // 1. Zpracování příchozích dat z PC (bk7231tools nebo diagnostika)
    int bytesFromPC = Serial.available();
    if (bytesFromPC > 0) {
        lastActivityTime = now;

        // Pokud jsme ve standby režimu, zkontrolujeme zda nejde o diagnostický PING z Pythonu
        if (currentState == STATE_STANDBY) {
            if (Serial.peek() == 'P') {
                String cmd = Serial.readStringUntil('\n');
                cmd.trim();
                if (cmd == "PING") {
                    Serial.println("PONG SMART-RIPPER READY");
                    return;
                }
            }

            // Pokud to není PING, začal proces vyčítání flash (bk7231tools posílá sync pakety)
            // Automaticky oživíme a resetujeme CB3S do bootloader režimu:
            pulseResetTarget();
            currentState = STATE_SYNCING;
            stateTimer = now;
            syncAttempts = 1;
        }

        // Přečtení a přeposlání dat z PC do CB3S
        int toRead = (bytesFromPC < BUFFER_SIZE) ? bytesFromPC : BUFFER_SIZE;
        int readBytes = Serial.readBytes((char*)buffer, toRead);
        if (readBytes > 0) {
            Serial1.write(buffer, readBytes);
        }
    }

    // 2. Zpracování příchozích dat z CB3S (Beken BK7231N)
    int bytesFromCB3S = Serial1.available();
    if (bytesFromCB3S > 0) {
        lastActivityTime = now;

        // Pokud jsme čekali na synchronizaci a CB3S poslal data, link je aktivní!
        if (currentState == STATE_SYNCING) {
            currentState = STATE_STREAMING;
        }

        int toRead = (bytesFromCB3S < BUFFER_SIZE) ? bytesFromCB3S : BUFFER_SIZE;
        int readBytes = Serial1.readBytes((char*)buffer, toRead);
        if (readBytes > 0) {
            Serial.write(buffer, readBytes);
        }
    }

    // 3. Řízení automatického resetu a návratu do spánku
    if (currentState == STATE_SYNCING) {
        // Pokud PC aktivně posílá data, ale z CB3S nepřišla odpověď do 1200 ms:
        if (now - stateTimer > 1200) {
            if (syncAttempts < 6) {
                syncAttempts++;
                pulseResetTarget();
                stateTimer = now;
            } else {
                // Po 6 pokusech necháme cíl zapnutý a přejdeme do streamingu pro případ zpoždění
                currentState = STATE_STREAMING;
            }
        }
    } else if (currentState == STATE_STREAMING) {
        // Pokud po dobu 6 sekund neproběhne žádný přenos (dump dokončen),
        // bezpečně odpojíme cíl a přejdeme zpět do STANDBY
        if (now - lastActivityTime > 6000) {
            powerDownTarget();
            currentState = STATE_STANDBY;
        }
    }
}