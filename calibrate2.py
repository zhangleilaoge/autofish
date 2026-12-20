# -*- coding: utf-8 -*-
"""Controlled calibration: focus game, cast once, record 30s loopback wav."""
import ctypes
import ctypes.wintypes as W
import time
import wave

import numpy as np
import soundcard as sc

SR = 22050
DURATION = 30.0
GAME_TITLE = "魔兽世界"

user32 = ctypes.windll.user32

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
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    user32.AttachThreadInput(cur, fg_tid, False)
    user32.AttachThreadInput(cur, tgt_tid, False)

def press_0():
    """SendInput '0' key (scan code 0x0B)."""
    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD),
                    ("time", W.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]
    class INPUT(ctypes.Structure):
        class _U(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT)]
        _anonymous_ = ("u",)
        _fields_ = [("type", W.DWORD), ("u", _U)]
    KEYEVENTF_SCANCODE = 0x0008
    KEYEVENTF_KEYUP = 0x0002
    SCAN_0 = 0x0B
    for flags in (KEYEVENTF_SCANCODE, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP):
        inp = INPUT(type=1, ki=KEYBDINPUT(0, SCAN_0, flags, 0, None))
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))
        time.sleep(0.05)

def main():
    hwnd = find_game_hwnd()
    assert hwnd, "game window not found"
    print(f"game hwnd={hwnd}, focusing...")
    force_foreground(hwnd)
    time.sleep(1.0)

    spk = sc.default_speaker()
    mic = sc.get_microphone(spk.name, include_loopback=True)
    frames = int(DURATION * SR)
    with mic.recorder(samplerate=SR, channels=1, blocksize=2048) as rec:
        rec.record(numframes=SR)  # warm-up discard
        t_cast = time.time()
        press_0()
        print(f"cast pressed at t=0")
        data = rec.record(numframes=frames).flatten()
    pcm = np.int16(np.clip(data, -1, 1) * 32767)
    with wave.open("calib_cast.wav", "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"saved calib_cast.wav ({DURATION}s), rms={np.sqrt(np.mean(data**2)):.5f}")

if __name__ == "__main__":
    main()
