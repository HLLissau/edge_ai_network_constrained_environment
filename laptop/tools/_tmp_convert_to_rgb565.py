import sys
from pathlib import Path

import numpy as np
from PIL import Image

src = Path(sys.argv[1])
dst = Path(sys.argv[2])
width, height = 320, 240

image = Image.open(src).convert("RGB").resize((width, height), Image.BILINEAR)
rgb = np.asarray(image, dtype=np.uint8)

red = (rgb[..., 0].astype(np.uint16) >> 3) & 0x1F
green = (rgb[..., 1].astype(np.uint16) >> 2) & 0x3F
blue = (rgb[..., 2].astype(np.uint16) >> 3) & 0x1F
rgb565 = (red << 11) | (green << 5) | blue

payload = np.empty((rgb565.size, 2), dtype=np.uint8)
payload[:, 0] = rgb565.reshape(-1) & 0xFF
payload[:, 1] = (rgb565.reshape(-1) >> 8) & 0xFF

dst.write_bytes(payload.tobytes())
print(f"Wrote {dst} ({dst.stat().st_size} bytes)")
