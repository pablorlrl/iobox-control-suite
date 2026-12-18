"""Sequence Automation tab: step-by-step timed command runner with loop and JSON save/load."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigManager
from ..protocol import COMMAND_SPECS, OPERATIONS, build_command
from ..serial_manager import AutomationWorker, PortInfo, SerialManager, timestamped


class SequenceAutomationTab(QWidget):
    """Tab 2: Build, reorder, save/load, and execute sequential timed automations."""

    def __init__(
        self,
        config: ConfigManager,
        serial_manager: SerialManager,
        log_callback: Callable[[str], None],
    ):
        super().__init__()
        self.config = config
        self.serial_manager = serial_manager
        self.log_callback = log_callback
        self.actions: list[dict] = []
        self.worker: AutomationWorker | None = None

        root = QHBoxLayout(self)
        root.setSpacing(12)

        # -------- Left: Add Step Form --------
        builder_group = QGroupBox("Add Sequence Step")
        form = QFormLayout(builder_group)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)

        self.op_combo = QComboBox()
        self.op_combo.addItems(OPERATIONS)
        self.op_combo.currentTextChanged.connect(self._on_op_changed)

        self.arg_input = QLineEdit()
        self.arg_input.setPlaceholderText("Channel, 8-char ID, or hex bitmask")

        self.delay_input = QDoubleSpinBox()
        self.delay_input.setRange(0.0, 86400.0)
        self.delay_input.setDecimals(1)
        self.delay_input.setSingleStep(0.5)
        self.delay_input.setSuffix(" s")
        self.delay_input.setValue(1.0)

        form.addRow("Serial Port:", self.port_combo)
        form.addRow("Operation:", self.op_combo)
        form.addRow("Argument:", self.arg_input)
        form.addRow("Delay After:", self.delay_input)

        self.add_btn = QPushButton("Add Step to Sequence")
        self.add_btn.setProperty("accent", "primary")
        self.add_btn.clicked.connect(self.add_step)

        left_col = QVBoxLayout()
        left_col.addWidget(builder_group)
        left_col.addWidget(self.add_btn)
        left_col.addStretch(1)

        # -------- Right: Sequence List & Controls --------
        seq_group = QGroupBox("Action Sequence")
        seq_layout = QVBoxLayout(seq_group)

        self.list_widget = QListWidget()
        seq_layout.addWidget(self.list_widget)

        edit_row = QHBoxLayout()
        self.up_btn = QPushButton("Move Up")
        self.up_btn.clicked.connect(self.move_up)
        self.down_btn = QPushButton("Move Down")
        self.down_btn.clicked.connect(self.move_down)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.clicked.connect(self.remove_selected)
        self.clear_btn = QPushButton("Clear All")
        self.clear_btn.clicked.connect(self.clear_all)
        edit_row.addWidget(self.up_btn)
        edit_row.addWidget(self.down_btn)
        edit_row.addWidget(self.remove_btn)
        edit_row.addWidget(self.clear_btn)
        seq_layout.addLayout(edit_row)

        file_row = QHBoxLayout()
        self.save_btn = QPushButton("Save JSON...")
        self.save_btn.clicked.connect(self.save_sequence)
        self.load_btn = QPushButton("Load JSON...")
        self.load_btn.clicked.connect(self.load_sequence)
        file_row.addWidget(self.save_btn)
        file_row.addWidget(self.load_btn)
        file_row.addStretch(1)
        self.loop_checkbox = QCheckBox("Loop continuously")
        file_row.addWidget(self.loop_checkbox)
        seq_layout.addLayout(file_row)

        run_row = QHBoxLayout()
        self.start_btn = QPushButton("Start Sequence")
        self.start_btn.setProperty("accent", "success")
        self.start_btn.clicked.connect(self.start_sequence)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setProperty("accent", "danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_sequence)

        self.status_label = QLabel("Idle")
        self.status_label.setStyleSheet("color: #8b95a8;")
        run_row.addWidget(self.start_btn)
        run_row.addWidget(self.stop_btn)
        run_row.addStretch(1)
        run_row.addWidget(self.status_label)
        seq_layout.addLayout(run_row)

        root.addLayout(left_col, 2)
        root.addWidget(seq_group, 3)

        self._on_op_changed(self.op_combo.currentText())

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

    def _on_op_changed(self, op: str) -> None:
        spec = COMMAND_SPECS.get(op)
        arg_type = spec.arg_type if spec else "none"
        self.arg_input.setEnabled(arg_type != "none")
        if arg_type == "channel":
            self.arg_input.setPlaceholderText("Channel (0-9, A-V, or 00-63)")
        elif arg_type == "id":
            self.arg_input.setPlaceholderText("Exact 8 ASCII characters")
        elif arg_type == "hex":
            self.arg_input.setPlaceholderText("Lowercase hex bitmask (e.g. ff)")
        else:
            self.arg_input.setPlaceholderText("No argument required")

    def add_step(self) -> None:
        port = self.selected_port()
        if not port:
            QMessageBox.warning(self, "Missing Port", "Select or enter a COM port.")
            return

        op = self.op_combo.currentText()
        arg = self.arg_input.text()
        ch_count = self.config.get_channel_count(port)
        try:
            cmd = build_command(
                op=op,
                io=arg,
                id_str=arg,
                hex_val=arg,
                channel_count=ch_count,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Step", str(exc))
            return

        action = {"port": port, "command": cmd, "delay": round(self.delay_input.value(), 2)}
        self.actions.append(action)
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        self.list_widget.clear()
        for idx, act in enumerate(self.actions, start=1):
            text = f"{idx}. [{act['port']}] {act['command']}   (wait {act['delay']}s)"
            self.list_widget.addItem(QListWidgetItem(text))

    def move_up(self) -> None:
        row = self.list_widget.currentRow()
        if row > 0:
            self.actions[row - 1], self.actions[row] = self.actions[row], self.actions[row - 1]
            self._rebuild_list()
            self.list_widget.setCurrentRow(row - 1)

    def move_down(self) -> None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self.actions) - 1:
            self.actions[row + 1], self.actions[row] = self.actions[row], self.actions[row + 1]
            self._rebuild_list()
            self.list_widget.setCurrentRow(row + 1)

    def remove_selected(self) -> None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self.actions):
            self.actions.pop(row)
            self._rebuild_list()

    def clear_all(self) -> None:
        self.actions.clear()
        self._rebuild_list()

    def save_sequence(self) -> None:
        if not self.actions:
            QMessageBox.information(self, "Empty Sequence", "Add at least one step before saving.")
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save Sequence", "sequence.json", "JSON Files (*.json)"
        )
        if file_path:
            Path(file_path).write_text(json.dumps(self.actions, indent=2), encoding="utf-8")
            self.log_callback(timestamped(f"[Automation] Saved sequence to {file_path}"))

    def load_sequence(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Load Sequence", "", "JSON Files (*.json)"
        )
        if not file_path:
            return
        try:
            loaded = json.loads(Path(file_path).read_text(encoding="utf-8"))
            if not isinstance(loaded, list):
                raise ValueError("JSON root must be a list of actions.")
            validated = [
                {
                    "port": str(item["port"]),
                    "command": str(item["command"]),
                    "delay": float(item.get("delay", 0)),
                }
                for item in loaded
            ]
            self.actions = validated
            self._rebuild_list()
            self.log_callback(timestamped(f"[Automation] Loaded {len(validated)} steps from {file_path}"))
        except Exception as exc:
            QMessageBox.warning(self, "Load Failed", f"Could not load sequence: {exc}")

    def start_sequence(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        if not self.actions:
            QMessageBox.warning(self, "Empty Sequence", "Add at least one step first.")
            return

        self.worker = AutomationWorker(
            self.serial_manager,
            self.actions,
            loop=self.loop_checkbox.isChecked(),
        )
        self.worker.log_signal.connect(self.log_callback)
        self.worker.step_signal.connect(self._on_step_active)
        self.worker.finished_signal.connect(self._on_finished)

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_label.setText("Running...")
        self.worker.start()

    def stop_sequence(self) -> None:
        if self.worker and self.worker.isRunning():
            self.status_label.setText("Stopping...")
            self.stop_btn.setEnabled(False)
            self.worker.stop()

    def shutdown(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(2000)

    def _on_step_active(self, idx: int) -> None:
        if 0 <= idx < self.list_widget.count():
            self.list_widget.setCurrentRow(idx)
            self.status_label.setText(f"Running step {idx + 1}/{len(self.actions)}")

    def _on_finished(self, cancelled: bool) -> None:
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.status_label.setText("Cancelled" if cancelled else "Finished")
        msg = "[Automation] Cancelled." if cancelled else "[Automation] Finished."
        self.log_callback(timestamped(msg))
