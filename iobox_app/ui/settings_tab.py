"""Settings tab: Theme (Dark/Light/System), serial defaults, and Numato board profiles."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigManager
from ..protocol import CHANNEL_COUNT_OPTIONS
from ..serial_manager import CommandResult, PortInfo


class SettingsTab(QWidget):
    """Tab 4: Appearance, serial communication defaults, and per-port board profiles."""

    def __init__(
        self,
        config: ConfigManager,
        on_settings_changed: Callable[[], None],
        dispatch_command: Callable[[str, str, str, Callable[[CommandResult], None] | None], None],
    ):
        super().__init__()
        self.config = config
        self.on_settings_changed = on_settings_changed
        self.dispatch_command = dispatch_command

        root = QVBoxLayout(self)
        root.setSpacing(12)

        top_row = QHBoxLayout()

        # -------- Appearance & Scheduler --------
        app_group = QGroupBox("Appearance & General")
        app_form = QFormLayout(app_group)
        app_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Dark Mode", "dark")
        self.theme_combo.addItem("Light Mode", "light")
        self.theme_combo.addItem("Nord Arctic", "nord")
        self.theme_combo.addItem("System Default", "system")
        idx = self.theme_combo.findData(self.config.theme)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.currentIndexChanged.connect(self._apply_general_settings)

        self.sync_startup_cb = QCheckBox("Sync active scheduler windows on startup")
        self.sync_startup_cb.setChecked(self.config.sync_on_startup)
        self.sync_startup_cb.toggled.connect(self._apply_general_settings)

        app_form.addRow("Theme:", self.theme_combo)
        app_form.addRow("Scheduler:", self.sync_startup_cb)

        # -------- Serial Settings --------
        self.serial_group = QGroupBox("Serial Defaults (Numato USB CDC)")
        ser_form = QFormLayout(self.serial_group)
        ser_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.baud_combo = QComboBox()
        self.baud_combo.setEditable(True)
        for rate in ["9600", "19200", "38400", "57600", "115200"]:
            self.baud_combo.addItem(rate)
        self.baud_combo.setCurrentText(str(self.config.baudrate))

        self.timeout_spin = QDoubleSpinBox()
        self.timeout_spin.setRange(0.2, 10.0)
        self.timeout_spin.setSingleStep(0.1)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setValue(self.config.timeout)

        self.refresh_spin = QSpinBox()
        self.refresh_spin.setRange(500, 30000)
        self.refresh_spin.setSingleStep(500)
        self.refresh_spin.setSuffix(" ms")
        self.refresh_spin.setValue(self.config.refresh_interval_ms)

        save_ser_btn = QPushButton("Apply Serial Settings")
        save_ser_btn.setProperty("accent", "primary")
        save_ser_btn.clicked.connect(self._apply_general_settings)

        ser_form.addRow("Baud Rate:", self.baud_combo)
        ser_form.addRow("Read Timeout:", self.timeout_spin)
        ser_form.addRow("Port Scan Interval:", self.refresh_spin)
        ser_form.addRow("", save_ser_btn)

        top_row.addWidget(app_group, 1)
        top_row.addWidget(self.serial_group, 1)
        root.addLayout(top_row)

        # -------- Board Profiles --------
        prof_group = QGroupBox("Board Profiles (Optional Aliases & Channel Width for Hex Auto-Padding)")
        prof_layout = QVBoxLayout(prof_group)

        add_row = QHBoxLayout()
        self.profile_port_combo = QComboBox()
        self.profile_port_combo.setEditable(True)
        self.profile_port_combo.setMinimumWidth(120)

        self.alias_input = QLineEdit()
        self.alias_input.setPlaceholderText("Friendly name (e.g. Lab Rack A)")

        self.channels_combo = QComboBox()
        for ch in CHANNEL_COUNT_OPTIONS:
            label = "Auto / Any" if ch == 0 else f"{ch} Channels"
            self.channels_combo.addItem(label, ch)

        self.device_id_input = QLineEdit()
        self.device_id_input.setMaxLength(8)
        self.device_id_input.setPlaceholderText("8-char ID (optional)")

        self.query_id_btn = QPushButton("Query ID")
        self.query_id_btn.clicked.connect(self._query_board_id)

        save_prof_btn = QPushButton("Save Profile")
        save_prof_btn.setProperty("accent", "primary")
        save_prof_btn.clicked.connect(self._save_profile)

        add_row.addWidget(self.profile_port_combo)
        add_row.addWidget(self.alias_input)
        add_row.addWidget(self.channels_combo)
        add_row.addWidget(self.device_id_input)
        add_row.addWidget(self.query_id_btn)
        add_row.addWidget(save_prof_btn)
        prof_layout.addLayout(add_row)

        self.profiles_table = QTableWidget(0, 4)
        self.profiles_table.setHorizontalHeaderLabels(["COM Port", "Alias", "Model Channels", "Device ID"])
        self.profiles_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.profiles_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.profiles_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.profiles_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        prof_layout.addWidget(self.profiles_table)

        remove_row = QHBoxLayout()
        del_prof_btn = QPushButton("Remove Selected Profile")
        del_prof_btn.setProperty("accent", "danger")
        del_prof_btn.clicked.connect(self._remove_profile)
        remove_row.addWidget(del_prof_btn)
        remove_row.addStretch(1)
        prof_layout.addLayout(remove_row)

        root.addWidget(prof_group, 1)

        self._refresh_profiles_table()

    def set_advanced_mode(self, is_advanced: bool) -> None:
        self.serial_group.setVisible(is_advanced)
        self.device_id_input.setVisible(is_advanced)
        self.query_id_btn.setVisible(is_advanced)
        self.profiles_table.setColumnHidden(3, not is_advanced)

    def update_ports(self, ports: list[PortInfo]) -> None:
        current = self.profile_port_combo.currentText()
        self.profile_port_combo.blockSignals(True)
        self.profile_port_combo.clear()
        for p in ports:
            self.profile_port_combo.addItem(p.device)
        if current:
            self.profile_port_combo.setEditText(current)
        self.profile_port_combo.blockSignals(False)

    def _apply_general_settings(self) -> None:
        try:
            baud = int(self.baud_combo.currentText().strip())
            if baud <= 0:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "Invalid Baud Rate", "Enter a positive integer baud rate.")
            return

        self.config.theme = str(self.theme_combo.currentData())
        self.config.baudrate = baud
        self.config.timeout = self.timeout_spin.value()
        self.config.refresh_interval_ms = self.refresh_spin.value()
        self.config.sync_on_startup = self.sync_startup_cb.isChecked()
        self.config.save()
        self.on_settings_changed()

    def _query_board_id(self) -> None:
        port = self.profile_port_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "Missing Port", "Select or enter a COM port first.")
            return

        def on_result(res: CommandResult) -> None:
            if res.ok and res.response and res.response != "(OK)":
                self.device_id_input.setText(res.response[:8])

        self.dispatch_command(port, "id get", "Settings", on_result)

    def _save_profile(self) -> None:
        port = self.profile_port_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "Missing Port", "Select or enter a COM port.")
            return
        alias = self.alias_input.text().strip()
        channels = int(self.channels_combo.currentData())
        dev_id = self.device_id_input.text().strip()
        self.config.set_board_profile(port, alias, channels, dev_id)
        self.config.save()
        self._refresh_profiles_table()
        self.on_settings_changed()

    def _remove_profile(self) -> None:
        row = self.profiles_table.currentRow()
        if row < 0:
            return
        port_item = self.profiles_table.item(row, 0)
        if port_item:
            self.config.remove_board_profile(port_item.text())
            self.config.save()
            self._refresh_profiles_table()
            self.on_settings_changed()

    def _refresh_profiles_table(self) -> None:
        profiles = self.config.data.get("board_profiles", {})
        self.profiles_table.setRowCount(len(profiles))
        for row, (port, info) in enumerate(sorted(profiles.items())):
            ch = int(info.get("channels", 0))
            ch_label = "Auto / Any" if ch == 0 else f"{ch}-ch"
            self.profiles_table.setItem(row, 0, QTableWidgetItem(port))
            self.profiles_table.setItem(row, 1, QTableWidgetItem(str(info.get("alias", ""))))
            self.profiles_table.setItem(row, 2, QTableWidgetItem(ch_label))
            self.profiles_table.setItem(row, 3, QTableWidgetItem(str(info.get("device_id", ""))))
