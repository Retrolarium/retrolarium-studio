"""Synthetic functional checks for bounded GUI process completion."""

import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location(
    "gui_lifecycle", Path(__file__).resolve().parents[1] / "tools/gui_regression/run.py"
)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class GuiRunnerLifecycleTests(unittest.TestCase):
    def invoke(self, waits):
        child = mock.Mock()
        child.wait.side_effect = waits
        child.returncode = 0

        def start(*args, **kwargs):
            kwargs["stdout"].write(b"captured output")
            kwargs["stderr"].write(b"captured diagnostic")
            return child

        with (
            tempfile.TemporaryDirectory() as temporary,
            mock.patch.object(runner.subprocess, "Popen", side_effect=start),
            mock.patch.object(runner, "terminate_process_tree") as stop,
        ):
            result = runner.run_process(Path("driver"), Path("scenario"), Path(temporary), {}, 7)
        return result, child, stop

    def test_completed_process_retains_both_logs(self):
        result, child, stop = self.invoke([0])
        self.assertEqual("captured output", result["stdout"])
        self.assertEqual("captured diagnostic", result["stderr"])
        self.assertFalse(result["timed_out"])
        child.wait.assert_called_once_with(timeout=7)
        stop.assert_not_called()

    def test_timeout_keeps_logs_and_bounds_the_cleanup_wait(self):
        result, child, stop = self.invoke([subprocess.TimeoutExpired("driver", 7), 0])
        self.assertTrue(result["timed_out"])
        self.assertEqual("captured output", result["stdout"])
        self.assertEqual([mock.call(timeout=7), mock.call(timeout=10)], child.wait.call_args_list)
        stop.assert_called_once_with(child)

    def test_cleanup_can_itself_time_out_without_hanging_the_runner(self):
        result, _, _ = self.invoke([subprocess.TimeoutExpired("driver", 7), subprocess.TimeoutExpired("driver", 10)])
        self.assertTrue(result["timed_out"])
        self.assertEqual("captured diagnostic", result["stderr"])
