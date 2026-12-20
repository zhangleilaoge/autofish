# -*- coding: utf-8 -*-
"""Auto-fishing bot: detect bite splash via loopback HF energy, press 0 to reel.

Hotkeys: F12 = stop.
"""
import ctypes
import ctypes.wintypes as W
import random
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
HF_ABS = 0.035      # quiet-bite floor in 3-10kHz band
HF_REL = 4.0
MF_ABS = 0.12       # bite splash dominates 800-3000Hz; music stays < 0.09
MF_REL = 4.0
CONFIRM_FRAMES = 3  # splash must persist ~140ms; clicks are 1 frame
CAST_TIMEOUT = 31.0   # max wait for a bite (channel 30s)
REEL_SETTLE = 2.5     # pause after reeling before recast
GAME_TITLE = "魔兽世界"
LURE_INTERVAL = 570.0   # nightcrawler lasts 10 min here; re-apply every 9.5 min
AFK_MIN, AFK_MAX = 270.0, 330.0  # anti-AFK jump every ~5 min
if getattr(sys, "frozen", False):
    _BASE = Path(sys.executable).parent
    # prefer the project data dir on this machine; fall back to exe-local data
    _proj = Path(r"F:\project\autofish\autofish_data")
    _DATA = _proj if Path(r"F:\project\autofish").is_dir() else _BASE / "autofish_data"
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

def press_key(hwnd, vk, scan, hold=0.05):
    """PostMessage a key to the game window (client ignores SendInput)."""
    user32.PostMessageW(hwnd, 0x0100, vk, (scan << 16) | 1)
    time.sleep(hold)
    user32.PostMessageW(hwnd, 0x0101, vk, (scan << 16) | 1 | 0xC0000000)
    time.sleep(0.05)

def click_world(hwnd, fx=0.5, fy=0.55):
    """Left-click a neutral world spot to clear any focused text box."""
    r = W.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    x = int((r.right - r.left) * fx)
    y = int((r.bottom - r.top) * fy)
    lp = (y << 16) | x
    user32.PostMessageW(hwnd, 0x0201, 1, lp)  # WM_LBUTTONDOWN
    time.sleep(0.05)
    user32.PostMessageW(hwnd, 0x0202, 0, lp)  # WM_LBUTTONUP
    time.sleep(0.2)

def press_0(hwnd):
    press_key(hwnd, 0x30, 0x0B)

def chat_command(hwnd, text):
    """Type a slash command into the game chat via WM_CHAR and submit it."""
    press_key(hwnd, 0x0D, 0x1C)          # Enter: open chat editbox
    time.sleep(0.3)
    for ch in text:
        user32.PostMessageW(hwnd, 0x0102, ord(ch), 0)  # WM_CHAR
        time.sleep(0.02)
    time.sleep(0.15)
    press_key(hwnd, 0x0D, 0x1C)          # Enter: send (editbox closes itself)
    time.sleep(0.2)

def apply_lure(hwnd):
    """Apply Nightcrawlers to the main-hand weapon via slash commands.
    The application itself is a ~5s channel: wait for it, never interrupt.
    Returns True when the channel was seen and completed."""
    log("applying lure (nightcrawlers)")
    click_world(hwnd)  # clear any stuck text focus first
    chat_command(hwnd, "/use 夜色虫")
    time.sleep(0.8)
    chat_command(hwnd, "/use 16")
    time.sleep(1.0)
    if not cast_bar_active(hwnd):
        log("WARNING: no lure cast bar seen - nightcrawlers left in bags?")
        return False
    deadline = time.time() + 8.0
    while time.time() < deadline and cast_bar_active(hwnd):
        time.sleep(0.5)
    log("lure applied")
    return True

