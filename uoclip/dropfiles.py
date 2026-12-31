"""Lets files be dropped on a Tk window, using plain Windows calls."""
import ctypes
import ctypes.wintypes as w

_WM_DROPFILES, _GWL_WNDPROC = 0x0233, -4
_PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_keep = []                      # Windows calls these for as long as the window lives


def accept_drops(window, received):
    """Appends dropped paths to `received`. The window should look there now and then: it is
    not safe to use Tk from inside the message handler."""
    user, shell = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
    change = user.SetWindowLongPtrW
    change.argtypes, change.restype = (w.HWND, ctypes.c_int, ctypes.c_void_p), ctypes.c_void_p
    user.CallWindowProcW.argtypes = (ctypes.c_void_p, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    user.CallWindowProcW.restype = ctypes.c_ssize_t
    shell.DragAcceptFiles.argtypes = w.HWND, w.BOOL
    shell.DragFinish.argtypes = (w.HANDLE,)
    shell.DragQueryFileW.argtypes = w.HANDLE, w.UINT, w.LPWSTR, w.UINT
    window.update_idletasks()
    handle = int(window.wm_frame(), 16)

    def handler(h, message, first, second):
        if message != _WM_DROPFILES:
            return user.CallWindowProcW(previous, h, message, first, second)
        length = shell.DragQueryFileW(first, 0, None, 0)
        name = ctypes.create_unicode_buffer(length + 1)
        shell.DragQueryFileW(first, 0, name, length + 1)
        shell.DragFinish(first)
        received.append(name.value)
        return 0

    proc = _PROC(handler)
    previous = change(handle, _GWL_WNDPROC, ctypes.cast(proc, ctypes.c_void_p))
    shell.DragAcceptFiles(handle, True)
    _keep.append(proc)
