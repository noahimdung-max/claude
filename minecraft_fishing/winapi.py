"""마인크래프트 창 찾기 / 창만 캡처 / 창에만 입력 보내기 (Windows 전용).

백그라운드 모드: 마크 창이 다른 창 뒤에 있어도
  - 화면은 PrintWindow 로 마크 창 안쪽만 캡처
  - 우클릭/Shift 는 PostMessage 로 마크 창에만 보냄 (지금 쓰는 다른 창엔 영향 없음)
마크에서 F3+P (포커스 잃어도 일시정지 안 함) 필요, 창 최소화하면 안 됨.
"""
import ctypes
import sys
import time

import numpy as np

IS_WIN = sys.platform == "win32"
if IS_WIN:
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # 64비트 윈도우에서 핸들/포인터가 잘리지 않게 인자 형식을 전부 지정
    def _sig(dll, name, res, *args):
        f = getattr(dll, name)
        f.restype, f.argtypes = res, list(args)

    H, HDC, HBMP, HGDI = wintypes.HWND, wintypes.HDC, wintypes.HBITMAP, wintypes.HGDIOBJ
    _sig(user32, "IsWindowVisible", wintypes.BOOL, H)
    _sig(user32, "GetWindowTextLengthW", ctypes.c_int, H)
    _sig(user32, "GetWindowTextW", ctypes.c_int, H, wintypes.LPWSTR, ctypes.c_int)
    _sig(user32, "GetClassNameW", ctypes.c_int, H, wintypes.LPWSTR, ctypes.c_int)
    _sig(user32, "GetForegroundWindow", H)
    _sig(user32, "IsIconic", wintypes.BOOL, H)
    _sig(user32, "IsWindow", wintypes.BOOL, H)
    _sig(user32, "ShowWindow", wintypes.BOOL, H, ctypes.c_int)
    _sig(user32, "SetForegroundWindow", wintypes.BOOL, H)
    _sig(user32, "keybd_event", None, wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
    _sig(user32, "GetClientRect", wintypes.BOOL, H, ctypes.POINTER(wintypes.RECT))
    _sig(user32, "ClientToScreen", wintypes.BOOL, H, ctypes.POINTER(wintypes.POINT))
    _sig(user32, "GetDC", HDC, H)
    _sig(user32, "ReleaseDC", ctypes.c_int, H, HDC)
    _sig(user32, "SetWindowPos", wintypes.BOOL, H, H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
    _sig(user32, "GetDpiForWindow", wintypes.UINT, H)
    _sig(user32, "PrintWindow", wintypes.BOOL, H, HDC, wintypes.UINT)
    _sig(user32, "PostMessageW", wintypes.BOOL, H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _sig(user32, "GetWindowThreadProcessId", wintypes.DWORD, H, ctypes.POINTER(wintypes.DWORD))
    _sig(kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _sig(kernel32, "SetPriorityClass", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD)
    _sig(kernel32, "SetProcessInformation", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
         wintypes.DWORD)
    _sig(kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    _sig(kernel32, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
         ctypes.POINTER(wintypes.DWORD))
    _sig(gdi32, "CreateCompatibleDC", HDC, HDC)
    _sig(gdi32, "CreateCompatibleBitmap", HBMP, HDC, ctypes.c_int, ctypes.c_int)
    _sig(gdi32, "SelectObject", HGDI, HDC, HGDI)
    _sig(gdi32, "DeleteObject", wintypes.BOOL, HGDI)
    _sig(gdi32, "DeleteDC", wintypes.BOOL, HDC)
    _sig(gdi32, "GetDIBits", ctypes.c_int, HDC, HBMP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
         ctypes.c_void_p, wintypes.UINT)

WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x0204, 0x0205
MK_RBUTTON = 0x0002
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0201, 0x0202
MK_LBUTTON = 0x0001
VK_SHIFT, SC_LSHIFT = 0x10, 0x2A
SNEAK_KEYS = {"shift": (VK_SHIFT, SC_LSHIFT), "ctrl": (0x11, 0x1D)}
PW_RENDERFULLCONTENT = 0x00000002
PW_CLIENTONLY = 0x00000001


# 마크 게임 창 종류: 26.x 는 SDL ('SDL_app', 실제 26.3 창), 1.13~1.21 은 GLFW, 그 전은 LWJGL
GAME_CLASSES = ("SDL_app", "GLFW", "LWJGL")
JAVA_EXES = ("javaw.exe", "java.exe")
CLIENT_WORDS = ("minecraft", "lunar", "feather", "badlion", "labymod", "prism", "multimc", "salwyrr")


def is_game_window(cls, exe):
    """게임 창 종류이거나 자바로 도는 창 (크롬·디스코드 같은 건 아님)."""
    return cls.startswith(GAME_CLASSES) or (exe or "").lower() in JAVA_EXES


def pick_game_window(cands):
    """창 후보 [(제목, 창 종류, 실행 파일, 넓이, hwnd)] 에서 마크 게임 창 hwnd (없으면 None).
    예전엔 제목에 'Minecraft' 가 있는 창이면 다 후보여서, 제목에 Minecraft 가 없는 클라이언트(루나·페더 등)를 쓰면
    크롬 탭('Minecraft 위키')·디스코드 같은 엉뚱한 창을 골라 백그라운드 모드에서 우클릭이 그 창으로 갔음 (아예 안 던짐).
    -> 게임 창 종류(SDL/GLFW/LWJGL)이거나 자바로 도는 창만 고르고, 그중 제목·자바·창 종류로 순위.
    (v1.9.1 은 GLFW/LWJGL 만 받아서 26.x(SDL 창)를 못 찾았음)"""
    best = None
    for title, cls, exe, area, hwnd in cands:
        if not is_game_window(cls, exe):
            continue
        t, e = title.lower(), (exe or "").lower()
        if "launcher" in t and "minecraft" in t:
            continue
        score = (4 if "minecraft" in t else 2 if any(w in t for w in CLIENT_WORDS) else 0) \
            + (2 if e in JAVA_EXES else 0) + (1 if cls.startswith(GAME_CLASSES) else 0)
        key = (score, area)
        if best is None or key > best[0]:
            best = (key, hwnd)
    return best[1] if best else None


def window_desc(hwnd):
    """로그용: 창 제목 / 종류 / 실행 파일."""
    if not IS_WIN or not hwnd:
        return "-"
    title, cls, exe, _ = _window_info(hwnd)
    return f"'{title}' / {cls} / {exe or '?'}"


def _window_info(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    exe = ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)              # QUERY_LIMITED_INFORMATION
    if h:
        try:
            pbuf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(h, 0, pbuf, ctypes.byref(size)):
                exe = pbuf.value.replace("/", "\\").rsplit("\\", 1)[-1]
        finally:
            kernel32.CloseHandle(h)
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return buf.value, cls.value, exe, (r.right - r.left) * (r.bottom - r.top)


def find_minecraft():
    """마크 게임 창 (SDL/GLFW/LWJGL 창이나 자바 창 중 제목에 Minecraft·클라이언트 이름이 있는 것 우선). 반환 hwnd 또는 None."""
    if not IS_WIN:
        return None
    cands = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        try:
            info = _window_info(hwnd)
        except Exception:
            return True
        if is_game_window(info[1], info[2]):
            cands.append(info + (hwnd,))
        return True

    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
                                   wintypes.LPARAM]
    user32.EnumWindows(cb, 0)
    return pick_game_window(cands)


def is_foreground(hwnd):
    return bool(IS_WIN and hwnd and user32.GetForegroundWindow() == hwnd)


def window_alive(hwnd):
    return (not IS_WIN) or bool(hwnd and user32.IsWindow(hwnd))


def is_minimized(hwnd):
    return IS_WIN and bool(user32.IsIconic(hwnd))


def bring_to_front(hwnd):
    """마크 창을 앞으로 (일반 모드에서 '게임 창 클릭' 대신)."""
    if not IS_WIN or not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)      # SW_RESTORE
    # 다른 앱이 포커스를 갖고 있으면 SetForegroundWindow 가 거부될 수 있어 Alt 를 한 번 눌렀다 뗌
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    return bool(user32.SetForegroundWindow(hwnd))


class _PowerThrottling(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]


def keep_awake(hwnd):
    """마크가 뒤에 있어도 느려지지 않게: 윈도우 절전 제한(EcoQoS) 끄기 + 우선순위 '높음 아래'.
    반환 (우선순위 성공, 절전 제한 끄기 성공)"""
    if not IS_WIN or not hwnd:
        return False, False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x0200 | 0x1000, False, pid.value)   # SET_INFORMATION | QUERY_LIMITED_INFORMATION
    if not h:
        return False, False
    try:
        prio = bool(kernel32.SetPriorityClass(h, 0x00008000))      # ABOVE_NORMAL_PRIORITY_CLASS
        st = _PowerThrottling(1, 0x1 | 0x4, 0)                     # 실행 속도/타이머 제한 둘 다 끔
        throttle = bool(kernel32.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st)))
        return prio, throttle
    finally:
        kernel32.CloseHandle(h)


