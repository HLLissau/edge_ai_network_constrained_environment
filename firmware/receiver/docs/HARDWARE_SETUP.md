# Hardware Setup Guide - ESP32S3 LoRa Receiver

**DTU Masters Thesis Project: Embedded AI Edge Device Network**

---

## 📋 Overview

This document describes the hardware setup for the **ESP32S3-based LoRa receiver** that forwards JSON messages from edge devices to a laptop via UART-over-USB.

### System Components

| Component | Model | Role | Quantity |
|-----------|-------|------|----------|
| Microcontroller | ESP32S3 Dev Board | Main receiver processor | 1 |
| LoRa Module | RFM96W | 433 MHz LoRa transceiver | 1 |
| Antenna | 433 MHz antenna | RF signal transmission | 1 |
| USB Cable | USB-C to USB-A | Power + UART communication | 1 |

---

## 🔌 Wiring Connections

### ESP32S3 to RFM96W LoRa Module

| RFM96W Pin   | ESP32S3 GPIO | Function | Color (Recommended) | Notes |
|--------------|--------------|----------|-------------------|-------|
| **3.3V**     | 3.3V         | Power | Red | ⚠️ **3.3V ONLY - NOT 5V tolerant** |
| **GND**      | GND          | Ground | Black | Common ground |
| **NSS (CS)** | GPIO 8       | Chip Select | Orange | Active low SPI select (labeled NSS on module) |
| **SCK**      | GPIO 11      | SPI Clock | Yellow | Clock signal |
| **MISO**     | GPIO 12      | Master In Slave Out | Green | Data from LoRa to ESP32 |
| **MOSI**     | GPIO 13      | Master Out Slave In | Blue | Data from ESP32 to LoRa |
| **RST**      | GPIO 9       | Reset | Purple | Active high reset |
| **DIO0**     | GPIO 10      | Interrupt | White | Packet received indicator |

### Visual Connection Diagram

```
ESP32S3 Dev Board                      RFM96W LoRa Module
+------------------+                   +------------------+
|                  |                   |                  |
| 3.3V    ---------+------------------>| 3.3V (Pin 2,14)  |
| GND     ---------+------------------>| GND (Pin 1,15)   |
| GPIO 8  ---------+------------------>| NSS (Pin 6, CS)  |
| GPIO 11 ---------+------------------>| SCK (Pin 3)      |
| GPIO 12 <---------+------------------>| MISO (Pin 4)     |
| GPIO 13 ---------+------------------>| MOSI (Pin 5)     |
| GPIO 9  ---------+------------------>| RST (Pin 7)      |
| GPIO 10 <---------+------------------>| DIO0 (Pin 8)     |
|                  |                   |                  |
+------------------+                   +------------------+
         |                                     |
         v                                     v
    USB-C (to laptop)                    ANT (Pin 16)
```

---

## 🎯 ESP32S3 Pinout Reference

### ESP32S3 (Seed Studio Xiao ESP32S3)

```
                   +------------------+
                   |      ESP32S3      |
                   |                  |
      UART TX --- GPIO 43 |           | GPIO 44 --- UART RX
      LoRa CS  --- GPIO 8  |           | GPIO 9  --- LoRa RST
      LoRa SCK --- GPIO 11 |           | GPIO 10 --- LoRa IRQ
      LoRa MISO-- GPIO 12 |           | GPIO 13 --- LoRa MOSI
      LED       --- GPIO 2  |           | GPIO 45 --- (unused)
                   |                  |
                   +------------------+
                         USB-C
```

### RFM96W Pinout

> **Note**: The Chip Select pin is labeled **NSS** (Slave Select) on the RFM96W module, not CS. Use the labels on your physical module.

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
- **RFM96W**: 3.3V **ONLY** - connecting to 5V will damage the module
- **ESP32S3**: 3.3V or USB power (5V via USB is regulated internally)

### Current Requirements
| Component | Active Current | Peak Current | Notes |
|-----------|---------------|--------------|-------|
| ESP32S3 | ~80 mA | ~200 mA | Normal operation |
| RFM96W (RX) | ~10 mA | ~120 mA | Receiving mode |
| RFM96W (TX) | ~45 mA | ~450 mA | At 20 dBm TX power |

### Power Supply Recommendations
1. **USB Power**: Standard USB 2.0 (500 mA) is sufficient for receiver-only operation
2. **Battery Power**: Use 3.7V LiPo with voltage regulator if needed
3. **Decoupling Capacitors**: Add 10 µF + 0.1 µF capacitors near RFM96W power pins

---

## 📡 Antenna Setup

### Requirements
- **Frequency**: 434 MHz (must match LoRa module frequency; EU/DK SRD band 433.050-434.790 MHz)
- **Type**: Wire antenna, PCB antenna, or external antenna
- **Impedance**: 50 Ω (standard for RFM96W)

### Antenna Connection
1. Connect antenna to the RFM96W **ANT** pin
2. Ensure proper grounding - antenna ground should connect to module ground
3. Keep antenna away from metal objects and other electronics
4. For best range: use a proper 433 MHz dipole or monopole antenna

