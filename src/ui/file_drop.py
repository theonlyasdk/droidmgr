"""File drops from Explorer onto Tk widgets.

tkdnd is not a dependency of this project, so on Windows the shell32 API is used
directly: DragAcceptFiles registers a window with the shell, and the shell answers
a drop with WM_DROPFILES, which a subclassed window procedure intercepts.

On any other platform `enable_file_drop` reports failure and callers keep using
their normal file picker.
"""

import ctypes
import sys
import traceback
from ctypes import wintypes


WM_DROPFILES = 0x0233
GWL_WNDPROC = -4

# iFile value that asks DragQueryFile for the number of dropped files.
_DRAG_QUERY_COUNT = 0xFFFFFFFF

_LRESULT = ctypes.c_ssize_t
_WNDPROC = ctypes.WINFUNCTYPE(
    _LRESULT, wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM
)


def _window_handle(widget):
    """The HWND of a widget's window, as Tk reports it on Windows."""
    raw = widget.winfo_toplevel().winfo_id()
    # Tk hands back an integer on Windows and a hex string on some other builds.
    handle = int(raw, 16) if isinstance(raw, str) else int(raw)
    if not handle:
        raise OSError('widget has no native window handle')
    return wintypes.HWND(handle)


def _as_handle(value):
    """Coerce a window message wparam into an HDROP handle, however it arrived."""
    if isinstance(value, int):
        return wintypes.HANDLE(value)
    return wintypes.HANDLE(ctypes.cast(value, ctypes.c_void_p).value)


class _FileDropTarget:
    """Accepts file drops on one widget, inside one window.

    The window itself is registered with the shell rather than the widget, so the
    drop position is hit-tested against the widget rectangle. That keeps a single
    subclass per window however many widgets want drops.

    The instance must outlive the window: it holds the window procedure that
    native code calls back into. `enable_file_drop` stores it on the widget.
    """

    def __init__(self, widget, on_paths):
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        shell32 = ctypes.WinDLL('shell32', use_last_error=True)

        # SetWindowLongPtrW on 64-bit, SetWindowLongW on 32-bit.
        set_long = getattr(user32, 'SetWindowLongPtrW', None) or user32.SetWindowLongW
        get_long = getattr(user32, 'GetWindowLongPtrW', None) or user32.GetWindowLongW
        set_long.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_void_p)
        set_long.restype = ctypes.c_void_p
        get_long.argtypes = (wintypes.HWND, ctypes.c_int)
        get_long.restype = ctypes.c_void_p

        shell32.DragAcceptFiles.argtypes = (wintypes.HWND, wintypes.BOOL)
        shell32.DragAcceptFiles.restype = None
        shell32.DragFinish.argtypes = (wintypes.HANDLE,)
        shell32.DragFinish.restype = None
        shell32.DragQueryPoint.argtypes = (
            wintypes.HANDLE, ctypes.POINTER(wintypes.POINT))
        shell32.DragQueryPoint.restype = wintypes.BOOL
        shell32.DragQueryFileW.argtypes = (
            wintypes.HANDLE, ctypes.c_uint, wintypes.LPWSTR, ctypes.c_uint)
        shell32.DragQueryFileW.restype = ctypes.c_uint
        user32.ClientToScreen.argtypes = (
            wintypes.HWND, ctypes.POINTER(wintypes.POINT))
        user32.ClientToScreen.restype = wintypes.BOOL
        user32.CallWindowProcW.argtypes = (
            ctypes.c_void_p, wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallWindowProcW.restype = _LRESULT

        self._shell32 = shell32
        self._user32 = user32
        self._widget = widget
        self._on_paths = on_paths

        self._hwnd = _window_handle(widget)
        self._old_proc = get_long(self._hwnd, GWL_WNDPROC)
        # Kept on the instance: if this reference dies, native code would call freed
        # memory the next time a message arrives.
        self._proc = _WNDPROC(self._window_proc)
        shell32.DragAcceptFiles(self._hwnd, True)
        set_long(self._hwnd, GWL_WNDPROC, ctypes.cast(self._proc, ctypes.c_void_p))

    def _hits_widget(self, x, y):
        """Whether a screen point falls inside the visible target widget."""
        try:
            if not self._widget.winfo_viewable():
                return False
            left = self._widget.winfo_rootx()
            top = self._widget.winfo_rooty()
            width = self._widget.winfo_width()
            height = self._widget.winfo_height()
        except Exception:
            return False
        return left <= x < left + width and top <= y < top + height

    def _drop_point(self, hdrop):
        """Screen coordinates of the drop, from HDROP client coordinates."""
        point = wintypes.POINT()
        if not self._shell32.DragQueryPoint(hdrop, ctypes.byref(point)):
            return None
        if not self._user32.ClientToScreen(self._hwnd, ctypes.byref(point)):
            return None
        return point.x, point.y

    def _dropped_paths(self, hdrop):
        """Read the dropped file list using DragQueryFileW (handles Unicode and ANSI)."""
        query = self._shell32.DragQueryFileW
        count = query(hdrop, _DRAG_QUERY_COUNT, None, 0)
        if count == _DRAG_QUERY_COUNT or count == 0:
            return []
        paths = []
        for index in range(count):
            needed = query(hdrop, index, None, 0)
            if needed <= 0 or needed > 32768:
                continue
            buffer = ctypes.create_unicode_buffer(needed + 1)
            if query(hdrop, index, buffer, needed + 1):
                paths.append(buffer.value)
        return paths

    def _deliver_drop(self, point, paths):
        """Hit-test against the widget on the Tk event loop and forward paths."""
        if point is not None and paths and self._hits_widget(*point):
            self._on_paths(paths)

    def _handle_drop(self, wparam):
        hdrop = _as_handle(wparam)
        point = None
        paths = []
        try:
            point = self._drop_point(hdrop)
            if point is not None:
                paths = self._dropped_paths(hdrop)
        except Exception:
            traceback.print_exc()
        finally:
            # The handle must be released whether or not the drop was ours.
            try:
                self._shell32.DragFinish(hdrop)
            except Exception:
                pass
        if point is None or not paths:
            return
        # Hand off to the event loop: hit-testing Tk widgets and installing APKs
        # inside a window procedure would run Tcl calls inside native dispatch.
        try:
            self._widget.after(0, lambda pt=point, p=paths: self._deliver_drop(pt, p))
        except Exception:
            traceback.print_exc()

    def _window_proc(self, hwnd, msg, wparam, lparam):
        """Window procedure: swallow WM_DROPFILES, pass everything else to Tk."""
        if msg == WM_DROPFILES:
            self._handle_drop(wparam)
            return 0
        return self._user32.CallWindowProcW(self._old_proc, hwnd, msg, wparam, lparam)


def enable_file_drop(widget, on_paths):
    """Let Explorer file drops on `widget` call `on_paths` with the dropped paths.

    Failures are reported rather than swallowed: a window procedure that raises
    inside native dispatch would otherwise cost the whole UI thread.

    Args:
        widget: The widget that should react to drops
        on_paths: Callable taking a list of path strings

    Returns:
        True when drops are now accepted, False when the platform cannot support it.
    """
    if not sys.platform.startswith('win'):
        return False
    try:
        target = _FileDropTarget(widget, on_paths)
    except Exception:
        traceback.print_exc()
        return False
    # Bound to the widget so the window procedure stays valid for as long as it does.
    widget._file_drop_target = target
    return True