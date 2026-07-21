from __future__ import annotations

import queue
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING, Any

from . import config
from .engine import MappingEngine
from .models import Mapping

if TYPE_CHECKING:
    from .hub import HubManager
    from .osc import OSCListener


_MAPPABLE_OSC_MARKERS = (
    "socket", "touch", "touchzone", "touch_zone", "contact",
    "orifice", "hole", "penetr", "depth", "sps", "tps", "ogb",
)


def is_socket_or_touch_address(address: str) -> bool:
    """Recognize common socket/touch OSC naming used by VRChat avatars."""
    if not address.lower().startswith("/avatar/parameters/"):
        return False
    parameter = address.rsplit("/", 1)[-1].lower()
    full_parameter = address[len("/avatar/parameters/"):].lower()
    return any(marker in parameter or marker in full_parameter for marker in _MAPPABLE_OSC_MARKERS)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("OSC-Go-Bzzt")
        self.geometry("1180x720")
        self.minsize(900, 580)
        self.settings = config.load()
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=1024)
        self.osc_values: dict[str, Any] = {}
        self._osc_dirty: set[str] = set()
        self._hub_started = False
        self._log_lines = 0
        self.hub: HubManager | None = None
        self.engine = MappingEngine(self.settings, self._send, lambda text: self.emit("log", text))
        self.listener: OSCListener | None = None
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(20, self._drain)
        self.after(150, self.start_monitoring)

    def emit(self, kind: str, value: Any) -> None:
        try: self.events.put_nowait((kind, value))
        except queue.Full:
            if kind != "osc": return
            try: self.events.get_nowait(); self.events.put_nowait((kind, value))
            except queue.Empty: pass

    def _build(self) -> None:
        style = ttk.Style(self); style.theme_use("clam")
        style.configure("Danger.TButton", font=("Segoe UI", 13, "bold"), foreground="white", background="#b91c1c", padding=12)
        top = ttk.Frame(self, padding=10); top.pack(fill="x")
        ttk.Label(top, text="OSC-Go-Bzzt", font=("Segoe UI", 18, "bold")).pack(side="left")
        self.status = tk.StringVar(value="Starting…"); ttk.Label(top, textvariable=self.status).pack(side="left", padx=24)
        ttk.Button(top, text="EMERGENCY STOP", style="Danger.TButton", command=self.estop).pack(side="right")
        self.arm_text = tk.StringVar(value="ARM OUTPUT")
        ttk.Button(top, textvariable=self.arm_text, command=self.toggle_arm).pack(side="right", padx=10)
        self.monitor_text = tk.StringVar(value="START MONITORING")
        self.monitor_button = ttk.Button(top, textvariable=self.monitor_text, command=self.start_monitoring)
        self.monitor_button.pack(side="right")
        book = ttk.Notebook(self); book.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.live_tab = ttk.Frame(book); self.map_tab = ttk.Frame(book); self.device_tab = ttk.Frame(book); self.log_tab = ttk.Frame(book)
        for tab, title in ((self.live_tab,"Live OSC"),(self.map_tab,"Mappings"),(self.device_tab,"Devices"),(self.log_tab,"Diagnostics")): book.add(tab,text=title)
        self.live = ttk.Treeview(self.live_tab, columns=("value","updated"), show="tree headings")
        self.live.heading("#0", text="OSC address"); self.live.heading("value", text="Value"); self.live.heading("updated", text="Updated")
        self.live.column("#0", width=600); self.live.pack(fill="both", expand=True, padx=8, pady=8)
        self.maps = ttk.Treeview(self.map_tab, columns=("enabled","mode","action","target","power"), show="tree headings")
        for col, title in (("#0","OSC / label"),("enabled","Enabled"),("mode","Mode"),("action","Action"),("target","Shocker"),("power","Max")): self.maps.heading(col,text=title)
        self.maps.column("enabled", width=75, minwidth=75, stretch=False, anchor="center")
        self.maps.bind("<Button-1>", self._mapping_click)
        self.maps.bind("<space>", self._mapping_space)
        self.maps.pack(fill="both", expand=True, padx=8, pady=8)
        buttons=ttk.Frame(self.map_tab); buttons.pack(fill="x", padx=8, pady=8)
        ttk.Button(buttons,text="Add mapping",command=lambda:self.edit_mapping()).pack(side="left")
        ttk.Button(buttons,text="Edit",command=self.edit_selected).pack(side="left",padx=6)
        ttk.Button(buttons,text="Delete",command=self.delete_selected).pack(side="left")
        self.devices = ttk.Treeview(self.device_tab, columns=("kind","port","name"), show="headings")
        for col in ("kind","port","name"): self.devices.heading(col,text=col.title())
        self.devices.pack(fill="both",expand=True,padx=8,pady=8)
        ttk.Button(self.device_tab,text="Scan now",command=self._manual_scan).pack(anchor="w",padx=8,pady=8)
        self.log = tk.Text(self.log_tab, state="disabled", wrap="word", font=("Consolas",10)); self.log.pack(fill="both",expand=True,padx=8,pady=8)
        self._refresh_mappings()
        self.status.set("Starting driver-free OSCQuery discovery…")

    def start_monitoring(self) -> None:
        if self.listener is not None:
            return
        from .hub import HubManager
        from .osc import OSCListener

        self.hub = HubManager(lambda: self.emit("devices", None), lambda text: self.emit("log", text))
        self.listener = OSCListener(
            self.settings.osc_host,
            self.settings.osc_port,
            lambda address, value: self.emit("osc", (address, value)),
            lambda status: self.emit("status", status),
            self.settings.capture_mode,
        )
        self.monitor_text.set("MONITORING STARTED")
        self.monitor_button.configure(state="disabled")
        self.status.set("Starting passive OSC monitoring…")
        self._write_log("Driver-free OSCQuery monitoring started")
        self.listener.start()

    def _send(self, targets: list[str], action: str, intensity: float, duration: float) -> None:
        if self.hub is None:
            self.emit("log", "Mapping result: Hub monitoring is not running")
            return
        ports, shockers = self.hub.snapshot()
        selected = shockers if "All shockers" in targets else [s for s in shockers if s.id in targets]
        if not ports or not selected:
            self.emit("log", f"Mapping result: no target shocker is connected ({', '.join(targets)})")
            return
        self.emit("log", f"Mapping result: queued {action} {intensity}% for {duration:g}s -> {', '.join(s.id for s in selected)}")
        self.hub.send(targets, action, intensity, duration)

    def _drain(self) -> None:
        for _ in range(250):
            try: kind, value = self.events.get_nowait()
            except queue.Empty: break
            if kind == "osc":
                address, val = value
                if not self._hub_started:
                    self._start_hub_monitoring("VRChat OSC detected; Hub monitoring started")
                self.osc_values[address] = val; self._osc_dirty.add(address); self.engine.process(address,val)
            elif kind == "status": self.status.set(value); self._write_log(value)
            elif kind == "log": self._write_log(value)
            elif kind == "devices": self._refresh_devices()
        for address in list(self._osc_dirty):
            value=self.osc_values[address]; now=datetime.now().strftime("%H:%M:%S.%f")[:-3]
            if self.live.exists(address): self.live.item(address,values=(str(value),now))
            else: self.live.insert("","end",iid=address,text=address,values=(str(value),now))
        self._osc_dirty.clear(); self.after(20,self._drain)

    def _start_hub_monitoring(self, reason: str) -> None:
        if self._hub_started or self.hub is None:
            return
        self._hub_started = True
        self.hub.start(self.settings.scan_interval)
        self._write_log(reason)

    def _manual_scan(self) -> None:
        if self.hub is None:
            messagebox.showinfo("Safe idle", "Load into VRChat, then click START MONITORING before scanning.")
            return
        if not self._hub_started:
            self._start_hub_monitoring("Hub monitoring started manually")
        self.hub._executor.submit(self.hub.scan_once)

    def _write_log(self, text: str) -> None:
        self.log.configure(state="normal"); self.log.insert("end",f"{datetime.now():%H:%M:%S}  {text}\n")
        self._log_lines += 1
        if self._log_lines > 2000:
            self.log.delete("1.0", "201.0")
            self._log_lines -= 200
        self.log.see("end"); self.log.configure(state="disabled")

    def _refresh_devices(self) -> None:
        self.devices.delete(*self.devices.get_children()); ports, shockers=self.hub.snapshot()
        for port in ports: self.devices.insert("","end",values=("Hub",port,"Connected"))
        for shocker in shockers: self.devices.insert("","end",values=("Shocker",shocker.port,shocker.name or shocker.id))

    def _refresh_mappings(self) -> None:
        self.maps.delete(*self.maps.get_children())
        for i,m in enumerate(self.settings.mappings): self.maps.insert("","end",iid=str(i),text=f"{m.label}  —  {m.osc_address}",values=("☑" if m.enabled else "☐",m.mode,m.action,m.target,f"{m.intensity}%"))

    def _toggle_mapping(self, index: int) -> None:
        mapping = self.settings.mappings[index]
        mapping.enabled = not mapping.enabled
        try:
            config.save(self.settings)
        except OSError as exc:
            mapping.enabled = not mapping.enabled
            messagebox.showerror("Mapping not saved", str(exc), parent=self)
            return
        self._write_log(f"Mapping {'enabled' if mapping.enabled else 'disabled'}: {mapping.label}")
        self._refresh_mappings()
        self.maps.selection_set(str(index))

    def _mapping_click(self, event: tk.Event) -> None:
        if self.maps.identify_column(event.x) == "#1":
            row = self.maps.identify_row(event.y)
            if row:
                self.after_idle(lambda: self._toggle_mapping(int(row)))

    def _mapping_space(self, _event: tk.Event) -> str:
        selected = self.maps.selection()
        if selected:
            self._toggle_mapping(int(selected[0]))
        return "break"

    def edit_selected(self) -> None:
        selected=self.maps.selection()
        if selected: self.edit_mapping(int(selected[0]))

    def delete_selected(self) -> None:
        selected=self.maps.selection()
        if selected and messagebox.askyesno("Delete mapping","Delete the selected mapping?"):
            del self.settings.mappings[int(selected[0])]; config.save(self.settings); self._refresh_mappings()

    def edit_mapping(self, index: int | None = None) -> None:
        mapping = self.settings.mappings[index] if index is not None else Mapping()
        win=tk.Toplevel(self); win.title("Mapping"); win.transient(self); win.grab_set(); win.resizable(False,False)
        shockers=[s.id for s in self.hub.snapshot()[1]] if self.hub is not None else []
        osc_choices = sorted(address for address in self.osc_values if is_socket_or_touch_address(address))
        if index is not None and mapping.osc_address and mapping.osc_address not in osc_choices:
            osc_choices.insert(0, mapping.osc_address)

        vars: dict[str, tk.StringVar] = {
            "label": tk.StringVar(value=mapping.label),
            "osc_address": tk.StringVar(value=mapping.osc_address if index is not None else ""),
            "mode": tk.StringVar(value=mapping.mode),
            "action": tk.StringVar(value=mapping.action),
            "target": tk.StringVar(value=mapping.target),
            "intensity": tk.StringVar(value=str(mapping.intensity)),
            "duration": tk.StringVar(value=str(mapping.duration)),
            "input_min": tk.StringVar(value=str(mapping.input_min)),
            "input_max": tk.StringVar(value=str(mapping.input_max)),
            "update_interval": tk.StringVar(value=str(mapping.update_interval)),
            "cooldown": tk.StringVar(value=str(mapping.cooldown)),
        }

        common = ttk.Frame(win, padding=10); common.grid(row=0, column=0, sticky="nsew")
        common_fields = (
            ("Label", "label", None),
            ("OSC address", "osc_address", osc_choices),
            ("Type", "mode", ["binary", "proximity", "pulse"]),
            ("Action", "action", ["vibrate", "beep", "shock"]),
            ("Target shocker", "target", ["All shockers", *shockers]),
            ("Intensity (0-100)", "intensity", None),
        )
        for row, (label, key, choices) in enumerate(common_fields):
            ttk.Label(common, text=label).grid(row=row, column=0, sticky="w", pady=5)
            if choices is not None:
                width = 62 if key == "osc_address" else 28
                widget = ttk.Combobox(common, textvariable=vars[key], values=choices, state="readonly", width=width)
            else:
                widget = ttk.Entry(common, textvariable=vars[key], width=48)
            widget.grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=5)

        if not osc_choices:
            ttk.Label(
                common,
                text="No socket or touch-zone addresses detected yet. Keep VRChat running and interact with the avatar, then reopen this window.",
                foreground="#9a6700",
                wraplength=500,
            ).grid(row=len(common_fields), column=0, columnspan=2, sticky="w", pady=(4, 5))

        options = ttk.LabelFrame(win, text="Type settings", padding=10)
        options.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))

        def show_type_settings(*_: object) -> None:
            for child in options.winfo_children():
                child.destroy()
            mode = vars["mode"].get()
            if mode == "binary":
                ttk.Label(options, text="ON while the OSC value is true; OFF when it becomes false.").grid(row=0, column=0, sticky="w")
            elif mode == "proximity":
                ttk.Label(options, text="Input minimum").grid(row=0, column=0, sticky="w", pady=4)
                ttk.Entry(options, textvariable=vars["input_min"], width=18).grid(row=0, column=1, padx=(12, 0), pady=4)
                ttk.Label(options, text="Input maximum").grid(row=1, column=0, sticky="w", pady=4)
                ttk.Entry(options, textvariable=vars["input_max"], width=18).grid(row=1, column=1, padx=(12, 0), pady=4)
                ttk.Label(options, text="Update interval (seconds)").grid(row=2, column=0, sticky="w", pady=4)
                ttk.Entry(options, textvariable=vars["update_interval"], width=18).grid(row=2, column=1, padx=(12, 0), pady=4)
                ttk.Label(options, text="0.05 = 20 Hz updates. Output uses the nearest 5% step and stops at the minimum.").grid(row=3, column=0, columnspan=2, sticky="w", pady=(5, 0))
            else:
                ttk.Label(options, text="Pulse duration (seconds)").grid(row=0, column=0, sticky="w", pady=4)
                ttk.Entry(options, textvariable=vars["duration"], width=18).grid(row=0, column=1, padx=(12, 0), pady=4)
                ttk.Label(options, text="Timeout between pulses (seconds)").grid(row=1, column=0, sticky="w", pady=4)
                ttk.Entry(options, textvariable=vars["cooldown"], width=18).grid(row=1, column=1, padx=(12, 0), pady=4)

        vars["mode"].trace_add("write", show_type_settings)
        show_type_settings()

        def accept() -> None:
            try:
                updated=Mapping(label=vars["label"].get(),osc_address=vars["osc_address"].get().strip(),mode=vars["mode"].get(),action=vars["action"].get(),target=vars["target"].get(),intensity=int(vars["intensity"].get()),duration=float(vars["duration"].get()),input_min=float(vars["input_min"].get()),input_max=float(vars["input_max"].get()),update_interval=float(vars["update_interval"].get()),cooldown=float(vars["cooldown"].get()),enabled=mapping.enabled)
                if not updated.osc_address.startswith("/"): raise ValueError("OSC address must start with /")
                if not 0 <= updated.intensity <= 100: raise ValueError("Intensity must be between 0 and 100")
                if updated.mode == "proximity" and updated.input_max <= updated.input_min: raise ValueError("Proximity maximum must be greater than its minimum")
                if updated.mode == "proximity" and not 0.02 <= updated.update_interval <= 1.0: raise ValueError("Proximity update interval must be between 0.02 and 1 second")
                if updated.mode == "pulse" and updated.duration <= 0: raise ValueError("Pulse duration must be greater than zero")
                if updated.mode == "pulse" and updated.cooldown < 0: raise ValueError("Pulse timeout cannot be negative")
            except ValueError as exc: messagebox.showerror("Invalid mapping",str(exc),parent=win); return
            previous = None if index is None else self.settings.mappings[index]
            if index is None: self.settings.mappings.append(updated)
            else: self.settings.mappings[index]=updated
            try:
                config.save(self.settings)
            except OSError as exc:
                if index is None: self.settings.mappings.pop()
                elif previous is not None: self.settings.mappings[index] = previous
                messagebox.showerror("Mapping not saved", str(exc), parent=win)
                self._write_log(f"Mapping save failed: {exc}")
                return
            self._write_log(f"Mapping saved: {updated.label} [{updated.mode}] {updated.osc_address} -> {updated.target}")
            self._refresh_mappings(); win.destroy()
        controls = ttk.Frame(win, padding=(10, 4, 10, 10)); controls.grid(row=2, column=0, sticky="e")
        ttk.Button(controls,text="Cancel",command=win.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(controls,text="Save",command=accept).pack(side="left")

    def toggle_arm(self) -> None:
        if self.engine.armed:
            self.engine.stop()
            if self.hub is not None:
                self.hub.emergency_stop()
        else:
            self.engine.armed = True
        self.arm_text.set("DISARM OUTPUT" if self.engine.armed else "ARM OUTPUT")
        self.status.set("OUTPUT ARMED" if self.engine.armed else "Output disarmed")

    def estop(self) -> None:
        self.engine.stop(); self.arm_text.set("ARM OUTPUT"); self.status.set("EMERGENCY STOP — OUTPUT LATCHED OFF")
        if self.hub is not None:
            self.hub.emergency_stop()
        self._write_log("EMERGENCY STOP activated")

    def close(self) -> None:
        self.engine.stop()
        if self.listener is not None:
            self.listener.stop()
        if self.hub is not None:
            self.hub.close()
        self.destroy()


def main() -> None:
    App().mainloop()


if __name__ == "__main__": main()
