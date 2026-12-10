"""Custom dark-themed popup menus and menubar for droidmgr.

Replaces native Win32 tk.Menu/tk.Menubutton popups (which on Windows draw
light-mode outer borders, embossed disabled shadows, and ignore hover/keyboard
menubar switching) with pure-Tk dark popups matching the Fusion Dark palette
while preserving the tk.Menu API used across the UI.
"""

import sys
import tkinter as tk
from typing import Any, Callable, Dict, List, Optional, Tuple

from .theme import THEME, get_monitor_workarea
from .dpi import scale_size
from .lucide_icons import get_icon_pair, render_lucide_icon


def _normalize_state(state: Any) -> str:
    s = str(state).lower() if state is not None else 'normal'
    return 'disabled' if s == 'disabled' else 'normal'


def _is_checked(item: Dict[str, Any]) -> bool:
    var = item.get('variable')
    if var is None:
        return False
    try:
        current = var.get()
    except Exception:
        return False
    if item['kind'] == 'radiobutton':
        return str(current) == str(item.get('value'))
    onval = item.get('onvalue', True)
    if isinstance(onval, bool):
        return bool(current) is onval
    return str(current) == str(onval)


class _MenuPopup:
    """Single visible Toplevel menu panel managed by a _MenuSession."""

    def __init__(
        self,
        session: '_MenuSession',
        menu: 'DarkMenu',
        level: int,
        x: int,
        y: int,
        anchor_y: Optional[int] = None,
        parent_rect: Optional[Tuple[int, int, int, int]] = None,
        min_width: int = 136,
    ):
        self.session = session
        self.menu = menu
        self.level = level
        self.active_index: Optional[int] = None
        self.open_cascade_index: Optional[int] = None
        self._row_widgets: List[Optional[Tuple[tk.Frame, List[Tuple[tk.Widget, bool, Optional[Tuple[tk.PhotoImage, tk.PhotoImage]]]]]]] = []
        self._images: List[tk.PhotoImage] = []

        owner = session.owner
        self.win = tk.Toplevel(owner)
        self.win.withdraw()
        self.win.overrideredirect(True)
        try:
            self.win.transient(owner)
        except Exception:
            pass
        self.win.configure(background=THEME['border'])

        inner = tk.Frame(self.win, background=THEME['surface'], padx=0, pady=4)
        inner.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)
        self._inner = inner

        items = menu._items
        has_indicators = any(it['kind'] in ('checkbutton', 'radiobutton') for it in items)
        has_icons = any(bool(it.get('icon')) for it in items)
        has_cascades = any(it['kind'] == 'cascade' for it in items)
        has_accels = any(bool(it.get('accelerator')) for it in items)
        icon_px = max(12, scale_size(14, owner)) if has_icons else 0

        for item in items:
            kind = item['kind']
            if kind == 'separator':
                sep = tk.Frame(inner, height=1, background=THEME['border'])
                sep.pack(fill=tk.X, padx=6, pady=4)
                self._row_widgets.append(None)
                continue

            row = tk.Frame(inner, background=THEME['surface'])
            row.pack(fill=tk.X, padx=4, pady=1)

            disabled = item['state'] == 'disabled'
            fg = THEME['fg_disabled'] if disabled else THEME['fg']
            children: List[Tuple[tk.Widget, bool, Optional[Tuple[tk.PhotoImage, tk.PhotoImage]]]] = []

            if has_indicators:
                mark = ''
                if kind == 'radiobutton' and _is_checked(item):
                    mark = '●'
                elif kind == 'checkbutton' and _is_checked(item):
                    mark = '✓'
                ind = tk.Label(
                    row,
                    text=mark,
                    width=2,
                    anchor='center',
                    font=('Segoe UI', 8 if kind == 'radiobutton' else 9),
                    background=THEME['surface'],
                    foreground=fg,
                    padx=2,
                    pady=3,
                )
                ind.pack(side=tk.LEFT)
                children.append((ind, False, None))

            if has_icons:
                icon_pad_l = 2 if has_indicators else 8
                icon_name = item.get('icon')
                icon_lbl = None
                if icon_name:
                    if disabled:
                        icon_d = render_lucide_icon(
                            icon_name,
                            size_px=icon_px,
                            color=THEME['fg_disabled'],
                            master=owner,
                        )
                        if icon_d is not None:
                            self._images.append(icon_d)
                            icon_lbl = tk.Label(
                                row,
                                image=icon_d,
                                background=THEME['surface'],
                                bd=0,
                                padx=0,
                                pady=0,
                            )
                            icon_lbl.pack(side=tk.LEFT, padx=(icon_pad_l, 7))
                            children.append((icon_lbl, False, None))
                    else:
                        icon_n, icon_a = get_icon_pair(
                            icon_name,
                            size_px=icon_px,
                            normal_color='#c4c4c4',
                            active_color=THEME['selection_fg'],
                            master=owner,
                        )
                        if icon_n is not None and icon_a is not None:
                            self._images.extend((icon_n, icon_a))
                            icon_lbl = tk.Label(
                                row,
                                image=icon_n,
                                background=THEME['surface'],
                                bd=0,
                                padx=0,
                                pady=0,
                            )
                            icon_lbl.pack(side=tk.LEFT, padx=(icon_pad_l, 7))
                            children.append((icon_lbl, False, (icon_n, icon_a)))
                if icon_lbl is None:
                    spacer = tk.Frame(row, width=icon_px, height=1, background=THEME['surface'])
                    spacer.pack(side=tk.LEFT, padx=(icon_pad_l, 7))
                    children.append((spacer, False, None))

            if has_icons:
                left_pad = 0
            elif has_indicators:
                left_pad = 4
            else:
                left_pad = 10
            right_pad = 12 if (has_cascades or has_accels) else 18
            lbl = tk.Label(
                row,
                text=item.get('label', ''),
                anchor='w',
                font=('Segoe UI', 9),
                background=THEME['surface'],
                foreground=fg,
                padx=0,
                pady=3,
            )
            lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(left_pad, right_pad))
            children.append((lbl, False, None))

            if has_accels:
                accel_lbl = tk.Label(
                    row,
                    text=item.get('accelerator', ''),
                    anchor='e',
                    font=('Segoe UI', 8),
                    background=THEME['surface'],
                    foreground=THEME['fg_disabled'] if disabled else THEME['fg_muted'],
                    padx=4,
                    pady=3,
                )
                accel_lbl.pack(side=tk.RIGHT)
                children.append((accel_lbl, True, None))

            if has_cascades:
                arrow = tk.Label(
                    row,
                    text='▸' if kind == 'cascade' else '',
                    width=2,
                    anchor='e',
                    font=('Segoe UI', 9),
                    background=THEME['surface'],
                    foreground=fg,
                    padx=4,
                    pady=3,
                )
                arrow.pack(side=tk.RIGHT)
                children.append((arrow, False, None))

            self._row_widgets.append((row, children))

        self.win.update_idletasks()
        req_w = max(self.win.winfo_reqwidth(), min_width)
        req_h = self.win.winfo_reqheight()

        mon_l, mon_t, mon_r, mon_b = get_monitor_workarea(owner, x, y)
        if parent_rect is not None:
            px, _py, _pw, _ph = parent_rect
            pos_x = x
            if pos_x + req_w > mon_r:
                alt_x = px - req_w + 2
                if alt_x >= mon_l:
                    pos_x = alt_x
                else:
                    pos_x = max(mon_l, mon_r - req_w)
            pos_y = min(max(mon_t, y), max(mon_t, mon_b - req_h))
        else:
            pos_x = x
            if pos_x + req_w > mon_r:
                pos_x = max(mon_l, mon_r - req_w)
            if pos_x < mon_l:
                pos_x = mon_l

            pos_y = y
            if pos_y + req_h > mon_b:
                if anchor_y is not None and anchor_y - req_h >= mon_t:
                    pos_y = anchor_y - req_h
                elif y - req_h >= mon_t and anchor_y is None:
                    pos_y = y - req_h
                else:
                    pos_y = max(mon_t, mon_b - req_h)
            if pos_y < mon_t:
                pos_y = mon_t

        self.win.geometry(f'{req_w}x{req_h}+{pos_x}+{pos_y}')
        self.win.deiconify()
        self.win.lift()
        self._geom = (pos_x, pos_y, req_w, req_h)

    def rect(self) -> Tuple[int, int, int, int]:
        try:
            w = self.win.winfo_width()
            h = self.win.winfo_height()
            if w > 1 and h > 1:
                return (self.win.winfo_rootx(), self.win.winfo_rooty(), w, h)
        except Exception:
            pass
        return self._geom

    def contains_point(self, x_root: int, y_root: int) -> bool:
        rx, ry, rw, rh = self.rect()
        return rx <= x_root < rx + rw and ry <= y_root < ry + rh

    def item_at(self, x_root: int, y_root: int) -> Optional[int]:
        for idx, entry in enumerate(self._row_widgets):
            if entry is None:
                continue
            row, _ = entry
            try:
                bw = row.winfo_width()
                bh = row.winfo_height()
                if bw <= 1 or bh <= 1:
                    continue
                bx = row.winfo_rootx()
                by = row.winfo_rooty()
            except Exception:
                continue
            if bx <= x_root < bx + bw and by <= y_root < by + bh:
                return idx
        return None

    def item_rect(self, index: int) -> Optional[Tuple[int, int, int, int]]:
        if 0 <= index < len(self._row_widgets):
            entry = self._row_widgets[index]
            if entry is None:
                return None
            row, _ = entry
            try:
                bw = row.winfo_width()
                bh = row.winfo_height()
                if bw > 1 and bh > 1:
                    return (row.winfo_rootx(), row.winfo_rooty(), bw, bh)
            except Exception:
                pass
        return None

    def set_active(self, index: Optional[int]) -> None:
        if index is not None and not self.menu._is_selectable(index):
            index = None
        if index == self.active_index:
            return
        if self.active_index is not None:
            self._paint_row(self.active_index, active=False)
        self.active_index = index
        if index is not None:
            self._paint_row(index, active=True)

    def _paint_row(self, index: int, active: bool) -> None:
        if not (0 <= index < len(self._row_widgets)):
            return
        entry = self._row_widgets[index]
        if entry is None:
            return
        item = self.menu._items[index]
        disabled = item['state'] == 'disabled'
        if active and not disabled:
            bg = THEME['selection_bg']
            fg = THEME['selection_fg']
        else:
            bg = THEME['surface']
            fg = THEME['fg_disabled'] if disabled else THEME['fg']

        row, children = entry
        row.configure(background=bg)
        for child, is_muted, icon_pair in children:
            if icon_pair is not None:
                child.configure(
                    background=bg,
                    image=icon_pair[1] if (active and not disabled) else icon_pair[0],
                )
            elif isinstance(child, tk.Frame):
                child.configure(background=bg)
            else:
                child_fg = THEME['fg_muted'] if (is_muted and not active and not disabled) else fg
                child.configure(background=bg, foreground=child_fg)

    def destroy(self) -> None:
        try:
            self.win.destroy()
        except Exception:
            pass


