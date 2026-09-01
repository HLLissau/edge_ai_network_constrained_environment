# Implementation Plan: Separate Edge and Receiver Firmware Projects with Shared Common Protocol Layer

## Objective

Keep the edge device and receiver device as two separate ESP-IDF firmware projects, while reducing code duplication by extracting only the shared protocol and packet-handling logic into a common layer.

This decision is intentional: the two firmware images have different responsibilities and should remain separate at the project level.

---

## Why this architecture is preferred

### 1. The edge and receiver devices do different jobs

The edge firmware is responsible for:
- AI inference
- generating result or raw-data payloads
- transmitting via LoRa
- camera/sensor input and edge-specific tasks

The receiver firmware is responsible for:
- receiving LoRa packets
- collecting fragments
- reassembling complete messages
- forwarding completed messages over UART to the laptop

Because their runtime responsibilities differ substantially, keeping separate firmware images avoids unnecessary conditional logic, hidden state, and board-role branching.

### 2. A single project would increase complexity

Combining both roles into one project would likely require:
- compile-time conditionals to select edge vs receiver behavior
- duplicate hardware initialization logic
- different task sets and priorities in the same binary
- extra complexity during flashing and debugging
- harder validation and deployment for each board

This is not a cleaner embedded architecture.

### 3. Shared logic should be centralized, not the entire app

The right balance is:
- separate project for edge firmware
- separate project for receiver firmware
- shared common module for protocol and message utilities

This preserves clear responsibilities while reducing duplication.

---

## Target architecture

### Top-level structure

- edge/
  - CMakeLists.txt
  - main/
    - edge_main.c
  - components/
    - ai_inference/
    - camera/
    - config/
    - lora/
    - message/
    - uart/
    - ...

- receiver/
  - CMakeLists.txt
  - main/
    - receiver_main.c
  - components/
    - config/
    - lora/
    - message/
    - uart/
    - statistics/
    - ...

- common/
  - message_protocol/
    - include/
    - src/
  - or an equivalent shared library component used by both projects

---

## Shared/common layer responsibilities

The common layer should contain only the logic that is truly identical between both projects.

### Message protocol utilities
- JSON generation and validation helpers
- message type detection
- shared message definitions
- timestamp helpers
- duplicate-string utilities

### Packet and fragment logic
- LoRa payload wrapper format
- fragment metadata structure
- fragment packet creation
- fragment parsing
- fragment reassembly
- fragment-freeing utilities

### LoRa protocol conventions
- standard message wrapper format used on both sides
- shared naming and field conventions
- fragment count/index metadata rules
- expected payload limits

### Validation logic
- checking whether a message is valid JSON
- validating fragment packet structure
- validating recovered payload structure
- shared message-type detection helpers

### Do not place here
- edge AI inference code
- receiver UART forwarding code
- board-specific GPIO configuration
- camera initialization
- board-specific tasks
- application-level control flow

---

## Edge-side requirements

The edge project should continue to own:
- camera and inference pipeline
- generation of structured messages
- LoRa transmit flow
- fragment splitting before sending
- statistics that are specific to edge operation

### Edge transmit behavior
When a payload exceeds the LoRa packet limit:
1. Build the original payload as JSON
2. Split it into fragments according to the shared protocol
3. Assign a unique message ID
4. Send fragments sequentially using the LoRa transmitter
5. Track success/failure per fragment or per full message

### Edge folder responsibilities
- message generation for results/raw-data payloads
- LoRa transmit scheduling
- edge config values
- example/test message generation

---

## Receiver-side requirements

The receiver project should continue to own:
- LoRa receive logic
- fragment buffering
- reassembly of complete message sets
- UART forwarding to laptop
- receiver-side validation and logging

### Receiver receive behavior
When a packet is received:
1. Check if it is a fragment packet
2. Parse fragment metadata
3. Store it in a temporary fragment buffer keyed by message ID
4. Wait until all expected fragments arrive
5. Reassemble the original payload
6. Forward the reconstructed message to UART
7. Clear the fragment set when complete

### Receiver folder responsibilities
- message queue handling
- UART output to laptop
- receiver statistics and logs
- board-specific initialization and tasks

---

## Refactor plan for the agent

### Phase 1: Define the shared protocol contract

Tasks:
1. Create a shared protocol component or common folder for message-related logic
2. Define the standard fragment packet structure
3. Document the fields:
   - message_id
   - fragment_index
   - fragment_total
   - data
4. Define the message wrapper convention for both single-packet and fragmented transmissions
5. Set the shared LoRa payload limit convention and document the implementation rules

Expected result:
- Both edge and receiver use the same packet schema
- Protocol decisions are centralized and not duplicated

