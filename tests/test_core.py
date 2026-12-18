"""Unit tests for Numato protocol, serial manager, scheduler, config, and UI smoke test."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from iobox_app.config import ConfigManager
from iobox_app.protocol import (
    build_command,
    decode_hex_bitmask,
    format_channel_token,
    parse_response,
)
from iobox_app.scheduler import ScheduleRule, SchedulerEngine
from iobox_app.serial_manager import SerialManager


class FakeSerial:
    """In-memory mock of pyserial.Serial mimicking Numato echo + payload + '>'."""

    def __init__(self, response_payload: bytes = b"on\r\n", **kwargs):
        self.kwargs = kwargs
        self.written = bytearray()
        self.response_payload = response_payload
        self.reset_called = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def reset_input_buffer(self):
        self.reset_called = True

    def write(self, data: bytes):
        self.written.extend(data)
        return len(data)

    def flush(self):
        pass

    def read_until(self, expected: bytes = b">"):
        # Numato echoes the sent command followed by payload and '>'
        cmd = bytes(self.written).rstrip(b"\r")
        return cmd + b"\r\n" + self.response_payload + expected


class TestNumatoProtocol(unittest.TestCase):
    def test_no_arg_commands(self):
        self.assertEqual(build_command("ver"), "ver")
        self.assertEqual(build_command("reset"), "reset")
        self.assertEqual(build_command("id get", id_str="IGNORED1"), "id get")
        self.assertEqual(build_command("relay readall", io="3"), "relay readall")
        self.assertEqual(build_command("gpio readall", io="3"), "gpio readall")

    def test_id_set_validation(self):
        self.assertEqual(build_command("id set", id_str="PUMP0001"), "id set PUMP0001")
        with self.assertRaises(ValueError):
            build_command("id set", id_str="SHORT")
        with self.assertRaises(ValueError):
            build_command("id set", id_str="123456789")

    def test_channel_commands_all_models(self):
        self.assertEqual(build_command("relay on", io="0"), "relay on 0")
        self.assertEqual(build_command("relay off", io="f"), "relay off F")
        self.assertEqual(build_command("relay read", io="v"), "relay read V")
        self.assertEqual(build_command("gpio set", io="63"), "gpio set 63")
        self.assertEqual(build_command("adc read", io="005"), "adc read 005")
        with self.assertRaises(ValueError):
            build_command("relay on", io="")

    def test_hex_commands_lowercase_and_padding(self):
        self.assertEqual(build_command("relay writeall", hex_val="0xFF", channel_count=8), "relay writeall ff")
        self.assertEqual(build_command("relay writeall", hex_val="F", channel_count=16), "relay writeall 000f")
        self.assertEqual(build_command("gpio iomask", hex_val="A5", channel_count=32), "gpio iomask 000000a5")
        self.assertEqual(build_command("gpio iodir", hex_val="00ff", channel_count=0), "gpio iodir 00ff")
        with self.assertRaises(ValueError):
            # Too wide for 8-ch board (max 2 hex chars)
            build_command("relay writeall", hex_val="fff", channel_count=8)

    def test_format_channel_token(self):
        self.assertEqual(format_channel_token(0, 8), "0")
        self.assertEqual(format_channel_token(10, 16), "A")
        self.assertEqual(format_channel_token(31, 32), "V")
        self.assertEqual(format_channel_token(5, 64), "05")
        self.assertEqual(format_channel_token(63, 64), "63")

    def test_parse_response_strips_echo_and_prompt(self):
        raw = b"relay read 0\r\n\ron\r\n>"
        self.assertEqual(parse_response(raw, "relay read 0"), "on")

        raw_ok = b"relay on 0\r\n>"
        self.assertEqual(parse_response(raw_ok, "relay on 0"), "(OK)")

        raw_ver = b"ver\r\n00000008\r\n>"
        self.assertEqual(parse_response(raw_ver, "ver"), "00000008")

    def test_decode_hex_bitmask(self):
        states = decode_hex_bitmask("05", channel_count=8)
        self.assertEqual(states, [True, False, True, False, False, False, False, False])
        self.assertIsNone(decode_hex_bitmask("(OK)"))


class TestSerialManager(unittest.TestCase):
    def test_send_command_uses_cr_and_parses_response(self):
        mgr = SerialManager(baudrate=19200, timeout=1.0)
        created = []

        def factory(**kwargs):
            s = FakeSerial(response_payload=b"off\r\n", **kwargs)
            created.append(s)
            return s

        res = mgr.send_command("COM3", "relay read 0", serial_factory=factory)
        self.assertTrue(res.ok)
        self.assertEqual(res.response, "off")
        self.assertEqual(bytes(created[0].written), b"relay read 0\r")
        self.assertTrue(created[0].reset_called)


class TestSchedulerEngine(unittest.TestCase):
    def test_daytime_window_startup_sync_and_transitions(self):
        rule = ScheduleRule(
            name="Pump",
            port="COM3",
            target_type="relay",
            channel="0",
            on_time="08:00:00",
            off_time="18:00:00",
            days=[0, 1, 2, 3, 4],  # Mon-Fri
            enabled=True,
            sync_in_window=True,
        )
        engine = SchedulerEngine([rule], global_sync_on_startup=True)

        # Startup inside window (Mon 10:00) -> must sync ON immediately
        mon_10 = datetime(2026, 12, 21, 10, 0, 0)  # Monday
        actions = engine.tick(mon_10)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].command, "relay on 0")
        self.assertEqual(actions[0].reason, "Window Sync (ON)")

        # Next tick inside window -> no duplicate command
        self.assertEqual(engine.tick(datetime(2026, 12, 21, 10, 0, 1)), [])

        # Crossing OFF boundary -> Scheduled OFF
        actions = engine.tick(datetime(2026, 12, 21, 18, 0, 0))
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].command, "relay off 0")
        self.assertEqual(actions[0].reason, "Scheduled OFF")

        # Next morning at 08:00 -> Scheduled ON
        actions = engine.tick(datetime(2026, 12, 22, 8, 0, 0))
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].command, "relay on 0")
        self.assertEqual(actions[0].reason, "Scheduled ON")

    def test_overnight_window(self):
        rule = ScheduleRule(
            name="Night Light",
            port="COM4",
            target_type="relay",
            channel="A",
            on_time="22:00:00",
            off_time="06:00:00",
            days=[0],  # Monday night only -> ends Tuesday 06:00
            enabled=True,
            sync_in_window=True,
        )
        # Monday 23:00 -> active
        self.assertTrue(rule.is_in_active_window(datetime(2026, 12, 21, 23, 0, 0)))
        # Tuesday 03:00 -> still active from Monday's window
        self.assertTrue(rule.is_in_active_window(datetime(2026, 12, 22, 3, 0, 0)))
        # Tuesday 06:00 -> inactive
        self.assertFalse(rule.is_in_active_window(datetime(2026, 12, 22, 6, 0, 0)))
        # Tuesday 23:00 -> inactive (Tuesday not in days)
        self.assertFalse(rule.is_in_active_window(datetime(2026, 12, 22, 23, 0, 0)))


class TestConfigManager(unittest.TestCase):
    def test_save_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "test_config.json"
            cfg = ConfigManager(cfg_path)
            cfg.theme = "light"
            cfg.baudrate = 115200
            cfg.set_board_profile("COM5", "Main Rack", 16, "RACK0001")
            cfg.save()

            reloaded = ConfigManager(cfg_path)
            self.assertEqual(reloaded.theme, "light")
            self.assertEqual(reloaded.baudrate, 115200)
            self.assertEqual(reloaded.get_channel_count("COM5"), 16)
            self.assertEqual(reloaded.get_port_alias("COM5"), "Main Rack")


class TestUISmoke(unittest.TestCase):
    def test_main_window_mounts_offscreen(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication
        from iobox_app.ui.main_window import IoBoxMainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(Path(tmp) / "ui_cfg.json")
            win = IoBoxMainWindow(app, config=cfg)
            self.assertEqual(win.tabs.count(), 4)
            # Defaults to Basic mode
            self.assertEqual(cfg.ui_mode, "basic")
            self.assertFalse(win.tabs.isTabVisible(win.automation_tab_idx))
            self.assertTrue(win.log_panel.isHidden())
            self.assertTrue(win.manual_tab.advanced_panel.isHidden())
            self.assertFalse(win.manual_tab.quick_group.isHidden())

            # Toggle to Advanced mode
            win.mode_toggle_btn.setChecked(True)
            self.assertEqual(cfg.ui_mode, "advanced")
            self.assertTrue(win.tabs.isTabVisible(win.automation_tab_idx))
            self.assertFalse(win.log_panel.isHidden())
            self.assertFalse(win.manual_tab.advanced_panel.isHidden())
            self.assertTrue(win.manual_tab.quick_group.isHidden())

            # Switch back to Basic mode
            win.mode_toggle_btn.setChecked(False)
            self.assertEqual(cfg.ui_mode, "basic")
            self.assertFalse(win.tabs.isTabVisible(win.automation_tab_idx))
            self.assertTrue(win.log_panel.isHidden())

            # Switch all themes live (dark, light, nord, system)
            for theme in ("light", "nord", "system", "dark"):
                cfg.theme = theme
                win._on_settings_changed()
            win.close()


if __name__ == "__main__":
    unittest.main()
