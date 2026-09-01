# Message protocol tests

Run the shared LoRa message fragment tests from the project root.

## PowerShell

```powershell
.\tests\run_message_protocol_tests.ps1
```

## Bash / WSL / Linux shell

```bash
bash ./tests/run_message_protocol_tests.sh
```

## What is being validated

The suite checks the shared protocol layer in `common/message_protocol` for:

- single-fragment message reassembly
- multi-fragment reassembly with out-of-order input
- rejection of incomplete fragment sets
- rejection of malformed metadata
- exact payload equality after reassembly

This is the correctness gate before adding ACK/NACK or handshake logic.
