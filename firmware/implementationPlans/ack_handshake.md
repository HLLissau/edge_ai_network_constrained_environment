# Implementation Plan: Lightweight LoRa Delivery Confirmation for Edge-to-Receiver Traffic

## Objective

Add a low-overhead delivery confirmation mechanism between the edge and receiver firmware so the edge knows when a message has been received and validated, without consuming too much of each 255-byte LoRa payload.

This plan preserves the existing architecture:
- two separate ESP-IDF projects
- a shared common protocol layer for transport-level logic
- device-specific application logic kept local to edge and receiver

---

## Why this is needed

The current message flow is already fragmented and reassembled, but without a receipt signal. That means:
- the edge cannot tell whether the receiver received a complete message
- the receiver cannot explicitly acknowledge success or report failure
- retransmission logic cannot be implemented safely without a confirmation model

A reliable LoRa link needs at least one of the following:
- full-message ACK after validation
- or a retry mechanism based on timeout and message ID tracking

Without this, packet loss is silent and difficult to debug.

---

## Design constraints

### 1. Keep channel overhead low
A 255-byte LoRa payload is limited; metadata must stay lean.

The protocol should avoid:
- per-fragment ACKs in the normal case
- large control headers
- duplicate fields across every packet type

### 2. Preserve project separation
The edge and receiver remain separate projects.

The shared layer must own only the common transport contract, not application logic.

### 3. Prefer simple, low-complexity behavior
The first implementation should favor:
- message-level ACK
- timeout-based retry
- optional NACK only when needed

This is more practical than a full handshake or TCP-like protocol.

---

## Recommended protocol model

### Core idea
Use a lightweight acknowledgement layer with a message ID and a control packet type.

### Packet categories
1. DATA packet
   - used for normal message fragments
   - includes message metadata and payload chunk

2. ACK packet
   - sent by receiver after message reassembly and validation succeeds
   - identifies the completed message_id

3. NACK packet
   - optional, used when the receiver has partial data or invalid message state
   - identifies the message_id and optionally missing fragment indexes

### Why this is the best tradeoff
- ACK per message is cheap
- ACK provides clear success confirmation
- retry logic is straightforward
- protocol remains small enough to fit within normal packet limits
- no need for a full multi-step handshake for every packet

---

## Proposed packet schema

### DATA fragment packet
Minimal fields:
- type: "data"
- message_id
- fragment_index
- fragment_total
- data

Example:
{
  "type": "data",
  "message_id": 42,
  "fragment_index": 1,
  "fragment_total": 3,
  "data": "...payload chunk..."
}

This is the current fragment-wrapper format, with a small `type` field added.

### ACK packet
Minimal fields:
- type: "ack"
- message_id

Example:
{
  "type": "ack",
  "message_id": 42
}

### NACK packet
Minimal fields:
- type: "nack"
- message_id
- missing: [3, 7]  (optional, only if needed)

Example:
{
  "type": "nack",
  "message_id": 42,
  "missing": [3, 7]
}

---

## Bandwidth budget guidance

The main objective is to avoid burning too much of each packet on metadata.

### Recommended target
- Keep the fixed header to roughly 16–32 bytes total for fragment packets
- Prefer no more than one small control field beyond the current fragment metadata
- Reserve most of the remaining payload for actual data

### Avoid
- full CRC or checksum in every fragment unless there is a real reliability problem
- per-fragment ACK if not necessary
- a complicated handshake state machine early in development

---

## Phase-by-phase implementation plan

### Phase 1: Define the shared protocol contract

Tasks:
1. Add a packet type field to the shared protocol contract
2. Define the canonical JSON structure for DATA, ACK, and NACK
3. Document the edge/receiver agreement on `message_id`, `fragment_index`, and `fragment_total`
4. Define what counts as a valid message completion event
5. Decide how the protocol handles malformed packets and duplicate fragments

Expected result:
- both devices interpret the same packet schema
- protocol semantics are centralized in one place
- all metadata decisions are documented before implementation

### Phase 2: Add minimal transport-level helpers in the shared layer

