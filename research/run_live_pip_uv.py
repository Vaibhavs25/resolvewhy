"""Offline pip/uv comparison on a closed, wheel-only domain (Python 3.11+)."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from copy import deepcopy
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from resolvewhy.trace import deserialize_trace
from resolvewhy.verification import verify


def make_wheel(directory, version):
    stem = f"a-{version}"
    info = f"{stem}.dist-info"
    files = {
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: a\nVersion: {version}\n\n".encode(),
        f"{info}/WHEEL": b"Wheel-Version: 1.0\nGenerator: resolvewhy\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = io.StringIO()
    rows = csv.writer(record)
    for name, data in files.items():
        digest = (
            base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            .rstrip(b"=")
            .decode()
        )
        rows.writerow((name, f"sha256={digest}", len(data)))
    rows.writerow((f"{info}/RECORD", "", ""))
    files[f"{info}/RECORD"] = record.getvalue().encode()
    with ZipFile(directory / f"{stem}-py3-none-any.whl", "w") as wheel:
        for name, data in files.items():
            wheel.writestr(ZipInfo(name), data)


def independent_check(wheels, pins, expected, complete=True):
    # Use the versioned canonical trace as a schema template. Replace its
    # example facts with the entire wheel inventory and the actual input pins.
    trace = json.loads((ROOT / "tests/fixtures/production_trace.json").read_bytes())
    (candidate,) = trace["candidates"]
    (artifact,) = trace["artifacts"]
    (domain,) = trace["candidate_domains"]
    trace["candidates"], trace["artifacts"] = [], []
    for path in sorted(wheels.iterdir()):
        with ZipFile(path) as wheel:
            (metadata_path,) = [
                n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")
            ]
            metadata = BytesParser().parsebytes(wheel.read(metadata_path))
        if metadata["Name"] != "a" or metadata.get_all("Requires-Dist"):
            raise ValueError(
                "experiment supports only dependency-free wheels of package a"
            )
        version = metadata["Version"]
        cid = f"candidate:a:{version}"
        trace["candidates"].append(
            dict(candidate, id=cid, version=version, source_ref="wheelhouse")
        )
        trace["artifacts"].append(
            dict(
                artifact, id=f"artifact:{version}", candidate_ref=cid, origin=path.name
            )
        )
    domain["candidate_refs"] = [c["id"] for c in trace["candidates"]]
    domain["scope"]["sources"] = ["wheelhouse"]
    if not complete:
        domain["coverage"].update(status="unknown", attestation=None)
    (runtime,) = trace["runtime_contexts"]
    runtime.update(
        id="env:host",
        os=sys.platform,
        architecture=platform.machine(),
        python_implementation=platform.python_implementation(),
        python_version=platform.python_version(),
        marker_values=[],
    )
    domain["runtime_context_ref"] = runtime["id"]
    trace["evaluation_domain"]["environment_refs"] = [runtime["id"]]
    trace["resolver"].update(name="resolvewhy-wheelhouse-inventory", version="1")
    (requirement,) = trace["requirements"]
    (constraint,) = trace["semantic_constraints"]
    (provenance,) = trace["provenance"]
    obs, coverage = trace["evidence_state"]["observations"]
    coverage["source_namespace"] = "wheelhouse-inventory"
    trace["requirements"], trace["semantic_constraints"], trace["provenance"] = (
        [],
        [],
        [],
    )
    trace["evidence_state"]["observations"] = [coverage]
    for version in pins:
        req, con, prov, fact = map(deepcopy, (requirement, constraint, provenance, obs))
        req.update(id=f"req:{version}", raw=f"a=={version}")
        req["constraint"]["version"] = version
        con["id"] = f"pin:{version}"
        con["literals"][0].update(value=version, candidate_ref=None)
        fact.update(id=f"input:{version}", source_namespace="input-pins")
        fact["supports_refs"][0]["id"] = con["id"]
        con["source_refs"][0]["id"] = req["evidence_refs"][0]["id"] = fact["id"]
        prov.update(id=f"prov:{version}", source_namespace="input-pins")
        prov["subject_ref"]["id"] = con["id"]
        trace["requirements"].append(req)
        trace["semantic_constraints"].append(con)
        trace["provenance"].append(prov)
        trace["evidence_state"]["observations"].append(fact)
    domain["requirement_refs"] = [req["id"] for req in trace["requirements"]]
    ids = [con["id"] for con in trace["semantic_constraints"]]
    trace["proof_claim"].update(
        status_claim=expected,
        premise_refs=ids,
        claimed_core_refs=ids if expected == "UNSAT" else [],
        subset_minimal_claim=expected == "UNSAT",
    )
    result = verify(deserialize_trace(json.dumps(trace).encode()))
    return result


def run_case(directory, wheels, pins, expected, uv, env):
    directory.mkdir()
    inputs = directory / "requirements.in"
    inputs.write_text("".join(f"a=={pin}\n" for pin in pins))
    common = ["--no-index", "--find-links", str(wheels), "--only-binary", ":all:"]
    commands = {
        "pip": [
            sys.executable,
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "install",
            "--ignore-installed",
            "--dry-run",
            "--report",
            "report.json",
            *common,
            "-r",
            str(inputs),
        ],
        "uv": [
            uv,
            "--no-config",
            "--offline",
            "--no-cache",
            "pip",
            "compile",
            "--python",
            sys.executable,
            *common,
            str(inputs),
            "-o",
            "pylock.toml",
        ],
    }
    observations = {}
    for tool, command in commands.items():
        run = subprocess.run(
            command, cwd=directory, env=env, capture_output=True, timeout=60
        )
        path = directory / ("report.json" if tool == "pip" else "pylock.toml")
        if run.returncode != (0 if expected == "SAT" else 1):
            raise RuntimeError(
                f"{tool} unexpected exit {run.returncode}: {run.stderr.decode()}"
            )
        selected = []
        if path.exists() and tool == "pip":
            selected = [
                (p["metadata"]["name"], p["metadata"]["version"])
                for p in json.loads(path.read_bytes())["install"]
            ]
        elif path.exists():
            selected = [
                (p["name"], p["version"])
                for p in tomllib.loads(path.read_text())["packages"]
            ]
        if expected == "SAT" and selected != [("a", pins[0])]:
            raise ValueError(f"{tool} unexpected selection {selected}")
        observations[tool] = dict(
            exit=run.returncode, structured_output=path.exists(), selected=selected
        )
    checked = independent_check(wheels, pins, expected)
    if checked.status_value != f"VERIFIED_{expected}" or (
        expected == "UNSAT" and not checked.minimality_verified
    ):
        raise ValueError(checked.to_dict())
    control = independent_check(wheels, pins, expected, complete=False)
    if control.status_value != "INSUFFICIENT_EVIDENCE":
        raise ValueError(control.to_dict())
    return dict(
        pins=pins,
        **observations,
        independent=checked.status_value,
        minimal_core=checked.core_ids,
        without_coverage=control.status_value,
    )


def main():
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("Install uv to run the live resolver comparison.")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "UV_"))}
    env.update(PIP_CONFIG_FILE=os.devnull, UV_PYTHON_DOWNLOADS="never")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        wheels = root / "wheels"
        wheels.mkdir()
        for version in ("1.0", "2.0"):
            make_wheel(wheels, version)
        cases = [
            ("pin-one", ["1.0"], "SAT"),
            ("pin-two", ["2.0"], "SAT"),
            ("disjoint-pins", ["1.0", "2.0"], "UNSAT"),
            ("missing-version", ["3.0"], "UNSAT"),
        ]
        results = {
            name: run_case(root / name, wheels, pins, expected, uv, env)
            for name, pins, expected in cases
        }
        print(
            json.dumps(
                dict(
                    python=platform.python_version(),
                    pip=subprocess.check_output(
                        [sys.executable, "-m", "pip", "--version"], text=True
                    ).split()[1],
                    uv=subprocess.check_output([uv, "--version"], text=True).split()[1],
                    cases=results,
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
