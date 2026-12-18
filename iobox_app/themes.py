"""Light, Dark, and System QSS themes for IoBox Control Suite."""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication


DARK_QSS = """
QMainWindow, QWidget {
    background-color: #181a20;
    color: #e4e7ef;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}

QTabWidget::pane {
    border: 1px solid #2c313d;
    border-radius: 6px;
    background-color: #1e2129;
    top: -1px;
}

QTabBar::tab {
    background-color: #181a20;
    color: #9aa3b5;
    padding: 8px 18px;
    margin-right: 2px;
    border: 1px solid #2c313d;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 500;
}

QTabBar::tab:selected {
    background-color: #1e2129;
    color: #ffffff;
    border-color: #3d7eff;
    border-bottom: 2px solid #3d7eff;
}

QTabBar::tab:hover:!selected {
    background-color: #232732;
    color: #d7dce8;
}

QGroupBox {
    border: 1px solid #2c313d;
    border-radius: 6px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #c9d1e0;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    background-color: #1e2129;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit, QTextEdit, QListWidget, QTableWidget {
    background-color: #13151a;
    color: #e4e7ef;
    border: 1px solid #303645;
    border-radius: 5px;
    padding: 5px 8px;
    selection-background-color: #3d7eff;
    selection-color: #ffffff;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTimeEdit:focus {
    border: 1px solid #3d7eff;
}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QTimeEdit:disabled {
    background-color: #191c22;
    color: #5e6678;
    border-color: #242833;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #1e2129;
    color: #e4e7ef;
    border: 1px solid #303645;
    selection-background-color: #3d7eff;
}

QPushButton {
    background-color: #2a303e;
    color: #e4e7ef;
    border: 1px solid #394154;
    border-radius: 5px;
    padding: 6px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #353d4f;
    border-color: #4d5870;
}

QPushButton:pressed {
    background-color: #232834;
}

QPushButton:disabled {
    background-color: #1e2129;
    color: #5a6273;
    border-color: #282c37;
}

QPushButton[accent="primary"] {
    background-color: #2f6fed;
    color: #ffffff;
    border: 1px solid #3d7eff;
}

QPushButton[accent="primary"]:hover {
    background-color: #3d7eff;
}

QPushButton[accent="danger"] {
    background-color: #b83232;
    color: #ffffff;
    border: 1px solid #d14343;
}

QPushButton[accent="danger"]:hover {
    background-color: #cf3c3c;
}

QPushButton[accent="success"] {
    background-color: #1f8a52;
    color: #ffffff;
    border: 1px solid #27a362;
}

QPushButton[accent="success"]:hover {
    background-color: #27a362;
}

QHeaderView::section {
    background-color: #232732;
    color: #cfd6e6;
    border: none;
    border-right: 1px solid #2f3545;
    border-bottom: 1px solid #2f3545;
    padding: 6px 8px;
    font-weight: 600;
}

QTableWidget {
    gridline-color: #262b38;
    alternate-background-color: #191c23;
}

QCheckBox {
    spacing: 6px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 3px;
    border: 1px solid #4a5368;
    background-color: #13151a;
}

QCheckBox::indicator:checked {
    background-color: #3d7eff;
    border-color: #3d7eff;
}

QStatusBar {
    background-color: #14161b;
    color: #9aa3b5;
    border-top: 1px solid #262b38;
}

QScrollBar:vertical {
    background: #181a20;
    width: 10px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #353c4d;
    min-height: 24px;
    border-radius: 5px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""

LIGHT_QSS = """
QMainWindow, QWidget {
    background-color: #f4f6f9;
    color: #1e2430;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}

QTabWidget::pane {
    border: 1px solid #d5dbe5;
    border-radius: 6px;
    background-color: #ffffff;
    top: -1px;
}

QTabBar::tab {
    background-color: #e9edf3;
    color: #525d70;
    padding: 8px 18px;
    margin-right: 2px;
    border: 1px solid #d5dbe5;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 500;
}

QTabBar::tab:selected {
    background-color: #ffffff;
    color: #161b26;
    border-color: #2f6fed;
    border-bottom: 2px solid #2f6fed;
}

QTabBar::tab:hover:!selected {
    background-color: #dfe5ee;
}

QGroupBox {
    border: 1px solid #d5dbe5;
    border-radius: 6px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #2c3545;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    background-color: #ffffff;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit, QTextEdit, QListWidget, QTableWidget {
    background-color: #ffffff;
    color: #1e2430;
    border: 1px solid #c5cddb;
    border-radius: 5px;
    padding: 5px 8px;
    selection-background-color: #2f6fed;
    selection-color: #ffffff;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTimeEdit:focus {
    border: 1px solid #2f6fed;
}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QTimeEdit:disabled {
    background-color: #eef1f6;
    color: #8c96a8;
    border-color: #dce1ea;
}

QPushButton {
    background-color: #eef1f6;
    color: #1e2430;
    border: 1px solid #c5cddb;
    border-radius: 5px;
    padding: 6px 14px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #e2e7f0;
    border-color: #aeb9cc;
}

QPushButton:disabled {
    background-color: #f3f5f8;
    color: #9ba4b4;
}

QPushButton[accent="primary"] {
    background-color: #2f6fed;
    color: #ffffff;
    border: 1px solid #255fd4;
}

QPushButton[accent="primary"]:hover {
    background-color: #255fd4;
}

QPushButton[accent="danger"] {
    background-color: #d13b3b;
    color: #ffffff;
    border: 1px solid #b83232;
}

QPushButton[accent="danger"]:hover {
    background-color: #b83232;
}

QPushButton[accent="success"] {
    background-color: #1f8a52;
    color: #ffffff;
    border: 1px solid #197343;
}

QPushButton[accent="success"]:hover {
    background-color: #197343;
}

QHeaderView::section {
    background-color: #eef1f6;
    color: #2c3545;
    border: none;
    border-right: 1px solid #d5dbe5;
    border-bottom: 1px solid #d5dbe5;
    padding: 6px 8px;
    font-weight: 600;
}

QTableWidget {
    gridline-color: #e3e8f0;
    alternate-background-color: #f8f9fb;
}

QStatusBar {
    background-color: #e9edf3;
    color: #525d70;
    border-top: 1px solid #d5dbe5;
}
"""


def apply_theme(app: QApplication, theme_name: str) -> None:
    """Apply 'dark', 'light', or 'system' theme to the QApplication."""
    name = (theme_name or "dark").lower()
    if name == "dark":
        app.setStyleSheet(DARK_QSS)
    elif name == "light":
        app.setStyleSheet(LIGHT_QSS)
    else:
        app.setStyleSheet("")
