"""Dialog for APK installs: per-item progress list, then the outcome.

One window covers the whole install. For a single APK it shows one
indeterminate bar; for multiple APKs or split bundles it lists every item in
the install queue with an inline progress bar on whichever item is currently
installing plus an overall progress bar. When the installs end, the same window
reports how long they took and lists failures/notes in a copyable box.
"""

import tkinter as tk
from tkinter import ttk

from .dpi import setup_window_dpi, scale_size
from .theme import THEME


_BUSY_DETAIL = "Please wait while ADB pushes and installs the package."


def format_elapsed(seconds: float) -> str:
    """Render a duration as '<n.n> s', or '<n> m <ss> s' for longer runs."""
    seconds = max(seconds, 0.0)
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, seconds = divmod(int(round(seconds)), 60)
    return f"{minutes} m {seconds:02d} s"


def _result_details(installed, failures, notes=()):
    """The report lines shown in the scrollable box: what installed, what failed."""
    lines = []
    if installed:
        lines.append("Installed:")
        lines.extend(f"  - {name}" for name in installed)
    if failures:
        if lines:
            lines.append("")
        lines.append("Failed:")
        lines.extend(f"  - {failure}" for failure in failures)
    for note in notes:
        if lines:
            lines.append("")
        lines.append(note)
    return "\n".join(lines)


