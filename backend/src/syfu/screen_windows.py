"""Interactive-session checks and visible Windows controls for screen capture."""
import ctypes as ct
import os
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread

import win32api as api
import win32con as wc
import win32gui as gui
import win32process
import win32ts
from PIL import ImageGrab

user = ct.WinDLL("user32",use_last_error=True)
kernel = ct.WinDLL("kernel32",use_last_error=True)
user.OpenInputDesktop.restype = ct.c_void_p
user.CloseDesktop.argtypes = [ct.c_void_p]
user.GetUserObjectInformationW.argtypes = [ct.c_void_p,ct.c_int,ct.c_void_p,ct.c_uint,ct.c_void_p]
user.SetThreadDpiAwarenessContext.restype = ct.c_void_p
user.SetThreadDpiAwarenessContext.argtypes = [ct.c_void_p]
kernel.QueryFullProcessImageNameW.argtypes = [ct.c_void_p,ct.c_ulong,ct.c_wchar_p,ct.c_void_p]


@contextmanager
def physical_pixels():
    old = user.SetThreadDpiAwarenessContext(-4)
    if not old:
        raise OSError("DPI unavailable")
    try:
        yield
    finally:
        user.SetThreadDpiAwarenessContext(old)


def monitors():
    with physical_pixels():
        items = []
        for handle,_,_ in api.EnumDisplayMonitors():
            m = api.GetMonitorInfo(handle)
            bounds = m["Monitor"]
            items.append(dict(id=m["Device"],primary=bool(m["Flags"] & 1),bounds=bounds,
                              width=bounds[2]-bounds[0],height=bounds[3]-bounds[1]))
        return sorted(items,key=lambda m:not m["primary"])


def unlocked():
    session = win32ts.ProcessIdToSessionId(os.getpid())
    if session != win32ts.WTSGetActiveConsoleSessionId():
        return False
    if not any(s["SessionId"] == session and s["State"] == win32ts.WTSActive
               for s in win32ts.WTSEnumerateSessions(win32ts.WTS_CURRENT_SERVER_HANDLE)):
        return False
    desktop = user.OpenInputDesktop(0,False,1)
    if not desktop:
        return False
    try:
        name = ct.create_unicode_buffer(256)
        needed = ct.c_uint()
        return bool(user.GetUserObjectInformationW(desktop,2,name,ct.sizeof(name),ct.byref(needed))
                    and name.value.lower()=="default")
    finally:
        user.CloseDesktop(desktop)


def process_name(hwnd):
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    handle = api.OpenProcess(0x1000,False,pid)
    try:
        size = ct.c_ulong(32768)
        name = ct.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(int(handle),0,name,ct.byref(size)):
            raise OSError("Process unavailable")
        return Path(name.value).name.lower()
    finally:
        handle.Close()


class LastInput(ct.Structure):
    _fields_ = [("size",ct.c_uint32),("tick",ct.c_uint32)]


def idle_seconds():
    info = LastInput(ct.sizeof(LastInput),0)
    if not user.GetLastInputInfo(ct.byref(info)):
        return None
    elapsed = (kernel.GetTickCount()-info.tick) & 0xffffffff
    return elapsed//1000


def focused_display():
    try:
        with physical_pixels():
            hwnd = gui.GetForegroundWindow()
            if not hwnd or gui.IsIconic(hwnd):
                return None
            return api.GetMonitorInfo(api.MonitorFromWindow(hwnd,0))["Device"]
    except Exception:
        return None


class CaptureSkip(Exception):
    """Expected privacy or desktop condition, not a collector failure."""


def inspect(display,blocked):
    """Deny the entire frame if any overlapping top-level window is uncertain."""
    with physical_pixels():
        if not unlocked():
            raise CaptureSkip("Locked or inactive desktop")
        target = next((m for m in monitors() if m["id"]==display),None)
        if not target:
            raise CaptureSkip("Monitor disconnected")
        left,top,right,bottom = target["bounds"]
        windows = []
        dominant = None
        foreground = gui.GetForegroundWindow()
        def visit(hwnd,_):
            nonlocal dominant
            if not gui.IsWindowVisible(hwnd) or gui.IsIconic(hwnd):
                return True
            x,y,r,b = gui.GetWindowRect(hwnd)
            if min(r,right)<=max(x,left) or min(b,bottom)<=max(y,top):
                return True
            app = process_name(hwnd)
            # A maximized window can overlap the adjacent monitor by a thin border.
            area = (min(r,right)-max(x,left))*(min(b,bottom)-max(y,top))
            if dominant is None and area >= (right-left)*(bottom-top)*0.12:
                dominant = app
            windows.append((hwnd,app))
            return True
        gui.EnumWindows(visit,None)
        if any(app in blocked for _,app in windows):
            raise CaptureSkip("Excluded application visible")
        if not windows:
            return None
        return target["bounds"],dominant or dict(windows).get(foreground,"Desktop"),tuple(windows)