def anti_afk(hwnd):
    """Small activity to reset the server idle timer: two quick jumps."""
    log("anti-afk jump")
    press_key(hwnd, 0x20, 0x39)
    time.sleep(0.4)
    press_key(hwnd, 0x20, 0x39)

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
    """Detect the fishing channel bar: a long contiguous run of its exact orange."""
    img = grab_window(hwnd)
    if img is None:
        return True  # can't verify, assume ok
    h, w = img.shape[:2]
    y0, y1 = int(0.85 * h), int(0.91 * h)
    x0, x1 = int(0.30 * w), int(0.70 * w)
    roi = img[y0:y1, x0:x1].astype(int)
    r_, g_, b_ = roi[..., 0], roi[..., 1], roi[..., 2]
    # channel bar is pure saturated orange (255,125,10); beach sand is muted
    orange = (r_ > 230) & (g_ > 90) & (g_ < 170) & (b_ < 50) & (r_ > g_ + 80)
    if orange.sum() < 100:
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

def char_select_active(hwnd):
    """Detect the character-select screen via the dark-red Enter-World button.
    The button is one solid block; in-world red pixels are fragmented icons."""
    img = grab_window(hwnd)
    if img is None:
        return False
    h, w = img.shape[:2]
    y0, y1 = int(0.90 * h), int(0.96 * h)
    x0, x1 = int(0.40 * w), int(0.60 * w)
    roi = img[y0:y1, x0:x1].astype(int)
    r_, g_, b_ = roi[..., 0], roi[..., 1], roi[..., 2]
    red = (r_ > 70) & (r_ < 170) & (g_ < 40) & (b_ < 40)
    # erode 3x3 twice: only a solid block (the button) survives
    m = red
    for _ in range(2):
        m = (m & np.roll(m, 1, 0) & np.roll(m, -1, 0)
             & np.roll(m, 1, 1) & np.roll(m, -1, 1)
             & np.roll(np.roll(m, 1, 0), 1, 1) & np.roll(np.roll(m, -1, 0), -1, 1)
             & np.roll(np.roll(m, 1, 0), -1, 1) & np.roll(np.roll(m, -1, 0), 1, 1))
    return int(m.sum()) >= 100

def screenshot(hwnd, name):
    arr = grab_window(hwnd)
    if arr is None:
        return
    from PIL import Image
    try:
        Image.fromarray(arr[::2, ::2]).save(SHOT_DIR / name)
    except OSError:
        pass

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

def pick_loopback_mic():
    """Pick the playback device that actually has audio (default device may be wrong)."""
    best, best_rms, best_name = None, -1.0, None
    for spk in sc.all_speakers():
        try:
            mic = sc.get_microphone(spk.name, include_loopback=True)
            with mic.recorder(samplerate=SR, channels=1) as rec:
                d = rec.record(numframes=int(SR * 0.4)).flatten()
            rms = float(np.sqrt(np.mean(d ** 2)))
        except Exception as e:
            log(f"audio device probe failed: {spk.name} ({e})")
            continue
        log(f"audio device: {spk.name} rms={rms:.5f}")
        if rms > best_rms:
            best, best_rms, best_name = mic, rms, spk.name
    assert best is not None, "no usable audio device"
    if best_rms < 1e-4:
        log("WARNING: all audio devices look silent - game sound may be off!")
    log(f"using audio device: {best_name}")
    return best

