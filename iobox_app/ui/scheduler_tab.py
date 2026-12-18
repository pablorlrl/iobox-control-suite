"""Time Scheduler tab: schedule COMx relay/GPIO ON and OFF times with active-window sync."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from PyQt6.QtCore import Qt, QTime, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigManager
from ..protocol import normalize_channel
from ..scheduler import DAY_NAMES, ScheduleRule, SchedulerEngine
from ..serial_manager import CommandResult, PortInfo, timestamped


class SchedulerTab(QWidget):
    """Tab 3: Time-of-day scheduler (ON at HH:MM:SS, OFF at HH:MM:SS) with startup window sync."""

    def __init__(
        self,
        config: ConfigManager,
        dispatch_command: Callable[[str, str, str, Callable[[CommandResult], None] | None], None],
        log_callback: Callable[[str], None],
    ):
        super().__init__()
        self.config = config
        self.dispatch_command = dispatch_command
        self.log_callback = log_callback
        self._editing_rule_id: str | None = None

        saved_rules = [ScheduleRule.from_dict(r) for r in self.config.data.get("schedules", [])]
        self.engine = SchedulerEngine(
            rules=saved_rules,
            global_sync_on_startup=self.config.sync_on_startup,
        )

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # -------- Top: Rule Editor --------
        editor_group = QGroupBox("Schedule Rule (COMx Relay / GPIO ON → OFF Window)")
        editor_layout = QVBoxLayout(editor_group)

        row1 = QHBoxLayout()
        self.form_left = QFormLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g. Lab Lights / Pump A")

        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)

        self.target_label = QLabel("Target:")
        self.target_combo = QComboBox()
        self.target_combo.addItems(["relay", "gpio"])

        self.channel_input = QLineEdit("0")
        self.channel_input.setPlaceholderText("0-9, A-V, or 00-63")

        self.form_left.addRow("Rule Name:", self.name_input)
        self.form_left.addRow("COM Port:", self.port_combo)
        self.form_left.addRow(self.target_label, self.target_combo)
        self.form_left.addRow("Channel:", self.channel_input)

        form_right = QFormLayout()
        self.on_time_edit = QTimeEdit(QTime(8, 0, 0))
        self.on_time_edit.setDisplayFormat("HH:mm:ss")

        self.off_time_edit = QTimeEdit(QTime(18, 0, 0))
        self.off_time_edit.setDisplayFormat("HH:mm:ss")

        days_row = QHBoxLayout()
        self.day_checks: list[QCheckBox] = []
        for day_name in DAY_NAMES:
            cb = QCheckBox(day_name)
            cb.setChecked(True)
            self.day_checks.append(cb)
            days_row.addWidget(cb)

        presets_row = QHBoxLayout()
        all_btn = QPushButton("All")
        all_btn.clicked.connect(lambda: self._set_days([0, 1, 2, 3, 4, 5, 6]))
        wd_btn = QPushButton("Weekdays")
        wd_btn.clicked.connect(lambda: self._set_days([0, 1, 2, 3, 4]))
        we_btn = QPushButton("Weekends")
        we_btn.clicked.connect(lambda: self._set_days([5, 6]))
        presets_row.addWidget(all_btn)
        presets_row.addWidget(wd_btn)
        presets_row.addWidget(we_btn)
        presets_row.addStretch(1)

        flags_row = QHBoxLayout()
        self.sync_checkbox = QCheckBox("Sync ON if started inside active window")
        self.sync_checkbox.setChecked(True)
        self.enabled_checkbox = QCheckBox("Enabled")
        self.enabled_checkbox.setChecked(True)
        flags_row.addWidget(self.sync_checkbox)
        flags_row.addWidget(self.enabled_checkbox)
        flags_row.addStretch(1)

        form_right.addRow("ON Time:", self.on_time_edit)
        form_right.addRow("OFF Time:", self.off_time_edit)
        form_right.addRow("Days:", days_row)
        form_right.addRow("", presets_row)
        form_right.addRow("Options:", flags_row)

        row1.addLayout(self.form_left, 2)
        row1.addLayout(form_right, 3)
        editor_layout.addLayout(row1)

        action_row = QHBoxLayout()
        self.save_rule_btn = QPushButton("Add Schedule")
        self.save_rule_btn.setProperty("accent", "primary")
        self.save_rule_btn.clicked.connect(self.save_rule)

        self.cancel_edit_btn = QPushButton("Cancel Edit")
        self.cancel_edit_btn.setVisible(False)
        self.cancel_edit_btn.clicked.connect(self.cancel_edit)

        self.sync_now_btn = QPushButton("Sync Active Windows Now")
        self.sync_now_btn.setProperty("accent", "success")
        self.sync_now_btn.clicked.connect(self.force_sync_now)

        self.clock_label = QLabel("")
        self.clock_label.setStyleSheet("font-weight: 600; color: #8b95a8;")

        action_row.addWidget(self.save_rule_btn)
        action_row.addWidget(self.cancel_edit_btn)
        action_row.addWidget(self.sync_now_btn)
        action_row.addStretch(1)
        action_row.addWidget(self.clock_label)
        editor_layout.addLayout(action_row)

        root.addWidget(editor_group)

        # -------- Bottom: Schedules Table --------
        table_group = QGroupBox("Configured Schedules")
        table_layout = QVBoxLayout(table_group)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "On", "Name", "Port", "Target", "Window (ON → OFF)", "Days",
            "State", "Next Event", "Last Action"
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellDoubleClicked.connect(lambda row, _: self.load_rule_for_edit(row))
        table_layout.addWidget(self.table)

        tbl_btns = QHBoxLayout()
        edit_btn = QPushButton("Edit Selected")
        edit_btn.clicked.connect(self._edit_selected)
        toggle_btn = QPushButton("Toggle Enabled")
        toggle_btn.clicked.connect(self._toggle_selected)
        delete_btn = QPushButton("Delete Selected")
        delete_btn.setProperty("accent", "danger")
        delete_btn.clicked.connect(self._delete_selected)

        tbl_btns.addWidget(edit_btn)
        tbl_btns.addWidget(toggle_btn)
        tbl_btns.addWidget(delete_btn)
        tbl_btns.addStretch(1)
        table_layout.addLayout(tbl_btns)

        root.addWidget(table_group, 1)

        self._refresh_table()

        # 1-second evaluation timer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(1000)
        # Perform initial startup evaluation shortly after UI mounts
        QTimer.singleShot(500, self._on_tick)

    def apply_settings(self) -> None:
        self.engine.global_sync_on_startup = self.config.sync_on_startup

    def set_advanced_mode(self, is_advanced: bool) -> None:
        self.target_label.setVisible(is_advanced)
        self.target_combo.setVisible(is_advanced)
        if not is_advanced:
            self.target_combo.setCurrentText("relay")

    def selected_port(self) -> str:
        idx = self.port_combo.currentIndex()
        if idx >= 0 and self.port_combo.itemText(idx) == self.port_combo.currentText():
            data = self.port_combo.itemData(idx)
            if data:
                return str(data)
        return self.port_combo.currentText().strip()

    def update_ports(self, ports: list[PortInfo]) -> None:
        current_text = self.port_combo.currentText()
        current_port = self.selected_port()
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        for p in ports:
            alias = self.config.get_port_alias(p.device)
            label = f"{p.device} — {alias}" if alias else p.label
            self.port_combo.addItem(label, p.device)
        idx = self.port_combo.findData(current_port)
        if idx >= 0:
            self.port_combo.setCurrentIndex(idx)
        elif current_text:
            self.port_combo.setEditText(current_text)
        self.port_combo.blockSignals(False)

    def _set_days(self, indices: list[int]) -> None:
        selected = set(indices)
        for i, cb in enumerate(self.day_checks):
            cb.setChecked(i in selected)

    def _selected_days(self) -> list[int]:
        return [i for i, cb in enumerate(self.day_checks) if cb.isChecked()]

    def _persist_rules(self) -> None:
        self.config.data["schedules"] = [r.to_dict() for r in self.engine.rules]
        self.config.save()

    def save_rule(self) -> None:
        port = self.selected_port()
        if not port:
            QMessageBox.warning(self, "Missing Port", "Select or type a COM port (e.g. COM3).")
            return
        try:
            channel = normalize_channel(self.channel_input.text())
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Channel", str(exc))
            return

        on_str = self.on_time_edit.time().toString("HH:mm:ss")
        off_str = self.off_time_edit.time().toString("HH:mm:ss")
        if on_str == off_str:
            QMessageBox.warning(self, "Invalid Window", "ON time and OFF time must be different.")
            return

        days = self._selected_days()
        if not days:
            QMessageBox.warning(self, "No Days Selected", "Select at least one day of the week.")
            return

        name = self.name_input.text().strip() or f"{port} {self.target_combo.currentText()} {channel}"
        target_type = self.target_combo.currentText()

        if self._editing_rule_id:
            for rule in self.engine.rules:
                if rule.id == self._editing_rule_id:
                    rule.name = name
                    rule.port = port
                    rule.target_type = target_type
                    rule.channel = channel
                    rule.on_time = on_str
                    rule.off_time = off_str
                    rule.days = days
                    rule.enabled = self.enabled_checkbox.isChecked()
                    rule.sync_in_window = self.sync_checkbox.isChecked()
                    self.engine.reset_rule_state(rule.id)
                    break
            self.cancel_edit()
        else:
            rule = ScheduleRule(
                name=name,
                port=port,
                target_type=target_type,
                channel=channel,
                on_time=on_str,
                off_time=off_str,
                days=days,
                enabled=self.enabled_checkbox.isChecked(),
                sync_in_window=self.sync_checkbox.isChecked(),
            )
            self.engine.rules.append(rule)

        self._persist_rules()
        self._on_tick()
        self._refresh_table()

    def load_rule_for_edit(self, row: int) -> None:
        if not (0 <= row < len(self.engine.rules)):
            return
        rule = self.engine.rules[row]
        self._editing_rule_id = rule.id
        self.name_input.setText(rule.name)
        idx = self.port_combo.findData(rule.port)
        if idx >= 0:
            self.port_combo.setCurrentIndex(idx)
        else:
            self.port_combo.setEditText(rule.port)
        self.target_combo.setCurrentText(rule.target_type)
        self.channel_input.setText(rule.channel)
        self.on_time_edit.setTime(QTime.fromString(rule.on_time, "HH:mm:ss"))
        self.off_time_edit.setTime(QTime.fromString(rule.off_time, "HH:mm:ss"))
        self._set_days(rule.days)
        self.sync_checkbox.setChecked(rule.sync_in_window)
        self.enabled_checkbox.setChecked(rule.enabled)
        self.save_rule_btn.setText("Update Schedule")
        self.cancel_edit_btn.setVisible(True)

    def cancel_edit(self) -> None:
        self._editing_rule_id = None
        self.save_rule_btn.setText("Add Schedule")
        self.cancel_edit_btn.setVisible(False)
        self.name_input.clear()

    def _edit_selected(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            self.load_rule_for_edit(row)

    def _toggle_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.engine.rules):
            rule = self.engine.rules[row]
            rule.enabled = not rule.enabled
            self.engine.reset_rule_state(rule.id)
            self._persist_rules()
            self._on_tick()
            self._refresh_table()

    def _delete_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.engine.rules):
            rule = self.engine.rules[row]
            if self._editing_rule_id == rule.id:
                self.cancel_edit()
            self.engine.remove_rule(rule.id)
            self._persist_rules()
            self._refresh_table()

    def force_sync_now(self) -> None:
        """Reset all rules' cached states so any rule currently inside an active window syncs ON."""
        for rule in self.engine.rules:
            self.engine.reset_rule_state(rule.id)
        self.log_callback(timestamped("[Scheduler] Evaluating all rules for active-window sync..."))
        self._on_tick()

    def _on_tick(self) -> None:
        now = datetime.now()
        self.clock_label.setText(f"Clock: {now:%a %Y-%m-%d %H:%M:%S}")

        actions = self.engine.tick(now)
        for act in actions:
            self.log_callback(
                timestamped(
                    f"[Scheduler] {act.reason} — '{act.rule.name}' -> `{act.command}` on {act.port}"
                )
            )
            self.dispatch_command(act.port, act.command, "Scheduler", None)

        self._refresh_table(now)

    def _refresh_table(self, now: datetime | None = None) -> None:
        if now is None:
            now = datetime.now()

        selected_row = self.table.currentRow()
        self.table.setRowCount(len(self.engine.rules))

        for row, rule in enumerate(self.engine.rules):
            enabled_item = QTableWidgetItem("✓" if rule.enabled else "—")
            enabled_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            alias = self.config.get_port_alias(rule.port)
            port_display = f"{rule.port} ({alias})" if alias else rule.port
            target_display = f"{rule.target_type} {rule.channel}"
            window_display = f"{rule.on_time} → {rule.off_time}"

            if not rule.enabled:
                state_str = "DISABLED"
            elif rule.is_in_active_window(now):
                state_str = "ACTIVE (ON)"
            else:
                state_str = "ARMED"

            next_evt = rule.next_transition_label(now)
            last_act = self.engine.last_action_text.get(rule.id, "—")

            values = [
                enabled_item,
                QTableWidgetItem(rule.name),
                QTableWidgetItem(port_display),
                QTableWidgetItem(target_display),
                QTableWidgetItem(window_display),
                QTableWidgetItem(rule.days_label()),
                QTableWidgetItem(state_str),
                QTableWidgetItem(next_evt),
                QTableWidgetItem(last_act),
            ]
            for col, item in enumerate(values):
                self.table.setItem(row, col, item)

        if 0 <= selected_row < self.table.rowCount():
            self.table.selectRow(selected_row)