def grab(bounds):
    with physical_pixels():
        return ImageGrab.grab(bbox=bounds,all_screens=True,include_layered_windows=True)


def display_lease(display):
    import hashlib
    import win32event
    name="SYFU.Display."+hashlib.sha256(display.encode()).hexdigest()
    handle=win32event.CreateEvent(None,True,False,name)
    if api.GetLastError()==183:
        handle.Close()
        return None
    return handle


class Tray:
    """No timer triggers capture. Ctrl+Alt+F10 can only pause."""
    def __init__(self,controller):
        self.controller = controller
        self.ready = Event()
        self.hwnd = None
        self.thread = Thread(target=self.run,daemon=True)
        self.thread.start()

    def update(self,add=False):
        text = self.controller.indicator() + (" / OCR on" if self.controller.processor.active else "")
        icon = gui.LoadIcon(0,wc.IDI_WARNING if self.controller.enabled else wc.IDI_APPLICATION)
        gui.Shell_NotifyIcon(gui.NIM_ADD if add else gui.NIM_MODIFY,
            (self.hwnd,1,gui.NIF_ICON|gui.NIF_MESSAGE|gui.NIF_TIP,wc.WM_USER+1,icon,
             "SYFU · "+text+" · Ctrl+Alt+F10 to pause"))

    def alert(self,message):
        if self.ready.is_set():
            try:
                gui.Shell_NotifyIcon(gui.NIM_MODIFY,(self.hwnd,1,0x10,0,0,"",
                    message[:240],10000,"SYFU screen activity",1))
            except Exception:
                # Jobs retains the alert even when Windows suppresses notifications.
                pass

    def menu(self,hwnd,msg,w,l):
        if l not in (wc.WM_RBUTTONUP,wc.WM_LBUTTONUP):
            return 0
        menu = gui.CreatePopupMenu()
        try:
            gui.AppendMenu(menu,wc.MF_GRAYED,0,"SYFU · "+self.controller.indicator())
            gui.AppendMenu(menu,0,1,"Pause until resumed   Ctrl+Alt+F10")
            gui.AppendMenu(menu,0,2,"Pause for 15 minutes")
            gui.AppendMenu(menu,0,3,"Stop screen capture")
            if self.controller.processor.active:
                gui.AppendMenu(menu,0,6,"Pause local OCR")
            gui.AppendMenu(menu,0,4,"Open SYFU")
            gui.AppendMenu(menu,0,5,"Quit SYFU and stop capture")
            gui.SetForegroundWindow(hwnd)
            x,y = gui.GetCursorPos()
            gui.TrackPopupMenu(menu,wc.TPM_RIGHTBUTTON,x,y,0,hwnd,None)
        finally:
            gui.DestroyMenu(menu)
        return 0

    def command(self,hwnd,msg,w,l):
        if msg==wc.WM_HOTKEY or w==1:
            self.controller.pause()
        elif w==2:
            self.controller.pause(900)
        elif w==3:
            self.controller.stop()
        elif w==4:
            self.controller.reopen()
        elif w==5:
            self.controller.quit_app()
        elif w==6:
            self.controller.processor.control("pause")
            self.controller.notify()
        return 0

    def restart(self,*args):
        self.controller.stop()
        self.update(True)
        return 0

    def run(self):
        cls = gui.WNDCLASS()
        cls.lpszClassName = "SYFUScreenControls"
        cls.hInstance = api.GetModuleHandle(None)
        cls.lpfnWndProc = {wc.WM_USER+1:self.menu, wc.WM_HOTKEY:self.command,
                           wc.WM_COMMAND:self.command,
                           gui.RegisterWindowMessage("TaskbarCreated"):self.restart}
        gui.RegisterClass(cls)
        self.hwnd = gui.CreateWindow(cls.lpszClassName,"SYFU screen controls",0,0,0,0,0,
                                     0,0,cls.hInstance,None)
        try:
            if not user.RegisterHotKey(ct.c_void_p(self.hwnd),1,wc.MOD_CONTROL|wc.MOD_ALT,wc.VK_F10):
                return
            self.update(True)
            self.ready.set()
            gui.PumpMessages()
        finally:
            self.ready.clear()
            user.UnregisterHotKey(ct.c_void_p(self.hwnd),1)
            self.controller.stop()
            gui.Shell_NotifyIcon(gui.NIM_DELETE,(self.hwnd,1))