def main():
    hwnd = find_game_hwnd()
    assert hwnd, "game window not found"
    log(f"game hwnd={hwnd}")
    chat_command(hwnd, "/console Sound_EnableSoundWhenGameIsInBG 1")
    time.sleep(0.5)

    mic = pick_loopback_mic()
    baseline_hf = deque(maxlen=110)  # ~5s of frames
    baseline_mf = deque(maxlen=110)
    catches = 0
    casts = 0
    t0 = time.time()
    next_lure = t0 + 8.0     # apply lure soon after start, then every LURE_INTERVAL
    lure_applied_at = None   # last successful application
    lure_log_at = 0.0        # next "remaining time" log line
    next_afk = t0 + random.uniform(AFK_MIN, AFK_MAX)
    stop = {"flag": False}
    keyboard.on_press_key("f12", lambda e: stop.__setitem__("flag", True))

    with mic.recorder(samplerate=SR, channels=1, blocksize=FRAME) as rec:
        rec.record(numframes=SR)  # warm-up
        ring = deque(maxlen=int(35 * SR / FRAME))  # last ~35s of audio

        def dump_wav(name):
            import wave
            data = np.concatenate([np.asarray(a).flatten() for a in ring])
            pcm = np.int16(np.clip(data / (np.abs(data).max() + 1e-9), -1, 1) * 32767)
            try:
                with wave.open(str(SHOT_DIR / f"{name}.wav"), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(SR)
                    w.writeframes(pcm.tobytes())
            except OSError:
                pass

        def dump_timeout_evidence():
            name = f"timeout_{time.strftime('%H%M%S')}"
            dump_wav(name)
            screenshot(hwnd, f"{name}.png")

        def drain(duration):
            """Consume (discard) audio for `duration` seconds, keeping the queue fresh."""
            end = time.time() + duration
            while time.time() < end:
                ring.append(rec.record(numframes=FRAME))

        def wait_bite(timeout):
            """Listen until splash or timeout. Returns True on bite.
            Requires HF+MF together for several consecutive frames."""
            deadline = time.time() + timeout
            confirm = 0
            while time.time() < deadline:
                if stop["flag"]:
                    return None
                data = rec.record(numframes=FRAME).flatten()
                ring.append(data)
                hf, mf = band_energies(data)
                if len(baseline_hf) > 40:
                    bl_hf = float(np.median(baseline_hf))
                    bl_mf = float(np.median(baseline_mf))
                    hit_hf = hf > HF_ABS and hf > bl_hf * HF_REL
                    hit_mf = mf > MF_ABS and mf > bl_mf * MF_REL
                    if hit_hf and hit_mf:
                        confirm += 1
                        if confirm >= CONFIRM_FRAMES:
                            log(f"[{time.time()-t0:7.1f}s] SPLASH hf={hf:.3f}/{bl_hf:.4f} "
                                f"mf={mf:.3f}/{bl_mf:.4f} conf={confirm}")
                            return True
                        continue  # don't feed splash frames into the baseline
                    else:
                        confirm = 0
                else:
                    bl_hf = bl_mf = 1e9
                baseline_hf.append(min(hf, bl_hf * 2 if baseline_hf else hf))
                baseline_mf.append(min(mf, bl_mf * 2 if baseline_mf else mf))
            return False

        while not stop["flag"]:
            # character-select screen: press Enter to re-enter the world
            if char_select_active(hwnd):
                log("character-select screen detected, pressing Enter to enter world")
                press_key(hwnd, 0x0D, 0x1C)
                drain(15.0)
                continue
            # periodic maintenance between casts (channel is down here)
            now = time.time()
            if now >= next_lure:
                if apply_lure(hwnd):
                    lure_applied_at = time.time()
                    next_lure = now + LURE_INTERVAL
                else:
                    next_lure = float("inf")  # out of worms: stop trying this session
                    log("no nightcrawlers - lure disabled, fishing on without it")
                drain(0.5)
            if lure_applied_at and now >= lure_log_at:
                lure_log_at = now + 60.0
                remaining = LURE_INTERVAL - (now - lure_applied_at)
                log(f"lure ~{max(0, int(remaining))}s left")
            if now >= next_afk:
                anti_afk(hwnd)
                next_afk = time.time() + random.uniform(AFK_MIN, AFK_MAX)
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
            if not cast_bar_active(hwnd):
                log(f"[{time.time()-t0:7.1f}s] no channel, click world to clear focus, wait and retry")
                click_world(hwnd)
                drain(5.0)
                continue
            baseline_hf.clear()
            baseline_mf.clear()
            hit = wait_bite(CAST_TIMEOUT)
            if hit is None:
                break
            if hit:
                dump_wav(f"reel_{time.strftime('%H%M%S')}")  # evidence if this was a false reel
                press_0(hwnd)  # reel
                catches += 1
                log(f"[{time.time()-t0:7.1f}s] reeled, total={catches}")
                drain(REEL_SETTLE)
                if catches <= 5 or catches % 5 == 0:
                    screenshot(hwnd, f"catch_{catches:03d}.png")
            else:
                log(f"[{time.time()-t0:7.1f}s] timeout, recast")
                dump_timeout_evidence()
            drain(0.3)

    log(f"stopped. total catches: {catches}")

if __name__ == "__main__":
    main()
