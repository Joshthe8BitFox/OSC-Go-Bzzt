from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

try:
    import serial
    import serial.tools.list_ports
except ImportError:  # lets parser/config tests run without hardware dependencies
    serial = None


@dataclass(slots=True)
class Shocker:
    id: str
    port: str
    name: str = ""


class HubManager:
    def __init__(self, on_change: Callable[[], None], log: Callable[[str], None]):
        self.on_change, self.log = on_change, log
        self.devices: dict[str, object] = {}
        self.shockers: dict[str, Shocker] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hub-io")
        self._generation = 0
        self._scanner: threading.Thread | None = None

    def start(self, interval: float = 4.0) -> None:
        self._scanner = threading.Thread(target=self._scan_loop, args=(interval,), daemon=True, name="hub-scan")
        self._scanner.start()

    def _scan_loop(self, interval: float) -> None:
        while not self._stop.is_set():
            self.scan_once()
            self._stop.wait(interval)

    def scan_once(self) -> None:
        if serial is None:
            self.log("pyserial is not installed")
            return
        known = set(self.devices)
        for info in serial.tools.list_ports.comports():
            if info.device not in known and self.is_candidate_port(info):
                self._probe(info.device)

    @staticmethod
    def is_candidate_port(info: object) -> bool:
        """Only probe hardware commonly used by PiShock hubs."""
        vid = getattr(info, "vid", None)
        pid = getattr(info, "pid", None)
        description = str(getattr(info, "description", "")).lower()
        hwid = str(getattr(info, "hwid", "")).lower()
        known_ids = {(0x1A86, 0x7523), (0x1A86, 0x5523)}
        return (vid, pid) in known_ids or "ch340" in description or "ch340" in hwid or "pishock" in description

    def _probe(self, port: str) -> None:
        handle = None
        try:
            handle = serial.Serial(port, 115200, timeout=0.5, write_timeout=0.5)
            handle.reset_input_buffer()
            handle.write(b'{"cmd":"info"}\n')
            handle.flush()
            time.sleep(0.55)
            response = handle.read_all().decode("utf-8", errors="ignore")
            marker = response.find("TERMINALINFO:")
            start, end = response.find("{", marker), response.rfind("}")
            if marker < 0 or start < 0 or end <= start:
                handle.close(); return
            payload = json.loads(response[start : end + 1])
            with self._lock:
                self.devices[port] = handle
                for item in payload.get("shockers", []):
                    sid = str(item.get("id"))
                    self.shockers[sid] = Shocker(sid, port, str(item.get("name", "")))
            self.log(f"PiShock Hub detected on {port}")
            self.on_change()
        except Exception as exc:
            if handle:
                try: handle.close()
                except Exception: pass
            self.log(f"Probe {port}: {exc}")

    def snapshot(self) -> tuple[list[str], list[Shocker]]:
        with self._lock:
            return sorted(self.devices), sorted(self.shockers.values(), key=lambda item: item.id)

    def send(self, targets: list[str], action: str, intensity: float, duration: float) -> None:
        with self._lock:
            generation = self._generation
        self._executor.submit(self._send_if_current, generation, targets, action, intensity, duration)

    def _send_if_current(self, generation: int, targets: list[str], action: str, intensity: float, duration: float) -> None:
        with self._lock:
            if generation != self._generation:
                return
        self._send_now(targets, action, intensity, duration)

    def _send_now(self, targets: list[str], action: str, intensity: float, duration: float) -> None:
        with self._lock:
            selected = list(self.shockers) if "All shockers" in targets else [x for x in targets if x in self.shockers]
            handles = list(self.devices.values())
        duration_ms = max(0, round(duration * 1000))
        for sid in selected:
            raw = json.dumps({"cmd": "operate", "value": {"id": sid, "op": action, "duration": duration_ms,
                              "intensity": 0 if action == "beep" else intensity}}).encode() + b"\n"
            for handle in handles:
                try:
                    handle.write(raw); handle.flush()
                    self.log(f"Command sent: {action} {intensity}% duration={duration:g}s ({duration_ms}ms) shocker={sid} port={handle.port}")
                except Exception as exc: self.log(f"Serial command failed: {exc}")

    def emergency_stop(self) -> None:
        with self._lock:
            self._generation += 1
            targets = list(self.shockers)
        for action in ("shock", "vibrate"):
            self.send(targets, action, 0, 0)

    def close(self) -> None:
        self._stop.set()
        self.emergency_stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
        with self._lock:
            for handle in self.devices.values():
                try: handle.close()
                except Exception: pass
            self.devices.clear()
