# -*- coding: utf-8 -*-
"""Auto-fishing bot: detect bite splash via loopback HF energy, press 0 to reel.

Hotkeys: F12 = stop.
"""
import ctypes
import ctypes.wintypes as W
import sys
import time
import warnings
from collections import deque
from pathlib import Path

warnings.filterwarnings("ignore")
_orig_warn = warnings.warn

def _warn_quiet(message, *args, **kwargs):
    if "data discontinuity" in str(message):
        return
    return _orig_warn(message, *args, **kwargs)

warnings.warn = _warn_quiet

import numpy as np
import soundcard as sc
import keyboard

SR = 22050
FRAME = 1024          # ~46ms
HF_ABS = 0.055      # quiet-bite floor in 3-10kHz band
HF_REL = 5.0
MF_ABS = 0.15       # bite splash dominates 800-3000Hz; music stays < 0.09
MF_REL = 5.0
CAST_TIMEOUT = 31.0   # max wait for a bite (channel 30s)
REEL_SETTLE = 2.5     # pause after reeling before recast
GAME_TITLE = "魔兽世界"
if getattr(sys, "frozen", False):
    _BASE = Path(sys.executable).parent
else:
    _BASE = Path(__file__).parent
_DATA = _BASE / "autofish_data"
SHOT_DIR = _DATA / "shots"
SHOT_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = _DATA / "autofish.log"

_log_fp = open(LOG_FILE, "a", encoding="utf-8")

def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    _log_fp.write(line + "\n")
    _log_fp.flush()

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

# ---------- window / input ----------

def find_game_hwnd():
    found = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, W.HWND, W.LPARAM)
    def cb(hwnd, lp):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if GAME_TITLE in buf.value:
                    found.append(hwnd)
        return True
    user32.EnumWindows(cb, 0)
    return found[0] if found else None

def force_foreground(hwnd):
    fg = user32.GetForegroundWindow()
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    tgt_tid = user32.GetWindowThreadProcessId(hwnd, None)
    user32.AttachThreadInput(cur, fg_tid, True)
    user32.AttachThreadInput(cur, tgt_tid, True)
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    user32.AttachThreadInput(cur, fg_tid, False)
    user32.AttachThreadInput(cur, tgt_tid, False)

def press_0(hwnd):
    """PostMessage '0' to the game window (client ignores SendInput)."""
    user32.PostMessageW(hwnd, 0x0100, 0x30, (0x0B << 16) | 1)
    time.sleep(0.05)
    user32.PostMessageW(hwnd, 0x0101, 0x30, (0x0B << 16) | 1 | 0xC0000000)
    time.sleep(0.05)

def grab_window(hwnd):
    """Capture window pixels (PrintWindow). Returns RGB ndarray or None."""
    r = W.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    hbm = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, hbm)
    ok = user32.PrintWindow(hwnd, mem, 2)
    if not ok:
        gdi32.DeleteObject(hbm); gdi32.DeleteDC(mem); user32.ReleaseDC(hwnd, hdc)
        return None
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                    ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                    ("biSizeImage", W.DWORD), ("biXP", W.LONG), ("biYP", W.LONG),
                    ("biClrUsed", W.DWORD), ("biClrImp", W.DWORD)]
    class BI(ctypes.Structure):
        _fields_ = [("h", BIH), ("c", W.DWORD * 3)]
    bi = BI()
    bi.h.biSize = ctypes.sizeof(BIH)
    bi.h.biWidth = w; bi.h.biHeight = -h
    bi.h.biPlanes = 1; bi.h.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, hbm, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(hbm); gdi32.DeleteDC(mem); user32.ReleaseDC(hwnd, hdc)
    return np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)[:, :, :3][:, :, ::-1].copy()

def cast_bar_active(hwnd):
    """Detect the fishing channel bar: a long contiguous orange run near bottom-center."""
    img = grab_window(hwnd)
    if img is None:
        return True  # can't verify, assume ok
    h, w = img.shape[:2]
    y0, y1 = int(0.85 * h), int(0.91 * h)
    x0, x1 = int(0.30 * w), int(0.70 * w)
    roi = img[y0:y1, x0:x1].astype(int)
    r_, g_, b_ = roi[..., 0], roi[..., 1], roi[..., 2]
    orange = (r_ > 110) & (g_ > 45) & (g_ < 170) & (b_ < 70) & (r_ > g_ + 25)
    if orange.sum() < 200:
        return False
    # max contiguous run per row; the channel bar is a long horizontal strip,
    # action-bar icons are short isolated segments
    for row in orange:
        run = mx = 0
        for v in row:
            run = run + 1 if v else 0
            if run > mx:
                mx = run
        if mx >= 120:
            return True
    return False

