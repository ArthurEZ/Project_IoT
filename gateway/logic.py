"""Pure decision logic for the gateway: no hardware, no MQTT, no clock reads."""
import math
from dataclasses import dataclass, replace
from typing import Literal


@dataclass(frozen=True)
class Config:
    full_pct: float = 85
    relock_seconds: float = 30
    vision_timeout: float = 20
    tilt_alarm_deg: float = 15
    accel_alarm_g: float = 0.35


@dataclass(frozen=True)
class Idle:
    pass


@dataclass(frozen=True)
class AwaitingVision:
    since: float


@dataclass(frozen=True)
class Unlocked:
    since: float
    lid_opened: bool


State = Idle | AwaitingVision | Unlocked


@dataclass(frozen=True)
class Machine:
    state: State = Idle()
    fill_pct: float = 0
    slot_present: bool = False
    alarm: bool = False


@dataclass(frozen=True)
class Slot:
    present: bool


@dataclass(frozen=True)
class Fill:
    pct: float


@dataclass(frozen=True)
class Lid:
    open: bool


@dataclass(frozen=True)
class Motion:
    alarm: bool


@dataclass(frozen=True)
class Vision:
    match: bool


@dataclass(frozen=True)
class Tick:
    pass


Input = Slot | Fill | Lid | Motion | Vision | Tick


@dataclass(frozen=True)
class Capture:
    pass


@dataclass(frozen=True)
class Command:
    name: Literal["lock", "unlock"]


@dataclass(frozen=True)
class Event:
    name: Literal[
        "unlocked", "locked", "denied_no_match", "denied_full", "theft_alarm", "vision_timeout"
    ]


Action = Capture | Command | Event


def step(m: Machine, event: Input, now: float, cfg: Config) -> tuple[Machine, list[Action]]:
    """Feed one input; return the next machine and the actions to execute."""
    state = m.state
    match event:
        case Fill(pct):
            return replace(m, fill_pct=pct), []
        case Motion(alarm):
            rising = alarm and not m.alarm
            return replace(m, alarm=alarm), [Event("theft_alarm")] if rising else []
        case Slot(present):
            rising = present and not m.slot_present
            if rising and isinstance(state, Idle):
                return replace(m, slot_present=present, state=AwaitingVision(now)), [Capture()]
            return replace(m, slot_present=present), []
        case Vision(match=matched) if isinstance(state, AwaitingVision):
            if not matched:
                return replace(m, state=Idle()), [Event("denied_no_match")]
            if m.fill_pct >= cfg.full_pct:
                return replace(m, state=Idle()), [Event("denied_full")]
            return (
                replace(m, state=Unlocked(now, lid_opened=False)),
                [Command("unlock"), Event("unlocked")],
            )
        case Lid(open=lid_open) if isinstance(state, Unlocked):
            if lid_open:
                return replace(m, state=replace(state, lid_opened=True)), []
            if state.lid_opened:
                return replace(m, state=Idle()), [Command("lock"), Event("locked")]
        case Tick():
            if isinstance(state, AwaitingVision) and now - state.since >= cfg.vision_timeout:
                return replace(m, state=Idle()), [Event("vision_timeout")]
            if (
                isinstance(state, Unlocked)
                and not state.lid_opened
                and now - state.since >= cfg.relock_seconds
            ):
                return replace(m, state=Idle()), [Command("lock"), Event("locked")]
    return m, []


Vec = tuple[float, float, float]


def _norm(v: Vec) -> float:
    return math.sqrt(sum(c * c for c in v))


def tilt_deg(accel: Vec, baseline: Vec) -> float:
    na, nb = _norm(accel), _norm(baseline)
    if na == 0 or nb == 0:
        return 0.0
    cos = sum(a * b for a, b in zip(accel, baseline)) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


def is_alarm(accel: Vec, baseline: Vec, cfg: Config) -> bool:
    return (
        tilt_deg(accel, baseline) > cfg.tilt_alarm_deg
        or abs(_norm(accel) - 1.0) > cfg.accel_alarm_g
    )
