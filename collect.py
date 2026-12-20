# -*- coding: utf-8 -*-
"""Collect: cast, record continuous audio + 2fps screenshots for one cast cycle."""
import time
import wave
from pathlib import Path

import numpy as np
import soundcard as sc

import autofish as A

OUT = Path(__file__).parent / "collect"
OUT.mkdir(exist_ok=True)
CASTS = 2

def main():
    hwnd = A.find_game_hwnd()
    assert hwnd
    A.log(f"collect start hwnd={hwnd}")
    spk = sc.default_speaker()
    mic = sc.get_microphone(spk.name, include_loopback=True)
    with mic.recorder(samplerate=A.SR, channels=1, blocksize=A.FRAME) as rec:
        rec.record(numframes=A.SR)
        for cast_i in range(CASTS):
            A.press_0(hwnd)
            A.log(f"collect cast #{cast_i+1}")
            t_cast = time.time()
            audio = []
            shot_i = 0
            next_shot = 0.0
            while time.time() - t_cast < 33:
                audio.append(rec.record(numframes=A.FRAME))
                now = time.time() - t_cast
                if now >= next_shot:
                    A.screenshot(hwnd, f"c{cast_i+1}_s{shot_i:03d}_{now:.1f}.png")
                    shot_i += 1
                    next_shot = now + 0.5
            data = np.concatenate(audio).flatten()
            pcm = np.int16(np.clip(data, -1, 1) * 32767)
            with wave.open(str(OUT / f"c{cast_i+1}.wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(A.SR)
                w.writeframes(pcm.tobytes())
            A.log(f"collect cast #{cast_i+1} saved, dur={len(data)/A.SR:.1f}s")
    A.log("collect done")

if __name__ == "__main__":
    main()
