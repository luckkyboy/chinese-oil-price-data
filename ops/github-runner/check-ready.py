"""Check live runner/cron processes; the launcher also checks connection logs."""
import os
from pathlib import Path


def ready() -> bool:
    names = set()
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            names.add((entry / 'comm').read_text().strip())
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return 'Runner.Listener' in names and (
        os.environ.get('ENABLE_WORKFLOW_CRON') != 'true' or 'cron' in names
    )


if __name__ == '__main__':
    raise SystemExit(0 if ready() else 1)
