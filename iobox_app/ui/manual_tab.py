"""Manual Control tab: Basic relay controls + toggleable Advanced Numato command console."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigManager
from ..protocol import (
    COMMAND_SPECS,
    OPERATIONS,
    build_command,
    decode_hex_bitmask,
    expected_hex_width,
    format_channel_token,
    normalize_channel,
)
from ..serial_manager import CommandResult, PortInfo


class ManualControlTab(QWidget):
    """Tab 1: Basic relay switching + live grid, with toggleable Advanced command console."""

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
        self._relay_buttons: list[QPushButton] = []

        outer = QVBoxLayout(self)
        outer.setSpacing(10)

        # -------- Top Shared Port Bar --------
        port_bar = QHBoxLayout()
        port_lbl = QLabel("Device / COM Port:")
        port_lbl.setStyleSheet("font-weight: 600;")
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(260)
        self.port_combo.currentIndexChanged.connect(self._update_field_hints)

        self.readall_btn = QPushButton("Read All Relays")
        self.readall_btn.setProperty("accent", "primary")
        self.readall_btn.clicked.connect(self.read_all_relays)

        self.reset_btn = QPushButton("Reset All OFF")
        self.reset_btn.setProperty("accent", "danger")
        self.reset_btn.clicked.connect(self.reset_board)

        port_bar.addWidget(port_lbl)
        port_bar.addWidget(self.port_combo, 1)
        port_bar.addWidget(self.readall_btn)
        port_bar.addWidget(self.reset_btn)
        outer.addLayout(port_bar)

        # -------- Main Content Row --------
        content_row = QHBoxLayout()
        content_row.setSpacing(12)

        # -------- Left Column: Quick Basic Controls + Advanced Command Panel --------
        self.left_col = QVBoxLayout()

        # Basic Quick Relay Switch (shown in Basic mode)
        self.quick_group = QGroupBox("Quick Relay Control")
        quick_layout = QHBoxLayout(self.quick_group)
        quick_layout.addWidget(QLabel("Relay:"))
        self.quick_channel_input = QLineEdit("0")
        self.quick_channel_input.setMaximumWidth(90)
        self.quick_channel_input.setPlaceholderText("0-9, A-V")

        self.quick_on_btn = QPushButton("Turn ON")
        self.quick_on_btn.setProperty("accent", "success")
        self.quick_on_btn.clicked.connect(lambda: self._quick_relay(True))

        self.quick_off_btn = QPushButton("Turn OFF")
        self.quick_off_btn.setProperty("accent", "danger")
        self.quick_off_btn.clicked.connect(lambda: self._quick_relay(False))

        quick_layout.addWidget(self.quick_channel_input)
        quick_layout.addWidget(self.quick_on_btn)
        quick_layout.addWidget(self.quick_off_btn)
        quick_layout.addStretch(1)
        self.left_col.addWidget(self.quick_group)

        # Advanced Command Console (hidden in Basic mode)
        self.advanced_panel = QWidget()
        adv_layout = QVBoxLayout(self.advanced_panel)
        adv_layout.setContentsMargins(0, 0, 0, 0)
        adv_layout.setSpacing(10)

        cmd_group = QGroupBox("Advanced Command Console")
        form = QFormLayout(cmd_group)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.op_combo = QComboBox()
        self.op_combo.addItems(OPERATIONS)
        self.op_combo.currentTextChanged.connect(self._on_operation_changed)

        self.io_input = QLineEdit()
        self.io_input.setPlaceholderText("e.g. 0, 7, A-V (16/32-ch), 00-63 (64-ch)")

        self.id_input = QLineEdit()
        self.id_input.setMaxLength(8)
        self.id_input.setPlaceholderText("Exact 8 ASCII characters (e.g. PUMP0001)")

        self.hex_input = QLineEdit()
        self.hex_input.setPlaceholderText("Lowercase hex bitmask (e.g. ff, 00ff)")

        self.hint_label = QLabel("")
        self.hint_label.setWordWrap(True)
        self.hint_label.setStyleSheet("color: #8b95a8; font-size: 12px;")

        form.addRow("Operation:", self.op_combo)
        form.addRow("IO / Channel:", self.io_input)
        form.addRow("Device ID:", self.id_input)
        form.addRow("Hex Bitmask:", self.hex_input)
        form.addRow("", self.hint_label)

        self.exec_btn = QPushButton("Execute Command")
        self.exec_btn.setProperty("accent", "primary")
        self.exec_btn.clicked.connect(self.execute_single)

        adv_layout.addWidget(cmd_group)
        adv_layout.addWidget(self.exec_btn)

        ref_group = QGroupBox("Numato Lab Command Reference")
        ref_layout = QVBoxLayout(ref_group)
        ref_label = QLabel(
            "• ver  |  reset (all relays OFF)\n"
            "• id get  |  id set <8-char-ASCII>\n"
            "• relay on/off/read <ch>  (0-9, A-V, or 00-63)\n"
            "• relay readall  |  relay writeall <hex>\n"
            "• gpio set/clear/read <ch>  |  gpio readall\n"
            "• gpio iomask <hex>  |  gpio iodir <hex>  |  gpio writeall <hex>\n"
            "• adc read <ch>"
        )
        ref_label.setWordWrap(True)
        ref_label.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")
        ref_layout.addWidget(ref_label)
        adv_layout.addWidget(ref_group)

        self.left_col.addWidget(self.advanced_panel)
        self.left_col.addStretch(1)

        # -------- Right Column: Interactive Relay Status Grid --------
        self.right_group = QGroupBox("Live Relay Controls (click Read All or toggle any relay)")
        right_layout = QVBoxLayout(self.right_group)

        self.grid_info_label = QLabel("Click 'Read All Relays' to load and toggle relays on the selected board.")
        self.grid_info_label.setStyleSheet("color: #8b95a8; font-size: 12px;")
        right_layout.addWidget(self.grid_info_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setSpacing(6)
        scroll.setWidget(self.grid_container)
        right_layout.addWidget(scroll)

        self.left_widget = QWidget()
        self.left_widget.setLayout(self.left_col)

        content_row.addWidget(self.left_widget, 3)
        content_row.addWidget(self.right_group, 3)
        outer.addLayout(content_row, 1)

        self._on_operation_changed(self.op_combo.currentText())

    def set_advanced_mode(self, is_advanced: bool) -> None:
        self.advanced_panel.setVisible(is_advanced)
        self.quick_group.setVisible(not is_advanced)

    def selected_port(self) -> str:
        data = self.port_combo.currentData()
        return str(data) if data else self.port_combo.currentText().strip()

    def update_ports(self, ports: list[PortInfo]) -> None:
        current = self.selected_port()
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        for p in ports:
            alias = self.config.get_port_alias(p.device)
            ch = self.config.get_channel_count(p.device)
            suffix = f" [{alias}]" if alias else ""
            ch_tag = f" ({ch}ch)" if ch > 0 else ""
            self.port_combo.addItem(f"{p.label}{suffix}{ch_tag}", p.device)
        if current:
            idx = self.port_combo.findData(current)
            if idx >= 0:
                self.port_combo.setCurrentIndex(idx)
        self.port_combo.blockSignals(False)
        self._update_field_hints()

    def _on_operation_changed(self, op: str) -> None:
        spec = COMMAND_SPECS.get(op)
        arg_type = spec.arg_type if spec else "none"
        self.io_input.setEnabled(arg_type == "channel")
        self.id_input.setEnabled(arg_type == "id")
        self.hex_input.setEnabled(arg_type == "hex")
        self._update_field_hints()

    def _update_field_hints(self) -> None:
        op = self.op_combo.currentText()
        spec = COMMAND_SPECS.get(op)
        if not spec:
            self.hint_label.setText("")
            return
        hint = spec.description
        port = self.selected_port()
        ch_count = self.config.get_channel_count(port) if port else 0
        if spec.arg_type == "hex":
            width = expected_hex_width(ch_count)
            if width:
                hint += f" — auto-padded to {width} lowercase hex chars ({ch_count}-ch profile)."
            else:
                hint += " — lowercase hex required (set board channel count in Settings for auto-padding)."
        elif spec.arg_type == "id":
            hint += " — must be exactly 8 ASCII characters."
        self.hint_label.setText(hint)

    def _quick_relay(self, turn_on: bool) -> None:
        port = self.selected_port()
        if not port:
            QMessageBox.warning(self, "No Port Selected", "Please select a serial COM port first.")
            return
        try:
            ch = normalize_channel(self.quick_channel_input.text())
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Channel", str(exc))
            return
        cmd = f"relay {'on' if turn_on else 'off'} {ch}"
        self.dispatch_command(port, cmd, "Manual", None)

    def execute_single(self) -> None:
        port = self.selected_port()
        if not port:
            QMessageBox.warning(self, "No Port Selected", "Please select a serial COM port first.")
            return

        op = self.op_combo.currentText()
        ch_count = self.config.get_channel_count(port)
        try:
            cmd = build_command(
                op=op,
                io=self.io_input.text(),
                id_str=self.id_input.text(),
                hex_val=self.hex_input.text(),
                channel_count=ch_count,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Input", str(exc))
            return

        callback = self._handle_readall_result if op == "relay readall" else None
        self.dispatch_command(port, cmd, "Manual", callback)

    def read_all_relays(self) -> None:
        port = self.selected_port()
        if not port:
            QMessageBox.warning(self, "No Port Selected", "Please select a serial COM port first.")
            return
        self.dispatch_command(port, "relay readall", "Manual", self._handle_readall_result)

    def reset_board(self) -> None:
        port = self.selected_port()
        if not port:
            QMessageBox.warning(self, "No Port Selected", "Please select a serial COM port first.")
            return
        reply = QMessageBox.question(
            self,
            "Reset All Relays",
            f"Send `reset` to {port}? This will turn ALL relays OFF immediately.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.dispatch_command(port, "reset", "Manual", lambda _: self.read_all_relays())

    def _handle_readall_result(self, result: CommandResult) -> None:
        if not result.ok:
            return
        ch_count = self.config.get_channel_count(result.port)
        states = decode_hex_bitmask(result.response, channel_count=ch_count)
        if states is None:
            self.grid_info_label.setText(
                f"Board {result.port} returned non-hex response: {result.response}"
            )
            return
        self._render_relay_grid(result.port, states)

    def _render_relay_grid(self, port: str, states: list[bool]) -> None:
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._relay_buttons.clear()

        total = len(states)
        on_count = sum(1 for s in states if s)
        self.grid_info_label.setText(
            f"{port}: {on_count}/{total} relays ON — click any channel to toggle"
        )

        cols = 4 if total <= 16 else 8
        for idx, is_on in enumerate(states):
            token = format_channel_token(idx, total)
            btn = QPushButton(f"R{token}\n{'ON' if is_on else 'OFF'}")
            btn.setCheckable(True)
            btn.setChecked(is_on)
            btn.setMinimumHeight(44)
            btn.setProperty("accent", "success" if is_on else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.clicked.connect(
                lambda checked, p=port, t=token: self._toggle_relay_from_grid(p, t, checked)
            )
            self.grid_layout.addWidget(btn, idx // cols, idx % cols)
            self._relay_buttons.append(btn)

    def _toggle_relay_from_grid(self, port: str, token: str, turn_on: bool) -> None:
        cmd = f"relay {'on' if turn_on else 'off'} {token}"
        self.dispatch_command(
            port,
            cmd,
            "Manual",
            lambda res: self.dispatch_command(port, "relay readall", "Manual", self._handle_readall_result)
            if res.ok
            else None,
        )
