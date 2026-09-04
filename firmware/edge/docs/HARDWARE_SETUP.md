# Hardware Setup Guide - ESP32S3 Edge Device

**DTU Masters Thesis Project: Embedded AI Edge Device Network**

---

## 📋 Overview

This document describes the hardware setup for the **ESP32S3-based edge device** that performs sensor data capture, AI inference (future), and transmits JSON messages via LoRa (RFM96W 433 MHz) to the receiver device.

### System Components

| Component | Model | Role | Quantity |
|-----------|-------|------|----------|
| Microcontroller | Seed Studio Xiao ESP32S3 Sense | Main edge processor | 1 |
| LoRa Module | RFM96W | 433 MHz LoRa transceiver | 1 |
| Antenna | 433 MHz antenna | RF signal transmission | 1 |
| USB Cable | USB-C to USB-A | Power + UART debugging | 1 |
| Camera Module | OV2640 (future) | Image capture | 1 (optional) |
| Microphone Module | INMP441 (future) | Audio capture | 1 (optional) |

---

## 🔌 Wiring Connections

### ESP32S3 to RFM96W LoRa Module

| RFM96W Pin   | ESP32S3 GPIO | Xiao Pin Label | Function | Color (Recommended) | Notes |
|--------------|--------------|----------------|----------|-------------------|-------|
| **3.3V**     | 3.3V         | 3V3            | Power               | Red | ⚠️ **3.3V ONLY - NOT 5V tolerant** |
| **GND**      | GND          | GND            | Ground              | Black(Brown) | Common ground |
| **NSS (CS)** | GPIO 4       | **D3**         | Chip Select         | Orange | Active low SPI select |
| **SCK**      | GPIO 7       | **D8**         | SPI Clock           | Yellow | Clock signal |
| **MISO**     | GPIO 6       | **D5**         | Master In Slave Out | Green | Data from LoRa to ESP32 |
| **MOSI**     | GPIO 5       | **D4**         | Master Out Slave In | Blue | Data from ESP32 to LoRa |
| **RST**      | GPIO 3       | **D2**         | Reset               | Purple | Active high reset |
| **DIO0**     | GPIO 1       | **D0**         | Interrupt           | Grey | Transmission complete indicator |

### Visual Connection Diagram

```
Seed Studio Xiao ESP32S3 Sense      RFM96W LoRa Module
+------------------+               +------------------+
|                  |               |                  |
| 3.3V    ---------+-------------->| 3.3V (Pin 2,14)  |
| GND     ---------+-------------->| GND (Pin 1,15)   |
| GPIO 4  ---------+-------------->| NSS (Pin 6, CS)  |
| GPIO 7  ---------+-------------->| SCK (Pin 3)      |
| GPIO 6  <---------+-------------->| MISO (Pin 4)     |
| GPIO 5  ---------+-------------->| MOSI (Pin 5)     |
| GPIO 3  ---------+-------------->| RST (Pin 7)      |
| GPIO 1  <---------+-------------->| DIO0 (Pin 8)     |
|                  |               |                  |
+------------------+               +------------------+
         |                             |
         v                             v
    USB-C (to laptop)              ANT (Pin 16)
```

---

## 🎯 ESP32S3 Pinout Reference

### ESP32S3 (Seed Studio Xiao ESP32S3 Sense)

> **Pin Availability**: The Xiao ESP32S3 Sense exposes **GPIO 1-21** as physical pins labeled D0-D21. GPIO 43/44 are internal (USB CDC only) and not available for external wiring.

**Updated Physical Pin to GPIO Mapping (Lower Numbers):**
| Xiao Pin Label | ESP32S3 GPIO | Function |
|----------------|--------------|----------|
| **D0**         | GPIO 1       | LoRa DIO0 (IRQ) |
| **D1**         | GPIO 2       | User LED |
| **D2**         | GPIO 3       | LoRa RST |
| **D3**         | GPIO 4       | LoRa CS (NSS) |
| **D4**         | GPIO 5       | LoRa MOSI |
| **D5**         | GPIO 6       | LoRa MISO |
| **D6**         | GPIO 43      | USB TX (internal) |
| **D7**         | GPIO 44      | USB RX (internal) |
| **D8**         | GPIO 7       | LoRa SCK |
| D9-D21        | GPIO 8-21    | Available for future use |

