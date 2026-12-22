"""The Windows functions and structures the app uses, with their exact signatures."""

import ctypes
from ctypes.wintypes import (
    BOOL, DWORD, HANDLE, HHOOK, HINSTANCE, HKL, HMODULE, HWND, LONG, LPARAM, LPCWSTR, LPWSTR, MSG, POINT, RECT, UINT,
    WORD, WPARAM,
)

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t

HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(None, HANDLE, DWORD, HWND, LONG, LONG, DWORD, DWORD)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shcore = ctypes.WinDLL("shcore")
dwmapi = ctypes.WinDLL("dwmapi")


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", DWORD), ("scanCode", DWORD), ("flags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", POINT), ("mouseData", DWORD), ("flags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", LONG), ("dy", LONG), ("mouseData", DWORD), ("dwFlags", DWORD), ("time", DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _InputUnion(ctypes.Union):
    # MOUSEINPUT is the largest member; without it INPUT would have the wrong size.
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("union",)
    _fields_ = [("type", DWORD), ("union", _InputUnion)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", DWORD)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", DWORD), ("flags", DWORD), ("hwndActive", HWND), ("hwndFocus", HWND), ("hwndCapture", HWND),
        ("hwndMenuOwner", HWND), ("hwndMoveSize", HWND), ("hwndCaret", HWND), ("rcCaret", RECT),
    ]


def _declare(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments


# Hooks, messages and timers
_declare(user32, "SetWindowsHookExW", HHOOK, ctypes.c_int, HOOKPROC, HINSTANCE, DWORD)
_declare(user32, "UnhookWindowsHookEx", BOOL, HHOOK)
_declare(user32, "CallNextHookEx", LRESULT, HHOOK, ctypes.c_int, WPARAM, LPARAM)
_declare(user32, "SetWinEventHook", HANDLE, DWORD, DWORD, HMODULE, WINEVENTPROC, DWORD, DWORD, DWORD)
_declare(user32, "UnhookWinEvent", BOOL, HANDLE)
_declare(user32, "GetMessageW", ctypes.c_int, ctypes.POINTER(MSG), HWND, UINT, UINT)
_declare(user32, "PeekMessageW", BOOL, ctypes.POINTER(MSG), HWND, UINT, UINT, UINT)
_declare(user32, "PostThreadMessageW", BOOL, DWORD, UINT, WPARAM, LPARAM)
_declare(user32, "SetTimer", ULONG_PTR, HWND, ULONG_PTR, UINT, ctypes.c_void_p)
_declare(user32, "KillTimer", BOOL, HWND, ULONG_PTR)
_declare(user32, "RegisterHotKey", BOOL, HWND, ctypes.c_int, UINT, UINT)
_declare(user32, "UnregisterHotKey", BOOL, HWND, ctypes.c_int)
_declare(kernel32, "GetCurrentThreadId", DWORD)
_declare(kernel32, "GetModuleHandleW", HMODULE, LPCWSTR)
_declare(kernel32, "CreateMutexW", HANDLE, ctypes.c_void_p, BOOL, LPCWSTR)
_declare(kernel32, "CloseHandle", BOOL, HANDLE)
_declare(user32, "SendMessageTimeoutW", LRESULT, HWND, UINT, WPARAM, LPARAM, UINT, UINT, ctypes.POINTER(ULONG_PTR))

# Keyboard
_declare(user32, "SendInput", UINT, UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_declare(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
_declare(user32, "GetKeyState", ctypes.c_short, ctypes.c_int)
_declare(user32, "GetKeyboardLayout", HKL, DWORD)
_declare(
    user32, "ToUnicodeEx", ctypes.c_int,
    UINT, UINT, ctypes.POINTER(ctypes.c_ubyte), LPWSTR, ctypes.c_int, UINT, HKL,
)

# Windows and screens
_declare(user32, "GetForegroundWindow", HWND)
_declare(user32, "GetWindowThreadProcessId", DWORD, HWND, ctypes.POINTER(DWORD))
_declare(user32, "GetGUIThreadInfo", BOOL, DWORD, ctypes.POINTER(GUITHREADINFO))
_declare(user32, "ClientToScreen", BOOL, HWND, ctypes.POINTER(POINT))
_declare(user32, "WindowFromPoint", HWND, POINT)
_declare(user32, "IsWindow", BOOL, HWND)
_declare(user32, "GetClassNameW", ctypes.c_int, HWND, LPWSTR, ctypes.c_int)
_declare(user32, "GetWindowRect", BOOL, HWND, ctypes.POINTER(RECT))
_declare(user32, "MessageBoxW", ctypes.c_int, HWND, LPCWSTR, LPCWSTR, UINT)
_declare(user32, "GetWindowLongPtrW", ctypes.c_ssize_t, HWND, ctypes.c_int)
_declare(user32, "SetWindowLongPtrW", ctypes.c_ssize_t, HWND, ctypes.c_int, ctypes.c_ssize_t)
_declare(user32, "SetProcessDpiAwarenessContext", BOOL, HANDLE)
_declare(user32, "MonitorFromPoint", HANDLE, POINT, DWORD)
_declare(user32, "MonitorFromWindow", HANDLE, HWND, DWORD)
_declare(user32, "GetMonitorInfoW", BOOL, HANDLE, ctypes.POINTER(MONITORINFO))
_declare(shcore, "GetDpiForMonitor", LONG, HANDLE, ctypes.c_int, ctypes.POINTER(UINT), ctypes.POINTER(UINT))
_declare(dwmapi, "DwmSetWindowAttribute", LONG, HWND, DWORD, ctypes.c_void_p, DWORD)


def process_of(window):
    """The id of the process a window belongs to."""
    process = DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(process))
    return process.value


def process_at(x, y):
    """The id of the process whose window is on top at a point of the screen."""
    return process_of(user32.WindowFromPoint(POINT(x, y)))


def is_window(window):
    """Does the window still exist?"""
    return bool(user32.IsWindow(window))


def class_of(window):
    """The name of the kind of window, as its program registered it."""
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, name, len(name))
    return name.value


def gui_info(window):
    """What the thread behind a window has focused, and its text cursor if it uses Windows' own."""
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(window, None), ctypes.byref(info))
    return info
