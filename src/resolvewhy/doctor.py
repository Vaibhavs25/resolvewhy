"""Diagnose exact pins by asking pip to resolve baseline and counterfactual inputs."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess  # nosec B404
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

NAME = r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"
VERSION = r"[0-9][A-Za-z0-9.!+_-]*"
PIN = re.compile(rf"(?P<name>{NAME})\s*==\s*(?P<version>{VERSION})", re.ASCII)
CAUSE = re.compile(
    rf"(?P<parent>{NAME}) (?P<version>{VERSION}) depends on (?P<child>{NAME})(?P<bounds>[<>=!~0-9a-zA-Z.,*+_ ()-]*)"
)
REQUEST = re.compile(
    rf"The user requested (?P<name>{NAME})(?:\s*==\s*(?P<version>{VERSION}))?"
)


class Inconclusive(Exception):
    """The inputs or available pip evidence are insufficient for this check."""


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass(frozen=True)
class Pin:
    name: str
    version: str
    line: int
    original: str
    start: int
    end: int

    def edited(self, version: str) -> str:
        return self.original[: self.start] + version + self.original[self.end :]


def read_pins(path: Path) -> list[Pin]:
    pins = []
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        requirement = re.split(r"(?:^|\s)#", raw, maxsplit=1)[0].rstrip()
        if not requirement.strip():
            continue
        match = PIN.fullmatch(requirement, len(requirement) - len(requirement.lstrip()))
        if not match:
            raise Inconclusive(
                f"{path}:{number}: expected a single name==version pin. "
                "Ranges, extras, URLs, markers, pip options and includes are unsupported."
            )
        pins.append(
            Pin(match["name"], match["version"], number, raw, *match.span("version"))
        )
    if not pins:
        raise Inconclusive(f"{path}: no package pins found.")
    return pins


@dataclass
class Attempt:
    versions: dict[str, str] | None
    causes: list[str]
    priorities: list[str]


def failed_attempt(log: str, pins: list[Pin], path: Path) -> Attempt:
    if "ResolutionImpossible" not in log or "The conflict is caused by:" not in log:
        if "No matching distribution found" in log:
            missing = re.search(
                rf"^ERROR: No matching distribution found for ({NAME}[<>=!~0-9a-zA-Z.,*+_-]*)$",
                log,
                re.MULTILINE,
            )
            detail = f" for {missing[1]}" if missing else ""
            raise Inconclusive(
                f"pip could not select a compatible wheel{detail}. Check the pin, Python "
                "version, platform and package source."
            )
        if "no such option: --" in log or "No module named pip" in log:
            raise Inconclusive(
                "This command needs pip 23 or newer in the active interpreter."
            )
        raise Inconclusive(
            "pip could not complete resolution. Check pip, index connectivity and wheel availability."
        )

    by_name: dict[str, list[Pin]] = {}
    for pin in pins:
        by_name.setdefault(canonical(pin.name), []).append(pin)
    causes: list[str] = []
    priorities: list[str] = []
    parents: list[str] = []
    for line in log.partition("The conflict is caused by:")[2].strip().splitlines():
        if not line.strip():
            break
        line = line.strip()
        requested = REQUEST.fullmatch(line)
        edge = CAUSE.fullmatch(line)
        if requested:
            priorities.append(canonical(requested["name"]))
        if edge:
            parents.append(canonical(edge["parent"]))
            priorities.append(canonical(edge["child"]))
        matched = requested or edge
        if matched is not None:
            name = matched["name"] if requested else matched["parent"]
            locations = [
                f"{path}:{p.line}"
                for p in by_name.get(canonical(name), [])
                if matched["version"] in (None, p.version)
            ]
            context = f" ({', '.join(locations)})" if locations else ""
            causes.append(line + context)
    return Attempt(
        None, list(dict.fromkeys(causes)), list(dict.fromkeys(priorities + parents))
    )


class PipResolver:
    def __init__(self, directory: Path, wheelhouse: Path | None, deadline: float):
        self.directory = directory
        self.deadline = deadline
        self.source = (
            ["--no-index", "--find-links", str(wheelhouse)]
            if wheelhouse
            else ["--index-url", "https://pypi.org/simple"]
        )

    def resolve(self, requirements: list[str], pins: list[Pin], path: Path) -> Attempt:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise Inconclusive(
                "Time budget reached. Increase --timeout to continue checking."
            )
        report = self.directory / "report.json"
        report.unlink(missing_ok=True)
        req = self.directory / "requirements.txt"
        req.write_text("\n".join(requirements) + "\n", encoding="utf-8")
        command = [
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--disable-pip-version-check",
            "--no-color",
            "--no-input",
            "install",
            "--dry-run",
            "--ignore-installed",
            "--only-binary=:all:",
            "--progress-bar",
            "off",
            "--retries",
            "1",
            "--report",
            str(report),
            *self.source,
            "-r",
            str(req),
        ]
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
        env["PIP_CONFIG_FILE"] = os.devnull
        try:
            # Execute the active interpreter with fixed argv. Pins are validated file data.
            run = subprocess.run(  # nosec B603
                command,
                cwd=self.directory,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=remaining,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise Inconclusive(
                "Time budget reached. Increase --timeout to continue checking."
            ) from exc
        if run.returncode:
            return failed_attempt(run.stdout, pins, path)
        try:
            data = json.loads(report.read_bytes())
            if data["version"] != "1":
                raise ValueError("unknown report version")
            versions = {
                canonical(item["metadata"]["name"]): item["metadata"]["version"]
                for item in data["install"]
            }
            if not all(isinstance(v, str) for v in versions.values()) or not all(
                canonical(p.name) in versions for p in pins
            ):
                raise ValueError("incomplete report")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise Inconclusive(
                "pip returned an incomplete or unsupported installation report."
            ) from exc
        return Attempt(versions, [], [])


def diagnose(path: Path, wheelhouse: Path | None, timeout: int, max_pins: int) -> int:
    pins = read_pins(path)
    if wheelhouse is not None:
        wheelhouse = wheelhouse.resolve()
        if not wheelhouse.is_dir():
            raise Inconclusive("--wheelhouse needs an existing directory of wheels.")
    requirements = [f"{p.name}=={p.version}" for p in pins]
    environment = f"Python {sys.version.split()[0]} on {sys.platform}"
    print(
        f"Checking {path} with {environment} ({wheelhouse or 'public PyPI'}, wheels only).",
        flush=True,
    )
    with tempfile.TemporaryDirectory(prefix="resolvewhy-") as tmp:
        resolver = PipResolver(Path(tmp), wheelhouse, time.monotonic() + timeout)
        baseline = resolver.resolve(requirements, pins, path)
        if baseline.versions is not None:
            print("pip resolved the original pins. No edit needed.")
            return 0
        print("pip reported a dependency conflict.")
        for cause in baseline.causes:
            print(f"  {cause}")
        order = {name: i for i, name in enumerate(baseline.priorities)}
        ranked = sorted(
            range(len(pins)),
            key=lambda i: order.get(canonical(pins[i].name), len(order)),
        )
        incomplete = False
        for i in ranked[:max_pins]:
            pin = pins[i]
            trial = requirements.copy()
            trial[i] = pin.name
            try:
                proposal = resolver.resolve(trial, pins, path)
                if proposal.versions is None:
                    continue
                version = proposal.versions[canonical(pin.name)]
                if not re.fullmatch(VERSION, version) or version == pin.version:
                    continue
                exact = requirements.copy()
                exact[i] = f"{pin.name}=={version}"
                if resolver.resolve(exact, pins, path).versions is None:
                    continue
            except Inconclusive:
                if time.monotonic() >= resolver.deadline:
                    raise
                incomplete = True
                continue
            print(f"\nOne edit passed a fresh pip resolution ({path}:{pin.line}):")
            print(f"- {pin.original}\n+ {pin.edited(version)}")
            print("No files changed. Application tests were not run.")
            return 1
        count = min(len(pins), max_pins)
        print(
            f"No single-pin edit confirmed after trying {count} of {len(pins)} pin(s)."
        )
        if incomplete:
            print("At least one trial could not complete.")
        print("Other versions or multi-line edits may still work.")
        return 1


def positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="resolvewhy", description="Python dependency diagnostics"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    doctor = sub.add_parser("doctor", help="Test one exact pin change with pip")
    doctor.add_argument(
        "-r",
        "--requirements",
        type=Path,
        required=True,
        help="UTF-8 file of name==version pins",
    )
    doctor.add_argument(
        "--wheelhouse",
        type=Path,
        help="Resolve from a local wheel directory instead of PyPI",
    )
    doctor.add_argument(
        "--max-pins",
        type=positive,
        default=8,
        help="Maximum pins to try changing (default: 8)",
    )
    doctor.add_argument(
        "--timeout",
        type=positive,
        default=180,
        help="Total resolver time budget in seconds (default: 180)",
    )
    args = parser.parse_args()
    try:
        return diagnose(args.requirements, args.wheelhouse, args.timeout, args.max_pins)
    except (Inconclusive, OSError, UnicodeError) as exc:
        print(f"Check incomplete: {exc}", file=sys.stderr)
        return 2
