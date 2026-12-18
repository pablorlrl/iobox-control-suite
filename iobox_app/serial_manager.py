"""Thread-safe serial communication manager and Qt worker threads for Numato boards."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

import serial
from serial.tools.list_ports import comports
from PyQt6.QtCore import QThread, pyqtSignal

from .protocol import parse_response


def timestamped(msg: str) -> str:
    return f"{datetime.now():%Y.%m.%d %H:%M:%S} | {msg}"


@dataclass(frozen=True)
class PortInfo:
    device: str
    description: str

    @property
    def label(self) -> str:
        if self.description and self.description.lower() != "n/a":
            return f"{self.device} — {self.description}"
        return self.device


@dataclass
class CommandResult:
    port: str
    command: str
    response: str
    ok: bool
    error: Optional[str] = None


class SerialManager:
    """Manages thread-safe serial command execution across multiple COM ports."""

    def __init__(self, baudrate: int = 19200, timeout: float = 1.0):
        self.baudrate = baudrate
        self.timeout = timeout
        self._locks_guard = threading.Lock()
        self._port_locks: dict[str, threading.Lock] = {}

    def update_settings(self, baudrate: int, timeout: float) -> None:
        self.baudrate = baudrate
        self.timeout = timeout

    def _get_lock(self, port: str) -> threading.Lock:
        key = port.upper()
        with self._locks_guard:
            lock = self._port_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._port_locks[key] = lock
            return lock

    @staticmethod
    def list_ports() -> list[PortInfo]:
        ports = sorted(comports(), key=lambda p: p.device)
        return [PortInfo(device=p.device, description=p.description or "") for p in ports]

    def send_command(
        self,
        port: str,
        command: str,
        serial_factory: Callable[..., serial.Serial] = serial.Serial,
    ) -> CommandResult:
        """Send a single Numato command with per-port locking and prompt-terminated read."""
        lock = self._get_lock(port)
        with lock:
            try:
                with serial_factory(
                    port=port,
                    baudrate=self.baudrate,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=self.timeout,
                    write_timeout=self.timeout,
                ) as ser:
                    try:
                        ser.reset_input_buffer()
                    except Exception:
                        pass

                    payload = (command.strip() + "\r").encode("ascii")
                    ser.write(payload)
                    ser.flush()

                    # Numato terminates every response block with '>'
                    raw = ser.read_until(b">")
                    parsed = parse_response(raw, command)
                    return CommandResult(port=port, command=command, response=parsed, ok=True)
            except Exception as exc:
                return CommandResult(
                    port=port,
                    command=command,
                    response="",
                    ok=False,
                    error=str(exc),
                )


class SerialWorker(QThread):
    """Executes a single command asynchronously via SerialManager."""

    log_signal = pyqtSignal(str)
    result_signal = pyqtSignal(object)  # emits CommandResult

    def __init__(self, manager: SerialManager, port_name: str, command: str, source: str = "Manual"):
        super().__init__()
        self.manager = manager
        self.port_name = port_name
        self.command = command
        self.source = source

    def run(self):
        self.log_signal.emit(
            timestamped(f"[{self.source}] Executing: `{self.command}` on {self.port_name}")
        )
        result = self.manager.send_command(self.port_name, self.command)
        if result.ok:
            self.log_signal.emit(
                timestamped(f"[{self.source}] Response ({self.port_name}): {result.response}")
            )
        else:
            self.log_signal.emit(
                timestamped(f"[{self.source}] Error ({self.port_name}): {result.error}")
            )
        self.result_signal.emit(result)


class AutomationWorker(QThread):
    """Executes a sequence of timed actions asynchronously via SerialManager."""

    log_signal = pyqtSignal(str)
    step_signal = pyqtSignal(int)  # current step index
    finished_signal = pyqtSignal(bool)  # True if cancelled, False if completed normally

    def __init__(self, manager: SerialManager, actions: list[dict], loop: bool = False):
        super().__init__()
        self.manager = manager
        # Snapshot list so UI edits cannot mutate a running sequence
        self.actions = [dict(a) for a in actions]
        self.loop = loop
        self._running = True
        self._cancelled = False

    def run(self):
        cycle = 0
        while self._running:
            cycle += 1
            if self.loop:
                self.log_signal.emit(timestamped(f"[Automation] --- Cycle {cycle} ---"))

            for idx, action in enumerate(self.actions):
                if not self._running:
                    break

                self.step_signal.emit(idx)
                port = action["port"]
                cmd = action["command"]
                delay = float(action.get("delay", 0))

                self.log_signal.emit(timestamped(f"[Automation] Executing: `{cmd}` on {port}"))
                result = self.manager.send_command(port, cmd)
                if result.ok:
                    self.log_signal.emit(
                        timestamped(f"[Automation] Response ({port}): {result.response}")
                    )
                else:
                    self.log_signal.emit(
                        timestamped(f"[Automation] Error ({port}): {result.error}")
                    )

                # Responsive sleep in 100ms increments
                steps = int(round(delay * 10))
                for _ in range(steps):
                    if not self._running:
                        break
                    time.sleep(0.1)

            if not self.loop:
                break

        self.finished_signal.emit(self._cancelled)

    def stop(self):
        self._running = False
        self._cancelled = True
