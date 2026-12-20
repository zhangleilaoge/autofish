# -*- coding: utf-8 -*-
"""Offline calibration: find the bobber and measure change signal per frame."""
import re
from pathlib import Path

import numpy as np
from PIL import Image

SHOTS = Path(__file__).parent / "autofish_data" / "shots"


def load(name):
    return np.asarray(Image.open(SHOTS / name).convert("RGB")).astype(int)


def find_bobber(img):
    """Red/orange saturated blob in the water ROI -> (y, x) centroid."""
    h, w = img.shape[:2]
    y0, y1 = int(0.20 * h), int(0.52 * h)
    x0, x1 = int(0.25 * w), int(0.65 * w)
    roi = img[y0:y1, x0:x1]
    r, g, b = roi[..., 0], roi[..., 1], roi[..., 2]
    red = (r > 110) & (r > g + 45) & (r > b + 45)
    ys, xs = np.nonzero(red)
    if len(ys) == 0:
        return None
    # cluster: pick the densest connected clump (simple: median of largest group)
    # group by proximity to median
    my, mx = int(np.median(ys)), int(np.median(xs))
    sel = (np.abs(ys - my) < 25) & (np.abs(xs - mx) < 25)
    if sel.sum() < 3:
        return None
    return y0 + int(ys[sel].mean()), x0 + int(xs[sel].mean()), int(sel.sum())


def main():
    frames = sorted(SHOTS.glob("c2_s*.png"))
    ref = None
    bob = None
    for f in frames:
        t = float(re.search(r"_([\d.]+)\.png$", f.name).group(1))
        img = load(f.name)
        if ref is None and t >= 4.0:  # bobber settled by ~4s
            ref = img
            bob = find_bobber(ref)
            print(f"ref={f.name} bobber={bob}")
            if bob is None:
                return
            continue
        if ref is None:
            continue
        by, bx, _ = bob
        R = 28
        win_ref = ref[by - R:by + R, bx - R:bx + R]
        win_cur = img[by - R:by + R, bx - R:bx + R]
        diff = np.abs(win_cur - win_ref).sum(axis=2)
        changed = int((diff > 40).sum())
        bright = win_cur.sum(axis=2)
        new_bright = int(((bright > 560) & (diff > 40)).sum())
        cur_bob = find_bobber(img)
        disp = None
        if cur_bob:
            disp = ((cur_bob[0] - by) ** 2 + (cur_bob[1] - bx) ** 2) ** 0.5
        print(f"t={t:5.1f} changed={changed:4d} new_bright={new_bright:3d} "
              f"bob_disp={disp if disp is None else round(disp,1)}")


if __name__ == "__main__":
    main()
