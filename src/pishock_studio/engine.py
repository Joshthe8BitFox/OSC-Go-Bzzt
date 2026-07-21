from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from .models import Mapping, Settings


class MappingEngine:
    def __init__(self, settings: Settings, send: Callable[[list[str], str, float, float], None], log: Callable[[str], None] | None = None):
        self.settings, self.send = settings, send
        self.log = log or (lambda _text: None)
        self.armed = False
        self._last_sent: dict[int, float] = {}
        self._last_log: dict[int, float] = {}
        self._previous: dict[str, Any] = {}
        self._active: set[int] = set()
        self._last_intensity: dict[int, float] = {}

    def process(self, address: str, value: Any) -> None:
        previous = self._previous.get(address, False)
        self._previous[address] = value
        if not self.armed:
            now = time.monotonic()
            for mapping in self.settings.mappings:
                if mapping.enabled and mapping.osc_address == address:
                    key = id(mapping)
                    if now - self._last_log.get(key, 0) >= 1.0:
                        self.log(f"Mapping ignored (output disarmed): {mapping.label} value={value!r}")
                        self._last_log[key] = now
            return
        now = time.monotonic()
        for mapping in self.settings.mappings:
            if not mapping.enabled or mapping.osc_address != address:
                continue
            key = id(mapping)
            intensity = min(max(0, mapping.intensity), self.settings.global_max_intensity)
            elapsed = now - self._last_sent.get(key, 0)

            if mapping.mode == "binary":
                is_on, was_on = bool(value), bool(previous)
                if is_on == was_on:
                    continue
                self.log(f"Mapping trigger: {mapping.label} binary {'ON' if is_on else 'OFF'} (value={value!r})")
                if is_on:
                    self.send([mapping.target], mapping.action, intensity, self.settings.global_max_duration)
                    self._active.add(key)
                else:
                    self.send([mapping.target], mapping.action, 0, 0)
                    self._active.discard(key)
                self._last_sent[key] = now

            elif mapping.mode == "pulse":
                if not bool(value) or bool(previous):
                    continue
                self.log(f"Mapping trigger: {mapping.label} pulse rising edge (value={value!r})")
                if elapsed < max(0.05, mapping.cooldown):
                    self.log(f"Mapping result: {mapping.label} suppressed by {mapping.cooldown:g}s pulse timeout")
                    continue
                duration = min(max(0.05, mapping.duration), self.settings.global_max_duration)
                self.send([mapping.target], mapping.action, intensity, duration)
                self._last_sent[key] = now

            elif mapping.mode == "proximity" and isinstance(value, (int, float)):
                span = mapping.input_max - mapping.input_min
                ratio = 0 if span <= 0 else (float(value) - mapping.input_min) / span
                # PiShock output is intentionally quantized to 5% steps. OSC
                # is still sampled at 20 Hz, so response remains immediate
                # without filling the serial queue with tiny changes.
                raw_intensity = intensity * min(1.0, max(0.0, ratio))
                scaled = min(float(intensity), round(raw_intensity / 5.0) * 5.0)
                if scaled <= 0:
                    # OFF must bypass rate limiting so a sustained operation is
                    # stopped immediately when contact/proximity ends.
                    if key in self._active:
                        self.log(f"Mapping trigger: {mapping.label} proximity OFF (value={value!r})")
                        self.send([mapping.target], mapping.action, 0, 0)
                        self._active.discard(key)
                        self._last_intensity.pop(key, None)
                        self._last_sent[key] = now
                    continue
                if elapsed < max(0.02, mapping.update_interval):
                    continue
                if self._last_intensity.get(key) == scaled:
                    continue
                self.log(f"Mapping trigger: {mapping.label} proximity={value!r} -> {scaled}%")
                self.send([mapping.target], mapping.action, scaled, self.settings.global_max_duration)
                self._active.add(key)
                self._last_intensity[key] = scaled
                self._last_sent[key] = now

    def stop(self) -> None:
        self.armed = False
        self._last_sent.clear()
        self._last_log.clear()
        self._active.clear()
        self._last_intensity.clear()
