"""Time-based relay/GPIO scheduler with active-window sync and overnight support."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any, Optional

from .protocol import normalize_channel


DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def parse_hms(value: str) -> time:
    parts = [int(p) for p in value.strip().split(":")]
    if len(parts) == 2:
        return time(parts[0], parts[1], 0)
    if len(parts) == 3:
        return time(parts[0], parts[1], parts[2])
    raise ValueError(f"Invalid time string '{value}'. Expected HH:MM or HH:MM:SS.")


@dataclass
class ScheduleRule:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str = ""
    port: str = ""
    target_type: str = "relay"  # "relay" or "gpio"
    channel: str = "0"
    on_time: str = "08:00:00"
    off_time: str = "18:00:00"
    days: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])  # 0=Mon..6=Sun
    enabled: bool = True
    sync_in_window: bool = True

    def normalized_channel(self) -> str:
        return normalize_channel(self.channel)

    def on_command(self) -> str:
        ch = self.normalized_channel()
        return f"relay on {ch}" if self.target_type == "relay" else f"gpio set {ch}"

    def off_command(self) -> str:
        ch = self.normalized_channel()
        return f"relay off {ch}" if self.target_type == "relay" else f"gpio clear {ch}"

    def days_label(self) -> str:
        unique = sorted(set(self.days))
        if unique == [0, 1, 2, 3, 4, 5, 6]:
            return "Every day"
        if unique == [0, 1, 2, 3, 4]:
            return "Weekdays"
        if unique == [5, 6]:
            return "Weekends"
        return ", ".join(DAY_NAMES[d] for d in unique if 0 <= d <= 6)

    def is_in_active_window(self, now: datetime) -> bool:
        """Return True if `now` falls inside [on_time, off_time) on an active day.

        Supports both daytime windows (08:00 -> 18:00) and overnight windows
        crossing midnight (e.g. 22:00 -> 06:00).
        """
        if not self.enabled or not self.days:
            return False

        t_on = parse_hms(self.on_time)
        t_off = parse_hms(self.off_time)
        t_now = now.time().replace(microsecond=0)
        today = now.weekday()

        if t_on == t_off:
            return False

        if t_on < t_off:
            # Standard same-day window
            return today in self.days and (t_on <= t_now < t_off)
        else:
            # Overnight window: starts on day D at t_on, ends on day (D+1) at t_off
            yesterday = (today - 1) % 7
            return (today in self.days and t_now >= t_on) or (
                yesterday in self.days and t_now < t_off
            )

    def next_transition_label(self, now: datetime) -> str:
        """Compute human-readable next ON or OFF transition time."""
        if not self.enabled or not self.days:
            return "Disabled"

        t_on = parse_hms(self.on_time)
        t_off = parse_hms(self.off_time)
        if t_on == t_off:
            return "Invalid window"

        active = self.is_in_active_window(now)
        target_action = "OFF" if active else "ON"
        target_t = t_off if active else t_on

        base_date = now.date()
        for offset in range(0, 8):
            candidate_date = base_date + timedelta(days=offset)
            candidate_dt = datetime.combine(candidate_date, target_t)
            if candidate_dt <= now:
                continue

            if not active:
                # Next ON occurs on a scheduled day
                if candidate_date.weekday() in self.days:
                    return f"{target_action} {candidate_dt:%a %H:%M:%S}"
            else:
                # Next OFF: for overnight window, OFF belongs to previous day's start
                if t_on < t_off:
                    if candidate_date.weekday() in self.days:
                        return f"{target_action} {candidate_dt:%a %H:%M:%S}"
                else:
                    prev_day = (candidate_date.weekday() - 1) % 7
                    if prev_day in self.days:
                        return f"{target_action} {candidate_dt:%a %H:%M:%S}"

        return "—"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "port": self.port,
            "target_type": self.target_type,
            "channel": self.channel,
            "on_time": self.on_time,
            "off_time": self.off_time,
            "days": sorted(set(int(d) for d in self.days)),
            "enabled": bool(self.enabled),
            "sync_in_window": bool(self.sync_in_window),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScheduleRule":
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:8]),
            name=str(data.get("name", "")),
            port=str(data.get("port", "")),
            target_type=str(data.get("target_type", "relay")),
            channel=str(data.get("channel", "0")),
            on_time=str(data.get("on_time", "08:00:00")),
            off_time=str(data.get("off_time", "18:00:00")),
            days=[int(d) for d in data.get("days", [0, 1, 2, 3, 4, 5, 6])],
            enabled=bool(data.get("enabled", True)),
            sync_in_window=bool(data.get("sync_in_window", True)),
        )


@dataclass
class ScheduledAction:
    rule: ScheduleRule
    port: str
    command: str
    reason: str  # "Window Sync (ON)", "Scheduled ON", "Scheduled OFF"


class SchedulerEngine:
    """Evaluates ScheduleRules on a 1s tick and emits edge & sync actions without duplicates."""

    def __init__(self, rules: Optional[list[ScheduleRule]] = None, global_sync_on_startup: bool = True):
        self.rules: list[ScheduleRule] = list(rules) if rules else []
        self.global_sync_on_startup = global_sync_on_startup
        # Tracks whether each rule id has been evaluated and its last known active state
        self._rule_active_state: dict[str, bool] = {}
        self.last_action_text: dict[str, str] = {}

    def reset_rule_state(self, rule_id: str) -> None:
        """Force re-evaluation (and sync if inside window) on the next tick."""
        self._rule_active_state.pop(rule_id, None)

    def remove_rule(self, rule_id: str) -> None:
        self.rules = [r for r in self.rules if r.id != rule_id]
        self._rule_active_state.pop(rule_id, None)
        self.last_action_text.pop(rule_id, None)

    def is_rule_active(self, rule_id: str) -> bool:
        return self._rule_active_state.get(rule_id, False)

    def tick(self, now: Optional[datetime] = None) -> list[ScheduledAction]:
        """Evaluate all rules at `now` and return any commands that should be dispatched."""
        if now is None:
            now = datetime.now()

        actions: list[ScheduledAction] = []
        active_ids = {r.id for r in self.rules}
        # Clean up stale state entries
        for rid in list(self._rule_active_state.keys()):
            if rid not in active_ids:
                self._rule_active_state.pop(rid, None)

        for rule in self.rules:
            if not rule.enabled or not rule.port:
                self._rule_active_state.pop(rule.id, None)
                continue

            in_window = rule.is_in_active_window(now)
            prev_state = self._rule_active_state.get(rule.id)

            if prev_state is None:
                # First observation (startup, newly added, or re-enabled)
                self._rule_active_state[rule.id] = in_window
                if in_window and self.global_sync_on_startup and rule.sync_in_window:
                    cmd = rule.on_command()
                    actions.append(
                        ScheduledAction(
                            rule=rule,
                            port=rule.port,
                            command=cmd,
                            reason="Window Sync (ON)",
                        )
                    )
                    self.last_action_text[rule.id] = f"Sync ON @ {now:%H:%M:%S}"
            elif in_window != prev_state:
                # Edge transition
                self._rule_active_state[rule.id] = in_window
                if in_window:
                    cmd = rule.on_command()
                    actions.append(
                        ScheduledAction(
                            rule=rule,
                            port=rule.port,
                            command=cmd,
                            reason="Scheduled ON",
                        )
                    )
                    self.last_action_text[rule.id] = f"ON @ {now:%H:%M:%S}"
                else:
                    cmd = rule.off_command()
                    actions.append(
                        ScheduledAction(
                            rule=rule,
                            port=rule.port,
                            command=cmd,
                            reason="Scheduled OFF",
                        )
                    )
                    self.last_action_text[rule.id] = f"OFF @ {now:%H:%M:%S}"

        return actions