class APKInstallProgressDialog(tk.Toplevel):
    def __init__(self, parent, filename: str, filesize_mb: float, items=None):
        super().__init__(parent)
        self.withdraw()
        self._parent = parent
        self._items = list(items) if items else [(filename, filesize_mb)]
        self._multi = len(self._items) > 1
        self._total_mb = sum(size for _, size in self._items)
        self._completed = 0
        self._rows = []
        self._details_text = None
        self._copy_btn = None
        self._list_canvas = None

        self.title("Installing APK..." if not self._multi else "Installing APKs...")
        self.resizable(self._multi, self._multi)
        self.transient(parent)

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)
        self._frame = frame

        if self._multi:
            first_label, first_mb = self._items[0]
            header_text = (f"Installing 1 of {len(self._items)}: "
                           f"{first_label} ({first_mb:.1f} MB)")
            detail_text = (f"0 of {len(self._items)} completed "
                           f"({self._total_mb:.1f} MB total)")
        else:
            header_text = f"Installing '{filename}' ({filesize_mb:.1f} MB)..."
            detail_text = _BUSY_DETAIL

        self._header = ttk.Label(
            frame,
            text=header_text,
            font=('', 10, 'bold'),
            wraplength=460 if self._multi else 380,
        )
        self._header.pack(anchor='w', pady=(0, 4))

        self._detail = ttk.Label(
            frame,
            text=detail_text,
            font=('', 9),
            wraplength=460 if self._multi else 380,
            justify='left',
        )
        self._detail.pack(anchor='w', pady=(0, 10))

        if self._multi:
            self.progressbar = ttk.Progressbar(
                frame, mode='determinate', maximum=len(self._items), value=0)
            self.progressbar.pack(fill=tk.X, pady=(0, 10))
            self._build_install_list(frame)
            setup_window_dpi(self, base_width=520, base_height=340,
                             min_width=460, min_height=280, parent=parent)
        else:
            self.progressbar = ttk.Progressbar(frame, mode='indeterminate')
            self.progressbar.pack(fill=tk.X, expand=True)
            self.progressbar.start(10)
            setup_window_dpi(self, base_width=420, base_height=155, parent=parent)

        self.deiconify()
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.grab_set()

    def _build_install_list(self, parent):
        """Build the scrollable per-APK status list with inline progress bars."""
        box = ttk.LabelFrame(parent, text=" Install Queue ", padding=6)
        box.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(
            box,
            borderwidth=0,
            highlightthickness=0,
            background=THEME['field_bg'],
            height=scale_size(140, self),
        )
        scrollbar = ttk.Scrollbar(box, orient=tk.VERTICAL, command=canvas.yview)
        inner = tk.Frame(canvas, background=THEME['field_bg'])
        window_id = canvas.create_window((0, 0), window=inner, anchor='nw')
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        inner.bind('<Configure>', lambda _e: canvas.configure(
            scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(
            window_id, width=e.width))

        def _on_wheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')

        canvas.bind('<MouseWheel>', _on_wheel)
        inner.bind('<MouseWheel>', _on_wheel)

        self._list_canvas = canvas
        self._list_inner = inner

        bar_len = scale_size(90, self)
        status_min = scale_size(102, self)

        for idx, (label, size_mb) in enumerate(self._items):
            row = tk.Frame(inner, background=THEME['field_bg'], padx=6, pady=4)
            row.pack(fill=tk.X)
            row.columnconfigure(0, weight=1)
            row.columnconfigure(2, minsize=status_min)
            row.bind('<MouseWheel>', _on_wheel)

            name_lbl = tk.Label(
                row,
                text=f"{idx + 1}. {label}",
                anchor='w',
                justify='left',
                background=THEME['field_bg'],
                foreground=THEME['fg'],
                font=('', 9),
            )
            name_lbl.grid(row=0, column=0, sticky='ew', padx=(0, 8))
            name_lbl.bind('<MouseWheel>', _on_wheel)

            size_lbl = tk.Label(
                row,
                text=f"{size_mb:.1f} MB",
                anchor='e',
                background=THEME['field_bg'],
                foreground=THEME['fg_muted'],
                font=('', 8),
            )
            size_lbl.grid(row=0, column=1, sticky='e', padx=(0, 10))
            size_lbl.bind('<MouseWheel>', _on_wheel)

            status_lbl = tk.Label(
                row,
                text="Pending",
                anchor='e',
                background=THEME['field_bg'],
                foreground=THEME['fg_muted'],
                font=('', 8),
            )
            status_lbl.grid(row=0, column=2, sticky='e')
            status_lbl.bind('<MouseWheel>', _on_wheel)

            row_bar = ttk.Progressbar(row, mode='indeterminate', length=bar_len)
            row_bar.grid(row=0, column=2, sticky='ew')
            row_bar.grid_remove()

            self._rows.append({
                'frame': row,
                'name': name_lbl,
                'size': size_lbl,
                'status': status_lbl,
                'bar': row_bar,
            })

    def set_item_state(self, index: int, state: str):
        """Update one item row in the install queue ('installing'|'installed'|'failed')."""
        if not self._multi or not (0 <= index < len(self._rows)):
            return
        try:
            if not self.winfo_exists():
                return
            row = self._rows[index]
            label, size_mb = self._items[index]

            if state == 'installing':
                self._header.config(
                    text=f"Installing {index + 1} of {len(self._items)}: "
                         f"{label} ({size_mb:.1f} MB)"
                )
                row_bg = THEME['surface_alt']
                row['frame'].config(background=row_bg)
                row['name'].config(background=row_bg, foreground=THEME['info'],
                                   font=('', 9, 'bold'))
                row['size'].config(background=row_bg)
                row['status'].grid_remove()
                row['bar'].grid()
                row['bar'].start(10)
                self._scroll_row_into_view(row['frame'])
            else:
                try:
                    row['bar'].stop()
                except Exception:
                    pass
                row['bar'].grid_remove()
                row_bg = THEME['field_bg']
                row['frame'].config(background=row_bg)
                row['name'].config(background=row_bg, foreground=THEME['fg'],
                                   font=('', 9))
                row['size'].config(background=row_bg)
                if state == 'installed':
                    row['status'].config(
                        text="✓ Installed", background=row_bg,
                        foreground=THEME['success'], font=('', 8, 'bold'))
                else:
                    row['status'].config(
                        text="✗ Failed", background=row_bg,
                        foreground=THEME['error'], font=('', 8, 'bold'))
                row['status'].grid()

                self._completed += 1
                self.progressbar['value'] = self._completed
                self._detail.config(
                    text=f"{self._completed} of {len(self._items)} completed "
                         f"({self._total_mb:.1f} MB total)"
                )
        except tk.TclError:
            pass

    def _scroll_row_into_view(self, row_frame):
        canvas = self._list_canvas
        if canvas is None:
            return
        try:
            self.update_idletasks()
            total_h = max(self._list_inner.winfo_reqheight(), 1)
            view_h = canvas.winfo_height()
            if total_h <= view_h:
                return
            top = row_frame.winfo_y()
            bottom = top + row_frame.winfo_height()
            first, last = canvas.yview()
            vis_top = first * total_h
            vis_bottom = last * total_h
            if top < vis_top:
                canvas.yview_moveto(top / total_h)
            elif bottom > vis_bottom:
                canvas.yview_moveto(max(0.0, (bottom - view_h) / total_h))
        except Exception:
            pass

    def _stop_all_bars(self):
        try:
            self.progressbar.stop()
        except Exception:
            pass
        for row in self._rows:
            try:
                row['bar'].stop()
            except Exception:
                pass
            try:
                row['bar'].grid_remove()
            except Exception:
                pass

    # -- result state ---------------------------------------------------

    def finish(self, elapsed_seconds: float, installed=None, failures=None,
               notes=None):
        """Replace the spinner with the install outcome, in the same window.

        Args:
            elapsed_seconds: How long the installs took, measured by the
                background thread.
            installed: Names of the APKs that installed successfully.
            failures: 'file: message' strings, one for each failed APK.
            notes: Extra outcome lines, e.g. grant-all results.
        """
        installed = installed or []
        failures = failures or []
        notes = notes or []
        duration = format_elapsed(elapsed_seconds)
        try:
            self._stop_all_bars()
            self.progressbar.pack_forget()

            if failures:
                self.title("Install Error")
                self._header.config(text="Installation finished with errors")
                if installed:
                    summary = (f"{len(installed)} installed, "
                               f"{len(failures)} failed in {duration}.")
                else:
                    summary = f"Installation failed after {duration}."
                self._detail.config(text=summary, foreground=THEME['error'])
            else:
                self.title("Install Complete")
                self._header.config(text="Installation complete")
                if len(installed) > 1:
                    summary = f"{len(installed)} APKs installed in {duration}."
                else:
                    summary = f"APK installed successfully in {duration}."
                self._detail.config(text=summary)

            # Errors, notes, or single-view multi-item logs go into the copyable box.
            show_box = bool(failures or notes or (not self._multi and len(installed) > 1))
            if show_box:
                self._show_details_box(_result_details(installed, failures, notes))
                self._show_buttons(with_copy=bool(failures or notes))
                base_h = 430 if self._multi else 360
                setup_window_dpi(self, base_width=520 if self._multi else 470,
                                 base_height=base_h,
                                 min_width=460, min_height=330,
                                 parent=self._parent)
                self.resizable(True, True)
            else:
                self._show_buttons(with_copy=False)
                if self._multi:
                    setup_window_dpi(self, base_width=520, base_height=340,
                                     min_width=460, min_height=280,
                                     parent=self._parent)
                else:
                    setup_window_dpi(self, base_width=430, base_height=175,
                                     parent=self._parent)

            self.protocol("WM_DELETE_WINDOW", self.close)
        except tk.TclError:
            # The main window was closed while the install was running.
            pass

    def _show_details_box(self, text: str):
        self._details_text = text

        box = ttk.Frame(self._frame)
        box.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        self._details = tk.Text(box, height=6 if self._multi else 8,
                                wrap='word', font=('', 9), state=tk.DISABLED)
        self._details.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = ttk.Scrollbar(box, orient=tk.VERTICAL,
                                  command=self._details.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self._details.config(yscrollcommand=scrollbar.set)

        self._details.config(state=tk.NORMAL)
        self._details.insert('1.0', text)
        self._details.config(state=tk.DISABLED)

    def _show_buttons(self, with_copy: bool):
        self._button_row = ttk.Frame(self._frame)
        self._button_row.pack(fill=tk.X, pady=(12, 0))

        close_btn = ttk.Button(self._button_row, text="Close", command=self.close)
        close_btn.pack(side=tk.RIGHT, padx=2)

        if with_copy:
            self._copy_btn = ttk.Button(self._button_row, text="Copy",
                                        command=self._copy_details)
            self._copy_btn.pack(side=tk.RIGHT, padx=2)

    def _copy_details(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self._details_text or "")
            self._copy_btn.config(text="Copied", state=tk.DISABLED)
            self.after(1500, self._restore_copy_button)
        except tk.TclError:
            pass

    def _restore_copy_button(self):
        try:
            self._copy_btn.config(text="Copy", state=tk.NORMAL)
        except tk.TclError:
            pass

    def close(self):
        self._stop_all_bars()
        try:
            self.grab_release()
            self.destroy()
        except Exception:
            pass