def client_rect(hwnd):
    """창 안쪽(게임 화면)의 화면 기준 (x, y, w, h)."""
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right - r.left, r.bottom - r.top


class _BMI(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32)]


def capture_client(hwnd):
    """가려져 있어도 마크 창 안쪽을 캡처 (BGR). 실패하면 None."""
    _, _, w, h = client_rect(hwnd)
    if w <= 0 or h <= 0:
        return None
    hdc_win = user32.GetDC(hwnd)
    hdc = gdi32.CreateCompatibleDC(hdc_win)
    bmp = gdi32.CreateCompatibleBitmap(hdc_win, w, h)
    old = gdi32.SelectObject(hdc, bmp)
    try:
        ok = user32.PrintWindow(hwnd, hdc, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
        if not ok:
            return None
        bmi = _BMI()
        bmi.biSize, bmi.biWidth, bmi.biHeight = ctypes.sizeof(_BMI), w, -h
        bmi.biPlanes, bmi.biBitCount = 1, 32
        buf = np.empty((h, w, 4), np.uint8)
        gdi32.GetDIBits(hdc, bmp, 0, h, ctypes.c_void_p(buf.ctypes.data), ctypes.byref(bmi), 0)
        return np.ascontiguousarray(buf[:, :, :3])
    finally:
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(hdc)
        user32.ReleaseDC(hwnd, hdc_win)


def _lparam_xy(hwnd):
    _, _, w, h = client_rect(hwnd)
    return ((h // 2) << 16) | (w // 2)


def post_right_click(hwnd):
    lp = _lparam_xy(hwnd)
    user32.PostMessageW(hwnd, WM_RBUTTONDOWN, MK_RBUTTON, lp)
    time.sleep(0.05)
    user32.PostMessageW(hwnd, WM_RBUTTONUP, 0, lp)


def post_left_click(hwnd):
    lp = _lparam_xy(hwnd)
    user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
    time.sleep(0.015)
    user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp)


WM_MOUSEMOVE = 0x0200
KEYS = {"e": (0x45, 0x12), "esc": (0x1B, 0x01), **{str(i): (0x30 + i, 0x01 + i) for i in range(1, 10)}}


def post_key(hwnd, name):
    """키 한 번 누르고 떼기 (마크는 스캔코드로 키를 구분)."""
    vk, sc = KEYS[name]
    user32.PostMessageW(hwnd, WM_KEYDOWN, vk, (sc << 16) | 1)
    time.sleep(0.04)
    user32.PostMessageW(hwnd, WM_KEYUP, vk, (sc << 16) | 1 | (1 << 30) | (1 << 31))


def post_mouse_move(hwnd, x, y):
    """창 안쪽 좌표 (x, y) 로 마우스 이동 (인벤 화면용)."""
    user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF))


