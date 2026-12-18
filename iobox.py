"""IoBox Control Suite entry point."""

import sys
from PyQt6.QtWidgets import QApplication

from iobox_app.ui.main_window import IoBoxMainWindow


def main() -> int:
    app = QApplication(sys.argv)
    window = IoBoxMainWindow(app)
    window.resize(1040, 680)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
