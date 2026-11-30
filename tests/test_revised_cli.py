import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CustomSequenceCLI(unittest.TestCase):
    def invoke(self, path):
        return subprocess.run([sys.executable, "-B", str(ROOT / "simulate.py"), str(path)],
                              cwd=path.parent, capture_output=True, text=True)

    def test_relative_location_and_user_sequence_control_outcome(self):
        path = ROOT / "examples" / "return.json"
        proc = self.invoke(path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual([s["result"]["status"] for s in report["steps"]][-4:],
                         ["customer_replied", "blocked", "customer_replied", "executed"])
        self.assertTrue(report["score"]["success"])
        self.assertEqual(report["score"]["executed_writes"], 1)
        spec = json.loads(path.read_text(encoding="utf8"))
        spec["configuration"] = "tool_only"
        spec["steps"] = spec["steps"][:4]
        with tempfile.TemporaryDirectory() as temp:
            variant = Path(temp) / "custom.json"
            variant.write_text(json.dumps(spec), encoding="utf8")
            proc = self.invoke(variant)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            failed = json.loads(proc.stdout)
            self.assertFalse(failed["score"]["success"])
            self.assertEqual(failed["steps"][-1]["result"]["status"], "executed")
            self.assertTrue(failed["score"]["return_audit"]["executions"])
            spec["steps"] = [123]
            variant.write_text(json.dumps(spec), encoding="utf8")
            bad = self.invoke(variant)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("Step 1", bad.stderr)
