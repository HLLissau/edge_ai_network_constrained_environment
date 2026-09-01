# AGENTS.md

## Project context

This repository contains ESP32-S3 firmware for an edge device and a receiver. The project uses a direct peer-to-peer LoRa link, not LoRaWAN.

The current design goal is to send structured payloads over LoRa using a shared fragment protocol. The application logic should remain independent from the radio driver implementation.

## Current engineering decision

The team has decided to migrate from the custom low-level RFM96W register driver to RadioLib for the LoRa transport layer.

This is a direct-device custom protocol project, so RadioLib is the appropriate abstraction. Do not introduce LoRaWAN or gateway/network-stack complexity unless the project scope changes.

## Keep these architectural constraints

- Keep the current fragment protocol contract: `message_id`, `fragment_index`, `fragment_total`, and `data`.
- Keep the application-layer message logic separate from low-level radio driver code.
- Keep common RF configuration centralized and consistent across edge and receiver.
- Prefer a thin radio adapter interface around RadioLib rather than spreading RadioLib calls through the app.
- Maintain the existing shared-protocol and reassembly logic unless a bug is proven to be in that layer.

## Legacy cleanup expectations

- Remove legacy rawdata-specific code paths that are no longer part of the intended design.
- Remove duplicate send logic and unused dead branches.
- Eliminate stale functions, old comments, and old message types that are not part of the final architecture.
- Keep only the active supported payload flow unless the project explicitly reintroduces a new use case.

## Verification expectations

Before claiming the migration is successful:

1. both firmware targets compile
2. a tiny known-good packet succeeds over the radio
3. a fragmented packet succeeds and reassembles correctly
4. the project no longer contains active legacy send paths that are not part of the final design

## Key files to inspect first

- `common/message_protocol/message_protocol.c`
- `common/message_protocol/include/message_protocol.h`
- `edge/components/lora/lora_handler.c`
- `receiver/components/lora/lora_handler.c`
- `edge/main/edge_main.c`
- `receiver/main/receiver_main.c`
- `common/lora_config/include/lora_config.h`
- `edge/components/config/include/config.h`

## Working style

- Prefer small, targeted changes.
- Do not add broad refactors unless they directly support the RadioLib migration or cleanup.
- Keep changes minimal and architecture-aligned.
- If a bug seems to be in the radio driver layer, investigate there before touching higher-level protocol code.