def post_shift(hwnd, down, key="shift"):
    """웅크리기 키(Shift 또는 Ctrl)를 마크 창에만 보냄."""
    vk, sc = SNEAK_KEYS.get(key, SNEAK_KEYS["shift"])
    if down:
        user32.PostMessageW(hwnd, WM_KEYDOWN, vk, (sc << 16) | 1)
    else:
        user32.PostMessageW(hwnd, WM_KEYUP, vk, (sc << 16) | 1 | (1 << 30) | (1 << 31))


class WindowScreen:
    """Screen 과 같은 모양(mon, grab, full). 좌표는 기존처럼 '화면 기준'으로 받고 창 캡처에서 잘라냄."""

    def __init__(self, hwnd, cache_sec=0.015):
        self.hwnd = hwnd
        self.cache_sec = cache_sec
        self._img, self._t, self._origin = None, 0.0, (0, 0)
        x, y, w, h = client_rect(hwnd)
        self.mon = {"left": 0, "top": 0, "width": x + w, "height": y + h}

    def _frame(self):
        now = time.perf_counter()
        if self._img is None or now - self._t > self.cache_sec:
            img = capture_client(self.hwnd)
            if img is not None:
                x, y, w, h = client_rect(self.hwnd)
                self._img, self._origin, self._t = img, (x, y), now
                self.mon = {"left": 0, "top": 0, "width": x + w, "height": y + h}
        return self._img

    def is_black(self):
        img = self._frame()
        return img is None or float(img.mean()) < 2.0

    def grab(self, roi):
        img = self._frame()
        x, y, w, h = roi
        out = np.zeros((h, w, 3), np.uint8)
        if img is None:
            return out
        ox, oy = self._origin
        x0, y0 = x - ox, y - oy
        sx0, sy0 = max(0, x0), max(0, y0)
        sx1, sy1 = min(img.shape[1], x0 + w), min(img.shape[0], y0 + h)
        if sx1 > sx0 and sy1 > sy0:
            out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = img[sy0:sy1, sx0:sx1]
        return out

    def full(self):
        return self.grab([0, 0, self.mon["width"], self.mon["height"]])


