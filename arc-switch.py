#!/usr/bin/python3
"""Arc Switch desktop app and GPU launch wrapper."""
import argparse
import json
import sys
import time
from math import tau
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

import gi

gi.require_version("Gio", "2.0")
from gi.repository import GLib

import backend as core


def gui():
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Adw", "1")
    gi.require_foreign("cairo")
    from gi.repository import Adw, Gdk, Gtk
    import hardware_scene as hardware

    css = b"""
    .control-bar { padding: 13px 22px; border-bottom: 1px solid alpha(currentColor, 0.12); }
    .hero { font-size: 32px; font-weight: 800; letter-spacing: -1.2px; }
    .brand { font-size: 14px; font-weight: 750; }
    .section-title { font-size: 17px; font-weight: 750; }
    .gpu-title { font-size: 17px; font-weight: 750; }
    .muted { opacity: 0.76; }
    .gpu { background: @card_bg_color; color: @card_fg_color; border-radius: 16px;
           border: 1px solid alpha(currentColor, 0.12); padding: 16px; min-width: 248px; }
    .activity { font-size: 34px; font-weight: 790; letter-spacing: -1px;
                font-feature-settings: "tnum"; }
    .status { background: alpha(@accent_bg_color, 0.17); border-radius: 18px;
              padding: 4px 9px; font-size: 11px; font-weight: 700; }
    .status.sleeping { opacity: 0.72; }
    .scale-label { font-size: 11px; opacity: 0.75; }
    .reading { font-weight: 690; font-feature-settings: "tnum"; }
    .plot { border-radius: 10px; }
    .hardware-panel { background: @card_bg_color; border: 1px solid alpha(currentColor, 0.12);
                      border-radius: 16px; padding: 13px; }
    .hardware-heading { font-size: 15px; font-weight: 750; }
    .hardware-reading { font-size: 13px; font-weight: 720; font-feature-settings: "tnum"; }
    .power-panel { border-radius: 16px; background: @card_bg_color;
                   border: 1px solid alpha(currentColor, 0.12); padding: 16px; }
    .listbox { background: @card_bg_color; border: 1px solid alpha(currentColor, 0.12);
               border-radius: 13px; }
    .listbox row { padding: 10px 13px; }
    .listbox row + row { border-top: 1px solid alpha(currentColor, 0.10); }
    button.suggested-action { font-weight: 700; }
    """

    def label(text="", style=None):
        widget = Gtk.Label(label=text, xalign=0, wrap=True)
        if style:
            widget.add_css_class(style)
        return widget

    def box(vertical=True, spacing=8):
        return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                       spacing=spacing)

    def margins(widget, size):
        widget.set_margin_start(size)
        widget.set_margin_end(size)
        widget.set_margin_top(size)
        widget.set_margin_bottom(size)

    def scroll(child):
        view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        view.set_child(child)
        return view

    def clamp(child):
        widget = Adw.Clamp(maximum_size=1120, tightening_threshold=760)
        widget.set_child(child)
        return widget

    def icon(size):
        path = core.icon_path(32)
        if path.is_file():
            image = Gtk.Image.new_from_file(str(path))
        else:
            image = Gtk.Image.new_from_icon_name(core.APP_ID)
        image.set_pixel_size(size)
        return image

    class HardwareMotion(Gtk.DrawingArea):
        def __init__(self, kind, index=0):
            super().__init__(content_width=112 if kind == "fan" else 220, content_height=154,
                             hexpand=True)
            self.kind = kind
            self.accent = hardware.ICE if kind == "gpu" or index == 1 else hardware.AMBER
            self.value = None
            self.awake = False
            self.phase = index * .35
            self.enabled = True
            self.previous_frame = None
            self.frame_callback = None
            self.set_draw_func(self.draw_model)
            self.connect("map", self.refresh_motion)
            self.connect("unmap", self.stop_motion)

        def update_model(self, value, awake=True, accent=None):
            new_accent = accent or self.accent
            if (value, awake, new_accent) != (self.value, self.awake, self.accent):
                self.value, self.awake, self.accent = value, awake, new_accent
                self.queue_draw()
            self.refresh_motion()

        def set_motion(self, enabled):
            self.enabled = enabled
            self.refresh_motion()

        def rate(self):
            if self.kind == "gpu":
                return hardware.gpu_rate(self.value, self.awake)
            return hardware.fan_rate(self.value)

        def refresh_motion(self, *_args):
            if self.enabled and self.get_mapped() and self.rate() > 0:
                if self.frame_callback is None:
                    self.frame_callback = self.add_tick_callback(self.animate)
            else:
                self.stop_motion()

        def stop_motion(self, *_args):
            if self.frame_callback is not None:
                self.remove_tick_callback(self.frame_callback)
                self.frame_callback = None
            self.previous_frame = None

        def animate(self, _widget, clock):
            now = clock.get_frame_time()
            if self.previous_frame is None:
                self.previous_frame = now
            elif now - self.previous_frame >= 41_000:
                elapsed = min((now - self.previous_frame) / 1_000_000, .09)
                self.phase = (self.phase + elapsed * self.rate()) % tau
                self.previous_frame = now
                self.queue_draw()
            return GLib.SOURCE_CONTINUE

        def draw_model(self, _widget, context, width, height):
            if self.kind == "gpu":
                hardware.draw_gpu(context, width, height, self.value, self.phase, self.awake, self.accent)
            else:
                hardware.draw_fan(context, width, height, self.value, self.phase, self.accent)

    class Card(Gtk.Box):
        def __init__(self, role):
            super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.add_css_class("gpu")
            self.role = role
            self.history = deque([None] * 45, maxlen=45)
            top = box(False, 16)
            self.title = label("Detecting GPU…", "gpu-title")
            self.title.set_hexpand(True)
            top.append(self.title)
            self.state = label("Checking…", "status")
            self.state.set_valign(Gtk.Align.CENTER)
            top.append(self.state)
            self.append(top)
            self.detail = label(style="muted")
            self.append(self.detail)
            activity = box(False, 10)
            self.activity = label("—", "activity")
            activity.append(self.activity)
            caption = label("GPU activity", "muted")
            caption.set_valign(Gtk.Align.CENTER)
            caption.set_wrap(False)
            activity.append(caption)
            self.append(activity)
            self.graph = Gtk.DrawingArea(hexpand=True, content_height=106)
            self.graph.add_css_class("plot")
            self.graph.set_tooltip_text("Busiest visible GPU engine over the last 90 seconds")
            self.graph.set_draw_func(self.draw)
            self.append(self.graph)
            axis = box(False)
            start = label("90 s ago", "scale-label")
            start.set_hexpand(True)
            axis.append(start)
            axis.append(label("Now", "scale-label"))
            self.append(axis)
            self.load = label("Collecting engine samples…")
            self.append(self.load)
            self.sensors = label(style="reading")
            self.append(self.sensors)
            self.clients = label(style="muted")
            self.append(self.clients)

        def draw(self, _widget, context, width, height):
            context.set_source_rgb(0.065, 0.102, 0.16)
            context.paint()
            context.set_source_rgb(0.18, 0.24, 0.34)
            context.set_line_width(1)
            for fraction in (0.2, 0.5, 0.8):
                y = 0.5 + (height - 1) * fraction
                context.move_to(0, y)
                context.line_to(width, y)
            context.stroke()
            color = (0.54, 0.87, 0.99) if self.role == "uhd" else (0.97, 0.72, 0.46)
            context.set_source_rgb(*color)
            context.set_line_width(2)
            previous = False
            for index, value in enumerate(self.history):
                if value is None:
                    previous = False
                    continue
                x = 2 + (width - 4) * index / (self.history.maxlen - 1)
                y = 2 + (height - 4) * (1 - value / 100)
                if previous:
                    context.line_to(x, y)
                else:
                    context.move_to(x, y)
                    context.line_to(x + 0.5, y)
                previous = True
            context.stroke()

        def update(self, gpu, sample):
            self.title.set_text(gpu.name if gpu else "GPU unavailable")
            self.state.set_text("Asleep" if sample.state == "Suspended" else sample.state)
            if sample.state == "Suspended":
                self.state.add_css_class("sleeping")
            else:
                self.state.remove_css_class("sleeping")
            role_label = {"uhd": "Primary", "arc": "High performance"}.get(self.role, "Additional adapter")
            self.detail.set_text(f"{role_label}  ·  {gpu.driver}  ·  {gpu.pci}" if gpu else role_label)
            load = sample.utilization if sample.utilization is not None else max(sample.engines.values(), default=None)
            self.activity.set_text(f"{load:.0f}%" if load is not None else "—")
            self.history.append(load)
            self.graph.queue_draw()
            if sample.engines:
                self.load.set_text("   ".join(f"{name.capitalize()} {usage:.0f}%"
                                               for name, usage in sorted(sample.engines.items())))
            elif sample.state == "Suspended":
                self.load.set_text("Telemetry paused while this GPU sleeps")
            elif load is not None:
                self.load.set_text("Total GPU utilization")
            else:
                self.load.set_text("Engine activity unavailable")
            readings = [
                f"{sample.clock} MHz" if sample.clock is not None else "Clock unavailable",
                f"{sample.temperature:.0f} °C" if sample.temperature is not None else "Temp unavailable",
                f"{sample.watts:.1f} W" if sample.watts is not None else "Power unavailable",
            ]
            if sample.resident is not None:
                readings.append(f"{sample.resident / 1024**2:.0f} MiB visible VRAM")
            if sample.sensors_paused:
                note = "Clock, temperature and power sampling paused"
                if sample.resident is not None:
                    note += f"  ·  {sample.resident / 1024**2:.0f} MiB visible VRAM"
                self.sensors.set_text(note)
            else:
                self.sensors.set_text("  ·  ".join(readings))
            apps = ", ".join(sample.apps[:6])
            if len(sample.apps) > 6:
                apps += f" and {len(sample.apps) - 6} more"
            self.clients.set_text(f"Open GPU clients · {apps}" if apps else "No visible GPU clients")

    class App(Adw.Application):
        def __init__(self):
            super().__init__(application_id=core.APP_ID)
            self.window = None
            self.gpus = {}
            self.monitor = core.Monitor()
            self.executor = ThreadPoolExecutor(max_workers=1)
            self.task = None
            self.app_routes = core.routes()
            self.syncing_selection = False
            self.gpu_mode = core.gpu_mode()
            self.power_task = None
            self.power_executor = ThreadPoolExecutor(max_workers=1)

        def do_activate(self):
            if self.window is not None:
                self.window.present()
                return
            provider = Gtk.CssProvider()
            provider.load_from_data(css)
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.PREFER_DARK)
            self.gpus = core.discover()
            self.window = Adw.ApplicationWindow(application=self, title="Arc Switch",
                                                default_width=1100, default_height=870,
                                                icon_name=core.APP_ID)
            self.window.set_size_request(420, 450)
            header = Adw.HeaderBar()
            brand = box(False, 8)
            brand.append(icon(26))
            brand.append(label("Arc Switch", "brand"))
            header.pack_start(brand)
            self.stack = Adw.ViewStack()
            switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.NARROW)
            header.set_title_widget(switcher)
            toolbar = Adw.ToolbarView()
            toolbar.add_top_bar(header)
            toolbar.add_top_bar(self.mode_bar())
            toolbar.set_content(self.stack)
            self.window.set_content(toolbar)
            self.stack.add_titled_with_icon(scroll(clamp(self.monitor_page())), "monitor",
                                            "Overview", "utilities-system-monitor-symbolic")
            self.stack.add_titled_with_icon(clamp(self.launch_page()), "launcher",
                                            "Launcher", "system-run-symbolic")
            compact = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 740px"))
            compact.add_setter(self.gpu_tiles, "min-children-per-line", 1)
            compact.add_setter(self.hardware_row, "orientation", Gtk.Orientation.VERTICAL)
            self.window.add_breakpoint(compact)
            self.stack.connect("notify::visible-child-name", self.refresh_motion)
            Gtk.Settings.get_default().connect("notify::gtk-enable-animations", self.refresh_motion)
            self.refresh_motion()
            try:
                core.migrate_menu()
            except (OSError, GLib.Error, ValueError) as error:
                print(f"Could not update the Arc Switch menu entry: {error}", file=sys.stderr)
            self.refresh_apps()
            self.tick()
            GLib.timeout_add_seconds(2, self.tick)
            self.window.present()

        def do_shutdown(self):
            self.executor.shutdown(wait=False, cancel_futures=True)
            self.power_executor.shutdown(wait=False, cancel_futures=True)
            Adw.Application.do_shutdown(self)

        def mode_bar(self):
            panel = box(spacing=4)
            panel.add_css_class("control-bar")
            row = box(False, 9)
            row.append(label("Launch mode", "reading"))
            self.mode_choice = Gtk.DropDown.new_from_strings(list(core.MODE_LABELS.values()))
            self.mode_choice.set_tooltip_text("Choose the GPU for apps launched through Arc Switch")
            self.mode_choice.set_sensitive("arc" in self.gpus)
            self.mode_choice.set_selected(list(core.MODE_LABELS).index(self.gpu_mode))
            self.mode_choice.connect("notify::selected", self.change_mode)
            row.append(self.mode_choice)
            panel.append(row)
            self.mode_text = label(style="muted")
            panel.append(self.mode_text)
            self.update_mode_text()
            return panel

        def update_mode_text(self):
            descriptions = {
                "hybrid": "Everyday apps use the primary GPU. Games and graphics apps use the high-performance GPU.",
                "integrated": "Managed apps launch on the primary GPU.",
                "dedicated": "Managed apps launch on the high-performance GPU.",
            }
            if "arc" not in self.gpus:
                self.mode_text.set_text("Apps use the available GPU on this system.")
                return
            self.mode_text.set_text(descriptions[self.gpu_mode])

        def change_mode(self, dropdown, _spec):
            new_mode = list(core.MODE_LABELS)[dropdown.get_selected()]
            if new_mode == self.gpu_mode or "arc" not in self.gpus:
                return
            try:
                core.persist_mode(new_mode)
            except OSError as error:
                dropdown.set_selected(list(core.MODE_LABELS).index(self.gpu_mode))
                self.mode_text.set_text(f"Could not save GPU mode: {error}")
                return
            self.show_mode(new_mode)

        def show_mode(self, new_mode):
            self.gpu_mode = new_mode
            self.mode_choice.set_selected(list(core.MODE_LABELS).index(new_mode))
            self.update_mode_text()
            index = 0
            while (row := self.listbox.get_row_at_index(index)) is not None:
                self.show_route(row)
                index += 1
            self.select_app(self.listbox, self.listbox.get_selected_row())

        def monitor_page(self):
            content = box(spacing=15)
            margins(content, 22)
            heading = box(False, 10)
            heading_text = box(spacing=3)
            heading_text.set_hexpand(True)
            heading_text.append(label("Hardware overview", "hero"))
            heading_text.append(label("GPU activity, fan speeds and power state", "muted"))
            heading.append(heading_text)
            self.motion_paused = Gtk.ToggleButton(icon_name="media-playback-pause-symbolic",
                                                   tooltip_text="Pause hardware animation")
            self.motion_paused.set_valign(Gtk.Align.CENTER)
            self.motion_paused.connect("toggled", self.refresh_motion)
            heading.append(self.motion_paused)
            content.append(heading)
            content.append(self.hardware_panel())
            content.append(label("GPU telemetry", "section-title"))
            self.gpu_tiles = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                         min_children_per_line=2 if len(self.gpus) > 1 else 1,
                                         max_children_per_line=2,
                                         row_spacing=12, column_spacing=12)
            content.append(self.gpu_tiles)
            self.cards = {}
            self.add_cards(self.gpus)
            self.no_gpu = label("No DRM graphics adapter detected.", "muted")
            self.no_gpu.set_visible(not self.gpus)
            content.append(self.no_gpu)
            self.power_panel = box(spacing=9)
            self.power_panel.add_css_class("power-panel")
            self.power_panel.append(label("GPU power", "section-title"))
            self.monitor_status = label(style="muted")
            self.power_panel.append(self.monitor_status)
            power_actions = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, halign=Gtk.Align.START,
                                        max_children_per_line=3, column_spacing=8, row_spacing=6)
            self.sleep_button = Gtk.Button(label="Enable Arc sleep", sensitive=False,
                                           tooltip_text="Allow Fedora to suspend the Arc when idle")
            self.sleep_button.connect("clicked", self.change_power, core.set_arc_power, "auto")
            power_actions.append(self.sleep_button)
            self.wake_button = Gtk.Button(label="Re-enable Arc", sensitive=False,
                                          tooltip_text="Wake the Intel Arc A530M and keep it awake")
            self.wake_button.connect("clicked", self.change_power, core.set_arc_power, "on")
            power_actions.append(self.wake_button)
            self.persist_button = Gtk.Button(label="Keep after reboot", sensitive=False,
                                              tooltip_text="Save the current Arc power setting for future boots")
            self.persist_button.connect("clicked", self.change_power, core.save_arc_power_policy)
            power_actions.append(self.persist_button)
            self.power_panel.append(power_actions)
            self.power_feedback = label(style="muted")
            self.power_feedback.set_selectable(True)
            self.power_feedback.set_visible(False)
            self.power_panel.append(self.power_feedback)
            content.append(self.power_panel)
            content.append(self.cooling_page())
            return content

        def hardware_panel(self):
            self.hardware_row = box(False, 12)
            gpu_panel = box(spacing=8)
            gpu_panel.add_css_class("hardware-panel")
            gpu_panel.set_hexpand(True)
            gpu_header = box(False)
            self.scene_gpu_name = label("Graphics adapter", "hardware-heading")
            self.scene_gpu_name.set_hexpand(True)
            gpu_header.append(self.scene_gpu_name)
            self.scene_gpu_state = label("Detecting", "status")
            self.scene_gpu_state.set_valign(Gtk.Align.CENTER)
            gpu_header.append(self.scene_gpu_state)
            gpu_panel.append(gpu_header)
            self.scene_gpu = HardwareMotion("gpu")
            self.scene_gpu.set_tooltip_text("Illustrative GPU model driven by live load and power state")
            gpu_panel.append(self.scene_gpu)
            self.scene_gpu_info = label("Waiting for GPU telemetry", "hardware-reading")
            gpu_panel.append(self.scene_gpu_info)
            self.hardware_row.append(gpu_panel)

            fan_panel = box(spacing=8)
            fan_panel.set_hexpand(True)
            fan_panel.add_css_class("hardware-panel")
            fan_panel.append(label("Cooling fans", "hardware-heading"))
            fans = box(False, 8)
            fans.set_homogeneous(True)
            self.scene_fans = []
            for index in range(2):
                slot = box(spacing=8)
                fan = HardwareMotion("fan", index)
                fan.set_tooltip_text("Illustrative fan motion follows the measured RPM")
                slot.append(fan)
                caption = label(f"Fan {index + 1}", "hardware-reading")
                slot.append(caption)
                fans.append(slot)
                self.scene_fans.append((fan, caption))
            fan_panel.append(fans)
            self.hardware_row.append(fan_panel)
            return self.hardware_row

        def refresh_motion(self, *_args):
            settings_enabled = Gtk.Settings.get_default().get_property("gtk-enable-animations")
            paused = self.motion_paused.get_active()
            running = settings_enabled and not paused and self.stack.get_visible_child_name() == "monitor"
            self.motion_paused.set_sensitive(settings_enabled)
            self.motion_paused.set_icon_name("media-playback-start-symbolic" if paused
                                             else "media-playback-pause-symbolic")
            self.motion_paused.set_tooltip_text(
                "Hardware motion follows your system setting" if not settings_enabled else
                "Resume hardware animation" if paused else "Pause hardware animation")
            for visual in (self.scene_gpu, *(fan for fan, _ in self.scene_fans)):
                visual.set_motion(running)

        def show_hardware(self, samples, cooling):
            role = "arc" if "arc" in self.gpus else "uhd"
            gpu = self.gpus.get(role)
            sample = samples.get(role, core.Sample())
            load = sample.utilization if sample.utilization is not None else max(sample.engines.values(), default=None)
            awake = sample.state == "Active"
            self.scene_gpu_name.set_text(gpu.name if gpu else "Graphics adapter")
            status = "Asleep" if sample.state == "Suspended" else sample.state
            self.scene_gpu_state.set_text(status)
            self.scene_gpu.update_model(load, awake, hardware.AMBER if role == "arc" else hardware.ICE)
            if status == "Asleep":
                info = "Runtime suspended"
            elif load is not None:
                info = f"{load:.0f}% GPU activity"
            else:
                info = "Activity unavailable"
            self.scene_gpu_info.set_text(info)
            for index, (fan, caption) in enumerate(self.scene_fans):
                if index < len(cooling.speeds):
                    name, rpm = cooling.speeds[index]
                    caption.set_text(f"Fan {name.removeprefix('fan')}  ·  {rpm:,} RPM")
                else:
                    rpm = None
                    caption.set_text(f"Fan {index + 1}  ·  RPM unavailable")
                fan.update_model(rpm)

        def cooling_page(self):
            self.cooling_panel = box(spacing=9)
            self.cooling_panel.add_css_class("power-panel")
            self.cooling_panel.set_visible(False)
            self.cooling_panel.append(label("Cooling", "section-title"))
            self.cooling_status = label(style="muted")
            self.cooling_panel.append(self.cooling_status)
            self.cooling_info = label(style="muted")
            self.cooling_panel.append(self.cooling_info)
            profile_row = box(False, 8)
            self.cooling_choices = ()
            self.cooling_profile = Gtk.DropDown.new_from_strings([])
            self.cooling_profile.set_tooltip_text("Lenovo thermal profile")
            self.cooling_profile.connect("notify::selected", self.cooling_selection)
            profile_row.append(self.cooling_profile)
            self.cooling_apply = Gtk.Button(label="Apply profile", sensitive=False)
            self.cooling_apply.connect("clicked", self.apply_cooling_profile)
            profile_row.append(self.cooling_apply)
            self.cooling_profile_row = profile_row
            self.cooling_panel.append(profile_row)
            fan_row = box(False, 8)
            self.full_fans = Gtk.Button(label="Full speed", sensitive=False,
                                        tooltip_text="Set supported fans to their firmware-reported maxima")
            self.full_fans.connect("clicked", self.change_cooling, core.set_fans_full_speed, True)
            fan_row.append(self.full_fans)
            self.auto_fans = Gtk.Button(label="Automatic fans", sensitive=False,
                                        tooltip_text="Return supported fans to firmware control")
            self.auto_fans.connect("clicked", self.change_cooling, core.set_fans_full_speed, False)
            fan_row.append(self.auto_fans)
            self.cooling_panel.append(fan_row)
            self.cooling_feedback = label(style="muted")
            self.cooling_feedback.set_visible(False)
            self.cooling_feedback.set_selectable(True)
            self.cooling_panel.append(self.cooling_feedback)
            self.cooling = core.Cooling()
            return self.cooling_panel

        def selected_cooling_profile(self):
            index = self.cooling_profile.get_selected()
            return self.cooling_choices[index] if index < len(self.cooling_choices) else None

        def cooling_selection(self, *_args):
            chosen = self.selected_cooling_profile()
            self.cooling_apply.set_sensitive(bool(chosen and chosen != self.cooling.profile
                                                  and self.power_task is None))

        def apply_cooling_profile(self, button):
            profile = self.selected_cooling_profile()
            if profile in self.cooling_choices:
                self.change_cooling(button, core.set_cooling_profile, profile)

        def show_cooling(self, cooling):
            old_profile = self.cooling.profile
            self.cooling = cooling
            self.cooling_panel.set_visible(bool(cooling.choices or cooling.speeds or cooling.targets))
            self.cooling_profile_row.set_visible(bool(cooling.choices))
            if self.cooling_choices != cooling.choices:
                self.cooling_choices = cooling.choices
                names = [core.COOLING_PROFILES[item] for item in self.cooling_choices]
                self.cooling_profile.set_model(Gtk.StringList.new(names))
            if cooling.profile != old_profile and cooling.profile in self.cooling_choices:
                self.cooling_profile.set_selected(self.cooling_choices.index(cooling.profile))
            self.cooling_selection()
            rpm = "  ·  ".join(f"Fan {name.removeprefix('fan')} {speed:,} RPM" for name, speed in cooling.speeds)
            self.cooling_status.set_text(rpm or "Fan RPM readings unavailable")
            if not cooling.targets:
                info = "Full-speed fan control is unavailable in the Lenovo driver on this system."
            elif cooling.profile != "custom":
                info = "Apply the Custom profile to set the supported fans to full speed."
            elif all(fan.current == fan.maximum for fan in cooling.targets):
                info = "Full speed requested. Compare the live RPM with the fans’ maximum targets."
            else:
                info = "Full speed uses the maximum RPM targets reported by Lenovo firmware."
            if cooling.profile:
                info = f"{core.COOLING_PROFILES.get(cooling.profile, cooling.profile)} profile. {info}"
            self.cooling_info.set_text(info)
            idle = self.power_task is None
            self.full_fans.set_sensitive(idle and cooling.profile == "custom"
                                         and any(fan.current != fan.maximum for fan in cooling.targets))
            self.auto_fans.set_sensitive(idle and any(fan.current != 0 for fan in cooling.targets))

        def add_cards(self, gpus):
            for role in gpus:
                if role not in self.cards:
                    card = Card(role)
                    self.cards[role] = card
                    self.gpu_tiles.append(card)

        def change_power(self, _button, operation, *arguments):
            self.change_hardware(self.power_feedback, "Arc power policy", operation, *arguments)

        def change_cooling(self, _button, operation, *arguments):
            self.change_hardware(self.cooling_feedback, "Cooling setting", operation, *arguments)

        def change_hardware(self, feedback, name, operation, *arguments):
            if self.power_task is not None:
                return
            for button in (self.sleep_button, self.wake_button, self.persist_button,
                           self.cooling_apply, self.full_fans, self.auto_fans):
                button.set_sensitive(False)
            feedback.set_text("Waiting for administrator authorization…")
            feedback.set_visible(True)
            self.power_task = self.power_executor.submit(operation, *arguments)
            self.power_task.add_done_callback(lambda future: GLib.idle_add(self.power_done, future, feedback, name))

        def power_done(self, future, feedback, name):
            self.power_task = None
            try:
                future.result()
            except (OSError, ValueError) as error:
                feedback.set_text(f"{name} could not be updated: {error}")
            else:
                feedback.set_text(f"{name} updated.")
            self.task = None
            self.tick()
            return GLib.SOURCE_REMOVE

        def tick(self):
            if self.task is None or self.task.done():
                self.task = self.executor.submit(self.collect)
                self.task.add_done_callback(lambda future: GLib.idle_add(self.show_samples, future))
            return GLib.SOURCE_CONTINUE

        def collect(self):
            gpus = core.discover()
            return gpus, self.monitor.sample(gpus), core.cooling_status()

        def show_samples(self, future):
            if future is not self.task:
                return GLib.SOURCE_REMOVE
            try:
                self.gpus, samples, cooling = future.result()
            except OSError as error:
                self.monitor_status.set_text(f"GPU sampling failed: {error}")
                return GLib.SOURCE_REMOVE
            self.add_cards(self.gpus)
            self.no_gpu.set_visible(not self.gpus)
            self.mode_choice.set_sensitive("arc" in self.gpus)
            self.update_mode_text()
            for role, card in self.cards.items():
                card.get_parent().set_visible(role in self.gpus)
                if role in self.gpus:
                    card.update(self.gpus[role], samples[role])
            saved_mode = core.gpu_mode()
            if saved_mode != self.gpu_mode:
                self.show_mode(saved_mode)
            arc = samples.get("arc")
            arc_sleep = core.is_supported_arc(self.gpus.get("arc"))
            self.sleep_button.set_visible(arc_sleep)
            self.wake_button.set_visible(arc_sleep)
            self.persist_button.set_visible(arc_sleep)
            if not arc_sleep:
                message = "The Fedora driver manages runtime power for this adapter."
            elif arc and arc.policy == "on":
                message = "Fedora is keeping the Arc awake. Enable Arc sleep to allow it to suspend when idle."
            elif arc and arc.policy == "auto":
                if arc.state == "Suspended":
                    message = "The Arc is asleep. Fedora will wake it when a workload needs it."
                else:
                    message = "Arc sleep is enabled. Workloads or displays using it can keep it awake."
            else:
                message = "Arc runtime power controls are unavailable."
            boot_policy = core.arc_boot_policy() if arc_sleep else None
            if boot_policy == "auto":
                message += " Sleep is enabled at boot."
            elif boot_policy == "on":
                message += " The Arc stays awake at boot."
            self.monitor_status.set_text(message)
            policy = arc.policy if arc_sleep and arc and self.power_task is None else None
            self.sleep_button.set_sensitive(policy == "on")
            self.wake_button.set_sensitive(policy == "auto")
            self.persist_button.set_sensitive(policy in core.ARC_POLICIES and policy != boot_policy)
            self.show_hardware(samples, cooling)
            self.show_cooling(cooling)
            return GLib.SOURCE_REMOVE

        def launch_page(self):
            content = box(spacing=10)
            margins(content, 22)
            content.append(label("App launcher", "hero"))
            content.append(label("Set a per-app preference for Hybrid mode. Menu shortcuts follow the selected mode.",
                                 "muted"))
            tools = box(False)
            self.search = Gtk.SearchEntry(hexpand=True, placeholder_text="Find an installed app")
            self.search.connect("search-changed", self.filter_apps)
            tools.append(self.search)
            refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reload installed apps")
            refresh.connect("clicked", lambda _button: self.refresh_apps())
            tools.append(refresh)
            content.append(tools)
            self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
            self.listbox.add_css_class("listbox")
            self.listbox.add_css_class("boxed-list")
            empty = label("No matching launchers", "muted")
            margins(empty, 12)
            self.listbox.set_placeholder(empty)
            self.listbox.set_filter_func(self.include_row)
            self.listbox.connect("row-selected", self.select_app)
            self.listbox.connect("row-activated", lambda _list, row: self.launch(row))
            listing = scroll(self.listbox)
            listing.set_vexpand(True)
            content.append(listing)
            actions = box(False)
            self.choice = Gtk.DropDown.new_from_strings(["Automatic", "Primary GPU", "High-performance GPU"])
            self.choice.set_tooltip_text("GPU preference for the selected app in Hybrid mode")
            self.choice.connect("notify::selected", self.change_route)
            actions.append(self.choice)
            self.launch_button = Gtk.Button(label="Launch", hexpand=True, halign=Gtk.Align.END)
            self.launch_button.add_css_class("suggested-action")
            self.launch_button.connect("clicked", lambda _button: self.launch(self.listbox.get_selected_row()))
            actions.append(self.launch_button)
            content.append(actions)
            extra = box(False)
            self.shortcut = Gtk.Button(label="Add menu shortcut")
            self.shortcut.connect("clicked", self.toggle_shortcut)
            extra.append(self.shortcut)
            steam = Gtk.Button(label="Copy Steam launch option")
            steam.connect("clicked", self.copy_steam)
            extra.append(steam)
            content.append(extra)
            self.feedback = label("Select an app to choose its GPU.", "muted")
            self.feedback.set_selectable(True)
            content.append(self.feedback)
            return content

        def refresh_apps(self):
            selected = self.listbox.get_selected_row()
            previous = selected.app.get_id() if selected else None
            while (row := self.listbox.get_row_at_index(0)) is not None:
                self.listbox.remove(row)
            for app in core.app_entries():
                try:
                    core.migrate_shortcut(app)
                except (OSError, GLib.Error, ValueError) as error:
                    print(f"Could not update {app.get_id()} shortcut: {error}", file=sys.stderr)
                row = Gtk.ListBoxRow()
                row.app = app
                row.search_text = f"{app.get_display_name()} {app.get_id()}".casefold()
                line = box(False, 10)
                icon = app.get_icon()
                image = Gtk.Image.new_from_gicon(icon) if icon else Gtk.Image.new_from_icon_name("application-x-executable")
                line.append(image)
                name = label(app.get_display_name())
                name.set_hexpand(True)
                line.append(name)
                row.route = label()
                line.append(row.route)
                row.set_child(line)
                self.show_route(row)
                self.listbox.append(row)
                if row.app.get_id() == previous:
                    self.listbox.select_row(row)
            self.select_app(self.listbox, self.listbox.get_selected_row())

        def filter_apps(self, _entry):
            self.listbox.invalidate_filter()
            row = self.listbox.get_selected_row()
            if row and not self.include_row(row):
                self.listbox.unselect_row(row)

        def include_row(self, row):
            return self.search.get_text().casefold().strip() in row.search_text

        def get_role(self, app):
            return core.profile_role(app.get_id(), core.smart_role(app), self.gpu_mode, self.app_routes)

        def show_route(self, row):
            if core.steam_link(row.app):
                row.route.set_text("Steam launch option")

                return
            role = self.get_role(row.app)
            row.route.set_text("Performance" if role == "arc" and "arc" in self.gpus else "Primary")
            row.route.add_css_class("status")

        def select_app(self, _list, row):
            steam_managed = row and core.steam_link(row.app)
            enabled = bool(row and not steam_managed)
            self.choice.set_sensitive(enabled and self.gpu_mode == "hybrid" and "arc" in self.gpus)
            self.launch_button.set_sensitive(enabled)
            self.shortcut.set_sensitive(enabled)
            self.shortcut.set_label("Remove menu shortcut" if enabled and core.owned(core.shortcut_path(row.app))
                                    else "Add menu shortcut")
            self.syncing_selection = True
            role = self.app_routes.get(row.app.get_id()) if row else None
            self.choice.set_selected({None: 0, "uhd": 1, "arc": 2}[role])
            self.syncing_selection = False
            if steam_managed:
                self.feedback.set_text("Paste the copied option into this game's Steam launch options.")
            elif row:
                self.feedback.set_text("Fully quit an app before relaunching it on another GPU.")
            else:
                self.feedback.set_text("Select an app to choose its GPU.")

        def change_route(self, _widget, _spec):
            row = self.listbox.get_selected_row()
            if row is None or self.syncing_selection or self.gpu_mode != "hybrid":
                return
            new_routes = self.app_routes.copy()
            role = (None, "uhd", "arc")[self.choice.get_selected()]
            if role:
                new_routes[row.app.get_id()] = role
            else:
                new_routes.pop(row.app.get_id(), None)
            try:
                core.write_atomic(core.config_file(), json.dumps(new_routes, indent=2) + "\n")
            except OSError as error:
                self.select_app(self.listbox, row)
                self.feedback.set_text(f"Could not save the GPU preference: {error}")
                return
            self.app_routes = new_routes
            self.show_route(row)
            self.feedback.set_text("GPU preference saved for the next launch.")

        def launch(self, row):
            if row is None or core.steam_link(row.app):
                return
            role = core.profile_role(row.app.get_id(), core.smart_role(row.app))
            gpus = core.discover()
            gpu = core.select_gpu(gpus, role)
            if not gpu and gpus:
                self.feedback.set_text("The selected GPU is unavailable.")
                return
            try:
                entry = core.GioUnix.DesktopAppInfo.new_from_keyfile(core.routed_entry(row.app))
                if not entry or not entry.launch([], Gdk.Display.get_default().get_app_launch_context()):
                    raise ValueError("The desktop launcher rejected the command.")
            except (OSError, GLib.Error, ValueError) as error:
                self.feedback.set_text(f"Could not launch {row.app.get_display_name()}: {error}")
                return
            target = gpu.name if gpu else "the system default GPU"
            self.feedback.set_text(f"Opening {row.app.get_display_name()} on {target}.")

        def toggle_shortcut(self, _button):
            row = self.listbox.get_selected_row()
            if row is None or core.steam_link(row.app):
                return
            try:
                if core.owned(core.shortcut_path(row.app)):
                    core.remove_shortcut(row.app)
                    self.select_app(self.listbox, row)
                    self.feedback.set_text("GPU shortcut removed.")
                else:
                    core.save_shortcut(row.app)
                    self.select_app(self.listbox, row)
                    self.feedback.set_text("GPU shortcut added to your desktop application menu.")
            except (OSError, GLib.Error, ValueError) as error:
                self.feedback.set_text(f"Could not change the menu shortcut: {error}")

        def copy_steam(self, _button):
            role = "uhd" if self.gpu_mode == "integrated" else "arc"
            gpu = core.select_gpu(core.discover(), role)
            if gpu:
                self.window.get_clipboard().set(core.steam_option(gpu))
                self.feedback.set_text(f"Copied the {gpu.name} option. Paste it in Steam under Properties → Launch Options.")
            else:
                self.feedback.set_text("The selected GPU is unavailable.")

    return App().run([])


