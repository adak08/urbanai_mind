"""Run a Python module with the same environment as the application."""

import runpy
import sys

from backend.src.config.settings import load_runtime_environment


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python -m scripts.with_config MODULE [ARGS ...]")
    load_runtime_environment()
    sys.argv.pop(0)
    runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
