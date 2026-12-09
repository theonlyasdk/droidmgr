"""Fusion-inspired dark theme and Windows dark title-bar helpers for droidmgr."""

import sys
import tkinter as tk
from tkinter import ttk


DARK_THEME = {
    'bg': '#2b2b2b',
    'menubar_bg': '#232323',
    'surface': '#333333',
    'surface_alt': '#3c3c3c',
    'surface_pressed': '#484848',
    'field_bg': '#1e1e1e',
    'border': '#454545',
    'fg': '#ebebeb',
    'fg_muted': '#a0a0a0',
    'fg_disabled': '#737373',
    'accent': '#2a82da',
    'accent_hover': '#3d94eb',
    'selection_bg': '#2a82da',
    'selection_fg': '#ffffff',
    'hover_bg': '#34383e',
    'hover_border': '#4a6b8c',
    'tile_sel_bg': '#24476c',
    'tile_sel_border': '#3d94eb',
    'skel_a': '#2f2f32',
    'skel_b': '#3a3a3e',
    'stripe_bg': '#242629',
    'link': '#5eb3f7',
    'success': '#66bb6a',
    'warning': '#ffb74d',
    'error': '#f48771',
    'info': '#64b5f6',
    'warn_banner_bg': '#3f3116',
    'warn_banner_fg': '#ffd580',
    'filter_unsaved': '#3d3317',
    'filter_empty': '#421f22',
    'filter_match': '#1b3824',
    'tooltip_bg': '#333333',
    'tooltip_fg': '#ebebeb',
    'chart_bg': '#1e1e1e',
    'chart_grid': '#2f3339',
    'chart_axis': '#9aa4b0',
    'cpu_line': '#5ba3f5',
    'cpu_fill': '#233b57',
    'mem_line': '#f0a34b',
    'cpu_box_bg': '#222d3a',
    'cpu_box_val': '#90c2ff',
    'mem_box_bg': '#362a1d',
    'mem_box_val': '#ffc478',
    'trough': '#232323',
    'trough_edge': '#454545',
}

# Alias exported for UI modules that import THEME directly.
THEME = DARK_THEME

_DWMWA_USE_IMMUTABLE_DARK_MODE = 20
_DWMWA_USE_IMMUTABLE_DARK_MODE_BEFORE_20H1 = 19