def frame_origin(hwnd):
    """WGC 가 캡처하는 창 이미지의 화면 기준 왼쪽 위 (보이지 않는 테두리 제외한 창 영역)."""
    r = wintypes.RECT()
    dwm = ctypes.WinDLL("dwmapi")
    if dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
        return r.left, r.top
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top


class WGCScreen:
    """Windows Graphics Capture (OBS·디스코드 화면공유 방식).
    게임에 '다시 그려줘' 요청을 안 해서 PrintWindow 보다 게임 부담이 적고 빠름. 가려져 있어도 됨(최소화는 X)."""

    def __init__(self, hwnd, first_frame_timeout=3.0):
        import threading
        from windows_capture import WindowsCapture
        self.hwnd = hwnd
        self._img, self._lock, self._stop = None, threading.Lock(), False
        self.frames = 0
        self.closed = False
        self.last_frame = time.perf_counter()
        self._geom_t = 0.0
        kw = dict(cursor_capture=False, window_hwnd=int(hwnd), minimum_update_interval=12)
        try:
            cap = WindowsCapture(draw_border=False, **kw)     # 노란 테두리 끔 (윈도우 11)
        except Exception:
            cap = WindowsCapture(**kw)

        @cap.event
        def on_frame_arrived(frame, control):
            if self._stop:
                control.stop()
                return
            img = np.array(frame.frame_buffer[:, :, :3])       # 콜백 밖에서 쓰려면 복사 필요
            with self._lock:
                self._img = img
                self.frames += 1
                self.last_frame = time.perf_counter()

        @cap.event
        def on_closed():
            self.closed = True

        self.control = cap.start_free_threaded()
        end = time.perf_counter() + first_frame_timeout
        while self._img is None and time.perf_counter() < end:
            time.sleep(0.02)
        if self._img is None:
            self.stop()
            raise RuntimeError("WGC 첫 화면이 안 옴")
        self._update_geom()

    def _update_geom(self):
        x, y, w, h = client_rect(self.hwnd)
        self.mon = {"left": 0, "top": 0, "width": x + w, "height": y + h}
        self._origin = frame_origin(self.hwnd)
        self._geom_t = time.perf_counter()

    def refresh_geom(self):
        """창을 옮겼으면 캡처 이미지의 화면 기준 위치도 따라감 (안 하면 옮긴 만큼 엉뚱한 곳을 잘라 읽음)."""
        try:
            self._update_geom()
        except Exception:
            pass

    def stalled(self, sec=3.0):
        """새 화면이 sec 초 넘게 안 오거나 캡처가 끊겼으면 True (다시 열어야 함)."""
        return self.closed or time.perf_counter() - self.last_frame > sec

    def stop(self):
        self._stop = True
        try:
            self.control.stop()
        except Exception:
            pass

    def is_black(self):
        with self._lock:
            img = self._img
        return img is None or float(img.mean()) < 2.0

    def grab(self, roi):
        if time.perf_counter() - self._geom_t > 0.25:
            self.refresh_geom()
        with self._lock:
            img = self._img
        x, y, w, h = roi
        out = np.zeros((h, w, 3), np.uint8)
        if img is None:
            return out
        ox, oy = self._origin
        x0, y0 = x - ox, y - oy
        sx0, sy0 = max(0, x0), max(0, y0)
        sx1, sy1 = min(img.shape[1], x0 + w), min(img.shape[0], y0 + h)
        if sx1 > sx0 and sy1 > sy0:
            out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = img[sy0:sy1, sx0:sx1]
        return out

    def full(self):
        return self.grab([0, 0, self.mon["width"], self.mon["height"]])