def main():
    parser = argparse.ArgumentParser(description="Monitor GPUs and route app launches.")
    parser.add_argument("--version", action="version", version=f"Arc Switch {core.VERSION}")
    commands = parser.add_subparsers(dest="mode")
    commands.add_parser("probe", help="Print a hardware and telemetry snapshot.")
    commands.add_parser("install-menu", help="Add Arc Switch to your desktop application menu.")
    commands.add_parser("remove-menu", help="Remove Arc Switch and its generated menu shortcuts.")
    modes = commands.add_parser("mode", help="Show or set the Arc Switch launch mode.")
    modes.add_argument("value", nargs="?", choices=tuple(core.MODE_LABELS))
    sleep = commands.add_parser("enable-sleep", help="Allow the Arc to sleep when idle.")
    sleep.add_argument("--persist", action="store_true", help="Also apply this policy at boot.")
    wake = commands.add_parser("reenable-arc", help="Wake the Arc and keep it awake.")
    wake.add_argument("--persist", action="store_true", help="Also apply this policy at boot.")
    profile = commands.add_parser("profile", help=argparse.SUPPRESS)
    profile.add_argument("app_id")
    profile.add_argument("automatic", choices=("uhd", "arc"))
    profile.add_argument("command", nargs=argparse.REMAINDER)
    run = commands.add_parser("run", help="Launch a command on the specified GPU.")
    run.add_argument("gpu", choices=("uhd", "arc"))
    run.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.mode == "probe":
            gpus = core.discover()
            monitor = core.Monitor()
            monitor.sample(gpus)
            time.sleep(0.4)
            samples = monitor.sample(gpus)
            print(json.dumps({role: {"name": gpu.name, "pci": gpu.pci, "driver": gpu.driver,
                                     "mesa_selector": gpu.prime, **asdict(samples[role])}
                              for role, gpu in gpus.items()}, indent=2))
        elif args.mode == "install-menu":
            print(core.install_menu())
        elif args.mode == "remove-menu":
            for path in core.app_dir().glob(f"{core.APP_ID}*.desktop"):
                if core.owned(path) and not path.is_symlink():
                    path.unlink()
        elif args.mode == "mode":
            if args.value:
                core.persist_mode(args.value)
            print(core.gpu_mode())
        elif args.mode in ("enable-sleep", "reenable-arc"):
            sleeping_allowed = args.mode == "enable-sleep"
            core.set_arc_power("auto" if sleeping_allowed else "on", graphical=False)
            if args.persist:
                core.save_arc_power_policy(graphical=False)
            print("Arc runtime sleep is enabled." if sleeping_allowed else "Fedora will keep the Arc awake.")
        elif args.mode in ("run", "profile"):
            command = args.command
            if command[:1] == ["--"]:
                command = command[1:]
            if not command:
                parser.error("run requires a command")
            role = args.gpu if args.mode == "run" else core.profile_role(args.app_id, args.automatic)
            core.run_on_gpu(role, command)
        else:
            return gui()
    except (OSError, GLib.Error, ValueError) as error:
        print(f"Arc Switch: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