def enable_dark_title_bar(window: tk.Misc, update_idle: bool = True) -> None:
    """Enable the Windows 10/11 dark title bar on a Tk or Toplevel window."""
    if not sys.platform.startswith('win') or window is None:
        return
    try:
        import ctypes
        from ctypes import wintypes

        if update_idle:
            window.update_idletasks()
        raw_id = window.winfo_id()
        hwnd = int(raw_id, 16) if isinstance(raw_id, str) else int(raw_id)
        if not hwnd:
            return

        user32 = ctypes.WinDLL('user32')
        user32.GetParent.argtypes = (wintypes.HWND,)
        user32.GetParent.restype = wintypes.HWND
        dwmapi = ctypes.WinDLL('dwmapi')
        dwmapi.DwmSetWindowAttribute.argtypes = (
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

        parent = user32.GetParent(wintypes.HWND(hwnd))
        targets = [parent, hwnd] if parent else [hwnd]
        value = ctypes.c_int(1)
        for target in targets:
            target_hwnd = wintypes.HWND(target)
            res = dwmapi.DwmSetWindowAttribute(
                target_hwnd,
                _DWMWA_USE_IMMUTABLE_DARK_MODE,
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            if res != 0:
                dwmapi.DwmSetWindowAttribute(
                    target_hwnd,
                    _DWMWA_USE_IMMUTABLE_DARK_MODE_BEFORE_20H1,
                    ctypes.byref(value),
                    ctypes.sizeof(value),
                )
    except Exception:
        pass


def style_menu_widget(menu: tk.Menu) -> None:
    """Apply Fusion dark styling to a tk.Menu popup or submenu."""
    t = THEME
    try:
        menu.configure(
            background=t['surface'],
            foreground=t['fg'],
            activebackground=t['selection_bg'],
            activeforeground=t['selection_fg'],
            selectcolor=t['fg'],
            disabledforeground=t['fg_disabled'],
            borderwidth=1,
            relief=tk.FLAT,
            activeborderwidth=0,
        )
    except Exception:
        pass


def _configure_tk_options(root: tk.Misc) -> None:
    """Set classic Tk widget defaults via the option database."""
    t = THEME
    options = (
        ('*Background', t['bg']),
        ('*Foreground', t['fg']),
        ('*insertBackground', t['fg']),
        ('*selectBackground', t['selection_bg']),
        ('*selectForeground', t['selection_fg']),
        ('*activeBackground', t['surface_alt']),
        ('*activeForeground', t['selection_fg']),
        ('*disabledForeground', t['fg_disabled']),
        ('*highlightBackground', t['border']),
        ('*highlightColor', t['accent_hover']),
        ('*Text.background', t['field_bg']),
        ('*Text.foreground', t['fg']),
        ('*Listbox.background', t['field_bg']),
        ('*Listbox.foreground', t['fg']),
        ('*Entry.background', t['field_bg']),
        ('*Entry.foreground', t['fg']),
        ('*Canvas.background', t['bg']),
        ('*Button.background', t['surface_alt']),
        ('*Button.foreground', t['fg']),
        ('*Button.activeBackground', t['surface_pressed']),
        ('*Button.activeForeground', t['selection_fg']),
        ('*Menu.background', t['surface']),
        ('*Menu.foreground', t['fg']),
        ('*Menu.activeBackground', t['selection_bg']),
        ('*Menu.activeForeground', t['selection_fg']),
        ('*Menu.selectColor', t['fg']),
        ('*Menu.disabledForeground', t['fg_disabled']),
        ('*Menu.borderWidth', 1),
        ('*Menu.relief', 'flat'),
        ('*TCombobox*Listbox.background', t['surface']),
        ('*TCombobox*Listbox.foreground', t['fg']),
        ('*TCombobox*Listbox.selectBackground', t['selection_bg']),
        ('*TCombobox*Listbox.selectForeground', t['selection_fg']),
        ('*Checkbutton.selectColor', t['surface']),
        ('*Radiobutton.selectColor', t['surface']),
        ('*Scale.background', t['bg']),
        ('*Scale.troughColor', t['surface']),
    )
    for pattern, value in options:
        try:
            root.option_add(pattern, value)
        except Exception:
            pass


def _configure_ttk_styles(window: tk.Misc) -> None:
    """Configure the 'clam' ttk theme to resemble Qt Fusion Dark."""
    t = THEME
    style = ttk.Style(window)
    try:
        style.theme_use('clam')
    except Exception:
        pass

    style.configure(
        '.',
        background=t['bg'],
        foreground=t['fg'],
        troughcolor=t['trough'],
        bordercolor=t['border'],
        darkcolor=t['border'],
        lightcolor=t['border'],
        selectbackground=t['selection_bg'],
        selectforeground=t['selection_fg'],
        fieldbackground=t['field_bg'],
        insertcolor=t['fg'],
        focuscolor=t['accent'],
    )
    style.configure('TFrame', background=t['bg'])
    style.configure('TLabel', background=t['bg'], foreground=t['fg'])
    style.configure('TLabelframe', background=t['bg'], bordercolor=t['border'],
                    lightcolor=t['border'], darkcolor=t['border'],
                    borderwidth=1, relief='solid')
    style.configure('TLabelframe.Label', background=t['bg'], foreground=t['fg'],
                    padding=(4, 0))

    style.configure(
        'TButton',
        background=t['surface'],
        foreground=t['fg'],
        bordercolor=t['border'],
        lightcolor=t['surface'],
        darkcolor=t['surface'],
        focuscolor=t['accent'],
        borderwidth=1,
        relief='flat',
        padding=(10, 4),
    )
    style.map(
        'TButton',
        background=[
            ('disabled', t['bg']),
            ('pressed', t['surface_pressed']),
            ('active', t['surface_alt']),
        ],
        foreground=[('disabled', t['fg_disabled'])],
        bordercolor=[('focus', t['accent_hover']), ('active', '#5c5c5c')],
    )

    style.configure(
        'TCheckbutton',
        background=t['bg'],
        foreground=t['fg'],
        indicatorcolor=t['field_bg'],
        indicatorrelief='flat',
        indicatormargin=4,
        focuscolor=t['accent'],
    )
    style.map(
        'TCheckbutton',
        background=[('active', t['bg'])],
        foreground=[('disabled', t['fg_disabled'])],
        indicatorcolor=[('selected', t['accent']), ('active', t['surface_alt'])],
    )

    style.configure(
        'TRadiobutton',
        background=t['bg'],
        foreground=t['fg'],
        indicatorcolor=t['field_bg'],
        indicatorrelief='flat',
        indicatormargin=4,
        focuscolor=t['accent'],
    )
    style.map(
        'TRadiobutton',
        background=[('active', t['bg'])],
        foreground=[('disabled', t['fg_disabled'])],
        indicatorcolor=[('selected', t['accent']), ('active', t['surface_alt'])],
    )

    style.configure(
        'TEntry',
        fieldbackground=t['field_bg'],
        foreground=t['fg'],
        bordercolor=t['border'],
        lightcolor=t['border'],
        darkcolor=t['border'],
        insertcolor=t['fg'],
        padding=(5, 3),
    )
    style.map(
        'TEntry',
        fieldbackground=[('disabled', t['bg']), ('readonly', t['surface'])],
        foreground=[('disabled', t['fg_disabled'])],
        bordercolor=[('focus', t['accent_hover'])],
    )

    style.configure('FilterUnsaved.TEntry', fieldbackground=t['filter_unsaved'],
                    foreground=t['fg'], bordercolor=t['border'],
                    insertcolor=t['fg'], padding=(5, 3))
    style.configure('FilterEmpty.TEntry', fieldbackground=t['filter_empty'],
                    foreground=t['fg'], bordercolor=t['border'],
                    insertcolor=t['fg'], padding=(5, 3))
    style.configure('FilterMatch.TEntry', fieldbackground=t['filter_match'],
                    foreground=t['fg'], bordercolor=t['border'],
                    insertcolor=t['fg'], padding=(5, 3))

    style.configure(
        'TCombobox',
        fieldbackground=t['field_bg'],
        background=t['surface'],
        foreground=t['fg'],
        arrowcolor=t['fg'],
        bordercolor=t['border'],
        lightcolor=t['border'],
        darkcolor=t['border'],
        insertcolor=t['fg'],
        padding=(5, 3),
    )
    style.map(
        'TCombobox',
        fieldbackground=[('readonly', t['surface']), ('disabled', t['bg'])],
        foreground=[('disabled', t['fg_disabled']), ('readonly', t['fg'])],
        background=[('active', t['surface_alt']), ('pressed', t['surface_pressed'])],
        bordercolor=[('focus', t['accent_hover'])],
        arrowcolor=[('disabled', t['fg_disabled'])],
    )

    style.configure(
        'TSpinbox',
        fieldbackground=t['field_bg'],
        background=t['surface'],
        foreground=t['fg'],
        arrowcolor=t['fg'],
        bordercolor=t['border'],
        lightcolor=t['border'],
        darkcolor=t['border'],
        insertcolor=t['fg'],
        padding=(5, 3),
    )
    style.map(
        'TSpinbox',
        fieldbackground=[('disabled', t['bg'])],
        foreground=[('disabled', t['fg_disabled'])],
        bordercolor=[('focus', t['accent_hover'])],
    )

    style.configure(
        'TNotebook',
        background=t['bg'],
        bordercolor=t['border'],
        lightcolor=t['border'],
        darkcolor=t['border'],
        tabmargins=[2, 4, 2, 0],
    )
    style.configure(
        'TNotebook.Tab',
        background=t['menubar_bg'],
        foreground=t['fg_muted'],
        bordercolor=t['border'],
        lightcolor=t['menubar_bg'],
        darkcolor=t['border'],
        padding=[12, 5],
        focuscolor=t['bg'],
    )
    style.map(
        'TNotebook.Tab',
        background=[('selected', t['bg']), ('active', t['surface'])],
        foreground=[('selected', t['fg']), ('active', t['fg'])],
        lightcolor=[('selected', t['bg']), ('active', t['surface'])],
        expand=[('selected', [1, 2, 1, 0])],
    )

    style.configure(
        'Treeview',
        background=t['field_bg'],
        fieldbackground=t['field_bg'],
        foreground=t['fg'],
        bordercolor=t['border'],
        lightcolor=t['border'],
        darkcolor=t['border'],
        relief='flat',
    )
    style.map(
        'Treeview',
        background=[('selected', t['selection_bg'])],
        foreground=[('selected', t['selection_fg'])],
    )
    style.configure(
        'Treeview.Heading',
        background=t['surface'],
        foreground=t['fg'],
        bordercolor=t['border'],
        lightcolor=t['surface'],
        darkcolor=t['border'],
        relief='flat',
        padding=(6, 4),
    )
    style.map(
        'Treeview.Heading',
        background=[('active', t['surface_alt']), ('pressed', t['surface_pressed'])],
    )

    for orient in ('Vertical.TScrollbar', 'Horizontal.TScrollbar'):
        style.configure(
            orient,
            background=t['surface_alt'],
            troughcolor=t['trough'],
            bordercolor=t['trough'],
            lightcolor=t['surface_alt'],
            darkcolor=t['surface_alt'],
            arrowcolor=t['fg_muted'],
            gripcount=0,
            relief='flat',
            borderwidth=0,
        )
        style.map(
            orient,
            background=[('active', '#525257'), ('pressed', '#626268')],
        )

    style.configure(
        'TProgressbar',
        background=t['accent'],
        troughcolor=t['trough'],
        bordercolor=t['border'],
        lightcolor=t['accent'],
        darkcolor=t['accent'],
        thickness=12,
    )
    style.configure('TSeparator', background=t['border'])
    style.configure('TPanedwindow', background=t['bg'])
    style.configure('Sash', sashthickness=5, gripcount=0, background=t['border'])
    style.configure('TScale', background=t['bg'], troughcolor=t['surface'],
                    bordercolor=t['border'])
    style.configure('Warning.TFrame', background=t['warn_banner_bg'])
    style.configure('Warning.TLabel', background=t['warn_banner_bg'],
                    foreground=t['warn_banner_fg'])


def _on_toplevel_map(event) -> None:
    """Apply dark title bar and dark background to newly shown Toplevels."""
    widget = getattr(event, 'widget', None)
    if not isinstance(widget, tk.Toplevel):
        return
    if getattr(widget, '_dark_chrome_applied', False):
        return
    widget._dark_chrome_applied = True
    try:
        if not widget.wm_overrideredirect():
            enable_dark_title_bar(widget, update_idle=False)
    except Exception:
        pass
    try:
        current_bg = str(widget.cget('background')).lower()
        if current_bg in ('', 'systembuttonface', '#f0f0f0', 'white', '#ffffff'):
            widget.configure(background=THEME['bg'])
    except Exception:
        pass


def apply_theme(window: tk.Misc) -> None:
    """Apply the Fusion dark theme to a Tk/Toplevel window and its interpreter."""
    if window is None:
        return
    try:
        root = window._root()
    except Exception:
        root = window

    if not getattr(root, '_droidmgr_theme_applied', False):
        root._droidmgr_theme_applied = True
        _configure_tk_options(root)
        _configure_ttk_styles(root)
        try:
            root.bind_class('Toplevel', '<Map>', _on_toplevel_map, add='+')
        except Exception:
            pass

    try:
        window.configure(background=THEME['bg'])
    except Exception:
        pass

    if not getattr(window, '_dark_chrome_applied', False):
        window._dark_chrome_applied = True
        enable_dark_title_bar(window, update_idle=False)