### Range Estimates (433 MHz)
| Environment | Expected Range |
|-------------|---------------|
| Indoor (line of sight) | 100-300 m |
| Urban (obstructed) | 500-1000 m |
| Rural (clear line of sight) | 2-5 km |
| Rural (elevated, clear) | 10-15 km |

*Range depends on TX power (10 dBm, EU/DK legal limit), spreading factor (12), bandwidth (125 kHz), and antenna quality*

---

## 🛠️ Physical Assembly Steps

### Step 1: Prepare Components
- [ ] ESP32S3 development board
- [ ] RFM96W LoRa module
- [ ] 433 MHz antenna
- [ ] Jumper wires (male-female or male-male as needed)
- [ ] Breadboard (optional, for prototyping)
- [ ] USB cable

### Step 2: Connect Power & Ground
1. Connect RFM96W **3.3V** pin to ESP32S3 **3.3V** pin
2. Connect RFM96W **GND** pin to ESP32S3 **GND** pin
3. Verify power connections before proceeding

### Step 3: Connect SPI Bus
1. Connect RFM96W **NSS** (Slave Select/CS) to ESP32S3 **GPIO 8**
2. Connect RFM96W **SCK** to ESP32S3 **GPIO 11**
3. Connect RFM96W **MISO** to ESP32S3 **GPIO 12**
4. Connect RFM96W **MOSI** to ESP32S3 **GPIO 13**

### Step 4: Connect Control Pins
1. Connect RFM96W **RST** to ESP32S3 **GPIO 9**
2. Connect RFM96W **DIO0** to ESP32S3 **GPIO 10**

### Step 5: Connect Antenna
1. Attach 433 MHz antenna to RFM96W **ANT** connector
2. Ensure secure connection

### Step 6: Verify All Connections
- [ ] All power connections correct (3.3V, GND)
- [ ] All SPI connections correct (NSS/CS, SCK, MISO, MOSI)
- [ ] All control connections correct (RST, DIO0)
- [ ] Antenna securely connected to ANT pin
- [ ] No loose connections

---

## 🔍 Connection Verification

### Visual Checklist
- [ ] No wires are connected to 5V on RFM96W
- [ ] All connections match the wiring table
- [ ] No short circuits between adjacent pins
- [ ] Antenna is connected

### Multimeter Checks (Optional)
1. **Continuity Test**: Verify GND connections between ESP32S3 and RFM96W
2. **Voltage Test**: Measure 3.3V at RFM96W power pin
3. **SPI Lines**: Verify no shorts between SPI signal lines

---

## 💡 Troubleshooting

### Common Issues

| Symptom | Likely Cause | Solution |
|---------|--------------|----------|
| No power to RFM96W | Wrong voltage or loose connection | Check 3.3V connection |
| ESP32S3 not detected by laptop | USB cable issue | Try different cable, check port |
| LoRa not receiving | Incorrect SPI wiring | Verify NSS/CS, SCK, MISO, MOSI |
| Garbled data | Wrong baud rate or UART pins | Check UART configuration |
| RFM96W gets hot | Connected to 5V | **IMMEDIATELY DISCONNECT** - use 3.3V only |
| No messages received | Antenna not connected or wrong frequency | Check antenna and LoRa config |

### Debugging Tips
1. **Check Serial Monitor**: `idf.py --port /dev/ttyUSB0 monitor`
2. **Verify Firmware**: Ensure production code is flashed (not PoC/test mode)
3. **Test UART First**: Confirm UART communication works before LoRa
4. **Check LED**: GPIO 2 LED should blink on activity

---

## 📄 Configuration Reference

### Firmware Configuration (sdkconfig.defaults)
```ini
# SPI Configuration
CONFIG_LORA_SPI_HOST=SPI2_HOST
CONFIG_LORA_SCK_PIN=11
CONFIG_LORA_MISO_PIN=12
CONFIG_LORA_MOSI_PIN=13
CONFIG_LORA_CS_PIN=8

# LoRa Parameters
CONFIG_LORA_FREQUENCY=434.0
CONFIG_LORA_SPREADING_FACTOR=12
CONFIG_LORA_BANDWIDTH=125.0
CONFIG_LORA_CODING_RATE=5
CONFIG_LORA_TX_POWER=20
CONFIG_LORA_SYNC_WORD=0x12
```

### Changing Parameters
To modify LoRa settings (frequency, power, etc.):
1. Edit `sdkconfig.defaults`
2. Run `idf.py menuconfig` for interactive configuration
3. Rebuild and flash firmware

---

## 🎓 Additional Resources

- [RFM96W Datasheet](https://www.hoperf.com/upload/rf/RFM95_96_97_98W.pdf)
- [ESP32S3 Technical Reference](https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf)
- [LoRa Modulation Guide](https://www.semtech.com/uploads/documents/AN1200.22_LR.pdf)

---

**Document Version**: 1.1  
**Last Updated**: 2026-08-24  
**Author**: DTU Masters Thesis - Embedded AI Edge Device Project
