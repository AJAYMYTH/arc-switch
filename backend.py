"""DRM monitoring, app routing and runtime power policy."""
import json
import os
import re
import shlex
import subprocess
import tempfile
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import gi

gi.require_version("GioUnix", "2.0")
from gi.repository import Gio, GioUnix, GLib


APP_ID = "io.github.arcswitch.ArcSwitch"
ENTRY = "Desktop Entry"
OWNED = "X-ArcSwitch-Managed"
MODE_LABELS = {"hybrid": "Hybrid", "integrated": "Integrated", "dedicated": "Dedicated"}
ARC_DEVICE_ID = "0x5697"
ARC_RULE_MATCH = (
    'ACTION=="add|bind", SUBSYSTEM=="pci", ATTR{vendor}=="0x8086", '
    'ATTR{device}=="0x5697", ATTR{class}=="0x03*", TEST=="power/control", '
)
ARC_POWER_FILE = Path("/etc/udev/rules.d/90-arc-switch-runtime-pm.rules")
ARC_POLICIES = ("auto", "on")
APP_FILE = Path(__file__).with_name("arc-switch.py").resolve()
VERSION = "1.0.2"
ICON_SIZES = (32, 64, 128, 256)
VENDORS = {"0x8086": "Intel", "0x1002": "AMD", "0x10de": "NVIDIA",
           "0x1af4": "Virtio", "0x15ad": "VMware"}
SMART_IDS = {
    "blender", "org.blender.Blender", "org.kde.kdenlive", "org.kde.krita",
    "org.openshot.OpenShot", "org.shotcut.Shotcut", "org.freecad.FreeCAD",
    "net.lutris.Lutris", "lutris", "com.heroicgameslauncher.hgl",
    "org.prismlauncher.PrismLauncher", "org.DolphinEmu.dolphin-emu",
    "org.libretro.RetroArch", "com.usebottles.bottles",
}


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def number(path):
    value = read(path)
    return int(value) if value and value.isdecimal() else None


def children(path):
    try:
        return list(path.iterdir())
    except OSError:
        return []


def xdg(variable, default):
    value = Path(os.environ.get(variable) or default).expanduser()
    return value if value.is_absolute() else Path(default).expanduser()


def app_dir():
    return xdg("XDG_DATA_HOME", "~/.local/share") / "applications"


def config_file():
    return xdg("XDG_CONFIG_HOME", "~/.config") / "arc-switch" / "routes.json"


def write_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(content)
            output.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def mode_file():
    return config_file().with_name("mode")


def gpu_mode():
    mode = read(mode_file())
    return mode if mode in MODE_LABELS else "hybrid"


def profile_role(app_id, automatic, mode=None, preferences=None):
    active = gpu_mode() if mode is None else mode
    if active == "integrated":
        return "uhd"
    if active == "dedicated":
        return "arc"
    saved = routes() if preferences is None else preferences
    return saved.get(app_id, automatic)


def persist_mode(mode):
    if mode not in MODE_LABELS:
        raise ValueError("Unknown graphics mode.")
    write_atomic(mode_file(), mode + "\n")


def routes():
    try:
        values = json.loads(config_file().read_text())
        if isinstance(values, dict):
            return {key: value for key, value in values.items() if value in ("arc", "uhd")}
    except (OSError, ValueError):
        pass
    return {}


@dataclass(frozen=True)
class GPU:
    card: Path
    pci: str
    role: str
    name: str
    driver: str
    nodes: frozenset
    vendor: str | None = None
    device_id: str | None = None

    @property
    def device(self):
        return self.card / "device"

    @property
    def prime(self):
        return "pci-" + self.pci.replace(":", "_").replace(".", "_")


@lru_cache(maxsize=1)
def pci_names():
    database = read(Path("/usr/share/hwdata/pci.ids")) or ""
    names = {}
    vendor = None
    for line in database.splitlines():
        if match := re.match(r"^([0-9a-f]{4})  (.+)$", line):
            vendor = "0x" + match[1]
        elif vendor and (match := re.match(r"^\t([0-9a-f]{4})  (.+)$", line)):
            names[vendor, "0x" + match[1]] = match[2]
        elif line.startswith("C "):
            break
    return names