```
                   +------------------+
                   |      ESP32S3      |
                   |                  |
      LoRa CS  --- GPIO 4  |           | GPIO 3  --- LoRa RST
      LoRa SCK --- GPIO 7  |           | GPIO 2  --- LED
      LoRa MISO-- GPIO 6  |           | GPIO 1  --- LoRa IRQ
      LoRa MOSI-- GPIO 5  |           | GPIO 14 --- (unused)
                   |                  |
                   +------------------+
                         USB-C
```

> **Note**: The Xiao ESP32S3 Sense uses **USB CDC** on GPIO 43 (TX) and 44 (RX) for UART-over-USB to laptop. This is the default USB serial interface and requires no physical wiring. The board exposes **GPIO 1-21** as physical pins.

### RFM96W Pinout

> **Note**: The Chip Select pin is labeled **NSS** (Slave Select) on the RFM96W module, not CS. Use the labels on your physical module.
>
> **Xiao ESP32S3 Sense Pin Mapping**: Physical pins D0-D8 correspond to ESP32S3 GPIO 1-7. All LoRa connections now use lower GPIO numbers (1, 3-7).
>
> **Correction (v1.1)**: The visual connection diagram previously showed GPIO 8 for NSS/CS - this was incorrect. The correct pin is **GPIO 4 (D3)**. Ensure your wiring matches the table and updated diagram.

```
          +------------------+
          |      RFM96W      |
          |                  |
    GND  | 1  +-----+ 16 | ANT
    3.3V | 2  |     | 15 | GND
    SCK  | 3  |     | 14 | 3.3V
    MISO | 4  |     | 13 | DIO5
    MOSI | 5  |     | 12 | DIO4
    NSS  | 6  |     | 11 | DIO3
    RST  | 7  |     | 10 | DIO2
    DIO0 | 8  |     | 9  | DIO1
          +------------------+
```

---

## ⚡ Power Considerations

### Voltage Requirements
- **RFM96W**: 3.3V **ONLY** - connecting to 5V will permanently damage the module
- **Xiao ESP32S3 Sense**: 3.3V or USB power (5V via USB is regulated internally)
- **Camera/Mic (future)**: 3.3V from ESP32S3

### Current Requirements
| Component | Active Current | Peak Current | Notes |
|-----------|---------------|--------------|-------|
| Xiao ESP32S3 | ~80 mA | ~200 mA | Normal operation |
| RFM96W (RX) | ~10 mA | ~120 mA | Receiving mode |
| RFM96W (TX) | ~45 mA | ~450 mA | At 20 dBm TX power |
| Camera (future) | ~100 mA | ~200 mA | During image capture |

### Power Supply Recommendations
1. **USB Power**: Standard USB 2.0 (500 mA) is sufficient for edge device with LoRa
2. **Battery Power**: Use 3.7V LiPo with voltage regulator for portable operation
3. **Decoupling Capacitors**: Add 10 µF + 0.1 µF capacitors near RFM96W power pins
4. **Current Margin**: For future sensor additions, consider 1A power supply

---

## 📡 Antenna Setup

### Requirements
- **Frequency**: 434 MHz (must match LoRa module frequency; EU/DK SRD band 433.050-434.790 MHz)
- **Type**: Wire antenna, PCB antenna, or external antenna
- **Impedance**: 50 Ω (standard for RFM96W)

### Antenna Connection
1. Connect antenna to the RFM96W **ANT** pin (Pin 16)
2. Ensure proper grounding - antenna ground should connect to module ground
3. Keep antenna away from metal objects and other electronics
4. For best range: use a proper 433 MHz dipole or monopole antenna
5. Maintain vertical orientation for optimal signal propagation

