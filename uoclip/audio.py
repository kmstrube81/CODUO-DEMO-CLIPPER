"""Records the sound of one process, using Windows' process loopback capture."""
import ctypes
import ctypes.wintypes as w
import threading
import time
import uuid
import wave

from .errors import CaptureError

RATE, CHANNELS, FRAME = 48000, 2, 4
_GAP = RATE // 50               # smaller timing differences are jitter, not missing sound
_LOOPBACK, _CONVERT = 0x00020000, 0x80000000 | 0x08000000
_SILENT, _BAD_TIME = 2, 4


class _GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


_CLIENT = _GUID("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
_CAPTURE = _GUID("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
_HANDLED = {uuid.UUID(x).bytes_le for x in ("00000000-0000-0000-C000-000000000046",
                                            "41D949AB-9862-444A-80F6-C261334DA5EB",
                                            "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")}


class _Params(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("pid", w.DWORD), ("mode", ctypes.c_int)]


class _Variant(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("pad", ctypes.c_ushort * 3),
                ("size", w.ULONG), ("data", ctypes.c_void_p)]


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("bytes", w.DWORD),
                ("align", w.WORD), ("bits", w.WORD), ("extra", w.WORD)]


def _call(obj, index, *args):
    """Calls a COM method by its position in the interface."""
    types = [ctypes.c_void_p] + [type(a) if isinstance(a, ctypes._SimpleCData)
                                 else ctypes.c_void_p for a in args]
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    result = ctypes.WINFUNCTYPE(ctypes.c_long, *types)(table[index])(obj, *args)
    if result < 0:
        raise CaptureError(f"Windows sound capture failed (0x{result & 0xFFFFFFFF:08X})")
    return result


_QUERY = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p,
                            ctypes.POINTER(ctypes.c_void_p))
_COUNT = ctypes.WINFUNCTYPE(w.ULONG, ctypes.c_void_p)
_DONE = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)


class _Handler:
    """The callback object Windows signals once capture is ready."""

    def __init__(self):
        self.ready = threading.Event()

        def query(this, iid, out):
            if ctypes.string_at(iid, 16) in _HANDLED:
                out[0] = this
                return 0
            out[0] = None
            return -0x7FFFBFFE                      # E_NOINTERFACE

        def done(this, operation):
            self.ready.set()
            return 0

        self._methods = _QUERY(query), _COUNT(lambda _: 1), _COUNT(lambda _: 1), _DONE(done)
        self._table = (ctypes.c_void_p * 4)(
            *(ctypes.cast(m, ctypes.c_void_p).value for m in self._methods))
        self.object = ctypes.pointer(ctypes.c_void_p(ctypes.addressof(self._table)))


def _activate(pid):
    params = _Params(1, pid, 0)                     # process loopback, including children
    variant = _Variant(65, (ctypes.c_ushort * 3)(), ctypes.sizeof(params),
                       ctypes.addressof(params))    # VT_BLOB
    handler, operation = _Handler(), ctypes.c_void_p()
    try:
        activate = ctypes.WinDLL("mmdevapi").ActivateAudioInterfaceAsync
    except (OSError, AttributeError):
        raise CaptureError("this version of Windows cannot record one program's sound") from None
    activate.restype = ctypes.c_long
    result = activate(ctypes.c_wchar_p("VAD\\Process_Loopback"), ctypes.byref(_CLIENT),
                      ctypes.byref(variant), handler.object, ctypes.byref(operation))
    if result < 0 or not handler.ready.wait(5):
        raise CaptureError("this version of Windows cannot record one program's sound "
                           f"(0x{result & 0xFFFFFFFF:08X})")
    status, client = ctypes.c_long(), ctypes.c_void_p()
    _call(operation, 3, ctypes.byref(status), ctypes.byref(client))
    _call_release(operation)
    if status.value < 0:
        raise CaptureError(f"cannot record the game's sound (0x{status.value & 0xFFFFFFFF:08X})")
    return client


def _call_release(obj):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    _COUNT(table[2])(obj)


class Timeline:
    """Writes packets where their timestamps say, filling any gaps with silence."""

    def __init__(self, write):
        self.write, self.start, self.frames, self.peak = write, None, 0, 0

    def add(self, data, when):
        if self.start is None:
            self.start = when
        behind = round((when - self.start) * RATE) - self.frames
        if behind > _GAP:
            self.write(bytes(behind * FRAME))
            self.frames += behind
        self.write(data)
        self.frames += len(data) // FRAME
        samples = memoryview(data).cast("h")
        self.peak = max(self.peak, max(samples, default=0), -min(samples, default=0))


class SoundRecorder:
    """Records a process to a WAV file. `start` is when it begins, on the perf_counter clock."""

    def __init__(self, pid, path):
        self.pid, self.path = pid, path
        self.error = None
        self._stop, self._ready = threading.Event(), threading.Event()
        self._line = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    @property
    def start(self):
        return self._line.start if self._line else None

    @property
    def peak(self):
        return self._line.peak if self._line else 0

    def __enter__(self):
        self._thread.start()
        self._ready.wait(10)
        self.check()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(10)

    def check(self):
        if self.error:
            raise self.error

    def _run(self):
        ole = ctypes.WinDLL("ole32")
        ole.CoInitializeEx(None, 0)
        try:
            self._record()
        except CaptureError as e:
            self.error = e
        except OSError as e:
            self.error = CaptureError(f"cannot record the game's sound: {e}")
        finally:
            self._ready.set()
            ole.CoUninitialize()

    def _record(self):
        client = _activate(self.pid)
        fmt = _Format(1, CHANNELS, RATE, RATE * FRAME, FRAME, 16, 0)
        capture = ctypes.c_void_p()
        _call(client, 3, ctypes.c_int(0), w.DWORD(_LOOPBACK | _CONVERT),
              ctypes.c_longlong(10_000_000), ctypes.c_longlong(0), ctypes.byref(fmt), None)
        _call(client, 14, ctypes.byref(_CAPTURE), ctypes.byref(capture))
        with wave.open(str(self.path), "wb") as out:
            out.setnchannels(CHANNELS)
            out.setsampwidth(2)
            out.setframerate(RATE)
            self._line = Timeline(out.writeframesraw)
            _call(client, 10)
            self._ready.set()
            while not self._stop.is_set():
                self._drain(capture)
                time.sleep(0.01)
            _call(client, 11)
        _call_release(capture)
        _call_release(client)

    def _drain(self, capture):
        while True:
            size = w.UINT()
            _call(capture, 5, ctypes.byref(size))
            if not size.value:
                return
            data, frames, flags = ctypes.c_void_p(), w.UINT(), w.DWORD()
            position, clock = ctypes.c_ulonglong(), ctypes.c_ulonglong()
            _call(capture, 3, ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags),
                  ctypes.byref(position), ctypes.byref(clock))
            count = frames.value * FRAME
            sound = bytes(count) if flags.value & _SILENT else ctypes.string_at(data, count)
            _call(capture, 4, frames)
            when = clock.value / 1e7                # the clock perf_counter uses
            if flags.value & _BAD_TIME or not clock.value:
                when = time.perf_counter() - frames.value / RATE
            self._line.add(sound, when)
