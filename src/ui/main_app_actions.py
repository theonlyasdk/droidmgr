"""MainWindow mixin: per-app actions (start/stop/clear/uninstall/APK)."""

import shutil
import tempfile
import threading
import time
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import ttk, messagebox, filedialog
from typing import Dict, List, Optional
from .apk_extract import extract_apk, extract_many
from .app_info_dialog import AppInfoDialog
from .apk_install_options import APKInstallOptionsDialog
from .apk_install_progress import APKInstallProgressDialog, format_elapsed
from .uninstall_options import UninstallOptionsDialog
from .main_utils import (_is_clear_denied, _CLEAR_DENIED_MESSAGE,
    _looks_like_system_package)
from .dark_menu import DarkMenu


_APK_EXTENSIONS = ('.apk',)
_BUNDLE_EXTENSIONS = ('.xapk', '.apks', '.apkm')


def _apk_manifest_meta(apk_path: Path) -> Dict[str, str]:
    """Read (package, split) from an APK manifest without signature parsing."""
    try:
        from core.apk_inspect import inspect_apk_manifest
        return inspect_apk_manifest(str(apk_path))
    except Exception:
        return {'package': '', 'split': ''}


def _expand_apk_inputs(paths) -> List[Path]:
    """Expand any dropped directories into their APK and bundle files."""
    expanded: List[Path] = []
    seen = set()
    allowed = _APK_EXTENSIONS + _BUNDLE_EXTENSIONS
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            children = sorted(
                (p for p in path.rglob('*')
                 if p.is_file() and p.suffix.lower() in allowed),
                key=lambda p: str(p).lower(),
            )
            for child in children:
                key = str(child.resolve()) if child.exists() else str(child)
                if key not in seen:
                    seen.add(key)
                    expanded.append(child)
        else:
            key = str(path.resolve()) if path.exists() else str(path)
            if key not in seen:
                seen.add(key)
                expanded.append(path)
    return expanded


def _extract_apk_container(container: Path, scratch: Path):
    """Pull the .apk members of an .xapk/.apks/.apkm bundle out to scratch.

    The base APK (detected via manifest `split == ''` with `base.apk` fallback)
    is ordered first so the list can be handed directly to `install-multiple`.
    """
    with zipfile.ZipFile(container) as bundle:
        names = [name for name in bundle.namelist()
                 if name.lower().endswith('.apk')]
        if not names:
            raise ValueError("The bundle contains no .apk files.")
        extracted = []
        used_names = set()
        for index, name in enumerate(names):
            stem_name = Path(name).name
            out_name = stem_name if stem_name not in used_names else f"{index}_{stem_name}"
            used_names.add(out_name)
            target = scratch / out_name
            with bundle.open(name) as source, open(target, 'wb') as sink:
                shutil.copyfileobj(source, sink)
            meta = _apk_manifest_meta(target)
            is_split = bool(meta.get('split')) or stem_name.lower().startswith('split_')
            is_base_name = stem_name.lower() == 'base.apk'
            sort_key = (
                0 if not is_split else 1,
                0 if is_base_name else 1,
                out_name.lower(),
            )
            extracted.append((sort_key, target))
        extracted.sort(key=lambda entry: entry[0])
        return [target for _, target in extracted]


