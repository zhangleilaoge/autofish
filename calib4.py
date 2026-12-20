# -*- coding: utf-8 -*-
"""Check consecutive-frame diffs and dump zoomed crops around the bite time."""
import re
from pathlib import Path

import numpy as np
from PIL import Image

SHOTS = Path(__file__).parent / "autofish_data" / "shots"
OUT = Path(__file__).parent / "calib"
OUT.mkdir(exist_ok=True)


def load(name):
    return np.asarray(Image.open(SHOTS / name).convert("RGB")).astype(int)


def main():
    frames = sorted(SHOTS.glob("c2_s*.png"))
    prev = None
    prev_t = 0.0
    imgs = {}
    for f in frames:
        t = float(re.search(r"_([\d.]+)\.png$", f.name).group(1))
        img = load(f.name)
        imgs[t] = img
        if prev is not None:
            diff = np.abs(img - prev).sum(axis=2)
            water = diff[150:400, 320:830]
            print(f"t={t:5.1f} water_changed={(water > 40).sum():5d} "
                  f"total_changed={(diff > 40).sum():6d} max={diff.max()}")
        prev, prev_t = img, t
    # zoomed crops around the orange dot (~627,283) for frames near the bite
    for t in (11.0, 11.5, 12.0, 12.5, 13.1):
        if t in imgs:
            crop = imgs[t][230:340, 560:700]
            Image.fromarray(crop.astype(np.uint8)).resize(
                (crop.shape[1] * 6, crop.shape[0] * 6), Image.NEAREST
            ).save(OUT / f"bite_zoom_{t}.png")


if __name__ == "__main__":
    main()
