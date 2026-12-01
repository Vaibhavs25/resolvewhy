from __future__ import annotations

import re
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from resolvewhy.doctor import (
    Attempt,
    Inconclusive,
    PipResolver,
    diagnose,
    failed_attempt,
    read_pins,
)


def wheel(directory, name, version, requires=()):
    """Write a metadata-only wheel pip can resolve without a network or build backend."""
    stem = f"{name}-{version}"
    info = f"{stem}.dist-info"
    with zipfile.ZipFile(directory / f"{stem}-py3-none-any.whl", "w") as archive:
        archive.writestr(
            f"{info}/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        metadata = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        archive.writestr(
            f"{info}/METADATA",
            metadata + "".join(f"Requires-Dist: {r}\n" for r in requires),
        )
        archive.writestr(f"{info}/RECORD", "")


class DoctorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.file = self.root / "requirements.txt"
        self.wheels = self.root / "wheelhouse"
        self.wheels.mkdir()
        wheel(self.wheels, "reports", "4.0", ["shared-lib>=2,<3"])
        wheel(self.wheels, "shared_lib", "1.8")
        wheel(self.wheels, "shared_lib", "2.1")

    def check(self, contents, attempts=8):
        self.file.write_bytes(contents)
        stream = StringIO()
        with redirect_stdout(stream):
            status = diagnose(self.file, self.wheels, 60, attempts)
        self.assertEqual(contents, self.file.read_bytes())
        return status, stream.getvalue()

    def test_real_pip_finds_and_rechecks_exact_single_edit(self):
        contents = b"\xef\xbb\xbf# generated\r\nreports==4.0\r\n\r\nShared_Lib == 1.8  # pinned\r\n"
        status, output = self.check(contents, attempts=1)
        self.assertEqual(status, 1)
        self.assertIn(f"{self.file}:2", output)
        self.assertIn(f"{self.file}:4", output)
        self.assertIn(
            "- Shared_Lib == 1.8  # pinned\n+ Shared_Lib == 2.1  # pinned", output
        )
        self.assertIn("depends on shared-lib", output)
        self.assertNotIn("VERIFIED_UNSAT", output)

    def test_resolved_baseline_ignores_installed_environment(self):
        status, output = self.check(b"reports==4.0\nshared-lib==2.1")
        self.assertEqual(status, 0)
        self.assertIn("No edit needed", output)

    def test_missing_wheel_is_inconclusive(self):
        with self.assertRaisesRegex(
            Inconclusive, "compatible wheel for missing-package==1.0"
        ):
            self.check(b"missing-package==1.0")

    def test_unsupported_lines_do_not_start_pip(self):
        for line in (
            "-r other.txt",
            "--index-url https://example.org",
            "pkg>=1.2",
            "x[extra]==1",
            'x==2; python_version<"3.12"',
            "x==1.*",
            "x @ https://example.org/x.whl",
        ):
            with self.subTest(line=line), patch.object(PipResolver, "resolve") as run:
                with self.assertRaisesRegex(Inconclusive, re.escape(f"{self.file}:3")):
                    self.check(("# header\na==1\n" + line).encode())
                run.assert_not_called()

    def test_original_failure_survives_unconfirmed_repin(self):
        conflict = Attempt(None, [], [])
        discovery = Attempt({"a": "2"}, [], [])
        with patch.object(
            PipResolver, "resolve", side_effect=[conflict, discovery, conflict]
        ) as resolve:
            status, output = self.check(b"a==1", attempts=1)
        self.assertEqual(status, 1)
        self.assertEqual(
            [call.args[0] for call in resolve.call_args_list],
            [["a==1"], ["a"], ["a==2"]],
        )
        self.assertIn("No single-pin edit confirmed", output)
        self.assertNotIn("+ a==2", output)

    def test_trials_keep_all_other_pins_and_respect_budget(self):
        conflict = Attempt(None, [], ["b"])
        with patch.object(
            PipResolver, "resolve", side_effect=[conflict, conflict]
        ) as resolve:
            status, output = self.check(b"a==1\nb==1", attempts=1)
        self.assertEqual(status, 1)
        self.assertEqual(resolve.call_args_list[1].args[0], ["a==1", "b"])
        self.assertIn("1 of 2", output)

    def test_network_failure_does_not_become_conflict(self):
        with self.assertRaises(Inconclusive):
            failed_attempt("Connection refused", [], self.file)

    def test_duplicate_pins_map_to_their_own_lines(self):
        self.file.write_text("a==1\na==2", encoding="utf-8")
        parsed = failed_attempt(
            "The conflict is caused by:\n    The user requested a==1\n"
            "    The user requested a==2\n\nERROR: ResolutionImpossible",
            read_pins(self.file),
            self.file,
        )
        self.assertEqual(
            parsed.causes,
            [
                f"The user requested a==1 ({self.file}:1)",
                f"The user requested a==2 ({self.file}:2)",
            ],
        )
