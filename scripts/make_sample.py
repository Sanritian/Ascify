#!/usr/bin/env python3
"""Generate static/sample.jpg: a layered dusk ridge, no external assets.

    python scripts/make_sample.py

It exists so the demo has something to convert on first load.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

W, H = 1280, 853


def build() -> Image.Image:
    rng = np.random.default_rng(20241122)
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None, None]  # (H, 1, 1)
    x = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :, None]  # (1, W, 1)

    # dusk sky: deep blue overhead, warm haze at the horizon
    top = np.array([24, 34, 66], dtype=np.float32)
    mid = np.array([126, 92, 110], dtype=np.float32)
    low = np.array([249, 176, 104], dtype=np.float32)
    t1 = np.clip(y / 0.55, 0, 1) ** 1.2
    t2 = np.clip((y - 0.55) / 0.35, 0, 1) ** 0.9
    img = top * (1 - t1) + mid * t1
    img = img * (1 - t2) + low * t2
    img = np.broadcast_to(img, (H, W, 3)).astype(np.float32).copy()

    # a low sun, slightly off centre
    cx, cy, r = 0.66, 0.52, 0.10
    d = np.sqrt(((x - cx) * (W / H)) ** 2 + (y - cy) ** 2)
    sun = np.clip(1.0 - d / r, 0.0, 1.0) ** 0.55
    glow = np.exp(-((d / (r * 2.6)) ** 2)) * 0.55
    img = img + glow * np.array([255, 196, 128], dtype=np.float32)
    img = img + sun * np.array([255, 244, 214], dtype=np.float32) * 0.95

    # five ridges, each darker and closer than the last
    for i in range(5):
        base = 0.50 + i * 0.088
        amp = 0.052 - i * 0.007
        freq = 1.9 + i * 1.6
        ridge = np.full_like(x, base)
        for k in range(4):
            phase = rng.uniform(0, 2 * np.pi)
            ridge = ridge + (amp / (k + 1)) * np.sin(
                x * freq * (k + 1) * 2.7 + phase
            )
        ridge = ridge + 0.012 * np.sin(x * 19.0 + i * 2.1)

        mask = (y > ridge).astype(np.float32)
        front = np.array([14, 14, 20], dtype=np.float32)
        back = np.array([112, 100, 116], dtype=np.float32)
        shade = back * (1 - i / 5.0) + front * (i / 5.0)
        img = img * (1 - mask) + shade * mask

        # rim light along the crest, warmest on the sun side
        rim = np.exp(-(((y - ridge) / 0.0035) ** 2))
        rim = rim * (0.35 + 0.65 * np.exp(-((x - cx) ** 2) / 0.06))
        img = img + rim * np.array([255, 176, 112], dtype=np.float32) * 0.5

    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "static" / "sample.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    build().save(out, quality=88, optimize=True, progressive=True)
    print("wrote %s (%.1f KB)" % (out, out.stat().st_size / 1024))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
