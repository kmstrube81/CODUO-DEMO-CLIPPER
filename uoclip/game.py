"""Plays a clip in the real game: in the background, or full screen as a preview. Windows only.

The game gets a private, temporary home folder (fs_homepath). It reads the player's settings
from the install but saves its config, log and downloads in the temporary one.
"""
import ctypes
import ctypes.wintypes as w
import os
import subprocess
import time

from .errors import GameError, NotReadyError
from .install import EXE

CLIP = "uoclip"
WINDOW_CLASS = "CoD:United Offensive Multiplayer"
CONSOLE_CLASS = "CoD United Offensive WinConsole"
STARTED, ENDED = b"cvar set cl_ingame 1", b"CL_Shutdown"
TO_MENU = b"cvar set cl_ingame 0"   # instead of ENDED, if a key press cancelled "nextdemo quit"
NEXT = f"execing {CLIP}".encode()     # going on to a queued clip
LOADED, FAILED = b"CL_InitCGame:", b"ERROR:"

_user = ctypes.WinDLL("user32", use_last_error=True)
_ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
_user.GetForegroundWindow.restype = _user.FindWindowW.restype = w.HWND
_user.FindWindowW.argtypes = w.LPCWSTR, w.LPCWSTR
_user.EnumWindows.argtypes = _ENUM, w.LPARAM
_user.EnumChildWindows.argtypes = w.HWND, _ENUM, w.LPARAM
_user.PostMessageW.argtypes = w.HWND, w.UINT, w.WPARAM, w.LPARAM
_user.SetWindowPos.argtypes = (w.HWND, w.HWND) + (ctypes.c_int,) * 4 + (w.UINT,)
_user.GetWindowLongW.argtypes = w.HWND, ctypes.c_int
_user.SetWindowLongW.argtypes = w.HWND, ctypes.c_int, w.LONG
_user.GetWindowThreadProcessId.argtypes = w.HWND, w.LPDWORD
for _f in (_user.IsWindowVisible, _user.SetForegroundWindow, _user.GetDlgCtrlID):
    _f.argtypes = (w.HWND,)
_user.EnableWindow.argtypes = w.HWND, w.BOOL
_user.GetClassNameW.argtypes = _user.GetWindowTextW.argtypes = w.HWND, w.LPWSTR, ctypes.c_int
_user.GetClientRect.argtypes = w.HWND, w.LPRECT
_user.SetProcessDPIAware()

GWL_STYLE, WS_POPUP, WS_FRAME = -16, -0x80000000, 0x00CF0000
WM_CLOSE, WM_COMMAND, ID_NO = 0x10, 0x111, 7
SPACE, ESCAPE = 0x20, 0x1B
HWND_BOTTOM, SWP_QUIET = 1, 0x0010 | 0x0020 | 0x0400    # no activate, new frame, no size limit


def desktop_size():
    return _user.GetSystemMetrics(0), _user.GetSystemMetrics(1)


