"""MainWindow mixin: app icon cache, async extraction, saving."""

from collections import OrderedDict
import hashlib
import os
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog
from typing import Dict, List, Optional
from .dpi import scale_size

# How many chunk extractions may run against the device at once. The adb calls
# are independent child processes, so the device extracts several chunks in
# parallel instead of strictly one after another.
_ICON_WORKER_LIMIT = 3
_ICON_BATCH_SIZE = 16
_MAX_ICON_CACHE = 160
_MAX_PENDING_QUEUE = 64


class _AppIconsMixin:
    """_AppIconsMixin for MainWindow (see main_window.py)."""

    def _get_default_icon_path(self) -> Optional[str]:
        candidates = [
            Path(__file__).resolve().parent / 'assets' / 'android.png',
            Path(__file__).resolve().parent.parent / 'assets' / 'android.png',
            Path(__file__).resolve().parent / 'android.png',
            Path(getattr(sys, '_MEIPASS', '')) / 'assets' / 'android.png',
        ]
        for p in candidates:
            if p.is_file():
                return str(p)
        return None

    def _create_default_app_icon(self) -> tk.PhotoImage:
        size = scale_size(48, self.root)
        default_path = self._get_default_icon_path()
        if default_path:
            try:
                raw_img = tk.PhotoImage(file=default_path)
                w = raw_img.width()
                sub = max(1, round(w / size))
                return raw_img.subsample(sub, sub) if sub > 1 else raw_img
            except Exception:
                pass

        img = tk.PhotoImage(width=size, height=size)
        r = int(size * 0.2)
        green = "#27ae60"
        img.put(green, to=(0, r, size, size - r))
        img.put(green, to=(r, 0, size - r, size))
        for i in range(r):
            dx = int((r * r - (r - i - 0.5) ** 2) ** 0.5)
            img.put(green, to=(r - dx, i, r, i + 1))
            img.put(green, to=(size - r, i, size - r + dx, i + 1))
            img.put(green, to=(r - dx, size - 1 - i, r, size - i))
            img.put(green, to=(size - r, size - 1 - i, size - r + dx, size - i))

        cx, cy = size // 2, int(size * 0.56)
        head_r = int(size * 0.22)
        white = "#ffffff"
        for y in range(cy - head_r, cy):
            dy = cy - y
            if head_r * head_r - dy * dy >= 0:
                hw = int((head_r * head_r - dy * dy) ** 0.5)
                img.put(white, to=(cx - hw, y, cx + hw + 1, y + 1))

        eye_y = int(cy - head_r * 0.45)
        eye_spacing = int(head_r * 0.45)
        eye_sz = max(2, int(size * 0.05))
        img.put(green, to=(cx - eye_spacing - eye_sz // 2, eye_y, cx - eye_spacing + eye_sz // 2 + 1, eye_y + eye_sz))
        img.put(green, to=(cx + eye_spacing - eye_sz // 2, eye_y, cx + eye_spacing + eye_sz // 2 + 1, eye_y + eye_sz))

        ant_len = int(size * 0.1)
        for d in range(ant_len):
            img.put(white, to=(cx - eye_spacing - d, cy - head_r - d, cx - eye_spacing - d + 2, cy - head_r - d + 1))
            img.put(white, to=(cx + eye_spacing + d, cy - head_r - d, cx + eye_spacing + d + 2, cy - head_r - d + 1))

        return img

    def _get_icon_cache_dir(self) -> str:
        try:
            return self.config.get_cache_dir('icons')
        except Exception:
            p = os.path.join(tempfile.gettempdir(), 'droidmgr_icons')
            os.makedirs(p, exist_ok=True)
            return p

    def _save_app_icon(self):
        pkgs = self._get_selected_packages()
        if not pkgs or not self._require_device():
            return

        cache_dir = self._get_icon_cache_dir()
        dev_id = self.selected_device
        device_key = hashlib.sha256(dev_id.encode('utf-8')).hexdigest()[:10]

        pkg_paths = {}
        for app in getattr(self, '_apps_data', []):
            if app.get('package') and app.get('path'):
                pkg_paths[app['package']] = app['path']

        def get_or_extract_icon(pkg):
            # 1. Check existing cached icon
            try:
                for fname in os.listdir(cache_dir):
                    if fname.startswith(f"{pkg}_{device_key}_") and fname.endswith("_icon.png"):
                        full_p = os.path.join(cache_dir, fname)
                        if os.path.isfile(full_p) and os.path.getsize(full_p) > 0:
                            return full_p
            except Exception:
                pass

            # 2. Extract icon using adb
            try:
                apk_p = pkg_paths.get(pkg)
                p = self.device_manager.adb.extract_app_icon(dev_id, pkg, cache_dir, known_apk_path=apk_p)
                if p and os.path.isfile(p) and os.path.getsize(p) > 0:
                    return p
            except Exception:
                pass
            return None

        if len(pkgs) == 1:
            pkg = pkgs[0]
            self._set_status(f"Fetching app icon for {pkg}...")
            icon_path = get_or_extract_icon(pkg) or self._get_default_icon_path()
            if not icon_path:
                self._show_warning(f"Could not extract icon for '{pkg}'.")
                self._set_status(f"Could not extract icon for {pkg}")
                return

            dest = filedialog.asksaveasfilename(
                parent=self.root,
                title="Save App Icon",
                defaultextension=".png",
                initialfile=f"{pkg}_icon.png",
                filetypes=[("PNG Image", "*.png"), ("All Files", "*.*")]
            )
            if dest:
                try:
                    shutil.copy2(icon_path, dest)
                    self._set_status(f"App icon saved to {dest}")
                    messagebox.showinfo("Save App Icon", f"App icon saved to:\n{dest}", parent=self.root)
                except Exception as exc:
                    self._show_error("Save Icon Error", f"Failed to save icon:\n{exc}")
        else:
            dest_dir = filedialog.askdirectory(
                parent=self.root,
                title=f"Select Directory to Save {len(pkgs)} App Icons"
            )
            if not dest_dir:
                return

            saved = 0
            default_path = self._get_default_icon_path()
            self._set_status(f"Saving {len(pkgs)} app icons...")
            for pkg in pkgs:
                ip = get_or_extract_icon(pkg) or default_path
                if ip:
                    try:
                        shutil.copy2(ip, os.path.join(dest_dir, f"{pkg}_icon.png"))
                        saved += 1
                    except Exception:
                        pass
            self._set_status(f"Saved {saved} of {len(pkgs)} app icons to {dest_dir}")
            messagebox.showinfo("Save App Icons", f"Saved {saved} of {len(pkgs)} app icons to:\n{dest_dir}", parent=self.root)

    def _clear_app_icon_memory(self):
        """Release cached PhotoImages, missing markers, and pending icon queues."""
        if hasattr(self, '_icon_disk_job') and self._icon_disk_job is not None:
            try:
                self.root.after_cancel(self._icon_disk_job)
            except Exception:
                pass
            self._icon_disk_job = None
        self._icon_disk_queue = []
        if hasattr(self, '_icon_lock'):
            with self._icon_lock:
                if hasattr(self, '_icon_pending_packages'):
                    self._icon_pending_packages.clear()
                if hasattr(self, '_app_icon_loading'):
                    self._app_icon_loading.clear()
        if hasattr(self, '_app_icon_cache'):
            self._app_icon_cache.clear()
        if hasattr(self, '_app_icon_missing'):
            self._app_icon_missing.clear()
        self._icon_visible_order = []
        self._icon_visible_snapshot = set()
        if hasattr(self, 'app_grid'):
            try:
                self.app_grid.set_icons({})
            except Exception:
                pass

    def _decode_scaled_icon(self, icon_path: str) -> Optional[tk.PhotoImage]:
        """Decode a PNG and subsample it to target icon size, freeing the raw image."""
        raw_img = None
        try:
            raw_img = tk.PhotoImage(file=icon_path)
            w = raw_img.width()
            target_sz = scale_size(48, self.root)
            sub = max(1, round(w / target_sz))
            if sub > 1:
                scaled = raw_img.subsample(sub, sub)
                del raw_img
                return scaled
            return raw_img
        except Exception:
            if raw_img is not None:
                del raw_img
            return None

    def _cache_put_icons(self, loaded: Dict[str, tk.PhotoImage]) -> None:
        """Insert icons into the bounded LRU cache and prune off-screen entries."""
        if not loaded:
            return
        cache = self._app_icon_cache
        if not isinstance(cache, OrderedDict):
            cache = OrderedDict(cache)
            self._app_icon_cache = cache
        for pkg, img in loaded.items():
            cache[pkg] = img
            cache.move_to_end(pkg)

        if len(cache) > _MAX_ICON_CACHE:
            keep_visible = getattr(self, '_icon_visible_snapshot', set())
            evict_candidates = [k for k in cache.keys() if k not in keep_visible]
            for old_pkg in evict_candidates:
                if len(cache) <= _MAX_ICON_CACHE:
                    break
                cache.pop(old_pkg, None)
            if hasattr(self, 'app_grid'):
                try:
                    self.app_grid.prune_icons(cache.keys())
                except Exception:
                    pass

    def _request_viewport_icons(self, visible_keys: List[str]) -> None:
        """Prioritize visible icons: RAM cache -> disk cache -> ADB batch queue."""
        if not self.selected_device or not visible_keys:
            return
        self._icon_visible_order = list(visible_keys)
        self._icon_visible_snapshot = set(visible_keys)

        if not hasattr(self, '_app_icon_missing'):
            self._app_icon_missing = set()

        cache = self._app_icon_cache
        missing = self._app_icon_missing
        cache_dir = self._get_icon_cache_dir()
        device_key = hashlib.sha256(self.selected_device.encode('utf-8')).hexdigest()[:10]

        disk_hits = []
        need_adb = []
        for pkg in visible_keys:
            if pkg in cache:
                if isinstance(cache, OrderedDict):
                    cache.move_to_end(pkg)
                continue
            if pkg in missing or pkg in self._app_icon_loading:
                continue
            local_icon_path = os.path.join(cache_dir, f"{pkg}_{device_key}_latest_icon.png")
            if os.path.isfile(local_icon_path) and os.path.getsize(local_icon_path) > 0:
                disk_hits.append((pkg, local_icon_path))
            else:
                need_adb.append(pkg)

        if disk_hits:
            self._schedule_disk_hydrate(disk_hits)

        if need_adb:
            self._load_app_icons_async(need_adb)

    def _schedule_disk_hydrate(self, disk_hits: List[tuple]) -> None:
        """Decode disk-cached PNGs in small slices so scrolling never hitches."""
        existing = {p for p, _ in getattr(self, '_icon_disk_queue', [])}
        queue = list(getattr(self, '_icon_disk_queue', []))
        new_items = [(p, path) for p, path in disk_hits if p not in existing]
        # Put current viewport disk hits at the front.
        self._icon_disk_queue = new_items + queue
        if getattr(self, '_icon_disk_job', None) is None:
            self._icon_disk_job = self.root.after(1, self._drain_disk_hydrate)

    def _drain_disk_hydrate(self) -> None:
        self._icon_disk_job = None
        if getattr(self, '_closing', False):
            return
        queue = getattr(self, '_icon_disk_queue', [])
        if not queue:
            return
        slice_items = queue[:8]
        self._icon_disk_queue = queue[8:]

        loaded = {}
        for pkg, path in slice_items:
            if pkg in self._app_icon_cache:
                continue
            img = self._decode_scaled_icon(path)
            if img is not None:
                loaded[pkg] = img
        if loaded:
            self._cache_put_icons(loaded)
            if hasattr(self, 'app_grid'):
                self.app_grid.update_icons(loaded)

        if self._icon_disk_queue and not getattr(self, '_closing', False):
            self._icon_disk_job = self.root.after(1, self._drain_disk_hydrate)

    def _load_app_icons_async(self, packages):
        if not self.selected_device or not packages:
            return
        manager = getattr(self, 'device_manager', None)
        if not manager or not hasattr(manager, 'adb'):
            return

        missing = getattr(self, '_app_icon_missing', set())
        to_fetch = [p for p in packages
                    if p not in self._app_icon_cache
                    and p not in missing
                    and p not in self._app_icon_loading]
        if not to_fetch:
            return

        if not hasattr(self, '_icon_pending_packages'):
            self._icon_pending_packages = []
        if not hasattr(self, '_icon_lock'):
            self._icon_lock = threading.Lock()

        with self._icon_lock:
            visible = getattr(self, '_icon_visible_snapshot', set())
            # Keep pending queue compact and viewport-prioritized.
            existing_offscreen = [
                p for p in self._icon_pending_packages
                if p not in visible and p not in to_fetch
            ]
            if len(existing_offscreen) > _MAX_PENDING_QUEUE:
                dropped = existing_offscreen[_MAX_PENDING_QUEUE:]
                existing_offscreen = existing_offscreen[:_MAX_PENDING_QUEUE]
                self._app_icon_loading.difference_update(dropped)
            existing_visible = [
                p for p in self._icon_pending_packages
                if p in visible and p not in to_fetch
            ]
            self._icon_pending_packages = list(to_fetch) + existing_visible + existing_offscreen
            self._app_icon_loading.update(to_fetch)

            active = int(getattr(self, '_icon_worker_active', 0) or 0)
            needed = min(len(self._icon_pending_packages), _ICON_WORKER_LIMIT)
            for _ in range(max(0, needed - active)):
                self._icon_worker_active = active = active + 1
                threading.Thread(target=self._icon_loader_worker, daemon=True).start()

    def _icon_loader_worker(self):
        dev_id = self.selected_device
        current_gen = getattr(self, '_icon_extract_generation', 0)
        cache_dir = self._get_icon_cache_dir()
        manager = getattr(self, 'device_manager', None)
        if not manager or not hasattr(manager, 'adb'):
            with self._icon_lock:
                self._icon_worker_active = max(
                    0, int(getattr(self, '_icon_worker_active', 0) or 0) - 1)
            return

        pkg_paths = {}
        pkg_is_system = {}
        for app in list(getattr(self, '_apps_data', [])):
            pkg = app.get('package')
            if not pkg:
                continue
            if app.get('path'):
                pkg_paths[pkg] = app['path']
            pkg_is_system[pkg] = bool(app.get('is_system', False))

        def is_cancelled():
            return (
                getattr(self, '_closing', False)
                or current_gen != getattr(self, '_icon_extract_generation', 0)
                or self.selected_device != dev_id
            )

        def apply_batch_paths(paths_map: Dict[str, str], missed: List[str]):
            if is_cancelled():
                return
            loaded = {}
            for p, ip in paths_map.items():
                img = self._decode_scaled_icon(ip)
                if img is not None:
                    loaded[p] = img
                else:
                    self._app_icon_missing.add(p)
                self._app_icon_loading.discard(p)
            for p in missed:
                self._app_icon_missing.add(p)
                self._app_icon_loading.discard(p)
            if loaded:
                self._cache_put_icons(loaded)
                if hasattr(self, 'app_grid'):
                    self.app_grid.update_icons(loaded)

        try:
            while not is_cancelled():
                chunk = []
                with self._icon_lock:
                    if not self._icon_pending_packages:
                        break
                    visible_order = getattr(self, '_icon_visible_order', [])
                    visible_set = getattr(self, '_icon_visible_snapshot', set())
                    pending_set = set(self._icon_pending_packages)
                    vis_chunk = [p for p in visible_order if p in pending_set]
                    if vis_chunk:
                        chunk = vis_chunk[:_ICON_BATCH_SIZE]
                    else:
                        vis_fallback = [p for p in self._icon_pending_packages if p in visible_set]
                        chunk = vis_fallback[:_ICON_BATCH_SIZE] if vis_fallback else self._icon_pending_packages[:_ICON_BATCH_SIZE]
                    chunk_set = set(chunk)
                    self._icon_pending_packages = [
                        p for p in self._icon_pending_packages if p not in chunk_set
                    ]

                if not chunk or is_cancelled():
                    break

                batch_extracted = {}
                if hasattr(manager.adb, 'extract_app_icons_batch'):
                    try:
                        batch_extracted = manager.adb.extract_app_icons_batch(
                            dev_id, chunk, cache_dir, cancel_check=is_cancelled
                        )
                    except Exception:
                        batch_extracted = {}

                if is_cancelled():
                    return

                extractor_ready = dev_id in getattr(manager.adb, '_icon_extractor_ready', ())
                remaining = [p for p in chunk if p not in batch_extracted]
                # When IconExtractor ran on device, headless system packages (overlays,
                # shared libs, services) were already checked by PackageManager.
                # Skip slow per-package unzip fallback for system packages so workers
                # never stall while scrolling.
                if extractor_ready:
                    system_missed = [p for p in remaining if pkg_is_system.get(p, False)]
                    fallback_candidates = [p for p in remaining if not pkg_is_system.get(p, False)]
                else:
                    system_missed = []
                    fallback_candidates = remaining

                if batch_extracted or system_missed:
                    self.root.after(
                        0,
                        lambda b=batch_extracted, m=system_missed: apply_batch_paths(b, m),
                    )

                for pkg in fallback_candidates:
                    if is_cancelled():
                        return
                    apk_path = pkg_paths.get(pkg)
                    try:
                        icon_path = manager.adb.extract_app_icon(
                            dev_id,
                            pkg,
                            cache_dir,
                            known_apk_path=apk_path,
                            skip_extractor=extractor_ready,
                        )
                    except Exception:
                        icon_path = None
                    if is_cancelled():
                        return
                    if icon_path and os.path.isfile(icon_path):
                        self.root.after(
                            0,
                            lambda p=pkg, ip=icon_path: apply_batch_paths({p: ip}, []),
                        )
                    else:
                        self.root.after(
                            0,
                            lambda p=pkg: apply_batch_paths({}, [p]),
                        )
        finally:
            with self._icon_lock:
                self._icon_worker_active = max(
                    0, int(getattr(self, '_icon_worker_active', 0) or 0) - 1)
                if (self._icon_pending_packages
                        and not is_cancelled()
                        and self._icon_worker_active < _ICON_WORKER_LIMIT):
                    self._icon_worker_active += 1
                    threading.Thread(target=self._icon_loader_worker, daemon=True).start()