### Phase 2: Move common message utilities

Tasks:
1. Move common JSON helpers to the shared layer
2. Move message validation helpers used by both projects
3. Move duplication-prone conversion utilities like string copy, free helpers, and type detection
4. Keep board-specific app code in edge/receiver mains

Expected result:
- common message logic exists only once
- duplicate validation and parsing code is removed

### Phase 3: Refactor edge firmware

Tasks:
1. Keep edge main focused on inference and transmit scheduling
2. Remove duplicated message protocol helpers from edge project if they are now in the shared layer
3. Ensure large payloads are split using the common shared fragment helper
4. Update edge transmit path to call the common fragment API

Expected result:
- edge project is smaller and more functional in purpose
- LoRa fragmentation logic is protocol-driven rather than app-specific

### Phase 4: Refactor receiver firmware

Tasks:
1. Keep receiver main focused on receiving and forwarding
2. Remove duplicated parser/reassembly logic from receiver if it already exists in the shared layer
3. Add fragment buffering and reassembly using the shared protocol API
4. Validate reassembled messages before forwarding to UART

Expected result:
- receiver project handles receiving and reassembly cleanly
- protocol logic is not duplicated across the system

### Phase 5: Final cleanup and validation

Tasks:
1. Remove stale duplicate code in both projects
2. Ensure both projects include the common protocol layer via their component structure
3. Build and validate both firmware images separately
4. Confirm the edge transmitter and receiver both follow the same shared packet contract

Expected result:
- both boards build successfully
- fragmenting and reassembly work end-to-end
- no unnecessary duplication remains

---

## Testing strategy for the migration

Tests should be added before or alongside the refactor so the migration can be checked systematically rather than only by manual flashing.

### 1. Protocol-level unit tests

Create tests for the shared message protocol layer that validate:
- a single packet is accepted as valid
- a fragmented payload is split into the expected number of packets
- each fragment contains the correct `message_id`, `fragment_index`, `fragment_total`, and `data`
- reassembly produces the original payload exactly
- fragment ordering is handled correctly even if packets arrive out of order
- invalid fragment metadata is rejected
- incomplete sets are not forwarded prematurely

These tests should be run on the common protocol code with a standard host build, not on hardware.

### 2. Edge-side tests

Add tests for the edge project that verify:
- a large payload larger than `LORA_MAX_PAYLOAD_SIZE` triggers fragmentation
- a small payload is sent as a single packet without unnecessary splitting
- fragment count calculation is correct
- edge-side logic calls the shared fragment function and preserves payload data

These tests ensure the edge side follows the protocol contract.

### 3. Receiver-side tests

Add tests for the receiver project that verify:
- fragment packets are detected correctly
- fragments are stored under the correct message ID
- a full fragment set is reassembled into the original JSON payload
- partial sets are not forwarded before completion
- duplicates or repeated fragment indexes are ignored safely

This is the most important migration test because it prevents malformed reassembly logic from being merged.

### 4. End-to-end integration checks

After the protocol layer is stable, perform limited end-to-end checks:
- build both firmware projects
- send a known large payload from edge to receiver
- confirm UART output matches the original message exactly
- verify that fragmentation is transparent to the application layer

This should be done with hardware or an emulated loop after the unit tests pass.

### 5. Migration safety checks

Before finishing the refactor, the agent should confirm:
- both projects build successfully
- there are no duplicate protocol implementations left behind
- shared logic is used by both edge and receiver
- hardware-specific code remains local to each project
- no compile-time role switching is required in either firmware

---

## Rules for the agent implementing this

### Keep these project boundaries
- Do not merge edge_main and receiver_main into one firmware project
- Do not put AI inference code into the receiver project
- Do not put UART forwarding into the edge project
- Do not duplicate protocol logic in both projects

### Prefer shared components over duplicate code
- Shared protocol logic belongs in a common library or shared component
- Hardware-specific logic stays local to each project
- Message format rules stay centralized and consistent

### Validate with both builds
- Run the edge build after refactor
- Run the receiver build after refactor
- Ensure the shared protocol still works under fragmentation conditions
- Run protocol tests before hardware validation

---

## Deliverable expectation for the agent

The agent should leave the repository in a state where:

1. There are two separate firmware projects for edge and receiver
2. Shared protocol logic is centralized in one common layer
3. The edge project splits large payloads before LoRa transmission
4. The receiver project buffers and reassembles fragments before forwarding
5. There is no duplicate protocol implementation between the two projects

---

## Summary

The architecture should not be a single monolithic ESP-IDF app. It should be:
- two separate firmware targets
- one common protocol layer for shared logic

This preserves clean embedded-system design while reducing duplication without introducing project-level complexity.
