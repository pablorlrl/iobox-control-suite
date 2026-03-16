import sys
import time
import serial
from serial.tools.list_ports import comports
from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QHBoxLayout, QComboBox, QTextEdit, QCheckBox,
    QListWidget, QListWidgetItem, QFrame, QSpinBox
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QIcon
from datetime import datetime


# ---------------- Helpers ---------------- #
def timestamped(msg: str) -> str:
    return f"{datetime.now():%Y.%m.%d %H:%M:%S} | {msg}"


# ---------------- Worker Threads ---------------- #
class SerialWorker(QThread):
    log_signal = pyqtSignal(str)

    def __init__(self, port_name, command):
        super().__init__()
        self.port_name = port_name
        self.command = command

    def run(self):
        try:
            with serial.Serial(port=self.port_name, baudrate=19200, timeout=1) as ser:
                self.log_signal.emit(timestamped(f"Executing: {self.command} on {self.port_name}"))
                ser.write(self.command.encode() + b"\r")
                response = ser.readline().decode().strip()
                self.log_signal.emit(timestamped(f"Response: {response}"))
        except Exception as e:
            self.log_signal.emit(timestamped(f"Error: {e}"))


class AutomationWorker(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal()

    def __init__(self, actions, loop=False):
        super().__init__()
        self.actions = actions
        self.loop = loop
        self._running = True

    def run(self):
        cycle = 0
        while self._running:
            cycle += 1

            if self.loop:
                self.log_signal.emit(timestamped(f"--- Automation Cycle: {cycle} ---"))

            for action in self.actions:
                if not self._running:
                    break

                port = action["port"]
                cmd = action["command"]
                delay = action["delay"]

                try:
                    with serial.Serial(port=port, baudrate=19200, timeout=1) as ser:
                        self.log_signal.emit(timestamped(f"Executing: {cmd} on {port}"))
                        ser.write(cmd.encode() + b"\r")
                        response = ser.readline().decode().strip()
                        self.log_signal.emit(timestamped(f"Response: {response}"))

                except Exception as e:
                    self.log_signal.emit(timestamped(f"Error: {e}"))

                for _ in range(int(delay * 10)):
                    if not self._running:
                        break
                    time.sleep(0.1)

            if not self.loop:
                break

        self.finished_signal.emit()

    def stop(self):
        self._running = False


# ---------------- Main GUI ---------------- #
class IoBoxGui(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("IoBox Automation GUI")
        self.setWindowIcon(QIcon("res/icon.png"))

        self.automation_expanded = False
        self.automation_actions = []
        self.automation_thread = None

        # IMPORTANT: store serial workers
        self.serial_workers = []

        # -------- Left Panel --------
        self.port_combo = QComboBox()
        self.refresh_ports()

        self.op_combo = QComboBox()
        self.op_combo.addItems([
            "ver", "id get", "id set", "relay on", "relay off", "relay read",
            "relay readall", "gpio set", "gpio clear", "gpio read",
            "gpio readall", "adc read"
        ])

        self.io_input = QLineEdit()
        self.id_input = QLineEdit()
        self.hex_input = QLineEdit()

        self.exec_btn = QPushButton("Execute")
        self.exec_btn.clicked.connect(self.execute_single)

        self.log = QTextEdit()
        self.log.setReadOnly(True)

        left_layout = QVBoxLayout()

        left_layout.addLayout(self.make_row("Serial Port:", self.port_combo))
        left_layout.addLayout(self.make_row("Operation:", self.op_combo))
        left_layout.addLayout(self.make_row("IO Number:", self.io_input))
        left_layout.addLayout(self.make_row("ID String:", self.id_input))
        left_layout.addLayout(self.make_row("Hex Value:", self.hex_input))

        left_layout.addWidget(self.exec_btn)

        help_text = (
            "IOBox Command Reference:\n"
            "• ver\n"
            "• id get\n"
            "• id set {idStr}\n"
            "• relay {on/off/read} {ioNumber}\n"
            "• relay readall\n"
            "• relay writeall {hexval}\n"
            "• gpio {set/clear/read} {ioNumber}\n"
            "• gpio readall\n"
            "• gpio writeall {hexval}\n"
            "• adc read {ioNumber}"
        )

        self.help_label = QLabel(help_text)
        self.help_label.setWordWrap(True)

        left_layout.addWidget(self.help_label)
        left_layout.addWidget(QLabel("Log Output"))
        left_layout.addWidget(self.log)

        # -------- Automation Panel --------
        self.automation_panel = QFrame()
        self.automation_panel.setFrameShape(QFrame.Shape.StyledPanel)
        self.automation_panel.setVisible(False)

        automation_layout = QVBoxLayout()

        delay_layout = QHBoxLayout()
        delay_layout.addWidget(QLabel("Seconds Delay:"))

        self.delay_input = QSpinBox()
        self.delay_input.setMinimum(0)
        self.delay_input.setMaximum(3600)

        delay_layout.addWidget(self.delay_input)

        automation_layout.addLayout(delay_layout)

        self.add_action_btn = QPushButton("Add Action")
        self.add_action_btn.clicked.connect(self.add_action)

        automation_layout.addWidget(self.add_action_btn)

        self.automation_list = QListWidget()

        automation_layout.addWidget(self.automation_list)

        self.loop_checkbox = QCheckBox("Loop")

        self.execute_automation_btn = QPushButton("Execute Automation")
        self.execute_automation_btn.clicked.connect(self.execute_automation)

        self.cancel_automation_btn = QPushButton("Cancel Automation")
        self.cancel_automation_btn.clicked.connect(self.cancel_automation)

        automation_layout.addWidget(self.loop_checkbox)
        automation_layout.addWidget(self.execute_automation_btn)
        automation_layout.addWidget(self.cancel_automation_btn)

        self.automation_panel.setLayout(automation_layout)

        self.expand_btn = QPushButton(">>")
        self.expand_btn.setFixedWidth(30)
        self.expand_btn.clicked.connect(self.toggle_automation_panel)

        main_layout = QHBoxLayout()
        main_layout.addLayout(left_layout)

        right_layout = QVBoxLayout()
        right_layout.addWidget(self.expand_btn)
        right_layout.addWidget(self.automation_panel)

        main_layout.addLayout(right_layout)

        self.setLayout(main_layout)

        timer = QTimer(self)
        timer.timeout.connect(self.refresh_ports)
        timer.start(3000)

    def make_row(self, label_text, widget):
        layout = QHBoxLayout()
        label = QLabel(label_text)
        label.setFixedWidth(120)
        layout.addWidget(label)
        layout.addWidget(widget)
        return layout

    def refresh_ports(self):
        current = self.port_combo.currentText()
        ports = [p.device for p in comports()]

        self.port_combo.clear()
        self.port_combo.addItems(ports)

        if current in ports:
            self.port_combo.setCurrentText(current)

    def construct_command(self, op, io, id_str, hex_val):

        if op in ["id set", "id get"]:
            return f"{op} {id_str}"

        elif op.startswith(("relay", "gpio")) or op == "adc read":
            return f"{op} {io}"

        elif op.endswith("all"):
            return f"{op} {hex_val}"

        elif op == "ver":
            return op

        return op

    def execute_single(self):

        port = self.port_combo.currentText()

        if not port:
            self.append_log(timestamped("No serial port selected"))
            return

        op = self.op_combo.currentText()
        io = self.io_input.text()
        id_str = self.id_input.text()
        hex_val = self.hex_input.text()

        cmd = self.construct_command(op, io, id_str, hex_val)

        worker = SerialWorker(port, cmd)

        worker.log_signal.connect(self.append_log)
        worker.finished.connect(lambda: self.cleanup_worker(worker))

        self.serial_workers.append(worker)

        worker.start()

    def cleanup_worker(self, worker):

        if worker in self.serial_workers:
            self.serial_workers.remove(worker)

        worker.deleteLater()

    def append_log(self, msg):

        scroll = self.log.verticalScrollBar()
        at_bottom = scroll.value() >= scroll.maximum() - 20

        self.log.append(msg)

        if at_bottom:
            scroll.setValue(scroll.maximum())

    def toggle_automation_panel(self):

        self.automation_expanded = not self.automation_expanded
        self.automation_panel.setVisible(self.automation_expanded)

    def add_action(self):

        port = self.port_combo.currentText()
        op = self.op_combo.currentText()
        io = self.io_input.text()
        id_str = self.id_input.text()
        hex_val = self.hex_input.text()
        delay = self.delay_input.value()

        cmd = self.construct_command(op, io, id_str, hex_val)

        action = {"port": port, "command": cmd, "delay": delay}

        self.automation_actions.append(action)

        item_widget = QWidget()

        item_layout = QHBoxLayout()

        item_label = QLabel(f"{port} -> {cmd} (delay {delay}s)")

        remove_btn = QPushButton("X")
        remove_btn.setFixedWidth(25)

        remove_btn.clicked.connect(lambda _, a=action, w=item_widget: self.remove_action(a, w))

        item_layout.addWidget(item_label)
        item_layout.addWidget(remove_btn)

        item_layout.setContentsMargins(0, 0, 0, 0)

        item_widget.setLayout(item_layout)

        list_item = QListWidgetItem()
        list_item.setSizeHint(item_widget.sizeHint())

        self.automation_list.addItem(list_item)
        self.automation_list.setItemWidget(list_item, item_widget)

    def remove_action(self, action, widget):

        if action in self.automation_actions:
            self.automation_actions.remove(action)

        for i in range(self.automation_list.count()):

            item = self.automation_list.item(i)

            if self.automation_list.itemWidget(item) == widget:
                self.automation_list.takeItem(i)
                break

    def execute_automation(self):

        if self.automation_thread and self.automation_thread.isRunning():
            self.append_log(timestamped("Automation already running!"))
            return

        loop = self.loop_checkbox.isChecked()

        self.automation_thread = AutomationWorker(self.automation_actions, loop)

        self.automation_thread.log_signal.connect(self.append_log)

        self.automation_thread.finished_signal.connect(
            lambda: self.append_log(timestamped("Automation finished."))
        )

        self.automation_thread.start()

    def cancel_automation(self):

        if self.automation_thread and self.automation_thread.isRunning():

            self.automation_thread.stop()
            self.automation_thread.wait()

            self.append_log(timestamped("Automation cancelled."))


# ---------------- Main ---------------- #
if __name__ == "__main__":

    app = QApplication(sys.argv)

    window = IoBoxGui()
    window.resize(900, 500)
    window.show()

    sys.exit(app.exec())