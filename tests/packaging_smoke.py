"""Artifact-only smoke test invoked from the packaging CI job."""

from __future__ import annotations

import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

from packaging.specifiers import SpecifierSet
from packaging.version import Version

import resolvewhy
from resolvewhy.explanation import build_explanation, render_explanation
from resolvewhy.solving import SemanticProblem
from resolvewhy.trace import TraceDecodeError, deserialize_trace
from resolvewhy.verification import verify


def main() -> None:
    fixture = files("resolvewhy").joinpath("production_trace.json")
    assert fixture.read_bytes() == Path(os.environ["RESOLVEWHY_SMOKE_FIXTURE"]).read_bytes()
    installed_root = Path(sys.prefix).resolve()
    package_path = Path(resolvewhy.__file__).resolve()
    assert package_path.is_relative_to(installed_root), package_path

    distribution = importlib.metadata.distribution("resolvewhy")
    assert distribution.metadata["Name"] == "resolvewhy"
    assert distribution.metadata["License-Expression"] == "MIT"
    assert "LICENSE" in distribution.metadata.get_all("License-File", [])
    license_path, = [path for path in distribution.files or () if str(path).endswith(".dist-info/licenses/LICENSE")]
    assert "MIT License" in distribution.locate_file(license_path).read_text(encoding="utf-8")
    assert distribution.version == os.environ["RESOLVEWHY_EXPECTED_VERSION"]
    requires_python = distribution.metadata.get("Requires-Python")
    assert requires_python is not None
    actual_python_support = SpecifierSet(requires_python)
    expected_python_support = SpecifierSet(">=3.10,<3.13")
    assert actual_python_support == expected_python_support
    for version in ("3.9", "3.10", "3.11", "3.12", "3.13", "3.14"):
        parsed_version = Version(version)
        assert (parsed_version in actual_python_support) == (
            parsed_version in expected_python_support
        )
    for version in ("3.10", "3.11", "3.12"):
        assert Version(version) in actual_python_support
    assert Version("3.13") not in actual_python_support

    # Exercise the installed console script, including wheel and sdist entry points.
    command = shutil.which("resolvewhy", path=str(Path(sys.executable).parent))
    assert command, "missing resolvewhy console script"
    help_text = subprocess.check_output([command, "doctor", "--help"], text=True)
    assert "--requirements" in help_text and "--wheelhouse" in help_text

    trace = deserialize_trace(fixture.read_bytes())
    assert verify(trace).status.value == "VERIFIED_SAT"

    conflict_payload = json.loads(fixture.read_text(encoding="utf-8"))
    conflict_payload["requirements"][0]["constraint"]["version"] = "2.0"
    conflict_payload["semantic_constraints"][0]["literals"][0]["value"] = "2.0"
    conflict_payload["proof_claim"]["status_claim"] = "UNSAT"
    conflict_trace = deserialize_trace(json.dumps(conflict_payload))
    conflict = verify(conflict_trace)
    assert conflict.status.value == "VERIFIED_UNSAT"

    problem = SemanticProblem.from_trace(
        conflict_trace,
        conflict_trace.semantic_constraints,
        conflict_trace.runtime_contexts,
        conflict_trace.proof_claim.quantifier,
    )
    assert render_explanation(build_explanation(problem, conflict))

    try:
        deserialize_trace(b'{"schema":"resolvewhy-trace/invalid"}')
    except TraceDecodeError:
        pass
    else:
        raise AssertionError("malformed serialized input was accepted")

    incomplete_payload = json.loads(fixture.read_text(encoding="utf-8"))
    incomplete_payload["evidence_state"]["overall"] = "incomplete"
    incomplete = verify(deserialize_trace(json.dumps(incomplete_payload)))
    assert incomplete.status.value == "INSUFFICIENT_EVIDENCE"


if __name__ == "__main__":
    main()
