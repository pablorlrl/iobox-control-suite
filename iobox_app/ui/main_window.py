"""Main application window with 4 tabs, shared log console, and smart COM port polling."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCloseEvent, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import ConfigManager, get_resource_path
from ..serial_manager import CommandResult, PortInfo, SerialManager, SerialWorker, timestamped
from ..themes import apply_theme
from .automation_tab import SequenceAutomationTab
from .manual_tab import ManualControlTab
from .scheduler_tab import SchedulerTab
from .settings_tab import SettingsTab


class IoBoxMainWindow(QMainWindow):
    """Main tabbed window for Numato Lab IOBox / USB Relay Control Suite."""

    def __init__(self, app: QApplication, config: ConfigManager | None = None):
        super().__init__()
        self.app = app
        self.config = config if config is not None else ConfigManager()
        self.serial_manager = SerialManager(
            baudrate=self.config.baudrate,
            timeout=self.config.timeout,
        )
        self._active_workers: list[SerialWorker] = []
        self._last_ports_signature: list[tuple[str, str]] = []
        self._current_ports: list[PortInfo] = []

        self.setWindowTitle("IoBox Control Suite")
        icon_path = get_resource_path("res/icon.png")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        apply_theme(self.app, self.config.theme)

        # -------- Central Splitter: Tabs (top) + Log Console (bottom) --------
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(10, 10, 10, 6)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.tabs = QTabWidget()
        self.manual_tab = ManualControlTab(
            config=self.config,
            dispatch_command=self.dispatch_command,
            log_callback=self.append_log,
        )
        self.automation_tab = SequenceAutomationTab(
            config=self.config,
            serial_manager=self.serial_manager,
            log_callback=self.append_log,
        )
        self.scheduler_tab = SchedulerTab(
            config=self.config,
            dispatch_command=self.dispatch_command,
            log_callback=self.append_log,
        )
        self.settings_tab = SettingsTab(
            config=self.config,
            on_settings_changed=self._on_settings_changed,
            dispatch_command=self.dispatch_command,
        )

        self.tabs.addTab(self.manual_tab, "Relay Control")
        self.automation_tab_idx = self.tabs.addTab(self.automation_tab, "Sequence Automation")
        self.tabs.addTab(self.scheduler_tab, "Time Scheduler")
        self.tabs.addTab(self.settings_tab, "Settings")

        # Basic / Advanced Mode toggle in top-right corner of the tab bar
        self.mode_toggle_btn = QPushButton()
        self.mode_toggle_btn.setCheckable(True)
        self.mode_toggle_btn.setToolTip("Switch between Basic (relay operation) and Advanced (full protocol & scripting)")
        self.mode_toggle_btn.toggled.connect(self._on_mode_toggled)
        self.tabs.setCornerWidget(self.mode_toggle_btn, Qt.Corner.TopRightCorner)

        # -------- Shared Log Console --------
        self.log_panel = QWidget()
        log_layout = QVBoxLayout(self.log_panel)
        log_layout.setContentsMargins(0, 4, 0, 0)

        log_header = QHBoxLayout()
        log_title = QLabel("Activity Log")
        log_title.setStyleSheet("font-weight: 600;")
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear_log)
        export_btn = QPushButton("Export Log...")
        export_btn.clicked.connect(self._export_log)

        log_header.addWidget(log_title)
        log_header.addStretch(1)
        log_header.addWidget(clear_btn)
        log_header.addWidget(export_btn)

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")

        log_layout.addLayout(log_header)
        log_layout.addWidget(self.log_view)

        splitter.addWidget(self.tabs)
        splitter.addWidget(self.log_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([470, 170])

        main_layout.addWidget(splitter)

        # Status bar: ports info on bottom-left, version on bottom-right
        self.status_label = QLabel("Ready")
        self.statusBar().addWidget(self.status_label)
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setProperty("muted", True)
        self.statusBar().addPermanentWidget(self.version_label)

        # Apply saved Basic / Advanced mode
        is_adv = self.config.ui_mode == "advanced"
        self.mode_toggle_btn.blockSignals(True)
        self.mode_toggle_btn.setChecked(is_adv)
        self.mode_toggle_btn.blockSignals(False)
        self.apply_ui_mode(is_adv)

        # Smart COM port refresh timer (only updates UI when port list changes)
        self.port_timer = QTimer(self)
        self.port_timer.timeout.connect(self.refresh_ports)
        self.refresh_ports(force=True)
        self.port_timer.start(self.config.refresh_interval_ms)

        self.append_log(timestamped(f"IoBox Control Suite v{__version__} started."))

    def refresh_ports(self, force: bool = False) -> None:
        ports = SerialManager.list_ports()
        signature = [(p.device, p.description) for p in ports]
        if not force and signature == self._last_ports_signature:
            return
        self._last_ports_signature = signature
        self._current_ports = ports

        self.manual_tab.update_ports(ports)
        self.automation_tab.update_ports(ports)
        self.scheduler_tab.update_ports(ports)
        self.settings_tab.update_ports(ports)

        count = len(ports)
        port_names = ", ".join(p.device for p in ports) if ports else "None detected"
        self.status_label.setText(f"Ports ({count}): {port_names}")

    def dispatch_command(
        self,
        port: str,
        command: str,
        source: str = "Manual",
        callback: Callable[[CommandResult], None] | None = None,
    ) -> None:
        worker = SerialWorker(self.serial_manager, port, command, source=source)
        worker.log_signal.connect(self.append_log)
        if callback is not None:
            worker.result_signal.connect(callback)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._active_workers.append(worker)
        worker.start()

    def _cleanup_worker(self, worker: SerialWorker) -> None:
        if worker in self._active_workers:
            self._active_workers.remove(worker)
        worker.deleteLater()

    def _on_mode_toggled(self, checked: bool) -> None:
        self.config.ui_mode = "advanced" if checked else "basic"
        self.config.save()
        self.apply_ui_mode(checked)

    def apply_ui_mode(self, is_advanced: bool) -> None:
        """Toggle between Basic (clean relay operation) and Advanced (full protocol/automation)."""
        self.mode_toggle_btn.setText("Mode: Advanced" if is_advanced else "Mode: Basic")
        self.mode_toggle_btn.setProperty("accent", "primary" if is_advanced else "")
        self.mode_toggle_btn.style().unpolish(self.mode_toggle_btn)
        self.mode_toggle_btn.style().polish(self.mode_toggle_btn)

        # Show/hide Sequence Automation tab; if currently on it when leaving Advanced, switch to tab 0
        if not is_advanced and self.tabs.currentIndex() == self.automation_tab_idx:
            self.tabs.setCurrentIndex(0)
        self.tabs.setTabVisible(self.automation_tab_idx, is_advanced)
        self.tabs.setTabText(0, "Manual Control" if is_advanced else "Relay Control")

        self.manual_tab.set_advanced_mode(is_advanced)
        self.scheduler_tab.set_advanced_mode(is_advanced)
        self.settings_tab.set_advanced_mode(is_advanced)
        self.log_panel.setVisible(is_advanced)

    def _on_settings_changed(self) -> None:
        apply_theme(self.app, self.config.theme)
        # Re-polish buttons and labels so dynamic accent/muted properties update immediately
        for widget in self.findChildren(QWidget):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.serial_manager.update_settings(
            baudrate=self.config.baudrate,
            timeout=self.config.timeout,
        )
        self.port_timer.setInterval(self.config.refresh_interval_ms)
        self.scheduler_tab.apply_settings()
        self.refresh_ports(force=True)
        self.append_log(
            timestamped(
                f"[Settings] Updated (theme={self.config.theme}, "
                f"baud={self.config.baudrate}, timeout={self.config.timeout}s)"
            )
        )

    def append_log(self, msg: str) -> None:
        scroll = self.log_view.verticalScrollBar()
        at_bottom = scroll.value() >= scroll.maximum() - 20
        self.log_view.append(msg)
        if at_bottom:
            scroll.setValue(scroll.maximum())

    def _clear_log(self) -> None:
        self.log_view.clear()

    def _export_log(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export Activity Log", "iobox_log.txt", "Text Files (*.txt)"
        )
        if file_path:
            Path(file_path).write_text(self.log_view.toPlainText(), encoding="utf-8")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.port_timer.stop()
        self.scheduler_tab.timer.stop()
        self.automation_tab.shutdown()
        for worker in list(self._active_workers):
            if worker.isRunning():
                worker.wait(1000)
        super().closeEvent(event)