class _MenuSession:
    """Coordinates grab, hover, cascade submenus, and keyboard navigation."""

    def __init__(
        self,
        owner: tk.Misc,
        menu: 'DarkMenu',
        x: int,
        y: int,
        anchor_y: Optional[int] = None,
        menubar: Optional['DarkMenubar'] = None,
        menubar_index: Optional[int] = None,
        drag_from_menubar: bool = False,
        blocking: bool = False,
    ):
        self.owner = owner
        try:
            self.root = owner._root()
        except Exception:
            self.root = owner
        self.menubar = menubar
        self.menubar_index = menubar_index
        self._drag_from_menubar = drag_from_menubar
        self._drag_entered_popup = False
        self._blocking = blocking
        self._done_var: Optional[tk.BooleanVar] = tk.BooleanVar(self.root, False) if blocking else None
        self._pending_invoke: Optional[Tuple['DarkMenu', int]] = None
        self._closed = False
        self._cascade_timer: Optional[str] = None
        self._close_sub_timer: Optional[str] = None
        self._owner_binds: List[Tuple[str, str]] = []
        self._stack: List[_MenuPopup] = []
        self._prev_focus: Optional[tk.Misc] = None

        # Replace any existing open menu session cleanly.
        prev = getattr(self.root, '_active_menu_session', None)
        if prev is not None and not prev._closed:
            prev.close()
        self.root._active_menu_session = self

        try:
            focused = owner.focus_get()
            if focused is not None and focused.winfo_toplevel() is owner:
                self._prev_focus = focused
        except Exception:
            self._prev_focus = None

        try:
            self._owner_geom = (
                owner.winfo_rootx(),
                owner.winfo_rooty(),
                owner.winfo_width(),
                owner.winfo_height(),
            )
        except Exception:
            self._owner_geom = None

        if menu._postcommand is not None:
            try:
                menu._postcommand()
            except Exception:
                pass

        root_popup = _MenuPopup(self, menu, level=0, x=x, y=y, anchor_y=anchor_y)
        self._stack.append(root_popup)
        self._root_popup = root_popup

        win = root_popup.win
        win.bind('<Motion>', self._on_motion)
        win.bind('<ButtonPress-1>', self._on_press_left)
        win.bind('<ButtonRelease-1>', self._on_release_left)
        win.bind('<ButtonPress-3>', self._on_press_other)
        win.bind('<Unmap>', self._on_unmap)

        # Keep Win32 keyboard focus on `owner` rather than the overrideredirect
        # Toplevel so opening/closing the popup never deactivates `owner` or
        # pushes it behind other windows.
        try:
            for seq, handler in (
                ('<KeyPress>', self._on_key),
                ('<Deactivate>', self._on_owner_deactivate),
                ('<Configure>', self._on_owner_configure),
                ('<Unmap>', self._on_owner_unmap),
            ):
                bid = owner.bind(seq, handler, add='+')
                if bid:
                    self._owner_binds.append((seq, bid))
        except Exception:
            pass

        try:
            owner.focus_set()
        except Exception:
            pass
        try:
            win.grab_set()
        except Exception:
            pass

    def run_blocking(self) -> None:
        if self._done_var is None:
            return
        try:
            self.root.wait_variable(self._done_var)
        except tk.TclError:
            pass
        pending = self._pending_invoke
        self._pending_invoke = None
        if pending is not None:
            target_menu, target_index = pending
            target_menu.invoke(target_index)

    def _cancel_timers(self) -> None:
        for attr in ('_cascade_timer', '_close_sub_timer'):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)

    def _close_from(self, level: int) -> None:
        while len(self._stack) > level:
            popup = self._stack.pop()
            popup.destroy()
        if self._stack:
            self._stack[-1].open_cascade_index = None

    def _open_cascade(self, level: int, index: int, select_first: bool = False) -> None:
        if self._closed or level >= len(self._stack):
            return
        parent = self._stack[level]
        if not (0 <= index < len(parent.menu._items)):
            return
        item = parent.menu._items[index]
        if item['kind'] != 'cascade' or item['state'] == 'disabled':
            return
        submenu = item.get('menu')
        if submenu is None:
            return
        if parent.open_cascade_index == index and len(self._stack) > level + 1:
            if select_first:
                self._stack[level + 1].set_active(submenu._first_selectable())
            return

        self._close_from(level + 1)
        if submenu._postcommand is not None:
            try:
                submenu._postcommand()
            except Exception:
                pass
        rect = parent.item_rect(index)
        parent_rect = parent.rect()
        if rect is not None:
            sx = parent_rect[0] + parent_rect[2] - 2
            sy = rect[1] - 4
        else:
            sx = parent_rect[0] + parent_rect[2] - 2
            sy = parent_rect[1]

        sub_popup = _MenuPopup(
            self,
            submenu,
            level=level + 1,
            x=sx,
            y=sy,
            parent_rect=parent_rect,
        )
        parent.open_cascade_index = index
        parent.set_active(index)
        self._stack.append(sub_popup)
        if select_first:
            sub_popup.set_active(submenu._first_selectable())

    def _hit_test(self, x_root: int, y_root: int) -> Optional[Tuple[int, Optional[int]]]:
        for level in range(len(self._stack) - 1, -1, -1):
            popup = self._stack[level]
            if popup.contains_point(x_root, y_root):
                return (level, popup.item_at(x_root, y_root))
        return None

    def _on_motion(self, event) -> None:
        if self._closed:
            return
        x_root, y_root = event.x_root, event.y_root
        hit = self._hit_test(x_root, y_root)

        if hit is not None:
            self._drag_entered_popup = True
            level, item_idx = hit
            popup = self._stack[level]

            # Entering a deeper submenu cancels any pending close on it.
            if self._close_sub_timer is not None and level == len(self._stack) - 1:
                try:
                    self.root.after_cancel(self._close_sub_timer)
                except Exception:
                    pass
                self._close_sub_timer = None

            if item_idx is not None and popup.menu._is_selectable(item_idx):
                popup.set_active(item_idx)
                kind = popup.menu._items[item_idx]['kind']
                if kind == 'cascade':
                    if self._cascade_timer is not None:
                        try:
                            self.root.after_cancel(self._cascade_timer)
                        except Exception:
                            pass
                        self._cascade_timer = None
                    if popup.open_cascade_index != item_idx:
                        if len(self._stack) > level + 1:
                            self._open_cascade(level, item_idx)
                        else:
                            self._cascade_timer = self.root.after(
                                80,
                                lambda l=level, i=item_idx: self._open_cascade(l, i),
                            )
                else:
                    if self._cascade_timer is not None:
                        try:
                            self.root.after_cancel(self._cascade_timer)
                        except Exception:
                            pass
                        self._cascade_timer = None
                    if len(self._stack) > level + 1 and self._close_sub_timer is None:
                        self._close_sub_timer = self.root.after(
                            100,
                            lambda l=level + 1: self._close_from(l),
                        )
            else:
                if popup.open_cascade_index is None:
                    popup.set_active(None)
                if self._cascade_timer is not None:
                    try:
                        self.root.after_cancel(self._cascade_timer)
                    except Exception:
                        pass
                    self._cascade_timer = None
            return

        # Check if pointer moved onto another menubar item.
        if self.menubar is not None:
            mb_idx = self.menubar._index_at(x_root, y_root)
            if mb_idx is not None and mb_idx != self.menubar_index:
                self.menubar._switch_to(mb_idx, drag_from_menubar=self._drag_from_menubar)
                return

        # Pointer outside popups: clear active highlight on deepest non-parent popup.
        deepest = self._stack[-1]
        if deepest.open_cascade_index is None:
            deepest.set_active(None)

    def _activate_item(self, menu: 'DarkMenu', index: int) -> None:
        if self._blocking:
            self._pending_invoke = (menu, index)
            self.close()
        else:
            self.close()
            menu.invoke(index)

    def _on_press_left(self, event) -> str:
        if self._closed:
            return 'break'
        x_root, y_root = event.x_root, event.y_root
        hit = self._hit_test(x_root, y_root)
        if hit is not None:
            level, item_idx = hit
            popup = self._stack[level]
            if item_idx is not None and popup.menu._is_selectable(item_idx):
                item = popup.menu._items[item_idx]
                if item['kind'] == 'cascade':
                    self._open_cascade(level, item_idx)
                else:
                    self._activate_item(popup.menu, item_idx)
            return 'break'

        if self.menubar is not None:
            mb_idx = self.menubar._index_at(x_root, y_root)
            if mb_idx is not None:
                if mb_idx == self.menubar_index:
                    self.close()
                else:
                    self.menubar._switch_to(mb_idx, drag_from_menubar=True)
                return 'break'

        self.close()
        return 'break'

    def _on_release_left(self, event) -> str:
        if self._closed:
            return 'break'
        if self._drag_from_menubar and self._drag_entered_popup:
            hit = self._hit_test(event.x_root, event.y_root)
            if hit is not None:
                level, item_idx = hit
                popup = self._stack[level]
                if item_idx is not None and popup.menu._is_selectable(item_idx):
                    item = popup.menu._items[item_idx]
                    if item['kind'] != 'cascade':
                        self._activate_item(popup.menu, item_idx)
                        return 'break'
        self._drag_from_menubar = False
        return 'break'

    def _on_press_other(self, event) -> str:
        if self._closed:
            return 'break'
        if self._hit_test(event.x_root, event.y_root) is None:
            self.close()
        return 'break'

    def _on_key(self, event) -> str:
        if self._closed or not self._stack:
            return 'break'
        deepest = self._stack[-1]
        keysym = event.keysym

        if keysym == 'Escape':
            if len(self._stack) > 1:
                self._close_from(len(self._stack) - 1)
            else:
                self.close()
            return 'break'

        if keysym in ('Down', 'Up'):
            step = 1 if keysym == 'Down' else -1
            nxt = deepest.menu._step_selectable(deepest.active_index, step)
            if nxt is not None:
                deepest.set_active(nxt)
            return 'break'

        if keysym == 'Right':
            idx = deepest.active_index
            if idx is not None and deepest.menu._is_selectable(idx):
                if deepest.menu._items[idx]['kind'] == 'cascade':
                    self._open_cascade(len(self._stack) - 1, idx, select_first=True)
                    return 'break'
            if self.menubar is not None and self.menubar_index is not None:
                next_mb = (self.menubar_index + 1) % len(self.menubar._entries)
                self.menubar._switch_to(next_mb, select_first=True)
            return 'break'

        if keysym == 'Left':
            if len(self._stack) > 1:
                self._close_from(len(self._stack) - 1)
                return 'break'
            if self.menubar is not None and self.menubar_index is not None:
                prev_mb = (self.menubar_index - 1) % len(self.menubar._entries)
                self.menubar._switch_to(prev_mb, select_first=True)
            return 'break'

        if keysym in ('Return', 'KP_Enter', 'space'):
            idx = deepest.active_index
            if idx is not None and deepest.menu._is_selectable(idx):
                if deepest.menu._items[idx]['kind'] == 'cascade':
                    self._open_cascade(len(self._stack) - 1, idx, select_first=True)
                else:
                    self._activate_item(deepest.menu, idx)
            return 'break'

        return 'break'

    def _on_unmap(self, event) -> None:
        if not self._closed and event.widget is self._root_popup.win:
            self.close()

    def _on_owner_unmap(self, event) -> None:
        if not self._closed and event.widget is self.owner:
            self.close()

    def _on_owner_deactivate(self, _event) -> None:
        if not self._closed:
            self.close()

    def _on_owner_configure(self, _event) -> None:
        if self._closed or self._owner_geom is None:
            return
        try:
            geom = (
                self.owner.winfo_rootx(),
                self.owner.winfo_rooty(),
                self.owner.winfo_width(),
                self.owner.winfo_height(),
            )
            if geom != self._owner_geom:
                self.close()
        except Exception:
            self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._cancel_timers()

        for seq, bid in self._owner_binds:
            try:
                self.owner.unbind(seq, bid)
            except Exception:
                pass
        self._owner_binds.clear()

        try:
            self._root_popup.win.grab_release()
        except Exception:
            pass

        self._close_from(0)

        if self._prev_focus is not None:
            try:
                if self._prev_focus.winfo_exists():
                    self._prev_focus.focus_set()
            except Exception:
                pass

        if getattr(self.root, '_active_menu_session', None) is self:
            self.root._active_menu_session = None

        if self.menubar is not None:
            self.menubar._on_session_closed(self)

        if self._done_var is not None:
            try:
                self._done_var.set(True)
            except Exception:
                pass


