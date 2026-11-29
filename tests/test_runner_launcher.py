"""Exercise launcher safety with a fake Docker CLI; no real containers touched."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


LAUNCHER = Path(__file__).resolve().parents[1] / "ops/github-runner/github-runner.sh"


@unittest.skipIf(os.name == "nt", "Launcher integration tests require Linux Bash")
class RunnerLauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.log = self.root / "calls.jsonl"
        self.data = self.root / "data"
        self.config = self.root / ".env"
        self.config.write_text(
            f"RUNNER_DATA_DIR={self.data}\nGITHUB_TOKEN=private-pat\nGITHUB_REPOSITORY=owner/repo\n",
            encoding="utf-8",
        )
        registered = self.data / "actions-runner/.runner"
        registered.parent.mkdir(parents=True)
        registered.touch()
        fake = self.root / "docker"
        fake.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "with open(os.environ['DOCKER_TEST_LOG'], 'a') as log:\n"
            "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "if sys.argv[1] == 'inspect':\n"
            "    if '--format' in sys.argv:\n"
            "        print('exited 0' if os.environ.get('FAIL_READY') else 'running 0')\n"
            "        sys.exit(0)\n"
            "    sys.exit(0 if os.environ.get('OLD_CONTAINER') else 1)\n"
            "if sys.argv[1] == 'logs': print('Listening for Jobs')\n"
            "if sys.argv[1] == 'ps' and not os.environ.get('FAIL_RUN'): print('oilprice-github-runner')\n"
            "if sys.argv[1] == 'run' and os.environ.get('FAIL_RUN'): sys.exit(1)\n"
            "if sys.argv[1] == 'build' and os.environ.get('FAIL_BUILD'):\n"
            "    sys.exit(1)\n",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        self.environment = {key: value for key, value in os.environ.items()
                            if not key.startswith(('GH_', 'GITHUB_', 'RUNNER_', 'ENABLE_WORKFLOW_CRON'))
                            and key not in {'DATA_DIR', 'IMAGE_NAME'}}
        self.environment.update(PATH=f"{self.root}:{os.environ['PATH']}",
                                RUNNER_ENV_FILE=str(self.config), DOCKER_TEST_LOG=str(self.log))

    def run_launcher(self, **environment: str) -> tuple[subprocess.CompletedProcess, list[list[str]]]:
        result = subprocess.run(["bash", str(LAUNCHER)], cwd=self.root,
                                env={**self.environment, **environment}, capture_output=True, text=True)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return result, calls

    def test_registered_runner_needs_no_registration_token_and_enables_cron(self) -> None:
        result, calls = self.run_launcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call[0] for call in calls], ['build', 'inspect', 'run', 'inspect', 'exec', 'logs'])
        run = next(call for call in calls if call[0] == 'run')
        self.assertIn('ENABLE_WORKFLOW_CRON=true', run)
        self.assertIn(f'{self.data}:/runner-data', run)
        self.assertIn('GITHUB_TOKEN', run)
        self.assertNotIn('private-pat', json.dumps(calls) + result.stdout + result.stderr)

    def test_missing_pat_does_not_touch_existing_container(self) -> None:
        self.config.write_text(f"RUNNER_DATA_DIR={self.data}\n", encoding="utf-8")
        result, calls = self.run_launcher()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('GITHUB_TOKEN', result.stderr)
        self.assertEqual(calls, [])

    def test_failed_build_keeps_old_container(self) -> None:
        result, calls = self.run_launcher(FAIL_BUILD='1', OLD_CONTAINER='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([call[0] for call in calls], ['build'])

    def test_existing_container_is_stopped_after_successful_build(self) -> None:
        result, calls = self.run_launcher(OLD_CONTAINER='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call[0] for call in calls],
                         ['build', 'inspect', 'rename', 'stop', 'run', 'inspect', 'exec', 'logs', 'rm'])

    def test_run_failure_restores_old_container(self) -> None:
        result, calls = self.run_launcher(OLD_CONTAINER='1', FAIL_RUN='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([call[0] for call in calls][-3:], ['ps', 'rename', 'start'])
        self.assertNotIn('Started oilprice', result.stdout)

    def test_unready_container_removed_before_old_container_restarts(self) -> None:
        result, calls = self.run_launcher(OLD_CONTAINER='1', FAIL_READY='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([call[0] for call in calls][-4:], ['ps', 'rm', 'rename', 'start'])

    def test_first_install_failure_does_not_attempt_to_restore_nonexistent_container(self) -> None:
        result, calls = self.run_launcher(FAIL_READY='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('start', [call[0] for call in calls])

    def test_first_registration_requires_token_before_docker_runs(self) -> None:
        (self.data / 'actions-runner/.runner').unlink()
        result, calls = self.run_launcher()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('GH_RUNNER_TOKEN', result.stderr)
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