def gpu_name(vendor, ident, driver):
    known = {("0x8086", "0x468b"): "Intel UHD Graphics",
             ("0x8086", ARC_DEVICE_ID): "Intel Arc A530M"}
    if (vendor, ident) in known:
        return known[vendor, ident]
    manufacturer = VENDORS.get(vendor)
    description = pci_names().get((vendor, ident))
    if description and manufacturer and not description.startswith(manufacturer):
        return f"{manufacturer} {description}"
    return description or f"{manufacturer or driver} graphics"


def discover(drm=Path("/sys/class/drm")):
    adapters = []
    for card in sorted(drm.glob("card*")):
        if not re.fullmatch(r"card\d+", card.name):
            continue
        device = card / "device"
        resolved = device.resolve()
        vendor, ident = read(device / "vendor"), read(device / "device")
        driver = (device / "driver").resolve().name if (device / "driver").exists() else "Unbound"
        if driver in ("simple-framebuffer", "simpledrm") or not device.exists():
            continue
        nodes = {str(Path("/dev/dri") / card.name)}
        for node in drm.glob("renderD*"):
            if (node / "device").resolve() == resolved:
                nodes.add(str(Path("/dev/dri") / node.name))
        if vendor is None and len(nodes) == 1:
            continue
        # Prefer a known integrated controller, otherwise use the firmware's
        # primary adapter. A single detected GPU always serves both launch roles.
        intel_igpu = vendor == "0x8086" and resolved.name.endswith(":00:02.0")
        boot = read(device / "boot_vga") == "1"
        name = gpu_name(vendor, ident, driver)
        adapters.append(((not intel_igpu, not boot, resolved.name),
                         (card, resolved.name, name, driver, frozenset(nodes), vendor, ident)))
    result = {}
    for index, (_, adapter) in enumerate(sorted(adapters, key=lambda item: item[0])):
        role = ("uhd", "arc")[index] if index < 2 else f"gpu{index + 1}"
        card, bus, name, driver, nodes, vendor, ident = adapter
        result[role] = GPU(card, bus, role, name, driver, nodes, vendor, ident)
    return result


def is_supported_arc(gpu):
    return bool(gpu and gpu.vendor == "0x8086" and gpu.device_id == ARC_DEVICE_ID
                and gpu.driver in ("i915", "xe"))


def select_gpu(gpus, role):
    return gpus.get(role) or (gpus.get("uhd") if len(gpus) == 1 else None)


def launch_environment(gpu):
    if gpu.driver == "nvidia":
        if gpu.role == "uhd":
            return {}
        return {"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
                "__VK_LAYER_NV_optimus": "NVIDIA_only"}
    if re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", gpu.pci):
        return {"DRI_PRIME": gpu.prime, "MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE": "1"}
    return {}


@dataclass
class Sample:
    state: str = "Unavailable"
    policy: str | None = None
    clock: int | None = None
    temperature: float | None = None
    watts: float | None = None
    resident: int | None = None
    engines: dict = field(default_factory=dict)
    apps: tuple = ()
    readable_clients: int = 0
    sensors_paused: bool = False
    utilization: int | None = None


def quantity(value, multipliers):
    pieces = value.split()
    if pieces and len(pieces) <= 2 and pieces[0].isdecimal():
        scale = multipliers.get(pieces[1] if len(pieces) == 2 else "")
        if scale is not None:
            return int(pieces[0]) * scale
    return None


def drm_clients(active, proc=Path("/proc")):
    node_roles = {node: role for role, gpu in active.items() for node in gpu.nodes}
    clients = {role: {} for role in active}
    if not node_roles:
        return clients
    for process in children(proc):
        if not process.name.isdecimal():
            continue
        for descriptor in children(process / "fd"):
            try:
                role = node_roles.get(os.readlink(descriptor))
            except OSError:
                continue
            if role is None:
                continue
            info = read(process / "fdinfo" / descriptor.name)
            if not info:
                continue
            fields = dict((key, value.strip()) for line in info.splitlines()
                          for key, sep, value in [line.partition(":")] if sep)
            client = fields.get("drm-client-id")
            if client is None or fields.get("drm-pdev", active[role].pci) != active[role].pci:
                continue
            if client not in clients[role]:
                clients[role][client] = (fields, read(process / "comm") or process.name)
    return clients


