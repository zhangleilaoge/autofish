# -*- coding: utf-8 -*-
"""Tight-window diff around the red bobber (~x625,y317 in 1280x720 frames)."""
import re
from pathlib import Path

import numpy as np
from PIL import Image

SHOTS = Path(__file__).parent / "autofish_data" / "shots"

Y0, Y1, X0, X1 = 298, 340, 600, 655  # tight box around red bobber


def load(name):
    return np.asarray(Image.open(SHOTS / name).convert("RGB")).astype(int)


def main():
    frames = sorted(SHOTS.glob("c2_s*.png"))
    prev = None
    ref = None
    for f in frames:
        t = float(re.search(r"_([\d.]+)\.png$", f.name).group(1))
        img = load(f.name)[Y0:Y1, X0:X1]
        if ref is None and t >= 4.0:
            ref = img
        d_prev = d_ref = -1
        if prev is not None:
            d_prev = int((np.abs(img - prev).sum(axis=2) > 40).sum())
        if ref is not None:
            d_ref = int((np.abs(img - ref).sum(axis=2) > 40).sum())
        print(f"t={t:5.1f} d_prev={d_prev:4d} d_ref={d_ref:4d}")
        prev = img


if __name__ == "__main__":
    main()
