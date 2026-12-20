# -*- coding: utf-8 -*-
"""Fast region capture test: capture bobber region at high fps during one cast."""
import ctypes
import ctypes.wintypes as W
import time

import numpy as np
from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

HWND = 131742
SR = 22050


def grab_region(hwnd, x0, y0, w, h):
    """PrintWindow a sub-rect of the window using SetWindowOrgEx."""
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    hbm = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, hbm)
    gdi32.SetWindowOrgEx(mem, x0, y0, None)
    ok = user32.PrintWindow(hwnd, mem, 2)
    gdi32.SetWindowOrgEx(mem, 0, 0, None)
    if not ok:
        gdi32.DeleteObject(hbm); gdi32.DeleteDC(mem); user32.ReleaseDC(hwnd, hdc)
        return None
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                    ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                    ("biSizeImage", W.DWORD), ("biXP", W.LONG), ("biYP", W.LONG),
                    ("biClrUsed", W.DWORD), ("biClrImp", W.DWORD)]
    bi = BIH()
    bi.biSize = ctypes.sizeof(BIH)
    bi.biWidth = w; bi.biHeight = -h
    bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, hbm, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(hbm); gdi32.DeleteDC(mem); user32.ReleaseDC(hwnd, hdc)
    return np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)[:, :, :3][:, :, ::-1].copy()


def main():
    import autofish
    hwnd = HWND
    # measure speed
    t0 = time.time()
    n = 20
    for _ in range(n):
        r = grab_region(hwnd, 1100, 500, 240, 200)
    dt = (time.time() - t0) / n
    print(f"region grab: {dt*1000:.1f} ms/frame, ok={r is not None}")
    if r is not None:
        Image.fromarray(r).save("autofish_data/shots/region_test.png")


if __name__ == "__main__":
    main()
