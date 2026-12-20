# -*- coding: utf-8 -*-
"""Track red-feather centroid over time; look for the dip at the bite."""
import re
from pathlib import Path

import numpy as np
from PIL import Image

SHOTS = Path(__file__).parent / "autofish_data" / "shots"


def load(name):
    return np.asarray(Image.open(SHOTS / name).convert("RGB")).astype(int)


def red_clusters(img):
    """Return list of (cy, cx, size, blue_ring_frac) for red blobs in water ROI."""
    h, w = img.shape[:2]
    y0, y1, x0, x1 = int(0.18 * h), int(0.55 * h), int(0.22 * w), int(0.62 * w)
    roi = img[y0:y1, x0:x1]
    r, g, b = roi[..., 0], roi[..., 1], roi[..., 2]
    red = ((r > 100) & (r > g + 40) & (r > b + 40)).astype(np.uint8)
    # simple connected components via scipy-free flood on downsampled mask
    from scipy import ndimage
    lab, n = ndimage.label(red)
    out = []
    for i in range(1, n + 1):
        ys, xs = np.nonzero(lab == i)
        if len(ys) < 4:
            continue
        cy, cx = float(ys.mean()), float(xs.mean())
        # ring around blob should be water-blue
        R = 10
        ry0, ry1 = max(0, int(cy) - R), min(red.shape[0], int(cy) + R)
        rx0, rx1 = max(0, int(cx) - R), min(red.shape[1], int(cx) + R)
        ring = roi[ry0:ry1, rx0:rx1]
        rb, gb, bb = ring[..., 0], ring[..., 1], ring[..., 2]
        blue = float(((bb > rb) & (bb > 60)).mean())
        out.append((y0 + cy, x0 + cx, len(ys), round(blue, 2)))
    return out


def main():
    frames = sorted(SHOTS.glob("c2_s*.png"))
    for f in frames:
        t = float(re.search(r"_([\d.]+)\.png$", f.name).group(1))
        cl = red_clusters(load(f.name))
        # keep blobs with water ring and reasonable size
        cl = [c for c in cl if c[3] > 0.5 and 4 <= c[2] <= 300]
        s = " ".join(f"(y={c[0]:.0f},x={c[1]:.0f},n={c[2]},bl={c[3]})" for c in cl)
        print(f"t={t:5.1f} {s}")


if __name__ == "__main__":
    main()
