"""CLI integration tests for House of Cards (`cards`)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from house_of_cards.cli import main


class TestCli(unittest.TestCase):
    def _run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(args))
        return code, buf.getvalue()

    def test_doctor_and_demo_dry_run(self) -> None:
        code, out = self._run_cli("--no-color", "doctor")
        self.assertEqual(code, 0)
        self.assertIn("ALL SYSTEMS NOMINAL", out)

        code2, out2 = self._run_cli("--dry-run", "--no-color", "demo")
        self.assertEqual(code2, 0)
        self.assertIn("JOKER ALERT", out2)

    def test_subcommands_json_and_html_output(self) -> None:
        for cmd in ("map", "cutsets", "collapse", "fortify", "inspect"):
            code, out = self._run_cli("--format", "json", cmd)
            self.assertEqual(code, 0)
            parsed = json.loads(out)
            self.assertIn("topology", parsed)

        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "dossier.html"
            code, _ = self._run_cli("--format", "html", "--output", str(html_path), "demo")
            self.assertEqual(code, 0)
            self.assertTrue(html_path.exists())
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("Fault-Tree &amp; Blast-Radius Dossier", html_text)


if __name__ == "__main__":
    unittest.main()
