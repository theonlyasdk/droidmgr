import json
import os
from pathlib import Path

CURRENT_CONFIG_VERSION = 2
DEFAULT_BACKUP_EXCLUSIONS = ['/storage/emulated/0/Android']
_LEGACY_SHELL_PRESETS = [
    {'name': 'Battery', 'command': 'dumpsys battery'},
    {'name': 'IP Address', 'command': 'ip addr'},
    {'name': 'Properties', 'command': 'getprop'},
]
DEFAULT_SHELL_PRESETS = [
    {'name': 'Battery Status', 'command': 'dumpsys battery'},
    {'name': 'IP Address', 'command': 'ip -4 addr show'},
    {'name': 'Device Properties', 'command': 'getprop'},
    {'name': 'Storage Usage', 'command': 'df -h'},
    {'name': 'Memory Info', 'command': 'cat /proc/meminfo | head -n 20'},
    {'name': 'Top Processes', 'command': 'top -n 1 -b | head -n 25'},
    {'name': 'Running Services', 'command': 'dumpsys activity services | head -n 40'},
    {'name': 'Screen Resolution & DPI', 'command': 'wm size; wm density'},
    {'name': 'Network Connections', 'command': 'netstat -tuln'},
    {'name': 'Kernel & SELinux', 'command': 'uname -a; getenforce'},
]
# Android's screenrecord refuses to record for longer than this.
MAX_RECORD_SECONDS = 180
# Console tab command history cap (newest first, deduped).
MAX_HISTORY_ENTRIES = 25