def _group_plain_apks(plain):
    """Chunk plain APKs into install sets plus singles.

    Returns a list of `(paths, is_set, partial_package)` tuples:
    - APKs in the same directory sharing a `package` name with a base APK plus
      one or more split APKs (detected via manifest `split` attribute or
      `base.apk` + `split_*.apk` naming) are grouped into one `install-multiple`
      set with the base APK first.
    - Split APKs sharing a `package` without a base APK are grouped with
      `partial_package=package` so `install-multiple -p` can update an
      already-installed app.
    - Everything else installs individually, preserving selection order.
    """
    meta_map = {path: _apk_manifest_meta(path) for path in plain}
    by_dir = {}
    for path in plain:
        by_dir.setdefault(path.parent, []).append(path)

    groups = []
    for paths in by_dir.values():
        by_pkg = {}
        no_pkg = []
        for path in paths:
            pkg = meta_map[path].get('package') or ''
            if pkg:
                by_pkg.setdefault(pkg, []).append(path)
            else:
                no_pkg.append(path)

        # Preserve order of first appearance within the directory.
        handled = set()
        for path in paths:
            if path in handled:
                continue
            pkg = meta_map[path].get('package') or ''
            if not pkg:
                continue
            pkg_paths = by_pkg[pkg]
            if len(pkg_paths) == 1:
                split_name = meta_map[path].get('split') or ''
                if split_name:
                    groups.append(([path], True, pkg))
                else:
                    groups.append(([path], False, None))
                handled.add(path)
                continue

            bases = [p for p in pkg_paths if not (meta_map[p].get('split') or '')]
            splits = [p for p in pkg_paths if (meta_map[p].get('split') or '')]
            if bases and splits:
                bases_sorted = sorted(bases, key=lambda p: (
                    0 if p.name.lower() == 'base.apk' else 1, p.name.lower()))
                splits_sorted = sorted(splits, key=lambda p: p.name.lower())
                if len(bases_sorted) == 1:
                    ordered = bases_sorted + splits_sorted
                    groups.append((ordered, True, None))
                else:
                    # Multiple base APKs of same package: attach splits to first base,
                    # install extra bases individually.
                    groups.append(([bases_sorted[0]] + splits_sorted, True, None))
                    for extra in bases_sorted[1:]:
                        groups.append(([extra], False, None))
                handled.update(pkg_paths)
            elif splits and not bases:
                splits_sorted = sorted(splits, key=lambda p: p.name.lower())
                groups.append((splits_sorted, True, pkg))
                handled.update(pkg_paths)
            else:
                # Multiple standalone base APKs of the same package (e.g. versions).
                for p in pkg_paths:
                    groups.append(([p], False, None))
                    handled.add(p)

        # Fallback filename heuristic when manifest package could not be parsed.
        if no_pkg:
            lower = {p: p.name.lower() for p in no_pkg}
            f_base = [p for p in no_pkg if lower[p] == 'base.apk']
            f_splits = [p for p in no_pkg if lower[p].startswith('split_')]
            if f_base and f_splits:
                split_set = sorted(f_base + f_splits, key=lambda p: (
                    0 if lower[p] == 'base.apk' else 1, lower[p]))
                groups.append((split_set, True, None))
                grouped = set(split_set)
                for p in no_pkg:
                    if p not in grouped:
                        groups.append(([p], False, None))
            else:
                for p in no_pkg:
                    groups.append(([p], False, None))
    return groups


def _apk_package_name(apk_path: Path) -> str:
    """The package an APK declares, read offline; '' when it cannot be read."""
    return _apk_manifest_meta(apk_path).get('package', '')


def _grant_all_note(watcher, device_id: str, apk_path: Path) -> str:
    """One report line for the grant-all outcome of an installed APK.

    Runs on the background install thread; it only touches device_manager
    and reads local files, never Tk.
    """
    package = _apk_package_name(apk_path)
    if not package:
        return (f"Grant-all skipped: the package name inside '{apk_path.name}' "
                "could not be read from its manifest.")
    try:
        outcome = watcher.device_manager.adb.grant_all_runtime_permissions(
            device_id, package)
    except Exception as e:
        return f"Grant-all on {package} failed: {e}"

    granted_count = len(outcome['granted'])
    failed = outcome['failed']
    if not outcome['requested']:
        return f"Grant-all: {package} requests no permissions."
    if failed:
        first_name = next(iter(failed))
        return (f"Grant-all on {package}: {granted_count} of "
                f"{len(outcome['requested'])} permissions granted; {len(failed)} "
                f"failed, e.g. {first_name}: {failed[first_name]}")
    return (f"Grant-all: all {granted_count} runtime permissions of {package} "
            "granted (root).")