Tasks:
1. Extend the common protocol library with packet-type detection helpers
2. Add helper functions for:
   - recognizing ACK/NACK packets
   - parsing ACK/NACK payloads
   - creating ACK/NACK JSON payloads
3. Ensure fragment packet parsing still works without breaking current logic
4. Add a lightweight validation helper for completed message sets

Expected result:
- common protocol layer handles both data and control packets
- transport logic is centralized and reusable

### Phase 3: Refactor receiver to send acknowledgements

Tasks:
1. Keep receiver main focused on receive, buffer, reassembly, and forwarding
2. On full message reassembly:
   - validate JSON payload
   - forward to UART
   - send ACK for that message_id
3. On partial/incomplete set:
   - keep buffering
   - optionally send NACK when a timeout occurs or message is invalid
4. Ignore duplicate fragments safely
5. Clear completed message state after ACK or abandon after timeout

Expected result:
- receiver acknowledges successful delivery
- receiver continues to own all message-handling logic locally

### Phase 4: Refactor edge to track delivery state

Tasks:
1. Add per-message tracking in the edge app:
   - message_id
   - fragment_total
   - retry counter
   - timeout timer
   - state: pending, acked, failed
2. When data fragments are sent, keep the corresponding message_id in a pending list
3. On ACK receipt, mark the message as delivered and remove it from retry tracking
4. On timeout, retransmit the message fragments up to a bounded retry count
5. If retries are exhausted, log the failure and move on

Expected result:
- edge knows when a message has been accepted
- edge does not endlessly retry forever
- the message flow becomes deterministic and observable

### Phase 5: Add protocol tests and validation

Tasks:
1. Add host-side unit tests for the shared protocol layer
2. Validate:
   - DATA packet creation
   - ACK packet creation
   - NACK generation
   - reassembly after a full valid set
   - recovery from a lost fragment or timeout path
   - duplicate packet handling
3. Add edge-side unit tests for retry state transitions
4. Add receiver-side tests for ACK emission and invalid message rejection

Expected result:
- handshake behavior is tested before hardware integration
- retry logic is predictable
- protocol remains low-overhead and correct

### Phase 6: Hardware validation and tuning

Tasks:
1. Run a controlled edge-to-receiver test with known payloads
2. Vary payload size and fragment count
3. Measure ACK behavior under normal and degraded conditions
4. Tune:
   - retry timeout
   - maximum retry count
   - ACK/NACK emission timing
5. Confirm that the protocol stays inside acceptable bandwidth use

Expected result:
- reliability is improved without excessive data overhead
- the protocol is tuned for real-world LoRa conditions

---

## Receiver-side state model

Recommended receiver state:
- pending_messages: map of message_id -> fragment buffer
- completed_messages: recently delivered IDs
- timeout tracker for incomplete messages

This keeps logic simple while avoiding unbounded memory growth.

---

## Edge-side state model

Recommended edge state:
- pending_send_queue: message IDs awaiting ACK
- retry_counter per message_id
- timer per message_id
- status: pending / acked / failed

This gives the edge enough context to retry without introducing a large state machine.

---

## Safety rules for implementation

1. Only ACK after the receiver successfully validates and reassembles the full payload.
2. Do not send ACK for a fragment-only packet.
3. Treat NACK as optional and only for diagnostics or partial retry optimization.
4. Keep retry counts bounded.
5. Avoid unlimited retransmission loops.
6. Do not mix application-layer ACK logic into the hardware drivers.

---

## Acceptance criteria

The feature is complete when:
1. The edge can send a fragmented message and wait for an ACK
2. The receiver can reassemble and validate a full message and emit an ACK
3. The edge retries only on timeout or missing ACK
4. The protocol keeps metadata overhead low enough to preserve usable payload space
5. Both firmware projects still build successfully
6. The common protocol layer owns the shared transport logic, while edge and receiver retain their application responsibilities

---

## Summary

The best next step is not a “full handshake” but a minimal ACK-based delivery confirmation scheme.

Use:
- DATA for fragments
- ACK for successful full-message delivery
- optional NACK only when needed

This gives you reliability without destroying the payload budget.