def screenshot(hwnd, name):
    arr = grab_window(hwnd)
    if arr is None:
        return
    from PIL import Image
    Image.fromarray(arr[::2, ::2]).save(SHOT_DIR / name)

# ---------- audio detection ----------

freqs = np.fft.rfftfreq(FRAME, 1 / SR)
HF_MASK = (freqs >= 3000) & (freqs <= 10000)
MF_MASK = (freqs >= 800) & (freqs <= 3000)
WINDOW = np.hanning(FRAME)

def band_energies(x):
    spec = np.abs(np.fft.rfft(x * WINDOW))
    hf = float(np.sqrt(np.mean(spec[HF_MASK] ** 2)))
    mf = float(np.sqrt(np.mean(spec[MF_MASK] ** 2)))
    return hf, mf

def main():
    hwnd = find_game_hwnd()
    assert hwnd, "game window not found"
    log(f"game hwnd={hwnd}")

    spk = sc.default_speaker()
    mic = sc.get_microphone(spk.name, include_loopback=True)
    baseline_hf = deque(maxlen=110)  # ~5s of frames
    baseline_mf = deque(maxlen=110)
    catches = 0
    casts = 0
    t0 = time.time()
    stop = {"flag": False}
    keyboard.on_press_key("f12", lambda e: stop.__setitem__("flag", True))

    with mic.recorder(samplerate=SR, channels=1, blocksize=FRAME) as rec:
        rec.record(numframes=SR)  # warm-up

        def drain(duration):
            """Consume (discard) audio for `duration` seconds, keeping the queue fresh."""
            end = time.time() + duration
            while time.time() < end:
                rec.record(numframes=FRAME)

        def wait_bite(timeout):
            """Listen until splash or timeout. Returns True on bite."""
            deadline = time.time() + timeout
            while time.time() < deadline:
                if stop["flag"]:
                    return None
                data = rec.record(numframes=FRAME).flatten()
                hf, mf = band_energies(data)
                if len(baseline_hf) > 40:
                    bl_hf = float(np.median(baseline_hf))
                    bl_mf = float(np.median(baseline_mf))
                    hit_hf = hf > HF_ABS and hf > bl_hf * HF_REL
                    hit_mf = mf > MF_ABS and mf > bl_mf * MF_REL
                    if hit_hf or hit_mf:
                        log(f"[{time.time()-t0:7.1f}s] SPLASH hf={hf:.3f}/{bl_hf:.4f} "
                            f"mf={mf:.3f}/{bl_mf:.4f} via={'hf' if hit_hf else 'mf'}")
                        return True
                else:
                    bl_hf = bl_mf = 1e9
                baseline_hf.append(min(hf, bl_hf * 2 if baseline_hf else hf))
                baseline_mf.append(min(mf, bl_mf * 2 if baseline_mf else mf))
            return False

        while not stop["flag"]:
            # ensure a cast (channel bar) is active; PostMessage: no focus needed
            if not cast_bar_active(hwnd):
                for attempt in range(3):
                    press_0(hwnd)
                    casts += 1
                    log(f"[{time.time()-t0:7.1f}s] cast #{casts} (caught={catches})")
                    drain(2.5)
                    if cast_bar_active(hwnd):
                        break
                    log(f"[{time.time()-t0:7.1f}s] cast not detected, retry {attempt+1}/3")
            baseline_hf.clear()
            baseline_mf.clear()
            hit = wait_bite(CAST_TIMEOUT)
            if hit is None:
                break
            if hit:
                press_0(hwnd)  # reel
                catches += 1
                log(f"[{time.time()-t0:7.1f}s] reeled, total={catches}")
                drain(REEL_SETTLE)
                if catches <= 5 or catches % 5 == 0:
                    screenshot(hwnd, f"catch_{catches:03d}.png")
            else:
                log(f"[{time.time()-t0:7.1f}s] timeout, recast")
            drain(0.3)

    log(f"stopped. total catches: {catches}")

if __name__ == "__main__":
    main()
