from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication


APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from gui.main_window import MainWindow  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.resize(1320, 850)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
