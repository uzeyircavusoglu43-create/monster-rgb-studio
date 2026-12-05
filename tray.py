"""Zero-dependency Windows System Tray icon & menu controller via ctypes."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import math
import os
import struct
import threading
from typing import Callable, Optional

# Win32 Constants
WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20

WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010
NIIF_INFO = 0x00000001

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
TPM_BOTTOMALIGN = 0x0020
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100

MENU_ID_SHOW = 1001
MENU_ID_TOGGLE_POWER = 1002
MENU_ID_EXIT = 1003

SINGLE_INSTANCE_MUTEX = "Local\\MonsterRGBStudio_SingleInstance_v1"
SHOW_WINDOW_MSG_NAME = "MonsterRGBStudio_ShowExistingWindow_v1"
TRAY_WINDOW_TITLE = "MonsterRGBTrayHidden"
ERROR_ALREADY_EXISTS = 183
HWND_BROADCAST = 0xFFFF
SW_RESTORE = 9

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


def ensure_app_icon(ico_path: str) -> str:
    """Create a sleek 32x32 32-bit BGRA Windows .ico file if missing."""
    if os.path.isfile(ico_path) and os.path.getsize(ico_path) >= 128:
        return ico_path

    size = 32
    pixels = bytearray()
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0

    # Bottom-up BGRA scanlines for ICO DIB
    for y in range(size - 1, -1, -1):
        for x in range(size):
            dx = abs(x - cx)
            dy = abs(y - cy)
            # Rounded square mask (radius ~6)
            edge_x = max(0.0, dx - 9.5)
            edge_y = max(0.0, dy - 9.5)
            corner_dist = math.hypot(edge_x, edge_y)

            if corner_dist > 5.8:
                pixels.extend((0, 0, 0, 0))
                continue

            dist = math.hypot(x - cx, y - cy)
            # Glowing royal-blue / magenta / white core on obsidian background
            if dist <= 5.2:
                # Bright white-to-magenta glowing core
                t = dist / 5.2
                r = round(255 * (1.0 - 0.15 * t))
                g = round(255 * (1.0 - 0.85 * t))
                b = round(255 * (1.0 - 0.10 * t))
            elif dist <= 9.2:
                # Transition ring: royal blue -> cosmic magenta
                angle = (math.atan2(y - cy, x - cx) + math.pi) / (2.0 * math.pi)
                r = round(65 + (185 - 65) * angle)
                g = round(105 + (10 - 105) * angle)
                b = round(225 + (95 - 225) * angle)
            elif corner_dist >= 4.2:
                # Sleek metallic border
                r, g, b = 75, 92, 165
            else:
                # Deep obsidian interior
                r, g, b = 17, 19, 29

            alpha = 255 if corner_dist <= 4.9 else max(0, min(255, round((5.8 - corner_dist) / 0.9 * 255)))
            pixels.extend((b, g, r, alpha))

    and_mask = b"\x00" * (size * (size // 8))
    dib_header = struct.pack(
        "<IiiHHIIiiII",
        40,              # biSize
        size,            # biWidth
        size * 2,        # biHeight (XOR + AND)
        1,               # biPlanes
        32,              # biBitCount
        0,               # biCompression (BI_RGB)
        len(pixels),     # biSizeImage
        0, 0, 0, 0,
    )
    img_data = dib_header + bytes(pixels) + and_mask
    icon_dir = struct.pack("<HHH", 0, 1, 1)
    dir_entry = struct.pack(
        "<BBBBHHII",
        size, size, 0, 0, 1, 32, len(img_data), 6 + 16
    )

    os.makedirs(os.path.dirname(os.path.abspath(ico_path)), exist_ok=True)
    with open(ico_path, "wb") as fh:
        fh.write(icon_dir + dir_entry + img_data)
    return ico_path


def _setup_win32_api():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.DefWindowProcW.restype = LRESULT

    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM

    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL

    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND

    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL

    user32.GetMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT
    ]
    user32.GetMessageW.restype = wintypes.BOOL

    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL

    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT

    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None

    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE

    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL

    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU

    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, WPARAM, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL

    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, wintypes.LPVOID,
    ]
    user32.TrackPopupMenu.restype = wintypes.BOOL

    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL

    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT

    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND

    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL

    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL

    return user32, kernel32, shell32


class SingleInstanceGuard:
    """Named Windows Mutex ensuring only one MonsterRGB instance runs at a time."""

    def __init__(self, mutex_name: str = SINGLE_INSTANCE_MUTEX) -> None:
        self.mutex_name = mutex_name
        self._handle: Optional[int] = None
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.CreateMutexW.restype = wintypes.HANDLE
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL

    def acquire(self) -> bool:
        """Acquire mutex; returns False if another instance already holds it."""
        if self._handle:
            return True
        ctypes.set_last_error(0)
        handle = self._kernel32.CreateMutexW(None, False, self.mutex_name)
        if not handle:
            return True  # fail-open if Win32 mutex creation is blocked
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            self._kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        """Release mutex handle cleanly."""
        if self._handle:
            try:
                self._kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


def notify_existing_instance(
    window_title: str = "Monster RGB Studio — Abra A7 V16.2",
) -> bool:
    """Bring the already-running MonsterRGB window to the foreground."""
    user32, _kernel32, _shell32 = _setup_win32_api()
    msg_id = user32.RegisterWindowMessageW(SHOW_WINDOW_MSG_NAME)

    tray_hwnd = user32.FindWindowW(None, TRAY_WINDOW_TITLE)
    if tray_hwnd and msg_id:
        user32.PostMessageW(tray_hwnd, msg_id, 0, 0)
        return True

    app_hwnd = user32.FindWindowW(None, window_title)
    if app_hwnd:
        user32.ShowWindow(app_hwnd, SW_RESTORE)
        user32.SetForegroundWindow(app_hwnd)
        return True

    if msg_id:
        user32.PostMessageW(wintypes.HWND(HWND_BROADCAST), msg_id, 0, 0)
    return False


class SystemTrayIcon:
    """Native Windows system tray icon running on a dedicated daemon Win32 thread."""

    _instance_counter = 0

    def __init__(
        self,
        tooltip: str,
        icon_path: str,
        on_show: Callable[[], None],
        on_toggle_power: Callable[[], None],
        on_exit: Callable[[], None],
        get_power_state: Callable[[], bool],
    ) -> None:
        self.tooltip = tooltip[:127]
        self.icon_path = icon_path
        self.on_show = on_show
        self.on_toggle_power = on_toggle_power
        self.on_exit = on_exit
        self.get_power_state = get_power_state

        self.running = False
        self.last_error: Optional[str] = None
        self._thread: Optional[threading.Thread] = None
        self._ready_event = threading.Event()
        self._hwnd: Optional[int] = None
        self._hicon: Optional[int] = None
        self._wndproc_ref = None
        self._taskbar_created_msg: int = 0
        self._show_existing_msg: int = 0
        self._user32 = None
        self._kernel32 = None
        self._shell32 = None

        SystemTrayIcon._instance_counter += 1
        self._class_name = f"MonsterRGBTrayWindow_{os.getpid()}_{SystemTrayIcon._instance_counter}"

    def start(self, timeout: float = 2.0) -> bool:
        """Start the Win32 message thread and register the tray icon."""
        if self.running:
            return True
        self._ready_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="MonsterRGBTray", daemon=True)
        self._thread.start()
        self._ready_event.wait(timeout=timeout)
        return self.running

    def stop(self) -> None:
        """Remove tray icon and shut down the hidden Win32 message loop cleanly."""
        if self._hwnd and self._user32:
            try:
                self._user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass
        if (
            self._thread is not None
            and self._thread.is_alive()
            and threading.current_thread() is not self._thread
        ):
            self._thread.join(timeout=2.0)
        self.running = False

    def show_balloon(self, title: str, message: str) -> bool:
        """Show a brief Windows notification balloon on the tray icon."""
        if not self.running or not self._hwnd or not self._shell32:
            return False
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = NIF_INFO
        nid.szInfoTitle = title[:63]
        nid.szInfo = message[:255]
        nid.dwInfoFlags = NIIF_INFO
        return bool(self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))

    def _add_notify_icon(self) -> bool:
        if not self._hwnd or not self._shell32:
            return False
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = self.tooltip
        return bool(self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))

    def _delete_notify_icon(self) -> None:
        if not self._hwnd or not self._shell32:
            return
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        try:
            self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        except Exception:
            pass

    def _show_context_menu(self) -> None:
        if not self._user32 or not self._hwnd:
            return
        menu = self._user32.CreatePopupMenu()
        if not menu:
            return
        try:
            power_label = "Işığı Kapat" if self.get_power_state() else "Işığı Aç"
            self._user32.AppendMenuW(menu, MF_STRING, MENU_ID_SHOW, "Pencereyi Aç")
            self._user32.AppendMenuW(menu, MF_STRING, MENU_ID_TOGGLE_POWER, power_label)
            self._user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            self._user32.AppendMenuW(menu, MF_STRING, MENU_ID_EXIT, "Tamamen Kapat (Çıkış)")

            pt = wintypes.POINT()
            self._user32.GetCursorPos(ctypes.byref(pt))
            self._user32.SetForegroundWindow(self._hwnd)

            cmd = int(
                self._user32.TrackPopupMenu(
                    menu,
                    TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN,
                    pt.x,
                    pt.y,
                    0,
                    self._hwnd,
                    None,
                )
            )
            self._user32.PostMessageW(self._hwnd, WM_NULL, 0, 0)

            if cmd == MENU_ID_SHOW:
                self.on_show()
            elif cmd == MENU_ID_TOGGLE_POWER:
                self.on_toggle_power()
            elif cmd == MENU_ID_EXIT:
                self.on_exit()
        finally:
            self._user32.DestroyMenu(menu)

    def _run_loop(self) -> None:
        user32, kernel32, shell32 = _setup_win32_api()
        self._user32 = user32
        self._kernel32 = kernel32
        self._shell32 = shell32

        hinst = kernel32.GetModuleHandleW(None)
        self._taskbar_created_msg = user32.RegisterWindowMessageW("TaskbarCreated")
        self._show_existing_msg = user32.RegisterWindowMessageW(SHOW_WINDOW_MSG_NAME)

        def wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAYICON:
                ev = lparam & 0xFFFF
                if ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self.on_show()
                    return 0
                if ev == WM_RBUTTONUP:
                    self._show_context_menu()
                    return 0
            elif msg == self._show_existing_msg and self._show_existing_msg != 0:
                self.on_show()
                return 0
            elif msg == self._taskbar_created_msg and self._taskbar_created_msg != 0:
                self._add_notify_icon()
                return 0
            elif msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                self._delete_notify_icon()
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wnd_proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = self._class_name

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            self.last_error = f"RegisterClassExW hatası: {ctypes.get_last_error()}"
            self._ready_event.set()
            return

        hwnd = user32.CreateWindowExW(
            0, self._class_name, TRAY_WINDOW_TITLE, 0,
            0, 0, 0, 0, None, None, hinst, None
        )
        if not hwnd:
            self.last_error = f"CreateWindowExW hatası: {ctypes.get_last_error()}"
            user32.UnregisterClassW(self._class_name, hinst)
            self._ready_event.set()
            return

        self._hwnd = hwnd
        self._hicon = user32.LoadImageW(
            None,
            self.icon_path,
            IMAGE_ICON,
            0,
            0,
            LR_LOADFROMFILE | LR_DEFAULTSIZE,
        )

        if not self._add_notify_icon():
            self.last_error = f"Shell_NotifyIconW hatası: {ctypes.get_last_error()}"
            user32.DestroyWindow(hwnd)
            if self._hicon:
                user32.DestroyIcon(self._hicon)
                self._hicon = None
            user32.UnregisterClassW(self._class_name, hinst)
            self._hwnd = None
            self._ready_event.set()
            return

        self.running = True
        self._ready_event.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        self.running = False
        self._hwnd = None
        if self._hicon:
            user32.DestroyIcon(self._hicon)
            self._hicon = None
        user32.UnregisterClassW(self._class_name, hinst)