class ConfigManager:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ConfigManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance
        
    def __init__(self):
        if self._initialized: return
        
        self.config_dir = Path.home() / '.droidmgr'
        self.config_file = self.config_dir / 'config.json'
        
        # Default settings
        self.settings = {
            'config_version': CURRENT_CONFIG_VERSION,
            'general': {
                'query_interval': 5
            },
            'file_manager': {
                'show_hidden': False,
                'use_exact_sizes': False,
                'confirm_rename': True,
                'view_mode': 'list',
                'grid_animations': True,
                'skeleton_delay_ms': 150
            },
            'applications': {
                'view_mode': 'grid'
            },
            'backup': {
                'exclude_paths': list(DEFAULT_BACKUP_EXCLUSIONS),
                'scope': 0,
                'parallelism': 4,
                'verify_checksums': False,
            },
            'paths': {
                'adb': '',
                'scrcpy': ''
            },
            'shell': {
                'presets': [dict(p) for p in DEFAULT_SHELL_PRESETS],
            },
            'forwards': {
                'sets': [],
            },
            'console': {
                'history': [],
            },
            'profiles': {
                'setups': [],
            },
            'macros': {
                'macros': [],
            },
            'capture': {
                'screenshot_dir': '',
                'screenshot_ask_everytime': True,
                'record_dir': '',
                'apk_dir': '',
                'record_time_limit': 30,
                'record_bit_rate': '',
                'record_size': '',
            },
            'scrcpy': {
                'video_bit_rate': '8M',
                'audio_bit_rate': '128K',
                'max_size': None,
                'max_fps': 0,
                'fullscreen': False,
                'always_on_top': False,
                'stay_awake': False,
                'turn_screen_off': False,
                'no_audio': False,
                'no_video': False,
                'show_touches': False,
                'window_borderless': False,
                'orientation': '0',
                'window_title': 'Droidmgr Mirroring',
                'video_codec': 'h264',
                'audio_codec': 'opus',
                'power_off_on_close': False,
                'mouse_mode': 'sdk',
                'angle': 0,
                'audio_buffer': 50,
                'audio_source': 'output',
                'video_source': 'display',
                'camera_id': '',
                'camera_facing': 'any',
                'camera_ar': '',
                'camera_fps': 0,
                'camera_size': '',
                'keyboard_mode': 'sdk',
                'no_control': False,
                'no_clipboard_autosync': False,
                'no_key_repeat': False,
                'no_mouse_hover': False,
                'no_power_on': False,
                'otg': False,
                'print_fps': False,
                'record': False,
                'record_path': ''
            }
        }
        
        self.load()
        self._initialized = True
        
    def load(self):
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    loaded_settings = json.load(f)
                    
                    # Version check and migration
                    loaded_version = loaded_settings.get('config_version', 0)
                    if loaded_version < CURRENT_CONFIG_VERSION:
                        loaded_settings = self._migrate(loaded_settings, loaded_version)
                        
                    # Merge loaded settings into defaults
                    self._deep_merge(self.settings, loaded_settings)
            except Exception as e:
                print(f"Error loading config: {e}")
        self._validate()

    def _migrate(self, settings: dict, from_version: int) -> dict:
        """Migrate configuration settings from older schema versions."""
        print(f"Migrating config schema from version {from_version} to {CURRENT_CONFIG_VERSION}")
        if from_version < 1:
            general = settings.setdefault('general', {})
            general.setdefault('query_interval', 5)
        if from_version < 2:
            backup = settings.setdefault('backup', {})
            if not backup.get('exclude_paths'):
                backup['exclude_paths'] = list(DEFAULT_BACKUP_EXCLUSIONS)
        settings['config_version'] = CURRENT_CONFIG_VERSION
        return settings

    def _validate(self):

        """Validate loaded configuration values and revert invalid fields to defaults."""
        # Validate query_interval (must be int/float between 1 and 300)
        try:
            val = self.settings.get('general', {}).get('query_interval')
            if val is None or not isinstance(val, (int, float)) or val < 1 or val > 300:
                print(f"Warning: Invalid query_interval {val!r} in config. Reverting to default 5.")
                self.settings.setdefault('general', {})['query_interval'] = 5
        except Exception:
            self.settings.setdefault('general', {})['query_interval'] = 5

        backup = self.settings.setdefault('backup', {})
        if backup.get('scope') not in (0, 1):
            backup['scope'] = 0
        if backup.get('parallelism') not in (1, 2, 4, 8):
            backup['parallelism'] = 4
        if not isinstance(backup.get('verify_checksums'), bool):
            backup['verify_checksums'] = False
        if not isinstance(backup.get('exclude_paths'), list):
            backup['exclude_paths'] = list(DEFAULT_BACKUP_EXCLUSIONS)

        # Validate paths (must be strings)
        for path_key in ('adb', 'scrcpy'):
            try:
                val = self.settings.get('paths', {}).get(path_key)
                if val is not None and not isinstance(val, str):
                    print(f"Warning: Invalid path type for '{path_key}': {val!r}. Reverting to empty string.")
                    self.settings.setdefault('paths', {})[path_key] = ''
            except Exception:
                self.settings.setdefault('paths', {})[path_key] = ''

        # Validate shell presets (list of {'name': str, 'command': str})
        shell = self.settings.setdefault('shell', {})
        presets = shell.get('presets')
        if not isinstance(presets, list):
            print("Warning: Invalid shell.presets in config. Reverting to defaults.")
            presets = list(DEFAULT_SHELL_PRESETS)
        cleaned = []
        for item in presets:
            if isinstance(item, dict):
                name = item.get('name')
                command = item.get('command')
                if isinstance(name, str) and isinstance(command, str) and name.strip() and command.strip():
                    cleaned.append({'name': name, 'command': command})
            else:
                print(f"Warning: Dropping malformed shell preset {item!r}.")
        if cleaned == _LEGACY_SHELL_PRESETS:
            cleaned = [dict(p) for p in DEFAULT_SHELL_PRESETS]
        shell['presets'] = cleaned

        # Validate saved forward sets (list of {'name': str, 'rows': [...]})
        forwards = self.settings.setdefault('forwards', {})
        sets = forwards.get('sets')
        if not isinstance(sets, list):
            sets = []
        cleaned_sets = []
        for entry in sets:
            if not isinstance(entry, dict):
                print(f"Warning: Dropping malformed forward set {entry!r}.")
                continue
            name = entry.get('name')
            if not isinstance(name, str) or not name.strip():
                print(f"Warning: Dropping forward set with no name: {entry!r}.")
                continue
            rows = []
            for item in entry.get('rows') or []:
                if isinstance(item, dict):
                    local = item.get('local')
                    remote = item.get('remote')
                    kind = item.get('type')
                    if (isinstance(local, str) and isinstance(remote, str)
                            and local.strip() and remote.strip()
                            and kind in ('forward', 'reverse')):
                        rows.append({'local': local.strip(),
                                     'remote': remote.strip(),
                                     'type': kind})
                else:
                    print(f"Warning: Dropping malformed forward rule {item!r} from set '{name}'.")
            if rows:
                cleaned_sets.append({'name': name.strip(), 'rows': rows})
        forwards['sets'] = cleaned_sets

        # Validate console command history (strings, newest first, deduped, capped)
        console = self.settings.setdefault('console', {})
        history = console.get('history')
        if not isinstance(history, list):
            history = []
        console['history'] = list(dict.fromkeys(
            c.strip() for c in history
            if isinstance(c, str) and c.strip()
        ))[:MAX_HISTORY_ENTRIES]

        # Validate saved device setups (list of {'name': str, 'steps': [...]})
        profiles = self.settings.setdefault('profiles', {})
        setups = profiles.get('setups')
        if not isinstance(setups, list):
            setups = []
        cleaned_setups = []
        for entry in setups:
            if not isinstance(entry, dict):
                print(f"Warning: Dropping malformed device setup {entry!r}.")
                continue
            name = entry.get('name')
            if not isinstance(name, str) or not name.strip():
                print(f"Warning: Dropping device setup with no name: {entry!r}.")
                continue
            steps = []
            for item in entry.get('steps') or []:
                if (isinstance(item, dict)
                        and isinstance(item.get('key'), str)
                        and item['key'].strip()):
                    step = {'key': item['key'].strip()}
                    address = item.get('address')
                    if isinstance(address, str) and address.strip():
                        step['address'] = address.strip()
                    steps.append(step)
                else:
                    print(f"Warning: Dropping malformed setup step {item!r} from '{name}'.")
            if steps:
                cleaned_setups.append({'name': name.strip(), 'steps': steps})
        profiles['setups'] = cleaned_setups

        # Validate saved macros (list of {'name': str, 'steps': [key, ...]})
        macros = self.settings.setdefault('macros', {})
        saved_macros = macros.get('macros')
        if not isinstance(saved_macros, list):
            saved_macros = []
        cleaned_macros = []
        for entry in saved_macros:
            if not isinstance(entry, dict):
                print(f"Warning: Dropping malformed macro {entry!r}.")
                continue
            name = entry.get('name')
            if not isinstance(name, str) or not name.strip():
                print(f"Warning: Dropping macro with no name: {entry!r}.")
                continue
            keys = [key.strip() for key in (entry.get('steps') or [])
                    if isinstance(key, str) and key.strip()]
            if keys:
                cleaned_macros.append({'name': name.strip(), 'steps': keys})
        macros['macros'] = cleaned_macros

        # Validate view modes (must be 'list' or 'grid')
        file_manager = self.settings.setdefault('file_manager', {})
        if file_manager.get('view_mode') not in ('list', 'grid'):
            file_manager['view_mode'] = 'list'
        if not isinstance(file_manager.get('grid_animations'), bool):
            file_manager['grid_animations'] = True
        try:
            delay = int(file_manager.get('skeleton_delay_ms', 150))
            file_manager['skeleton_delay_ms'] = max(0, min(1000, delay))
        except (TypeError, ValueError):
            file_manager['skeleton_delay_ms'] = 150
        applications = self.settings.setdefault('applications', {})
        if applications.get('view_mode') not in ('list', 'grid'):
            applications['view_mode'] = 'grid'

        # Validate capture settings (screenshot/recording defaults)
        capture = self.settings.setdefault('capture', {})
        for key in ('screenshot_dir', 'record_dir', 'apk_dir', 'record_bit_rate', 'record_size'):
            if not isinstance(capture.get(key), str):
                capture[key] = ''
        if not isinstance(capture.get('screenshot_ask_everytime'), bool):
            capture['screenshot_ask_everytime'] = True
        try:
            limit = capture.get('record_time_limit')
            if isinstance(limit, bool) or not isinstance(limit, (int, float)):
                raise ValueError
            capture['record_time_limit'] = max(1, min(int(limit), MAX_RECORD_SECONDS))
        except (TypeError, ValueError):
            print("Warning: Invalid capture.record_time_limit in config. Reverting to default 30.")
            capture['record_time_limit'] = 30


    def _deep_merge(self, base, update):
        for key, value in update.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = value
                
    def save(self):
        self.config_dir.mkdir(parents=True, exist_ok=True)
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, indent=4)
        except Exception as e:
            print(f"Error saving config: {e}")
            
    def get(self, section, key, default=None):
        return self.settings.get(section, {}).get(key, default)
        
    def set(self, section, key, value):
        if section not in self.settings:
            self.settings[section] = {}
        self.settings[section][key] = value
        self.save()

    def get_cache_dir(self, subfolder: str = "") -> str:
        """Return the persistent cache directory (under ~/.droidmgr/cache/...)."""
        cache = self.config_dir / 'cache'
        if subfolder:
            cache = cache / subfolder
        try:
            cache.mkdir(parents=True, exist_ok=True)
            return str(cache)
        except Exception:
            import tempfile
            fallback = os.path.join(tempfile.gettempdir(), 'droidmgr_cache', subfolder)
            os.makedirs(fallback, exist_ok=True)
            return fallback