class Monitor:
    def __init__(self):
        self.engines = {}
        self.energy = {}

    def sample(self, gpus):
        now = time.monotonic()
        result = {}
        for role, gpu in gpus.items():
            status = read(gpu.device / "power/runtime_status")
            result[role] = Sample(state=(status or "unavailable").capitalize(),
                                  policy=read(gpu.device / "power/control"),
                                  sensors_paused=status == "suspended")
        active = {role: gpu for role, gpu in gpus.items() if result[role].state == "Active"}
        clients = drm_clients(active)
        next_engines = {}
        next_energy = {}
        for role, gpu in active.items():
            sample = result[role]
            sample.readable_clients = len(clients[role])
            sample.apps = tuple(sorted({name for _, name in clients[role].values()}, key=str.casefold))
            usage = defaultdict(float)
            for client, (fields, _) in clients[role].items():
                if role != "uhd" and gpu.driver != "amdgpu":
                    local = next((value for key, value in fields.items()
                                  if key in ("drm-resident-local0", "drm-resident-vram0",
                                             "drm-resident-vram")), None)
                    if local is not None:
                        resident = quantity(local, {"": 1, "KiB": 1024, "MiB": 1024**2})
                        if resident is not None:
                            sample.resident = (sample.resident or 0) + resident
                for key, value in fields.items():
                    if not key.startswith("drm-engine-") or key.startswith("drm-engine-capacity-"):
                        continue
                    name = key.removeprefix("drm-engine-")
                    busy = quantity(value, {"ns": 1})
                    if busy is None:
                        continue
                    capacity = quantity(fields.get(f"drm-engine-capacity-{name}", ""), {"": 1}) or 1
                    identity = (gpu.pci, client, name)
                    old = self.engines.get(identity)
                    if old and now > old[0]:
                        if busy >= old[1]:
                            usage[name] += (busy - old[1]) / ((now - old[0]) * 1e9 * capacity) * 100
                        else:
                            next_engines[identity] = old
                            continue
                    next_engines[identity] = (now, busy)
            sample.engines = {name: min(value, 100) for name, value in usage.items()}
            # Waking sensors on every refresh can prevent the idle timeout.
            busy = max(sample.engines.values(), default=0) >= 1
            if role != "uhd" and sample.policy == "auto":
                if not busy or read(gpu.device / "power/runtime_status") != "active":
                    sample.sensors_paused = True
                    continue
            sample.clock = number(gpu.card / "gt/gt0/rps_act_freq_mhz")
            if gpu.driver == "amdgpu":
                sample.utilization = number(gpu.device / "gpu_busy_percent")
                sample.resident = number(gpu.device / "mem_info_vram_used")
            for hwmon in sorted((gpu.device / "hwmon").glob("hwmon*")):
                if read(hwmon / "name") not in ("i915", "xe", "amdgpu"):
                    continue
                temp = number(hwmon / "temp1_input")
                average = number(hwmon / "power1_average")
                if average is not None:
                    sample.watts = average / 1_000_000
                energy = number(hwmon / "energy1_input")
                if temp is not None:
                    sample.temperature = temp / 1000
                if energy is not None:
                    next_energy[gpu.pci] = (now, energy)
                    old = self.energy.get(gpu.pci)
                    if old and energy >= old[1] and now > old[0]:
                        sample.watts = (energy - old[1]) / (now - old[0]) / 1_000_000
                break
        self.engines = next_engines
        self.energy = next_energy
        return result


def app_entries():
    return sorted((app for app in Gio.AppInfo.get_all()
                   if isinstance(app, GioUnix.DesktopAppInfo) and app.should_show() and
                   app.get_filename() and not app.get_id().startswith(APP_ID)),
                  key=lambda app: app.get_display_name().casefold())


def smart_role(app):
    categories = set((app.get_categories() or "").split(";"))
    app_id = app.get_id().removesuffix(".desktop")
    if categories.intersection({"Game", "3DGraphics"}) or app_id in SMART_IDS:
        return "arc"
    if app.get_boolean("PrefersNonDefaultGPU"):
        return "arc"
    return "uhd"


