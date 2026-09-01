#!/usr/bin/env bash
set -eu

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/tests/message_protocol_tests.c"
PROTO="$ROOT/common/message_protocol/message_protocol.c"
CJSON="$ROOT/edge/components/cjson/cJSON.c"
INCLUDE_ROOT="$ROOT/common/message_protocol/include"
COMMON_ROOT="$ROOT/common/message_protocol"
CJSON_INCLUDE="$ROOT/edge/components/cjson/include"
OUT="$ROOT/tests/message_protocol_tests"

COMPILER="${CC:-}"
if [ -z "$COMPILER" ]; then
  if command -v gcc >/dev/null 2>&1; then
    COMPILER="gcc"
  elif command -v clang >/dev/null 2>&1; then
    COMPILER="clang"
  else
    echo "No C compiler found. Install GCC or Clang and try again." >&2
    exit 1
  fi
fi

echo "Running: $COMPILER -std=c11 -Wall -Wextra -I$INCLUDE_ROOT -I$COMMON_ROOT -I$CJSON_INCLUDE $SRC $PROTO $CJSON -o $OUT"
"$COMPILER" -std=c11 -Wall -Wextra \
  -I"$INCLUDE_ROOT" \
  -I"$COMMON_ROOT" \
  -I"$CJSON_INCLUDE" \
  "$SRC" "$PROTO" "$CJSON" \
  -o "$OUT"

echo "Executing protocol verification suite..."
"$OUT"