class _AppActionsMixin:
    """_AppActionsMixin for MainWindow (see main_window.py)."""

    def _show_app_info(self, event=None):
        package = self._get_selected_package()
        if not package:
            return
            
        def task():
            try:
                info = self.device_manager.adb.get_app_info(self.selected_device, package)
                self.root.after(0, lambda: AppInfoDialog(self.root, info, self.selected_device, self.device_manager))

            except Exception as e:
                msg = str(e)
                self.root.after(0, lambda: self._show_error("App Info Error", msg))
                
        threading.Thread(target=task, daemon=True).start()

    def _start_app(self):
        if not self._require_device():
            return
        
        package = self._get_selected_package()
        if not package:
            self._show_warning("Please select an app to start")
            return
        
        def task():
            try:
                self.device_manager.start_app(self.selected_device, package)
                self.root.after(0, lambda: self._show_info(f"Started {package}"))
            except Exception as e:
                msg = str(e)
                self.root.after(0, lambda: self._show_error("Start App Error", msg))
        
        self._set_status(f"Starting {package}...")
        threading.Thread(target=task, daemon=True).start()

    def _stop_app(self):
        if not self._require_device():
            return
        
        package = self._get_selected_package()
        if not package:
            self._show_warning("Please select an app to stop")
            return
        
        try:
            self.device_manager.stop_app(self.selected_device, package)
            self._show_info(f"Stopped {package}")
        except Exception as e:
            self._show_error("Stop App Error", str(e))

    def _clear_app_cache(self):
        if not self._require_device():
            return

        packages = self._get_selected_packages()
        if not packages:
            self._show_warning("Please select one or more applications to clear")
            return

        if not self._confirm_clear_cache(packages):
            return

        device_id = self.selected_device
        self._set_status(f"Clearing data for {len(packages)} "
                         f"application{'s' if len(packages) > 1 else ''}...")

        def task():
            cleared = []
            failed = {}
            for package in packages:
                try:
                    self.device_manager.clear_app_data(device_id, package)
                    cleared.append(package)
                except Exception as e:
                    failed[package] = str(e)
            self.root.after(0, self._refresh_apps)
            self.root.after(0, lambda: self._report_clear_cache(cleared, failed))

        threading.Thread(target=task, daemon=True).start()

    def _confirm_clear_cache(self, packages: List[str]) -> bool:
        """Confirm a clear, spelling out that an app's data goes with its cache."""
        listed = '\n'.join(f"  - {pkg}" for pkg in packages[:10])
        if len(packages) > 10:
            listed += f"\n  ... and {len(packages) - 10} more"
        count = len(packages)
        return messagebox.askyesno(
            "Confirm Clear Cache",
            "Android cannot clear one app's cache on its own: its cache sits inside "
            "the app's own data directory, which only this operation can reach.\n\n"
            f"So the {count} selected application{'s' if count != 1 else ''} will also "
            "lose their stored data. Each will be signed out, its settings reset and "
            "anything it downloaded removed. What is not held by an account is lost.\n\n"
            f"{listed}\n\nClear data now?",
            icon=messagebox.WARNING)

    def _report_clear_cache(self, cleared: List[str], failed: Dict[str, str]):
        """Say what was cleared, and give the reason for anything that was not."""
        total = len(cleared) + len(failed)
        if not failed:
            self._show_info(f"Cleared data for {total} "
                            f"application{'s' if total != 1 else ''}")
            return
        if not cleared and all(_is_clear_denied(msg) for msg in failed.values()):
            self._show_error("Clear Cache Denied", _CLEAR_DENIED_MESSAGE)
            return
        detail = '\n'.join(f'  - {pkg}: {msg}'
                           for pkg, msg in list(failed.items())[:10])
        if len(failed) > 10:
            detail += f"\n  ... and {len(failed) - 10} more"
        self._show_error("Clear Cache Error",
                         f"{len(failed)} of {total} could not be cleared:\n{detail}")

    def _uninstall_app(self):
        if not self._require_device():
            return

        packages = self._get_selected_packages()
        if not packages:
            self._show_warning("Please select an application to uninstall")
            return

        device_id = self.selected_device

        options_dialog = UninstallOptionsDialog(self.root, packages)
        self.root.wait_window(options_dialog)
        options = options_dialog.result
        if not options:
            return
        keep_data = options['keep_data']
        all_users = options['all_users']

        if len(packages) > 1:
            if not self._confirm_bulk_uninstall(packages):
                return
        else:
            if not self._confirm_single_uninstall(device_id, packages[0]):
                return

        self._set_status(f"Uninstalling {len(packages)} "
                         f"application{'s' if len(packages) > 1 else ''}...")

        def task():
            failed = {}
            for package in packages:
                try:
                    self.device_manager.uninstall_app(device_id, package,
                                                      keep_data, all_users)
                except Exception as e:
                    failed[package] = str(e)
            self.root.after(0, self._refresh_apps)
            suffix = ' (data kept)' if keep_data else ''
            if failed:
                detail = '\n'.join(f"  - {pkg}: {msg}"
                                   for pkg, msg in list(failed.items())[:10])
                if len(failed) > 10:
                    detail += f"\n  ... and {len(failed) - 10} more"
                self.root.after(0, lambda: self._show_error(
                    "Uninstall Error",
                    f"{len(failed)} of {len(packages)} could not be "
                    f"uninstalled:\n{detail}"))
            elif len(packages) == 1:
                self.root.after(0, lambda: messagebox.showinfo(
                    "Success", f"Successfully uninstalled {packages[0]}{suffix}"))
            else:
                self.root.after(0, lambda: messagebox.showinfo(
                    "Success", f"Successfully uninstalled {len(packages)} "
                               f"applications{suffix}"))

        threading.Thread(target=task, daemon=True).start()

    def _confirm_bulk_uninstall(self, packages: List[str]) -> bool:
        """One confirmation for a multi-app uninstall, with a system-app warning."""
        # A listed app is judged by the install path the device reports, which
        # catches vendor system apps the name heuristic would miss. The name
        # check stays on as a floor for core packages.
        types = self._get_visible_app_types()
        risky = [pkg for pkg in packages
                 if types.get(pkg) == 'System' or _looks_like_system_package(pkg)]
        if risky:
            listed = '\n'.join(risky[:10])
            if len(risky) > 10:
                listed += f"\n  ... and {len(risky) - 10} more"
            if not messagebox.askyesno(
                    "Warning - System Applications",
                    f"{len(risky)} of the {len(packages)} selected applications look like "
                    f"system or core apps:\n\n{listed}\n\n"
                    "Uninstalling them can break core functionality, cause boot loops, "
                    "or disable system services.\n\nDo you want to proceed?",
                    icon=messagebox.WARNING):
                return False
            if not messagebox.askyesno(
                    "Critical Confirmation",
                    "You selected system or core applications. Your device may become "
                    "unusable.\n\nAre you ABSOLUTELY sure you want to proceed?",
                    icon=messagebox.WARNING):
                return False

        listed = '\n'.join(f"  - {pkg}" for pkg in packages[:10])
        if len(packages) > 10:
            listed += f"\n  ... and {len(packages) - 10} more"
        return messagebox.askyesno(
            "Confirm Uninstall",
            f"Are you sure you want to uninstall {len(packages)} applications?\n\n{listed}")

    def _confirm_single_uninstall(self, device_id: str, package: str) -> bool:
        """The original per-app checks, including the exact install path."""
        app_path = ""
        try:
            info = self.device_manager.adb.get_app_info(device_id, package)
            app_path = info.get('path', '')
        except Exception:
            pass

        is_system_app = _looks_like_system_package(package, app_path)
        app_type = "System Application" if is_system_app else "User Application"
        path_display = app_path if app_path else "Unknown"

        if is_system_app:
            msg1 = (
                f"Warning: '{package}' is a System Application.\n\n"
                f"Package: {package}\n"
                f"Type: {app_type}\n"
                f"Install Path: {path_display}\n\n"
                "Uninstalling system applications can break core functionality, cause boot loops, or disable system services.\n\n"
                "Do you want to proceed?"
            )
            if not messagebox.askyesno("Warning - System Application", msg1, icon=messagebox.WARNING):
                return False

            msg2 = (
                f"This is a system application ({package}).\n\n"
                "Uninstalling it may cause system instability or render your device unusable.\n\n"
                "Are you ABSOLUTELY sure you want to proceed and uninstall this application?"
            )
            if not messagebox.askyesno("Critical Confirmation", msg2, icon=messagebox.WARNING):
                return False
        else:
            msg = (
                f"Are you sure you want to uninstall this application?\n\n"
                f"Package: {package}\n"
                f"Type: {app_type}\n"
                f"Install Path: {path_display}"
            )
            if not messagebox.askyesno("Confirm Uninstall", msg):
                return False
        return True

    def _install_apk(self):
        """Ask for APK files, split APKs, or APK bundles and install them."""
        if not self._require_device():
            return

        apk_paths = filedialog.askopenfilenames(
            title="Select APK file(s), split APKs, or bundle(s)",
            filetypes=[("APK files", "*.apk *.xapk *.apks *.apkm"),
                       ("All files", "*.*")]
        )

        if apk_paths:
            self._install_apk_paths(list(apk_paths))

    def _install_apk_paths(self, paths):
        """Install APKs from the picker or a drop; bundles and split sets are grouped.

        Standalone files install via `adb install`. An .xapk/.apks/.apkm
        bundle, or split APKs sharing a package, are installed together through
        `adb install-multiple`. Every gate waits for a click in a dialog: the
        options-and-confirm window, the per-item progress queue window, then
        the outcome with a copyable report.
        """
        if not self._require_device():
            return

        if getattr(self, '_apk_install_active', False):
            self._show_warning(
                "An APK installation is already running. Please wait for it to finish.")
            return
        if self.root.grab_current() is not None:
            return

        raw = _expand_apk_inputs(paths)
        plain = [path for path in raw if path.suffix.lower() in _APK_EXTENSIONS]
        containers = [path for path in raw
                      if path.suffix.lower() in _BUNDLE_EXTENSIONS]
        if not plain and not containers:
            self._show_error("No APKs",
                             "None of the selected files are .apk, .xapk, .apks or .apkm files.")
            return

        for path in plain + containers:
            if not path.exists() or not path.is_file():
                self._show_error("Invalid File",
                                 f"This file does not exist or is invalid:\n{path}")
                return

        install_sets = []
        scratch = tempfile.TemporaryDirectory(prefix='droidmgr-apk-') if containers else None
        try:
            if scratch is not None:
                scratch_path = Path(scratch.name)
                for index, container in enumerate(containers):
                    bundle_dir = scratch_path / f"bundle_{index}"
                    bundle_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        members = _extract_apk_container(container, bundle_dir)
                    except Exception as e:
                        raise ValueError(f"'{container.name}' could not be "
                                         f"opened as an APK bundle:\n{e}")
                    if not members:
                        raise ValueError(f"'{container.name}' holds no APKs.")
                    total_mb = sum(m.stat().st_size for m in members) / (1024 * 1024)
                    install_sets.append({
                        'label': f"{container.name} ({len(members)} APKs)",
                        'paths': members,
                        'is_set': True,
                        'partial_package': None,
                        'size_mb': total_mb,
                    })
        except Exception as e:
            if scratch is not None:
                scratch.cleanup()
            self._show_error("Bad APK Bundle", str(e))
            return

        for group_paths, is_set, partial_package in _group_plain_apks(plain):
            total_mb = sum(path.stat().st_size for path in group_paths) / (1024 * 1024)
            if partial_package:
                label = (f"{partial_package} ({len(group_paths)} split"
                         f"{'s' if len(group_paths) != 1 else ''})")
            elif is_set:
                label = f"{group_paths[0].name} (+{len(group_paths) - 1} splits)"
            else:
                label = group_paths[0].name
            install_sets.append({
                'label': label,
                'paths': group_paths,
                'is_set': is_set,
                'partial_package': partial_package,
                'size_mb': total_mb,
            })

        entries = [(item['label'], item['size_mb']) for item in install_sets]
        biggest_mb = max(item['size_mb'] for item in install_sets)
        big_note = ''
        if biggest_mb > 500:
            big_note = (f"Note: the largest file is {biggest_mb:.1f} MB. Installing "
                        "large applications over ADB may take several minutes.")

        dialog = APKInstallOptionsDialog(self.root, self.selected_device, entries,
                                         big_note=big_note)
        self.root.wait_window(dialog)
        options = dialog.result
        if not options:
            if scratch is not None:
                scratch.cleanup()
            return

        summary_label = install_sets[0]['label'] if len(install_sets) == 1 \
            else f"{len(install_sets)} install set(s)"
        total_mb = sum(item['size_mb'] for item in install_sets)
        progress_dialog = APKInstallProgressDialog(
            self.root, summary_label, total_mb, items=entries)
        device_id = self.selected_device
        self._apk_install_active = True
        self._apk_install_scratch = scratch
        grant_all = options.get('grant_all')

        def task():
            installed, failures, notes = [], [], []
            started = time.monotonic()
            total_count = len(install_sets)
            for idx, item in enumerate(install_sets):
                item_label = item['label']
                self.root.after(0, lambda i=idx, lbl=item_label: (
                    progress_dialog.set_item_state(i, 'installing'),
                    self._set_status(f"Installing ({i + 1}/{total_count}): {lbl}..."),
                ))
                try:
                    if item['is_set']:
                        self.device_manager.adb.install_apk_set(
                            device_id, [str(path) for path in item['paths']],
                            options, partial_package=item.get('partial_package'))
                    else:
                        self.device_manager.adb.install_apk(
                            device_id, str(item['paths'][0]), options)
                    installed.append(item_label)
                    self.root.after(0, lambda i=idx: progress_dialog.set_item_state(i, 'installed'))

                    if grant_all:
                        notes.append(_grant_all_note(
                            self, device_id, item['paths'][0]))
                except Exception as e:
                    failures.append(f"{item_label}: {e}")
                    self.root.after(0, lambda i=idx: progress_dialog.set_item_state(i, 'failed'))
            elapsed = time.monotonic() - started
            self.root.after(0, lambda: self._finish_apk_install(
                progress_dialog, summary_label, elapsed, installed, failures, notes))

        self._set_status(f"Installing {summary_label}...")
        threading.Thread(target=task, daemon=True).start()

    def _finish_apk_install(self, progress_dialog, label, elapsed, installed,
                            failures, notes=None):
        """Report the finished install in the install dialog and refresh the list."""
        self._apk_install_active = False
        scratch = getattr(self, '_apk_install_scratch', None)
        self._apk_install_scratch = None
        if scratch is not None:
            scratch.cleanup()
        progress_dialog.finish(elapsed, installed, failures, notes)
        if failures:
            self._set_status(f"Install Error: {len(failures)} of "
                             f"{len(installed) + len(failures)} install(s) failed")
        else:
            self._set_status(f"Installed '{label}' in {format_elapsed(elapsed)}")
        self._refresh_apps()

    def _extract_apk(self):
        """Applications > Extract APK: pull the selected package(s) off the device."""
        if not self._require_device():
            return
        packages = self._get_selected_packages()
        if not packages:
            self._show_warning("Please select an application first")
            return
        if len(packages) == 1:
            extract_apk(self.root, self.device_manager, self.selected_device,
                        packages[0], self._set_status, self._show_error,
                        self._show_info)
            return
        extract_many(self.root, self.device_manager, self.selected_device,
                     packages, self._set_status, self._show_error,
                     self._show_info)



    def _show_app_context_menu(self, event):
        pkgs = self._get_selected_packages()
        if not pkgs:
            return
        menu = DarkMenu(self.root, tearoff=0)
        menu.add_command(label="App Details", command=self._show_app_info, icon="info")
        menu.add_separator()
        menu.add_command(label="Start App", command=self._start_app, icon="play")
        menu.add_command(label="Stop App", command=self._stop_app, icon="square")
        menu.add_command(label="Extract APK...", command=self._extract_apk, icon="package")
        menu.add_command(label="Save App Icon...", command=self._save_app_icon, icon="image")
        menu.add_command(label="Clear Cache", command=self._clear_app_cache, icon="eraser")
        menu.add_separator()
        menu.add_command(label="Uninstall App", command=self._uninstall_app, icon="trash-2")
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

