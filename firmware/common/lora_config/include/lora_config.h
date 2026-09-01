#ifndef LORA_CONFIG_H
#define LORA_CONFIG_H

// Shared RF configuration for the RFM96W / SX127x-based LoRa link.
// These values must match across edge and receiver firmware.
#define LORA_FREQUENCY        433.0f
#define LORA_BANDWIDTH        125.0f
#define LORA_SPREADING_FACTOR 12
#define LORA_CODING_RATE      5
#define LORA_TX_POWER         20
#define LORA_SYNC_WORD        0x12
#define LORA_PREAMBLE_LENGTH  8
#define LORA_SPI_CLOCK_SPEED  10000000  // 10 MHz shared SPI clock for RFM96W

#endif // LORA_CONFIG_H
