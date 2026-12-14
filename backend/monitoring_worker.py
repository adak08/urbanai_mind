"""Compatibility entry point for the dedicated monitoring worker."""

from backend.src.workers.monitoring import main


if __name__ == "__main__":
    raise SystemExit(main())
