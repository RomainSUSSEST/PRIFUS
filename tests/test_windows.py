import json
import unittest
from unittest.mock import MagicMock, patch

from prifus.windows import game_windows, watch


class WindowsModuleTest(unittest.TestCase):
    def test_game_windows_parses_subprocess_json(self):
        payload = [{"title": "Dofus", "handle": 1, "process_id": 42}]
        completed = MagicMock(returncode=0, stdout=json.dumps(payload), stderr="")
        with patch("prifus.windows.subprocess.run", return_value=completed) as run:
            self.assertEqual(game_windows(), payload)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][-2:], ["-Mode", "list"])

    def test_watch_starts_powershell_watch_mode(self):
        process = MagicMock()
        with patch("prifus.windows.subprocess.Popen", return_value=process) as popen:
            self.assertIs(watch({"handle": 9, "process_id": 3}), process)
        command = popen.call_args.args[0]
        self.assertIn("watch", command)
        self.assertEqual(command[-4:], ["-Handle", "9", "-ProcessId", "3"])