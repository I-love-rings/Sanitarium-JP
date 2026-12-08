# -*- coding: utf-8 -*-
"""動作確認用: 指定プロセスのウィンドウを前面に出さずに画像に保存する／キーを送る（開発用）。
  python wincap.py cap <exe 名> <出力 png>
  python wincap.py key <exe 名> <仮想キーコード 10 進> [回数]
  python wincap.py click <exe 名> <x> <y>   （クライアント座標）
"""
import ctypes
import ctypes.wintypes as wt
import sys
import time

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
psapi = ctypes.windll.psapi


def proc_name(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    n = wt.DWORD(512)
    kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
    kernel32.CloseHandle(h)
    return buf.value.split("\\")[-1].lower()


def find_window(exe):
    res = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if proc_name(pid.value) == exe.lower():
            r = wt.RECT()
            user32.GetClientRect(hwnd, ctypes.byref(r))
            if r.right > 100:
                res.append(hwnd)
        return True
    user32.EnumWindows(cb, 0)
    return res[0] if res else None


def capture(hwnd, out):
    from PIL import Image
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    w, h = r.right, r.bottom
    hdc = user32.GetDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT

    class BMI(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]
    bmi = BMI(ctypes.sizeof(BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    img.save(out)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)
    print("saved", out, w, h)


def main():
    cmd, exe = sys.argv[1], sys.argv[2]
    hwnd = find_window(exe)
    if not hwnd:
        raise SystemExit("window not found")
    if cmd == "cap":
        capture(hwnd, sys.argv[3])
    elif cmd == "key":
        vk = int(sys.argv[3])
        n = int(sys.argv[4]) if len(sys.argv) > 4 else 1
        for _ in range(n):
            sc = user32.MapVirtualKeyW(vk, 0)
            user32.PostMessageW(hwnd, 0x100, vk, 1 | (sc << 16))
            time.sleep(0.05)
            user32.PostMessageW(hwnd, 0x101, vk, 1 | (sc << 16) | 0xC0000000)
            time.sleep(0.3)
    elif cmd == "click":
        x, y = int(sys.argv[3]), int(sys.argv[4])
        lp = (y << 16) | (x & 0xFFFF)
        user32.PostMessageW(hwnd, 0x200, 0, lp)
        time.sleep(0.1)
        user32.PostMessageW(hwnd, 0x201, 1, lp)
        time.sleep(0.08)
        user32.PostMessageW(hwnd, 0x202, 0, lp)


if __name__ == "__main__":
    main()
