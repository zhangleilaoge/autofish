# -*- coding: utf-8 -*-
"""Live experiment: cast, then track bobber feather centroid at ~12fps for 32s.
Saves frames where the centroid moves a lot, prints the full trace."""
import time

import numpy as np
from PIL import Image

import autofish

HWND = 131742
DUR = 32.0

# full-res water ROI (2560x1440): half-res was x 560-1900, y 300-800
RX0, RX1 = 500, 2000
RY0, RY1 = 280, 820


def feather_centroid(img):
    roi = img[RY0:RY1, RX0:RX1].astype(int)
    r, g, b = roi[..., 0], roi[..., 1], roi[..., 2]
    m = (r > g + 15) & (r > b + 10) & (r < 180) & (g < 110) & (r > 60)
    ys, xs = np.nonzero(m)
    if len(ys) < 4:
        return None, 0
    # densest cluster near median
    my, mx = np.median(ys), np.median(xs)
    sel = (np.abs(ys - my) < 12) & (np.abs(xs - mx) < 12)
    if sel.sum() < 4:
        return None, 0
    return (ys[sel].mean() + RY0, xs[sel].mean() + RX0), int(sel.sum())


def main():
    hwnd = HWND
    print("casting...")
    autofish.press_0(hwnd)
    time.sleep(2.0)
    t0 = time.time()
    rows = []
    i = 0
    while time.time() - t0 < DUR:
        img = autofish.grab_window(hwnd)
        t = time.time() - t0
        if img is None:
            continue
        c, n = feather_centroid(img)
        if c:
            rows.append((t, c[0], c[1], n))
            print(f"t={t:6.2f} cy={c[0]:7.2f} cx={c[1]:7.2f} n={n}")
        else:
            rows.append((t, -1, -1, 0))
            print(f"t={t:6.2f} lost")
        if i % 20 == 0:
            Image.fromarray(img[::2, ::2]).save(
                f"autofish_data/shots/exp_{i:04d}_{t:.1f}.png")
        i += 1
    arr = np.array(rows)
    np.savetxt("autofish_data/exp_trace.csv", arr, fmt="%.3f", delimiter=",")


if __name__ == "__main__":
    main()