class DarkMenu(tk.Frame):
    """Pure-Tk dark menu widget implementing the tk.Menu API."""

    def __init__(self, master: Optional[tk.Misc] = None, tearoff: int = 0,
                 postcommand: Optional[Callable[[], Any]] = None, **kwargs):
        # Accept and ignore classic tk.Menu styling kwargs for drop-in use.
        for ignored in (
            'background', 'bg', 'foreground', 'fg',
            'activebackground', 'activeforeground', 'activeborderwidth',
            'selectcolor', 'disabledforeground', 'borderwidth', 'bd',
            'relief', 'font', 'cursor', 'takefocus', 'title',
        ):
            kwargs.pop(ignored, None)
        super().__init__(master, **kwargs)
        self._tearoff = tearoff
        self._postcommand = postcommand
        self._items: List[Dict[str, Any]] = []

    def configure(self, cnf=None, **kw):
        if 'postcommand' in kw:
            self._postcommand = kw.pop('postcommand')
        for ignored in (
            'background', 'bg', 'foreground', 'fg',
            'activebackground', 'activeforeground', 'activeborderwidth',
            'selectcolor', 'disabledforeground', 'borderwidth', 'bd',
            'relief', 'font', 'tearoff',
        ):
            kw.pop(ignored, None)
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def add_command(self, **kw) -> None:
        self._items.append({
            'kind': 'command',
            'label': str(kw.get('label', '')),
            'command': kw.get('command'),
            'state': _normalize_state(kw.get('state', 'normal')),
            'accelerator': str(kw.get('accelerator', '')),
            'icon': kw.get('icon'),
        })

    def add_separator(self, **_kw) -> None:
        self._items.append({'kind': 'separator'})

    def add_cascade(self, **kw) -> None:
        self._items.append({
            'kind': 'cascade',
            'label': str(kw.get('label', '')),
            'menu': kw.get('menu'),
            'state': _normalize_state(kw.get('state', 'normal')),
            'accelerator': str(kw.get('accelerator', '')),
            'icon': kw.get('icon'),
        })

    def add_radiobutton(self, **kw) -> None:
        self._items.append({
            'kind': 'radiobutton',
            'label': str(kw.get('label', '')),
            'variable': kw.get('variable'),
            'value': kw.get('value', kw.get('label', '')),
            'command': kw.get('command'),
            'state': _normalize_state(kw.get('state', 'normal')),
            'accelerator': str(kw.get('accelerator', '')),
            'icon': kw.get('icon'),
        })

    def add_checkbutton(self, **kw) -> None:
        self._items.append({
            'kind': 'checkbutton',
            'label': str(kw.get('label', '')),
            'variable': kw.get('variable'),
            'onvalue': kw.get('onvalue', True),
            'offvalue': kw.get('offvalue', False),
            'command': kw.get('command'),
            'state': _normalize_state(kw.get('state', 'normal')),
            'accelerator': str(kw.get('accelerator', '')),
            'icon': kw.get('icon'),
        })

    def index(self, idx: Any) -> Optional[int]:
        if idx in ('end', 'last'):
            return len(self._items) - 1 if self._items else None
        if idx == 'none':
            return None
        if isinstance(idx, int):
            if 0 <= idx < len(self._items):
                return idx
            raise tk.TclError(f'bad menu index "{idx}"')
        s = str(idx)
        if s.isdigit():
            val = int(s)
            if 0 <= val < len(self._items):
                return val
            raise tk.TclError(f'bad menu index "{idx}"')
        for i, item in enumerate(self._items):
            if item.get('label') == s:
                return i
        raise tk.TclError(f'bad menu entry "{idx}"')

    def type(self, idx: Any) -> str:
        i = self.index(idx)
        if i is None:
            raise tk.TclError(f'bad menu index "{idx}"')
        return self._items[i]['kind']

    def entrycget(self, idx: Any, option: str) -> Any:
        i = self.index(idx)
        if i is None:
            raise tk.TclError(f'bad menu index "{idx}"')
        key = str(option).lstrip('-')
        item = self._items[i]
        if key == 'menu':
            sub = item.get('menu')
            return str(sub) if sub is not None else ''
        if key in item:
            return item[key]
        if key == 'state':
            return item.get('state', 'normal')
        if key == 'label':
            return item.get('label', '')
        raise tk.TclError(f'unknown option "{option}"')

    def entryconfig(self, idx: Any, **kw) -> None:
        i = self.index(idx)
        if i is None:
            raise tk.TclError(f'bad menu index "{idx}"')
        item = self._items[i]
        if 'label' in kw:
            item['label'] = str(kw['label'])
        if 'state' in kw:
            item['state'] = _normalize_state(kw['state'])
        if 'command' in kw:
            item['command'] = kw['command']
        if 'menu' in kw:
            item['menu'] = kw['menu']
        if 'variable' in kw:
            item['variable'] = kw['variable']
        if 'value' in kw:
            item['value'] = kw['value']
        if 'onvalue' in kw:
            item['onvalue'] = kw['onvalue']
        if 'offvalue' in kw:
            item['offvalue'] = kw['offvalue']
        if 'accelerator' in kw:
            item['accelerator'] = str(kw['accelerator'])
        if 'icon' in kw:
            item['icon'] = kw['icon']

    entryconfigure = entryconfig

    def delete(self, idx1: Any, idx2: Any = None) -> None:
        start = self.index(idx1)
        if start is None:
            return
        if idx2 is None:
            del self._items[start]
            return
        end = self.index(idx2)
        if end is None:
            return
        if end >= start:
            del self._items[start:end + 1]

    def _is_selectable(self, idx: int) -> bool:
        if not (0 <= idx < len(self._items)):
            return False
        item = self._items[idx]
        return item['kind'] != 'separator' and item.get('state', 'normal') != 'disabled'

    def _first_selectable(self) -> Optional[int]:
        for i in range(len(self._items)):
            if self._is_selectable(i):
                return i
        return None

    def _step_selectable(self, current: Optional[int], step: int) -> Optional[int]:
        n = len(self._items)
        if n == 0:
            return None
        if current is None:
            indices = range(n) if step > 0 else range(n - 1, -1, -1)
            for i in indices:
                if self._is_selectable(i):
                    return i
            return None
        for offset in range(1, n + 1):
            cand = (current + step * offset) % n
            if self._is_selectable(cand):
                return cand
        return None

    def invoke(self, idx: Any) -> Any:
        i = self.index(idx)
        if i is None or not self._is_selectable(i):
            return None
        item = self._items[i]
        kind = item['kind']
        if kind == 'radiobutton':
            var = item.get('variable')
            if var is not None:
                var.set(item.get('value'))
        elif kind == 'checkbutton':
            var = item.get('variable')
            if var is not None:
                onval = item.get('onvalue', True)
                offval = item.get('offvalue', False)
                var.set(offval if _is_checked(item) else onval)
        cmd = item.get('command')
        if callable(cmd):
            return cmd()
        return None

    def tk_popup(self, x_root: int, y_root: int, _entry: Any = None) -> None:
        if not self._items:
            return
        try:
            owner = self.winfo_toplevel()
        except Exception:
            owner = self.master
        session = _MenuSession(
            owner=owner,
            menu=self,
            x=int(x_root),
            y=int(y_root),
            blocking=True,
        )
        session.run_blocking()

    def grab_release(self) -> None:
        try:
            root = self._root()
        except Exception:
            return
        session = getattr(root, '_active_menu_session', None)
        if session is not None and not session._closed:
            try:
                session._root_popup.win.grab_release()
            except Exception:
                pass