def steam_link(app):
    return bool(re.search(r"steam://(?:rungameid|run)/", app.get_commandline() or ""))


def desktop_arg(arg):
    # Exec quoting is applied after key-file unescaping.
    if re.fullmatch(r"[A-Za-z0-9_./:+-]+", arg):
        return arg
    escaped = re.sub(r'([\\`"$])', r'\\\1', arg.replace("%", "%%"))
    return f'"{escaped}"'


def keyfile(source=None):
    keys = GLib.KeyFile()
    if source is not None:
        keys.load_from_file(str(source), GLib.KeyFileFlags.KEEP_TRANSLATIONS)
    return keys


def executable_prefix(*args):
    return " ".join(desktop_arg(str(part)) for part in ("/usr/bin/python3", APP_FILE, *args))


def routed_entry(app, shortcut=False):
    source = app.get_filename()
    keys = keyfile(source)
    command = keys.get_string(ENTRY, "Exec")
    if not command.strip():
        raise ValueError("This app does not publish a launch command.")
    if steam_link(app):
        raise ValueError("Set the Steam launch option shown below for this game.")
    prefix = executable_prefix("profile", app.get_id(), smart_role(app), "--")
    for group in keys.get_groups()[0]:
        if group != ENTRY and not group.startswith("Desktop Action "):
            continue
        if "Exec" not in keys.get_keys(group)[0]:
            continue
        original = keys.get_string(group, "Exec")
        # A desktop file can use %k to find its original location.
        original = re.sub(r"%%|%k", lambda m: desktop_arg(source) if m[0] == "%k" else m[0],
                          original)
        if original.strip():
            keys.set_string(group, "Exec", f"{prefix} {original}")
    keys.set_boolean(ENTRY, "DBusActivatable", False)
    keys.set_boolean(ENTRY, "PrefersNonDefaultGPU", False)
    if shortcut:
        keys.set_string(ENTRY, "Name", app.get_display_name() + " (Arc Switch)")
        for key in keys.get_keys(ENTRY)[0]:
            if key.startswith("Name["):
                keys.remove_key(ENTRY, key)
        for key in ("MimeType", "X-Flatpak", "X-Flatpak-RenamedFrom"):
            if key in keys.get_keys(ENTRY)[0]:
                keys.remove_key(ENTRY, key)
        keys.set_boolean(ENTRY, OWNED, True)
    return keys


def shortcut_path(app):
    ident = app.get_id()
    if not ident or "/" in ident:
        raise ValueError("This app has an invalid desktop ID.")
    return app_dir() / f"{APP_ID}.{ident}"


def owned(path):
    try:
        return keyfile(path).get_boolean(ENTRY, OWNED)
    except GLib.Error:
        return False


def save_shortcut(app):
    target = shortcut_path(app)
    if target.is_symlink() or (target.exists() and not owned(target)):
        raise ValueError("An existing launcher already uses this shortcut name.")
    write_atomic(target, routed_entry(app, shortcut=True).to_data()[0])


def remove_shortcut(app):
    target = shortcut_path(app)
    if owned(target) and not target.is_symlink():
        target.unlink(missing_ok=True)


def route_command(command, overrides):
    if len(command) > 1 and Path(command[0]).name == "flatpak" and command[1] == "run":
        options = [f"--env={key}={value}" for key, value in overrides.items()]
        return [*command[:2], *options, *command[2:]]
    return command


def run_on_gpu(role, command):
    gpus = discover()
    gpu = select_gpu(gpus, role)
    if gpu is None and gpus:
        raise ValueError("The requested graphics adapter is unavailable.")
    environment = os.environ.copy()
    overrides = launch_environment(gpu) if gpu else {}
    for key in ("DRI_PRIME", "MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE",
                "__NV_PRIME_RENDER_OFFLOAD", "__GLX_VENDOR_LIBRARY_NAME", "__VK_LAYER_NV_optimus"):
        environment.pop(key, None)
    environment.update(overrides)
    os.execvpe(command[0], route_command(command, overrides), environment)