def fit_size(desktop, wanted=None):
    """The game silently uses a small mode instead of one that does not fit the desktop."""
    if wanted:
        if wanted[0] > desktop[0] or wanted[1] > desktop[1]:
            raise NotReadyError(f"{wanted[0]}x{wanted[1]} does not fit your {desktop[0]}x{desktop[1]} "
                            "desktop, and the game needs it to")
        return wanted
    width, height = (4, 3) if desktop[0] < desktop[1] * 1.5 else (16, 9)
    unit = min(desktop[0] // width, desktop[1] // height, 1080 // height) // 2 * 2
    return unit * width, unit * height


def _owner(window):
    pid = w.DWORD()
    _user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    return pid.value


def _text(function, window):
    buffer = ctypes.create_unicode_buffer(300)
    function(window, buffer, 300)
    return buffer.value


def _enumerate(function, *args):
    found = []
    function(*args, _ENUM(lambda h, _: found.append(h) or True), 0)
    return found


class Game:
    """One run of the game. Use as a context manager, so it is always closed."""

    def __init__(self, install, mod, home, size, preview=False):
        self.install, self.mod, self.home, self.size = install, mod, home, size
        self.preview, self._held = preview, set()
        self.clip, self.clips = 1, 1        # the one playing, and how many are queued in all
        self.folder = home / (mod or "uo")
        self.process = self.window = self.started = self.ended = None
        self._log, self._pending, self._loaded = None, b"", False
        self._console_since = None

    @property
    def clip_path(self):
        return self.folder / "demos" / f"{CLIP}.dm_3"

    def after(self, number):
        """What the game does when a clip ends: play the next one, or quit."""
        return f"exec {CLIP}{number + 1}.cfg" if number < self.clips else "quit"

    def enqueue(self, number, write):
        """Adds a later clip, even while the game runs. write(path) creates its demo."""
        write(self.clip_path.with_name(f"{CLIP}{number}.dm_3"))
        # Written last: until it exists the game cannot go on to this clip.
        (self.folder / f"{CLIP}{number}.cfg").write_text(
            f'set nextdemo "{self.after(number)}"\ndemo {CLIP}{number}\n', "ascii")

    def command(self):
        settings = {"fs_homepath": self.home}
        if self.mod:
            settings["fs_game"] = self.mod
        settings |= {"r_fullscreen": int(self.preview), "r_mode": -1, "r_customwidth": self.size[0],
                     "r_customheight": self.size[1], "com_maxfps": 125, "cg_drawfps": 0,
                     "logfile": 2, "nextdemo": self.after(1)}
        return [str(self.install / EXE),
                *(str(x) for k, v in settings.items() for x in ("+set", k, v)), "+demo", CLIP]

    def __enter__(self):
        if _user.FindWindowW(WINDOW_CLASS, None):
            raise NotReadyError("United Offensive is already running; close it first")
        self._previous = _user.GetForegroundWindow()
        startup = subprocess.STARTUPINFO()
        if not self.preview:
            _user.LockSetForegroundWindow(1)    # stops the game taking focus; clicks still work
            startup.dwFlags, startup.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 4  # no activate
        # Stops Windows scaling the window on high-DPI screens.
        env = os.environ | {"__COMPAT_LAYER": "HighDpiAware"}
        try:
            self.process = subprocess.Popen(self.command(), cwd=self.install, env=env,
                                            startupinfo=startup)
        except OSError as e:
            _user.LockSetForegroundWindow(2)
            if e.winerror == 740:
                raise NotReadyError(f"{EXE} is set to run as administrator; turn that off") from e
            raise GameError(f"cannot start the game: {e.strerror}") from e
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def running(self):
        return self.process.poll() is None

    def pressed(self):
        """SPACE or ESCAPE if it was just pressed and released in the game, otherwise None."""
        front = _user.GetForegroundWindow()
        if not front or _owner(front) != self.process.pid:
            self._held = set()
            return None
        down = {key for key in (SPACE, ESCAPE) if _user.GetAsyncKeyState(key) & 0x8000}
        released, self._held = self._held - down, down
        return max(released, default=None)

    def poll(self):
        """Call often: tends the windows and follows the log."""
        self._tend_windows()
        self._read_log()

    def _tend_windows(self):
        pid, console = self.process.pid, False
        for h in _enumerate(_user.EnumWindows):
            if _owner(h) != pid or not _user.IsWindowVisible(h):
                continue
            kind = _text(_user.GetClassNameW, h)
            if kind == WINDOW_CLASS and self.window is None:
                self._prepare(h)
            elif kind == "#32770":
                self._answer(h)
            elif kind == CONSOLE_CLASS:
                console = True
        # The console flashes up during a normal exit, but stays after an error.
        if not console:
            self._console_since = None
        elif self._console_since is None:
            self._console_since = time.perf_counter()
        elif time.perf_counter() - self._console_since > 3:
            raise GameError(f"the game stopped with an error: {self._last_words()}")

    def _prepare(self, window):
        """Blocks input, and undoes Windows shrinking the window to fit its title bar.
        A preview only needs to be in front."""
        if self.preview:
            _user.SetForegroundWindow(window)
            self.window = window
            return
        _user.EnableWindow(window, False)
        style = _user.GetWindowLongW(window, GWL_STYLE)
        _user.SetWindowLongW(window, GWL_STYLE, style & ~WS_FRAME | WS_POPUP)
        _user.SetWindowPos(window, HWND_BOTTOM, 0, 0, *self.size, SWP_QUIET)
        rect = w.RECT()
        _user.GetClientRect(window, ctypes.byref(rect))
        if (rect.right, rect.bottom) != self.size:
            raise GameError(f"the game window is {rect.right}x{rect.bottom}, not "
                            f"{self.size[0]}x{self.size[1]}")
        front = _user.GetForegroundWindow()
        if front and _owner(front) == self.process.pid and self._previous:
            _user.SetForegroundWindow(self._previous)       # Windows allows this only once
        self.window = window

    def _answer(self, dialog):
        """Declines safe mode, which the game offers after a crash."""
        texts = {_user.GetDlgCtrlID(h): _text(_user.GetWindowTextW, h)
                 for h in _enumerate(_user.EnumChildWindows, dialog)}
        message = " ".join(texts.values())
        if ID_NO in texts and "safe mode" in message.lower():
            _user.PostMessageW(dialog, WM_COMMAND, ID_NO, 0)
        else:
            raise GameError(f"the game showed a message: {message[:300]}")

    def _read_log(self):
        if self._log is None:
            try:
                self._log = open(self.folder / "console_mp.log", "rb")
            except OSError:
                return
        now = time.perf_counter()
        *lines, self._pending = (self._pending + self._log.read()).split(b"\n")
        for line in lines:
            if line.startswith(FAILED) and self.ended is None:
                raise GameError("the game could not play the clip: "
                                + line[len(FAILED):].decode("latin1").strip()[:200])
            if line.startswith(NEXT):
                self.clip += 1
                self.started, self.ended, self._loaded = None, None, False
            elif line.startswith(LOADED):
                self._loaded = True
            elif self._loaded and self.started is None and STARTED in line:
                self.started = now
            elif self.started and self.ended is None and (ENDED in line or TO_MENU in line):
                self.ended = now

    def _last_words(self):
        try:
            text = (self.folder / "console_mp.log").read_bytes()[-2000:].decode("latin1")
        except OSError:
            return "it wrote no log"
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        errors = [x for x in lines if "error" in x.lower() or "couldn't" in x.lower()]
        return (errors or lines or ["its log is empty"])[-1][:200]

    def close(self):
        """Closes only the process started here, politely if possible."""
        _user.LockSetForegroundWindow(2)
        if self._log:
            self._log.close()
            self._log = None
        if self.process is None or not self.running:
            return
        if self.preview and self.window:
            # A key used while the game is told to quit would garble its "quit" command.
            _user.EnableWindow(self.window, False)
            time.sleep(0.1)
        for h in _enumerate(_user.EnumWindows):
            if _owner(h) == self.process.pid:
                _user.PostMessageW(h, WM_CLOSE, 0, 0)
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(10)
