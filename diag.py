# -*- coding: utf-8 -*-
"""Diagnostic: fish normally, but log EVERY hf event + screenshot for labeling."""
import time
from collections import deque

import numpy as np
import soundcard as sc

import autofish as A

DURATION = 90
EVENT_FLOOR = 0.05   # log everything above this hf energy
REL_FLOOR = 2.5

def main():
    hwnd = A.find_game_hwnd()
    assert hwnd
    A.log(f"diag start hwnd={hwnd}")
    spk = sc.default_speaker()
    mic = sc.get_microphone(spk.name, include_loopback=True)
    baseline_hist = deque(maxlen=110)
    events = 0
    t0 = time.time()
    with mic.recorder(samplerate=A.SR, channels=1, blocksize=A.FRAME) as rec:
        rec.record(numframes=A.SR)
        # ensure cast active
        if not A.cast_bar_active(hwnd):
            A.press_0(hwnd)
            A.log("cast")
            time.sleep(2.5)
        cast_start = time.time()
        while time.time() - t0 < DURATION:
            data = rec.record(numframes=A.FRAME).flatten()
            e = A.hf_energy(data)
            bl = float(np.median(baseline_hist)) if baseline_hist else 1e9
            if len(baseline_hist) > 40 and e > EVENT_FLOOR and e > bl * REL_FLOOR:
                events += 1
                dt_cast = time.time() - cast_start
                A.log(f"EVENT#{events} t={time.time()-t0:5.1f} into_cast={dt_cast:4.1f}s hf={e:.3f} base={bl:.4f}")
                A.screenshot(hwnd, f"ev_{events:02d}.png")
                # debounce 1.2s by draining
                time.sleep(1.2)
            else:
                baseline_hist.append(min(e, bl * 2 if baseline_hist else e))
            # new cast after channel end
            if time.time() - cast_start > 33:
                A.press_0(hwnd)
                A.log("cast")
                time.sleep(2.5)
                cast_start = time.time()
                baseline_hist.clear()
    A.log(f"diag done, {events} events")

if __name__ == "__main__":
    main()