### Range Estimates (433 MHz)
| Environment | Expected Range |
|-------------|---------------|
| Indoor (line of sight) | 100-300 m |
| Urban (obstructed) | 500-1000 m |
| Rural (clear line of sight) | 2-5 km |
| Rural (elevated, clear) | 10-15 km |

*Range depends on TX power (10 dBm, EU/DK legal limit), spreading factor (12), bandwidth (125 kHz), antenna quality, and receiver sensitivity*

---

## 🛠️ Physical Assembly Steps

### Step 1: Prepare Components
- [ ] Seed Studio Xiao ESP32S3 Sense board
- [ ] RFM96W LoRa module
- [ ] 433 MHz antenna
- [ ] Jumper wires (male-female or male-male as needed)
- [ ] Breadboard (optional, for prototyping)
- [ ] USB-C cable

### Step 2: Connect Power & Ground
1. Connect RFM96W **3.3V** pin to Xiao ESP32S3 **3.3V** pin
2. Connect RFM96W **GND** pin to Xiao ESP32S3 **GND** pin
3. **Double-check**: Verify 3.3V and GND connections before proceeding

### Step 3: Connect SPI Bus
1. Connect RFM96W **NSS** (Slave Select/CS) to Xiao ESP32S3 **GPIO 4 (D3)**
2. Connect RFM96W **SCK** to Xiao ESP32S3 **GPIO 7 (D8)**
3. Connect RFM96W **MISO** to Xiao ESP32S3 **GPIO 6 (D5)**
4. Connect RFM96W **MOSI** to Xiao ESP32S3 **GPIO 5 (D4)**

### Step 4: Connect Control Pins
1. Connect RFM96W **RST** to Xiao ESP32S3 **GPIO 3 (D2)**
2. Connect RFM96W **DIO0** to Xiao ESP32S3 **GPIO 1 (D0)**

### Step 5: Connect Antenna
1. Attach 433 MHz antenna to RFM96W **ANT** connector
2. Ensure secure connection - antenna should not be loose

### Step 6: Verify All Connections
- [ ] All power connections correct (3.3V, GND)
- [ ] All SPI connections correct (NSS/CS, SCK, MISO, MOSI)
- [ ] All control connections correct (RST, DIO0)
- [ ] Antenna securely connected to ANT pin
- [ ] No loose connections
- [ ] No wires connected to 5V on RFM96W

---

## 🔍 Connection Verification

### Visual Checklist
- [ ] No wires are connected to 5V on RFM96W (3.3V only!)
- [ ] All connections match the wiring table above
- [ ] No short circuits between adjacent pins
- [ ] Antenna is properly connected
- [ ] USB cable is connected to laptop for power and debugging

### Multimeter Checks (Optional)
1. **Continuity Test**: Verify GND connections between ESP32S3 and RFM96W
2. **Voltage Test**: Measure exactly 3.3V at RFM96W power pin
3. **SPI Lines**: Verify no shorts between SPI signal lines (NSS, SCK, MISO, MOSI)

---

## 💡 Troubleshooting

### Common Issues

| Symptom | Likely Cause | Solution |
|---------|--------------|----------|
| No power to RFM96W | Wrong voltage or loose connection | Check 3.3V connection |
| ESP32S3 not detected by laptop | USB cable issue | Try different cable, check port |
| LoRa not transmitting | Incorrect SPI wiring | Verify NSS/CS, SCK, MISO, MOSI |
| No UART output | Wrong UART pins | Check GPIO 43/44 (USB CDC) |
| RFM96W gets hot | Connected to 5V | **IMMEDIATELY DISCONNECT** - use 3.3V only |
| Messages not received | Antenna not connected or wrong frequency | Check antenna and LoRa config |
| LED not blinking | Incorrect GPIO 2 connection | Check LED wiring |