def install_menu():
    target = app_dir() / f"{APP_ID}.desktop"
    if target.is_symlink() or (target.exists() and not owned(target)):
        raise ValueError(f"An existing launcher already uses {target.name}.")
    keys = keyfile()
    for key, value in {
        "Type": "Application", "Name": "Arc Switch", "Comment": "Monitor Intel GPUs and launch apps on Arc",
        "Icon": "video-display", "Exec": executable_prefix(), "Categories": "System;Monitor;",
    }.items():
        keys.set_string(ENTRY, key, value)
    keys.set_boolean(ENTRY, OWNED, True)
    install_user_icons()
    keys.set_string(ENTRY, "Icon", APP_ID)
    write_atomic(target, keys.to_data()[0])
    return target


def data_dir():
    return APP_FILE.parent / "data"


def icon_path(size):
    return data_dir() / "icons" / f"{APP_ID}-{size}.png"


def install_user_icons():
    root = xdg("XDG_DATA_HOME", "~/.local/share") / "icons/hicolor"
    for size in ICON_SIZES:
        source = icon_path(size)
        if source.is_file():
            destination = root / f"{size}x{size}/apps/{APP_ID}.png"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(source.read_bytes())


def steam_option(gpu):
    assignments = [f"{key}={shlex.quote(value)}" for key, value in launch_environment(gpu).items()]
    return " ".join([*assignments, "%command%"])


def migrate_shortcut(app):
    target = shortcut_path(app)
    if target.is_symlink() or not owned(target):
        return
    command = keyfile(target).get_string(ENTRY, "Exec")
    prefix = executable_prefix("profile", app.get_id(), smart_role(app), "--")
    if not command.startswith(prefix + " "):
        save_shortcut(app)


def migrate_menu():
    target = app_dir() / f"{APP_ID}.desktop"
    if target.is_symlink() or not owned(target):
        return
    keys = keyfile(target)
    if (keys.get_string(ENTRY, "Exec") != executable_prefix()
            or keys.get_string(ENTRY, "Icon") != APP_ID):
        install_menu()


