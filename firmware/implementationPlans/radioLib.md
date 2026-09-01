# RadioLib migration and legacy cleanup plan

## Goal

Replace the custom RFM96W register-level LoRa driver with a proven public radio library, while preserving the application-layer protocol and cleaning up legacy code paths that are no longer needed.

This project is a direct device-to-device LoRa link, not a LoRaWAN network. For that use case, RadioLib is the correct fit.

---

## Why this migration is justified

The current implementation is spending effort on low-level radio correctness instead of on the actual application logic. The communication layer is already separated fairly well, but the hardware driver layer is brittle and is a common source of issues around:

- TX_DONE timeout handling
- FIFO address pointer state
- IRQ flag clearing
- RX buffer length mismatches
- register sequencing and timing
- mode transitions between STDBY / TX / RX

A mature library like RadioLib reduces this risk substantially while preserving the project’s custom packet structure and fragmentation logic.

---

## Decision

Use RadioLib for peer-to-peer LoRa communication.

Do not move this project to LoRaWAN unless the scope changes to include gateways, network servers, and cloud interoperability.

---

## Scope of work

### Phase 1: Establish the target architecture

1. Define the new radio abstraction boundary.
   - Edge and receiver keep their app logic.
   - Both projects use a shared radio wrapper or common driver interface.
   - The higher-level packet protocol stays the same.

2. Decide on the library and module type.
   - Use RadioLib with the SX127x family (RFM96W is compatible).
   - Configure the module as a raw packet radio, not a LoRaWAN node.

3. Freeze the current packet contract.
   - Keep `message_id`, `fragment_index`, `fragment_total`, and `data`.
   - Keep fragment reassembly logic as-is unless it exposes bugs during validation.

4. Document the target behavior.
   - one-way raw packet transfers
   - no gateway or join procedure
   - explicit fragmentation over LoRa
   - receiver validates and reassembles payloads

---

### Phase 2: Remove legacy and duplicate code paths

1. Audit the legacy message code.
   - Find old rawdata/send_image_payload/send_result_payload variations.
   - Remove or isolate code that is no longer used.
   - Keep only the active payload paths required for validation.

2. Remove outdated assumptions.
   - eliminate rawdata-specific logic if it is not part of the actual product architecture
   - remove unused PoC/test generator code that is no longer needed in production mode
   - delete dead functions, stale comments, and unused config values

3. Consolidate the shared config.
   - Keep only one canonical LoRa configuration source.
   - Ensure edge and receiver use the same frequency, SF, BW, CR, sync word, and preamble values.

4. Clean the application layering.
   - app logic should not directly manipulate radio registers
   - the driver layer should expose `init`, `send`, `receive`, and `available`
   - protocol code should stay above the radio adapter

---

### Phase 3: Replace the custom driver with RadioLib

1. Add the RadioLib dependency to both edge and receiver builds.
   - Use the project dependency mechanism supported by the ESP-IDF environment.
   - Verify the library matches the ESP32-S3 toolchain and the RFM96W/SX127x module.

2. Create a thin radio adapter.
   - `lora_send(const char* payload)`
   - `lora_receive(char* buffer, size_t buffer_size)`
   - `lora_available()`
   - `lora_init()`

3. Port configuration values.
   - frequency = 433.0 MHz
   - bandwidth = 125 kHz
   - spreading factor = 12
   - coding rate = 4/5
   - sync word = 0x12
   - power = 20 dBm
   - preamble length = 8

4. Validate raw packet reliability.
   - small known-good payload first
   - then one fragment packet
   - then multi-fragment message path

5. Preserve the fragmented message format.
   - no change in JSON structure or fragment semantics unless required by a discovered platform bug

---

### Phase 4: Simplify the software surface

1. Disable unnecessary paths.
   - remove unused image payload generators unless actively needed
   - focus runtime code on the supported message types
   - keep only the active send path under test

2. Remove duplicate send logic.
   - there should be a single function that creates fragments and transmits them in a standardized way
   - the edge main loop should not branch between multiple unrelated send implementations

3. Remove stale reporting and debug-only paths.
   - old stats counters for unsupported message types should be deleted
   - production code should avoid PoC-specific branching that is no longer relevant

---

### Phase 5: Verification before claiming success

1. Unit test the protocol layer.
   - the fragment builder/reassembler should still pass the existing protocol tests
   - validate edge cases: empty payload, single packet, boundary conditions, invalid JSON

2. Validate the raw radio path.
   - send a tiny fixed ASCII packet
   - verify exact byte-for-byte payload integrity
   - confirm no deterministic corruption offset remains

3. Validate the fragment path.
   - send a small JSON fragment packet
   - verify reassembly on receiver
   - confirm message_id and fragmentation metadata survive without corruption

4. Validate a real payload.
   - send a compact result message
   - then a larger fragmented result message
   - finally reintroduce the image path only after the transport is proven stable

5. Confirm full regression coverage.
   - compile both firmware targets
   - confirm no leftover legacy function calls remain
   - confirm no stale rawdata code is still active

---

## Recommended migration sequence

### Step 1: freeze current working contract
- confirm the protocol and packet structure are stable
- note the exact valid packet sizes and limits
- identify all app paths that still depend on the legacy driver

### Step 2: implement RadioLib adapter
- keep the public API shape compatible with the current code
- integrate a minimal radio wrapper that hides the library internals

### Step 3: run simple link validation
- one packet, exact bytes, no fragmentation
- then a two-fragment example
- then a larger result message

### Step 4: clean the project
- remove duplicate send methods and old dead paths
- remove legacy rawdata code and stale variables
- centralize common config and radio settings

### Step 5: reintroduce image payload transfer
- only after the transport is demonstrably stable
- test as a fragmented image message using the same underlying protocol

---

## Cleanup checklist

- remove legacy rawdata-specific helpers
- remove dead message generation paths not used in the final application
- keep only the active protocol and supported payload types
- remove duplicate send loops from edge main
- centralize all LoRa RF settings in common config
- ensure radio driver code is isolated from higher-level message logic
- delete stale comments that describe old architecture decisions
- remove any unused compile-time flags or testing branches

---

## Success criteria

The migration is successful when all of the following are true:

- RadioLib is handling the actual LoRa transport
- the custom fragment protocol still works reliably
- no legacy rawdata/send_image_payload loops are active unless explicitly needed
- both edge and receiver compile cleanly
- a minimal real packet is received and validated byte-for-byte
- larger fragmented messages are successfully reassembled
- the project is reduced to the intended final architecture

---

## Notes

This is a refactor with a clear boundary: keep all application-layer protocol behavior, but replace the low-level radio transport with a trusted library. That is a better engineering choice than continuing to debug custom register-level RFM96W behavior in a project whose main goal is higher-level data transmission.
