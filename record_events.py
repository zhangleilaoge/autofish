# -*- coding: utf-8 -*-
"""Record audio events (splashes) from system loopback while user fishes."""
import time
import wave
from pathlib import Path

import numpy as np
import soundcard as sc

SR = 22050
FRAME = 1024  # ~46ms
OUT = Path(__file__).parent / "calib"
OUT.mkdir(exist_ok=True)

def band_energy(x):
    """RMS energy in 300-9000 Hz band."""
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    mask = (freqs >= 300) & (freqs <= 9000)
    return float(np.sqrt(np.mean(spec[mask] ** 2)) + 1e-12)

def main():
    spk = sc.default_speaker()
    mic = sc.get_microphone(spk.name, include_loopback=True)
    print(f"loopback mic: {mic.name}")
    baseline = None
    cooldown_until = 0.0
    events = 0
    t0 = time.time()
    with mic.recorder(samplerate=SR, channels=1, blocksize=FRAME) as rec:
        while time.time() - t0 < 180:  # record up to 3 minutes
            data = rec.record(numframes=FRAME).flatten()
            e = band_energy(data)
            if baseline is None:
                baseline = e
                continue
            # slow-adapting baseline
            baseline = 0.98 * baseline + 0.02 * min(e, baseline * 2)
            now = time.time()
            ratio = e / max(baseline, 1e-9)
            if ratio > 4.0 and e > 0.002 and now > cooldown_until:
                cooldown_until = now + 2.0
                events += 1
                # capture 0.6s clip including the trigger frame
                clip = [data]
                for _ in range(int(0.6 * SR / FRAME)):
                    clip.append(rec.record(numframes=FRAME).flatten())
                clip = np.concatenate(clip)
                pcm = np.int16(np.clip(clip / (np.abs(clip).max() + 1e-9), -1, 1) * 32767)
                name = OUT / f"ev_{events:03d}_r{ratio:.1f}.wav"
                with wave.open(str(name), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(SR)
                    w.writeframes(pcm.tobytes())
                print(f"[{now - t0:6.1f}s] event {events}: ratio={ratio:.1f} -> {name.name}", flush=True)
    print(f"done, {events} events captured")

if __name__ == "__main__":
    main()
