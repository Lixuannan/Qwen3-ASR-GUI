"""Entry point for the Qwen3-ASR desktop app."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if len(argv) > 1 and argv[1].startswith("--self-test"):
        from selfcheck import run_self_test

        return run_self_test(argv)

    from asrgui.bootstrap import create_app
    from asrgui.main_window import MainWindow

    app = create_app(argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