class DarkMenubar(tk.Frame):
    """Fusion-dark horizontal menubar with hover switching and keyboard navigation."""

    def __init__(self, master: tk.Misc):
        super().__init__(master, background=THEME['menubar_bg'])
        self._entries: List[Tuple[str, tk.Label, DarkMenu, Optional[tk.PhotoImage], Optional[tk.PhotoImage]]] = []
        self._hovered_index: Optional[int] = None
        self._open_index: Optional[int] = None
        self._session: Optional[_MenuSession] = None

        try:
            owner = self.winfo_toplevel()
        except Exception:
            owner = master
        self._owner_win = owner
        owner.bind('<F10>', self._on_f10, add='+')

    def add_menu(
        self,
        label: str,
        menu: Optional[DarkMenu] = None,
        icon: Optional[str] = None,
    ) -> DarkMenu:
        if menu is None:
            menu = DarkMenu(self)
        idx = len(self._entries)
        icon_normal = None
        icon_active = None
        if icon:
            icon_px = max(12, scale_size(14, self))
            icon_normal, icon_active = get_icon_pair(
                icon,
                size_px=icon_px,
                normal_color='#c4c4c4',
                active_color=THEME['selection_fg'],
                master=self._owner_win,
            )

        btn_kwargs: Dict[str, Any] = {
            'text': f' {label}' if icon_normal is not None else label,
            'background': THEME['menubar_bg'],
            'foreground': THEME['fg'],
            'font': ('Segoe UI', 9),
            'padx': 9,
            'pady': 4,
            'cursor': 'arrow',
        }
        if icon_normal is not None:
            btn_kwargs['image'] = icon_normal
            btn_kwargs['compound'] = tk.LEFT

        btn = tk.Label(self, **btn_kwargs)
        btn.pack(side=tk.LEFT)
        btn.bind('<Enter>', lambda _e, i=idx: self._on_enter(i))
        btn.bind('<Leave>', lambda _e, i=idx: self._on_leave(i))
        btn.bind('<ButtonPress-1>', lambda _e, i=idx: self._on_press(i))
        self._entries.append((label, btn, menu, icon_normal, icon_active))

        if label:
            key = label[0].lower()
            self._owner_win.bind(
                f'<Alt-{key}>',
                lambda _e, i=idx: self._on_alt(i),
                add='+',
            )
        return menu

    def _paint_button(self, idx: int) -> None:
        if not (0 <= idx < len(self._entries)):
            return
        _, btn, _, icon_normal, icon_active = self._entries[idx]
        if idx == self._open_index:
            cfg: Dict[str, Any] = {
                'background': THEME['surface_alt'],
                'foreground': THEME['selection_fg'],
            }
            if icon_active is not None:
                cfg['image'] = icon_active
            btn.configure(**cfg)
        elif idx == self._hovered_index:
            cfg = {
                'background': THEME['surface'],
                'foreground': THEME['fg'],
            }
            if icon_active is not None:
                cfg['image'] = icon_active
            btn.configure(**cfg)
        else:
            cfg = {
                'background': THEME['menubar_bg'],
                'foreground': THEME['fg'],
            }
            if icon_normal is not None:
                cfg['image'] = icon_normal
            btn.configure(**cfg)

    def _on_enter(self, idx: int) -> None:
        self._hovered_index = idx
        self._paint_button(idx)

    def _on_leave(self, idx: int) -> None:
        if self._hovered_index == idx:
            self._hovered_index = None
        self._paint_button(idx)

    def _on_press(self, idx: int) -> str:
        if self._open_index == idx and self._session is not None and not self._session._closed:
            self._session.close()
        else:
            self._open_menu(idx, drag_from_menubar=True)
        return 'break'

    def _on_alt(self, idx: int) -> str:
        if self._open_index == idx and self._session is not None and not self._session._closed:
            self._session.close()
        else:
            self._open_menu(idx, select_first=True)
        return 'break'

    def _on_f10(self, _event) -> str:
        if self._entries:
            if self._session is not None and not self._session._closed:
                self._session.close()
            else:
                self._open_menu(0, select_first=True)
        return 'break'

    def _index_at(self, x_root: int, y_root: int) -> Optional[int]:
        for idx, (_label, btn, _menu, _in, _ia) in enumerate(self._entries):
            try:
                bx = btn.winfo_rootx()
                by = btn.winfo_rooty()
                bw = btn.winfo_width()
                bh = btn.winfo_height()
            except Exception:
                continue
            if bx <= x_root < bx + bw and by <= y_root < by + bh:
                return idx
        return None

    def _open_menu(
        self,
        idx: int,
        drag_from_menubar: bool = False,
        select_first: bool = False,
    ) -> None:
        if not (0 <= idx < len(self._entries)):
            return
        _, btn, menu, _in, _ia = self._entries[idx]
        if not menu._items:
            return
        if self._session is not None and not self._session._closed:
            self._session.close()
        self._session = None

        btn.update_idletasks()
        x = btn.winfo_rootx()
        y = btn.winfo_rooty() + btn.winfo_height()
        anchor_y = btn.winfo_rooty()

        prev_open = self._open_index
        self._open_index = idx
        if prev_open is not None and prev_open != idx:
            self._paint_button(prev_open)
        self._paint_button(idx)

        session = _MenuSession(
            owner=self._owner_win,
            menu=menu,
            x=x,
            y=y,
            anchor_y=anchor_y,
            menubar=self,
            menubar_index=idx,
            drag_from_menubar=drag_from_menubar,
            blocking=False,
        )
        self._session = session
        if select_first and session._stack:
            session._stack[0].set_active(menu._first_selectable())

    def _switch_to(
        self,
        idx: int,
        drag_from_menubar: bool = False,
        select_first: bool = False,
    ) -> None:
        self._open_menu(idx, drag_from_menubar=drag_from_menubar, select_first=select_first)

    def _on_session_closed(self, session: _MenuSession) -> None:
        if self._session is session:
            self._session = None
            prev = self._open_index
            self._open_index = None
            if prev is not None:
                self._paint_button(prev)
