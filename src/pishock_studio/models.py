from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Action = Literal["shock", "vibrate", "beep"]
Mode = Literal["binary", "proximity", "pulse"]


@dataclass(slots=True)
class Mapping:
    osc_address: str = "/avatar/parameters/TouchZone"
    label: str = "Touch zone"
    mode: Mode = "binary"
    action: Action = "vibrate"
    target: str = "All shockers"
    intensity: int = 20
    duration: float = 0.5
    input_min: float = 0.0
    input_max: float = 1.0
    update_interval: float = 0.05
    cooldown: float = 0.25
    enabled: bool = True

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Mapping":
        allowed = {key for key in cls.__dataclass_fields__}
        return cls(**{key: val for key, val in value.items() if key in allowed})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Settings:
    osc_host: str = "127.0.0.1"
    osc_port: int = 9001
    capture_mode: str = "oscquery"
    scan_interval: float = 4.0
    global_max_intensity: int = 100
    global_max_duration: float = 5.0
    mappings: list[Mapping] = field(default_factory=list)