def write_power_setting(path, content, graphical=True):
    if os.geteuid() == 0:
        path.write_text(content)
        return
    command = ["/usr/bin/pkexec"]
    if graphical:
        command.append("--disable-internal-agent")
    result = subprocess.run([*command, "/usr/bin/tee", "--", str(path)],
                            input=content, text=True, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    if result.returncode:
        message = result.stderr.strip().splitlines()
        raise OSError(message[-1] if message else "Administrator authorization was declined.")


def arc_power_control():
    gpu = discover().get("arc")
    if not is_supported_arc(gpu):
        raise ValueError("A supported Arc A530M driver was not found.")
    device = gpu.device.resolve()
    if not device.is_relative_to("/sys/devices") or read(device / "device") != ARC_DEVICE_ID:
        raise ValueError("Could not confirm the Arc power control path.")
    return device / "power/control"


def set_arc_power(policy, graphical=True):
    if policy not in ARC_POLICIES:
        raise ValueError("Unknown Arc runtime power policy.")
    control = arc_power_control()
    current = read(control)
    if current == policy:
        return
    if current not in ARC_POLICIES:
        raise ValueError("The Arc runtime power control is unavailable.")
    write_power_setting(control, policy + "\n", graphical)
    if read(control) != policy:
        raise OSError("Fedora did not retain the Arc runtime power setting.")


def arc_rule_for(policy):
    return f'{ARC_RULE_MATCH}ATTR{{power/control}}="{policy}"'


def arc_boot_policy():
    if ARC_POWER_FILE.is_symlink():
        return None
    rule = read(ARC_POWER_FILE)
    return next((policy for policy in ARC_POLICIES if rule == arc_rule_for(policy)), None)


def save_arc_power_policy(graphical=True):
    policy = read(arc_power_control())
    if policy not in ARC_POLICIES:
        raise ValueError("The Arc runtime power control is unavailable.")
    existing = arc_boot_policy()
    if existing == policy:
        return
    if ARC_POWER_FILE.is_symlink() or (ARC_POWER_FILE.exists() and existing is None):
        raise ValueError(f"A different rule already exists at {ARC_POWER_FILE}.")
    write_power_setting(ARC_POWER_FILE, arc_rule_for(policy) + "\n", graphical)
    if arc_boot_policy() != policy:
        raise OSError("Could not verify the Arc runtime power rule.")


COOLING_PROFILES = {
    "low-power": "Low power",
    "balanced": "Balanced",
    "balanced-performance": "Balanced performance",
    "performance": "Performance",
    "max-power": "Max power",
    "custom": "Custom",
}


@dataclass(frozen=True)
class FanTarget:
    path: Path
    current: int
    maximum: int


@dataclass(frozen=True)
class Cooling:
    profile_path: Path | None = None
    profile: str | None = None
    choices: tuple = ()
    speeds: tuple = ()
    targets: tuple = ()


def cooling_status(profile_root=Path("/sys/class/platform-profile"),
                   hwmon_root=Path("/sys/class/hwmon")):
    profile_path = None
    profile = None
    choices = ()
    for entry in sorted(profile_root.glob("platform-profile-*")):
        if read(entry / "name") != "lenovo-wmi-gamezone":
            continue
        candidate = (entry / "profile").resolve()
        if not candidate.is_relative_to("/sys/devices") or not candidate.is_file():
            continue
        available = (read(entry / "choices") or "").split()
        choices = tuple(item for item in available if item in COOLING_PROFILES)
        profile_path = candidate
        profile = read(candidate)
        break

    speeds = {}
    targets = []
    readers = {"yogafan": {}, "lenovo_wmi_other": {}}
    for entry in sorted(hwmon_root.glob("hwmon*")):
        driver = read(entry / "name")
        if driver not in readers:
            continue
        for sensor in sorted(entry.glob("fan*_input")):
            rpm = number(sensor)
            if rpm is not None:
                readers[driver][sensor.name.removesuffix("_input")] = rpm
        if driver != "lenovo_wmi_other":
            continue
        for target in sorted(entry.glob("fan*_target")):
            fan = target.name.removesuffix("_target")
            maximum = number(entry / f"{fan}_max")
            minimum = number(entry / f"{fan}_min")
            step = number(entry / f"{fan}_div") or 1
            current = number(target)
            path = target.resolve()
            if (maximum is None or minimum is None or current is None
                    or not path.is_relative_to("/sys/devices")):
                continue
            maximum -= maximum % step
            try:
                writable = bool(path.stat().st_mode & 0o200)
            except OSError:
                continue
            if writable and maximum >= max(minimum, 1):
                targets.append(FanTarget(path, current, maximum))
    speeds.update(readers["yogafan"])
    speeds.update(readers["lenovo_wmi_other"])
    return Cooling(profile_path, profile, choices, tuple(sorted(speeds.items())), tuple(targets))


def set_cooling_profile(profile, graphical=True):
    cooling = cooling_status()
    if cooling.profile_path is None or profile not in cooling.choices:
        raise ValueError("Fedora does not expose that Lenovo thermal profile.")
    if cooling.profile == profile:
        return
    write_power_setting(cooling.profile_path, profile + "\n", graphical)
    if read(cooling.profile_path) != profile:
        raise OSError("The firmware did not retain the selected thermal profile.")


def set_fans_full_speed(full_speed, graphical=True):
    cooling = cooling_status()
    if not cooling.targets:
        raise ValueError("The Lenovo driver does not expose writable fan RPM targets.")
    if full_speed and cooling.profile != "custom":
        raise ValueError("Apply the Lenovo Custom thermal profile first.")
    changed = []
    try:
        for fan in cooling.targets:
            desired = fan.maximum if full_speed else 0
            if desired != fan.current:
                write_power_setting(fan.path, f"{desired}\n", graphical)
                changed.append(fan)
                if number(fan.path) != desired:
                    raise OSError("The firmware did not retain a fan RPM target.")
    except OSError:
        rollback_failed = False
        for fan in reversed(changed):
            try:
                write_power_setting(fan.path, f"{fan.current}\n", graphical)
            except OSError:
                rollback_failed = True
        if rollback_failed:
            raise OSError("Some fan targets could not be restored. Check the Cooling panel.")
        raise
