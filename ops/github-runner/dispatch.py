"""Send one automatic dispatch, preserving its original Beijing timestamp."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


CONFIG_PATH = Path("/run/oilprice-cron/environment.json")
CONFIG_KEYS = ("GITHUB_REPOSITORY", "GITHUB_TOKEN", "GITHUB_REF", "GITHUB_WORKFLOW")


def configure_cron() -> None:
    """Persist only the dispatch environment for cron's minimal environment."""
    repository, token, ref, workflow = configuration()
    CONFIG_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    CONFIG_PATH.parent.chmod(0o700)
    descriptor = os.open(CONFIG_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        CONFIG_PATH.chmod(0o600)
        json.dump(dict(zip(CONFIG_KEYS, (repository, token, ref, workflow))), output)


def configuration() -> tuple[str, str, str, str]:
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    ref = os.environ.get("GITHUB_REF", "main")
    workflow = os.environ.get("GITHUB_WORKFLOW", "daily-fetch.yml")
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository) is None:
        raise ValueError("GITHUB_REPOSITORY must be owner/repository")
    if not token or token == "replace-with-fine-grained-personal-access-token":
        raise ValueError("Set GITHUB_TOKEN to a token with repository Actions: write permission")
    if not ref or not workflow:
        raise ValueError("GITHUB_REF and GITHUB_WORKFLOW must not be empty")
    return repository, token, ref, workflow


def workflow_busy(base_url: str, headers: dict[str, str]) -> bool:
    # Check all branches: the same collector must not overlap with a manual run.
    for status in ("in_progress", "queued", "requested", "waiting", "pending"):
        request = Request(f"{base_url}/runs?status={status}&per_page=1", headers=headers)
        with urlopen(request, timeout=30) as response:
            payload = json.load(response)
        if not isinstance(payload, dict) or not isinstance(payload.get("workflow_runs"), list):
            raise RuntimeError("Invalid workflow status response; dispatch withheld")
        if payload["workflow_runs"]:
            print(f"Dispatch skipped: workflow_busy, status={status}", flush=True)
            return True
    return False


def dispatch() -> None:
    repository, token, ref, workflow = configuration()
    triggered_at = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
    base_url = f"https://api.github.com/repos/{repository}/actions/workflows/{quote(workflow, safe='')}"
    headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2026-03-10",
            "Content-Type": "application/json",
            "User-Agent": "oilprice-workflow-cron",
        }
    # GET may be retried safely; a failed status check must never send a POST.
    for attempt in range(1, 4):
        try:
            if workflow_busy(base_url, headers):
                return
            break
        except HTTPError as exc:
            # Do not print response bodies or request headers containing secrets.
            print(f"Dispatch HTTP {exc.code}: triggered_at={triggered_at}, attempt={attempt}", file=sys.stderr, flush=True)
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise RuntimeError(f"GitHub dispatch failed: HTTP {exc.code}") from None
        except (URLError, TimeoutError):
            print(f"Dispatch network error: triggered_at={triggered_at}, attempt={attempt}", file=sys.stderr, flush=True)
            if attempt == 3:
                raise RuntimeError("GitHub dispatch failed after 3 attempts") from None
        time.sleep(5 * attempt)

    request = Request(
        f"{base_url}/dispatches",
        data=json.dumps({"ref": ref, "inputs": {"triggered_at": triggered_at}}).encode("utf-8"),
        headers=headers, method="POST",
    )
    # A timeout or 5xx may occur AFTER GitHub accepted the dispatch. Do not
    # repeat a non-idempotent POST and accidentally create a queued run.
    try:
        with urlopen(request, timeout=30) as response:
            if response.status not in {200, 204}:
                raise RuntimeError(f"Unexpected GitHub response: HTTP {response.status}")
        print(f"Dispatch accepted: triggered_at={triggered_at}, repository={repository}, ref={ref}", flush=True)
    except HTTPError as exc:
        raise RuntimeError(f"Dispatch HTTP {exc.code}; not retried") from None
    except (URLError, TimeoutError):
        raise RuntimeError("Dispatch result unknown after network error; not retried") from None


if __name__ == "__main__":
    if sys.argv[1:] == ["--configure"]:
        configure_cron()
    elif sys.argv[1:] == ["--cron"]:
        import fcntl
        with (CONFIG_PATH.parent / "dispatch.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("Dispatch skipped: another local dispatcher is checking or sending", flush=True)
            else:
                os.environ.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
                dispatch()
    elif not sys.argv[1:]:
        dispatch()
    else:
        raise SystemExit("Usage: dispatch.py [--configure | --cron]")
