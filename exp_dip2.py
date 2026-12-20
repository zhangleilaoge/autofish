# -*- coding: utf-8 -*-
"""Live dip hunt: continuous feather tracking at ~14fps across casts.
Logs full trace; saves frames around big deviations. Runs up to 7 min."""
import time
from collections import deque

import numpy as np
from PIL import Image
from scipy import ndimage

import autofish

HWND = 131742
DUR = 420.0
# half-res water ROI
RY0, RY1, RX0, RX1 = 150, 400, 250, 950


def find_feather(roi, prev=None):
    """Return (cy, cx, n) of the bobber feather cluster, or None."""
    r, g, b = roi[..., 0], roi[..., 1], roi[..., 2]
    m = ((r > g + 15) & (r > b + 10) & (r < 180) & (g < 110) & (r > 55)).astype(np.uint8)
    lab, n = ndimage.label(m)
    cands = []
    for i in range(1, n + 1):
        ys, xs = np.nonzero(lab == i)
        if not (4 <= len(ys) <= 30):
            continue
        h = ys.max() - ys.min() + 1
        w = xs.max() - xs.min() + 1
        if h > 6 or w > 8:  # feather is a tiny compact blob
            continue
        cands.append((ys.mean(), xs.mean(), len(ys)))
    if not cands:
        return None
    if prev is not None:
        near = [c for c in cands if (c[0] - prev[0]) ** 2 + (c[1] - prev[1]) ** 2 < 900]
        if near:
            return min(near, key=lambda c: (c[0] - prev[0]) ** 2 + (c[1] - prev[1]) ** 2)
    return max(cands, key=lambda c: c[2])


def main():
    hwnd = HWND
    t0 = time.time()
    autofish.press_0(hwnd)
    print("cast")
    time.sleep(2.3)
    hist = deque(maxlen=14)  # ~1s rolling
    rows = []
    last_cast = time.time()
    saved = 0
    prev = None
    while time.time() - t0 < DUR:
        img = autofish.grab_window(hwnd)
        t = time.time() - t0
        if img is None:
            continue
        small = img[::2, ::2].astype(int)
        roi = small[RY0:RY1, RX0:RX1]
        fe = find_feather(roi, prev)
        if fe is None:
            rows.append((t, -1, -1, 0))
            continue
        cy, cx, n = fe
        cy += RY0
        cx += RX0
        rows.append((t, cy, cx, n))
        prev = (cy - RY0, cx - RX0)
        if len(hist) >= 8:
            med = float(np.median([h[1] for h in hist]))
            dev = cy - med
            if dev > 2.5 and saved < 30:
                saved += 1
                Image.fromarray(small.astype(np.uint8)).save(
                    f"autofish_data/shots/dip_{saved:02d}_{t:.1f}_dev{dev:.1f}.png")
                print(f"t={t:6.2f} DIP? cy={cy:.1f} med={med:.1f} dev={dev:+.1f} n={n}", flush=True)
        hist.append((t, cy, cx))
        # recast if channel over (>30s since cast)
        if time.time() - last_cast > 31:
            autofish.press_0(hwnd)
            last_cast = time.time()
            hist.clear()
            prev = None
            print(f"t={t:6.2f} recast", flush=True)
            time.sleep(2.3)
    arr = np.array(rows)
    np.savetxt("autofish_data/dip_trace.csv", arr, fmt="%.3f", delimiter=",")
    print(f"done, {len(rows)} frames, saved {saved} dip candidates")


if __name__ == "__main__":
    main()