### Debugging Tips
1. **Check Serial Monitor**: `idf.py --port COM7 monitor` (replace COM7 with your port)
2. **Verify Firmware**: Ensure edge firmware is flashed (check for startup messages)
3. **Test UART First**: Confirm UART communication works via serial monitor
4. **Check LED**: GPIO 2 LED should blink on message transmission
5. **Verify LoRa Config**: Ensure frequency, sync word, and spreading factor match receiver

---

## 📄 Configuration Reference

### Firmware Configuration (sdkconfig.defaults)
```ini
# Target Chip
CONFIG_IDF_TARGET=esp32s3

# SPI Configuration (LOWER GPIO NUMBERS)
CONFIG_LORA_SPI_HOST=SPI2_HOST
CONFIG_LORA_SCK_PIN=7   # D8
CONFIG_LORA_MISO_PIN=6  # D5
CONFIG_LORA_MOSI_PIN=5  # D4
CONFIG_LORA_CS_PIN=4    # D3
CONFIG_LORA_RST_PIN=3   # D2
CONFIG_LORA_IRQ_PIN=1   # D0

# LoRa Parameters (MUST MATCH RECEIVER)
CONFIG_LORA_FREQUENCY=434.0
CONFIG_LORA_SPREADING_FACTOR=12
CONFIG_LORA_BANDWIDTH=125.0
CONFIG_LORA_CODING_RATE=5
CONFIG_LORA_TX_POWER=20
CONFIG_LORA_SYNC_WORD=0x12
CONFIG_LORA_PREAMBLE_LENGTH=8

# UART Configuration (USB CDC - internal, uses GPIO 43/44)
CONFIG_USB_CDC_ENABLE=y
CONFIG_UART_BAUD_RATE=115200

# Test Mode
CONFIG_TEST_MESSAGE_INTERVAL_MS=2000
```

### Critical: Matching Receiver Configuration
For LoRa communication to work, the following **must match** between edge and receiver:
- Frequency: 434.0 MHz
- Sync Word: 0x12
- Spreading Factor: 12
- Bandwidth: 125.0 kHz
- Coding Rate: 5
- SPI Host: SPI2_HOST (both devices)

### Changing Parameters
To modify LoRa settings:
1. Edit `sdkconfig.defaults`
2. Run `idf.py menuconfig` for interactive configuration
3. Rebuild and flash firmware

---

## 🎓 Additional Resources

- [RFM96W Datasheet](https://www.hoperf.com/upload/rf/RFM95_96_97_98W.pdf)
- [ESP32S3 Technical Reference](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf)
- [Seed Studio Xiao ESP32S3 Sense](https://wiki.seeedstudio.com/XIAO_ESP32S3_Sense/)
- [LoRa Modulation Guide](https://www.semtech.com/uploads/documents/AN1200.22_LR.pdf)

---

## 📝 Notes for Edge Device

### Key Differences from Receiver
| Aspect | Edge Device | Receiver |
|--------|--------------|----------|
| Primary Role | Transmit sensor/AI data | Receive and forward to laptop |
| LoRa Direction | TX (transmit) | RX (receive) |
| DIO0 Usage | Transmission complete | Packet received |
| UART Usage | Debugging only | Data forwarding to laptop |

### Future Sensor Integration
The Xiao ESP32S3 Sense includes:
- **OV2640 Camera**: 2MP camera for image capture
- **Digital Microphone**: For audio capture
- **8MB PSRAM**: For AI model storage
- **WiFi/BLE**: Disabled in current firmware, available for future use

To enable sensors:
1. Connect camera module to camera interface
2. Connect microphone to I2S interface
3. Enable in `sdkconfig`: `CONFIG_CAMERA_ENABLED=y`
4. Implement data capture in firmware

---

**Document Version**: 1.1  
**Last Updated**: 2026-08-25  
**Author**: DTU Masters Thesis - Embedded AI Edge Device Project  
**Change**: Fixed NSS/CS pin in visual diagram (was GPIO 8, now GPIO 4/D3 to match table and firmware config)