def open_window_screen(hwnd):
    """가려진 마크 창 캡처: WGC 먼저, 안 되면 PrintWindow. 반환 (screen, 방식 이름)"""
    try:
        s = WGCScreen(hwnd)
        if not s.is_black():
            return s, "WGC"
        s.stop()
    except Exception:
        pass
    return WindowScreen(hwnd), "PrintWindow"


# ---------------------------------------------------------------- 시점 돌리기 (모루 자동 수리)
# 마크는 '원시 입력'으로 마우스 실제 이동량을 그대로 시점 회전에 씀.
# 그래서 사람이 물 -> 모루로 돌린 마우스 이동량을 원시 입력으로 기록해 두었다가
# 같은 양을 SendInput 상대 이동으로 보내면 같은 각도로 돌고, 반대로 보내면 정확히 되돌아옴.
if IS_WIN:
    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _INPUTU(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTU)]

    class _RAWINPUTHEADER(ctypes.Structure):
        _fields_ = [("dwType", wintypes.DWORD), ("dwSize", wintypes.DWORD), ("hDevice", wintypes.HANDLE),
                    ("wParam", wintypes.WPARAM)]

    class _RAWMOUSE(ctypes.Structure):
        _fields_ = [("usFlags", wintypes.USHORT), ("ulButtons", wintypes.ULONG), ("ulRawButtons", wintypes.ULONG),
                    ("lLastX", wintypes.LONG), ("lLastY", wintypes.LONG), ("ulExtraInformation", wintypes.ULONG)]

    class _RAWINPUT(ctypes.Structure):
        _fields_ = [("header", _RAWINPUTHEADER), ("mouse", _RAWMOUSE)]

    class _RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT), ("dwFlags", wintypes.DWORD),
                    ("hwndTarget", wintypes.HWND)]

    _LRESULT = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    _sig(user32, "SendInput", wintypes.UINT, wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
    _sig(user32, "DefWindowProcW", _LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    _sig(user32, "RegisterClassW", wintypes.ATOM, ctypes.POINTER(_WNDCLASSW))
    _sig(user32, "CreateWindowExW", wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
         wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
         wintypes.HINSTANCE, wintypes.LPVOID)
    _sig(user32, "DestroyWindow", wintypes.BOOL, wintypes.HWND)
    _sig(user32, "UnregisterClassW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.HINSTANCE)
    _sig(user32, "RegisterRawInputDevices", wintypes.BOOL, ctypes.POINTER(_RAWINPUTDEVICE), wintypes.UINT,
         wintypes.UINT)
    _sig(user32, "GetRawInputData", wintypes.UINT, wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID,
         ctypes.POINTER(wintypes.UINT), wintypes.UINT)
    _sig(user32, "GetMessageW", wintypes.BOOL, ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
         wintypes.UINT)
    _sig(user32, "TranslateMessage", wintypes.BOOL, ctypes.POINTER(wintypes.MSG))
    _sig(user32, "DispatchMessageW", _LRESULT, ctypes.POINTER(wintypes.MSG))
    _sig(user32, "PostThreadMessageW", wintypes.BOOL, wintypes.DWORD, wintypes.UINT, wintypes.WPARAM,
         wintypes.LPARAM)
    _sig(kernel32, "GetCurrentThreadId", wintypes.DWORD)
    _sig(kernel32, "GetModuleHandleW", wintypes.HMODULE, wintypes.LPCWSTR)


def send_mouse_move(dx, dy, duration=None, step=4):
    """마우스를 상대적으로 (dx, dy) 만큼 부드럽게. 천천히 출발해서 천천히 멈춤.
    잘게(최대 step 칸씩) 나눠 보내고 정수로 누적해서 총 이동량은 정확히 (dx, dy).
    duration 을 안 주면 거리에 맞춰 0.15~1.2초."""
    import math
    dx, dy = int(round(dx)), int(round(dy))
    dist = max(abs(dx), abs(dy))
    if dist == 0:
        return
    if duration is None:
        duration = min(1.2, max(0.15, dist / 3000))
    n = max(1, int(dist / step + 0.999), int(duration / 0.004))
    t0 = time.perf_counter()
    sent_x = sent_y = 0
    for i in range(1, n + 1):
        f = (1 - math.cos(math.pi * i / n)) / 2                 # 천천히 -> 빠르게 -> 천천히
        tx, ty = round(dx * f), round(dy * f)
        if tx != sent_x or ty != sent_y:
            inp = _INPUT(type=0)                             # INPUT_MOUSE
            inp.u.mi = _MOUSEINPUT(tx - sent_x, ty - sent_y, 0, 0x0001, 0, 0)   # MOUSEEVENTF_MOVE (상대)
            user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
            sent_x, sent_y = tx, ty
        wait = t0 + duration * i / n - time.perf_counter()
        if wait > 0.002:
            time.sleep(wait)
    if (sent_x, sent_y) != (dx, dy):                         # 혹시 남은 것 (반올림)
        inp = _INPUT(type=0)
        inp.u.mi = _MOUSEINPUT(dx - sent_x, dy - sent_y, 0, 0x0001, 0, 0)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


class RawMouseRecorder:
    """원시 입력으로 마우스 실제 이동량(dx, dy)을 모음. 다른 창이 앞에 있어도 받음 (RIDEV_INPUTSINK)."""

    _seq = 0

    def __init__(self):
        import threading
        self.dx = self.dy = 0
        self.events = 0
        self._tid = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        self._ready.wait(2)
        return self

    def stop(self):
        if self._tid:
            user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)     # WM_QUIT
        self._thread.join(2)
        return self.dx, self.dy

    def _proc(self, hwnd, msg, wp, lp):
        if msg == 0x00FF:                                          # WM_INPUT
            size = wintypes.UINT(0)
            hdr = ctypes.sizeof(_RAWINPUTHEADER)
            user32.GetRawInputData(lp, 0x10000003, None, ctypes.byref(size), hdr)   # RID_INPUT
            if size.value:
                buf = ctypes.create_string_buffer(size.value)
                if user32.GetRawInputData(lp, 0x10000003, buf, ctypes.byref(size), hdr) == size.value:
                    raw = ctypes.cast(buf, ctypes.POINTER(_RAWINPUT)).contents
                    if raw.header.dwType == 0 and not (raw.mouse.usFlags & 1):    # 마우스, 상대 이동
                        self.dx += raw.mouse.lLastX
                        self.dy += raw.mouse.lLastY
                        self.events += 1
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _run(self):
        self._tid = kernel32.GetCurrentThreadId()
        self._wndproc = _WNDPROC(self._proc)                       # 참조 유지 (GC 되면 튕김)
        hinst = kernel32.GetModuleHandleW(None)
        RawMouseRecorder._seq += 1                                 # 매번 다른 이름 (id() 는 재사용될 수 있음)
        name = f"FishRawRec{kernel32.GetCurrentThreadId()}_{RawMouseRecorder._seq}"
        wc = _WNDCLASSW(0, self._wndproc, 0, 0, hinst, None, None, None, None, name)
        user32.RegisterClassW(ctypes.byref(wc))
        hwnd = user32.CreateWindowExW(0, name, name, 0, 0, 0, 0, 0, None, None, hinst, None)
        dev = _RAWINPUTDEVICE(0x01, 0x02, 0x00000100, hwnd)       # 마우스, RIDEV_INPUTSINK
        user32.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(_RAWINPUTDEVICE))
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.DestroyWindow(hwnd)
        user32.UnregisterClassW(name, hinst)                       # 창 클래스도 정리


def read_mouse_sensitivity():
    """마크 options.txt 의 마우스 감도·원시 입력 (기본 .minecraft). 못 읽으면 (None, None)."""
    import os
    path = os.path.join(os.environ.get("APPDATA", ""), ".minecraft", "options.txt")
    sens = raw = None
    try:
        for line in open(path, encoding="utf-8", errors="ignore"):
            k, _, v = line.strip().partition(":")
            if k == "mouseSensitivity":
                sens = float(v)
            elif k == "rawMouseInput":
                raw = v == "true"
    except OSError:
        pass
    return sens, raw


# ---------------------------------------------------------------- 단축키 (F7/F8/F12)
class KeyPoller:
    """키가 눌렸는지 윈도우에 직접 물어봄 (20ms 마다).
    키보드 후킹(keyboard 라이브러리)은 Alt+Tab 뒤 Alt 가 계속 눌린 걸로 착각해 F8 을 'Alt+F8' 로 보는 문제가 있어서
    다른 키 상태·어느 창이 앞에 있는지와 상관없이 그 키 하나만 봄."""
    VK = {"f7": 0x76, "f8": 0x77, "f9": 0x78, "f12": 0x7B}

    def __init__(self, interval=0.02, gap=0.4):
        import threading
        self.binds = {}                  # vk -> 콜백
        self.interval, self.gap = interval, gap
        self.down, self.last = {}, {}
        self.stop_ev = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def add(self, key, fn):
        vk = self.VK[key]
        user32.GetAsyncKeyState(vk)      # '지난번 이후 눌림' 표시 비우기 (예전에 누른 게 바로 실행되지 않게)
        self.down[vk] = False
        self.binds = {**self.binds, vk: fn}   # 새 dict 로 바꿔 끼움 (도는 중인 스레드와 안 부딪히게)
        return self

    def start(self):
        if not self.thread.is_alive():
            self.thread.start()
        return self

    def stop(self):
        self.stop_ev.set()

    def _run(self):
        while not self.stop_ev.wait(self.interval):
            now = time.perf_counter()
            for vk, fn in list(self.binds.items()):
                st = user32.GetAsyncKeyState(vk)
                is_down = bool(st & 0x8000)
                was_down = self.down.get(vk, False)
                # 새로 눌림 / 확인 사이에 아주 짧게 눌렀다 뗌. 꾹 눌렀다 뗄 때(was_down)는 다시 실행 안 함
                pressed = (is_down and not was_down) or (not is_down and not was_down and st & 1)
                self.down[vk] = is_down
                if pressed and now - self.last.get(vk, 0) >= self.gap:
                    self.last[vk] = now
                    try:
                        fn()
                    except Exception:
                        pass


if IS_WIN:
    _sig(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)


def resize_async(hwnd, w, h):
    """창 크기 변경을 요청만 하고 바로 돌아옴 (SWP_ASYNCWINDOWPOS). w, h 는 96DPI 기준. 요청이 들어가면 True."""
    if not IS_WIN or not hwnd:
        return False
    s = (user32.GetDpiForWindow(hwnd) or 96) / 96
    # SWP_ASYNCWINDOWPOS | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE
    return bool(user32.SetWindowPos(hwnd, None, 0, 0, round(w * s), round(h * s), 0x4000 | 0x0002 | 0x0004 | 0x0010))
