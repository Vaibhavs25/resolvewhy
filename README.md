# ResolveWhy

**Which Python package requirements conflict, and how can you check the explanation?** ResolveWhy reads a structured record of a dependency-resolution problem, checks the requirements against the recorded candidates, and explains the result. Someone else can replay that check without the original resolver or access to the package index.

[Diagnose a failed install](#diagnose-a-failed-install) · [Library quick start](#installation-and-quick-start) · [Who uses it?](#who-uses-it) · [Bring your own trace](#bring-your-own-trace) · [Python API](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/PUBLIC_API.md)

![Two requirements for pkg. Version 1.0 satisfies the requirement below 2.0. Version 2.0 satisfies the requirement at or above 2.0. Neither version satisfies both.](https://raw.githubusercontent.com/Vaibhavs25/resolvewhy/main/docs/assets/version-conflict.png)

In this example, one requirement asks for `pkg >= 2.0` and another for `pkg < 2.0`. The trace records two available versions, 1.0 and 2.0. ResolveWhy checks both candidates and verifies that the two requirements conflict. It also checks that removing either requirement makes the remaining one satisfiable. That's what **subset-minimal** means here. [Inspect the example trace](https://github.com/Vaibhavs25/resolvewhy/blob/main/examples/version-conflict.json)

## Diagnose a failed install

If your project has a pinned `requirements.txt`, **Doctor** can test a one-line fix with pip. This command is available in the development version on GitHub. Install it with Python 3.10–3.12 in a separate virtual environment matching the Python version of the failing project:

```bash
python -m pip install https://github.com/Vaibhavs25/resolvewhy/archive/refs/heads/main.zip
resolvewhy doctor -r requirements.txt
```

For example, `fastapi==0.115.6` on line 1 requires Starlette below 0.42, while line 2 pins `starlette==0.45.2`. Doctor reproduced the conflict and checked this edit with both requirements present:

```diff
- starlette==0.45.2
+ starlette==0.41.3
```

Doctor checks resolution for the active Python and platform. You review the diff, edit the file and run your application tests. The command accepts exact pins and uses public PyPI by default. A local wheelhouse is also supported. [Doctor usage, outcomes and validation](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/DOCTOR.md)

## Installation and quick start

Install the [0.1.0rc1 release candidate](https://pypi.org/project/resolvewhy/0.1.0rc1/) with **Python 3.10, 3.11 or 3.12**. The core library has no third-party runtime dependencies.

```bash
python -m pip install resolvewhy==0.1.0rc1
```

**Try it immediately.** Run this Python snippet from any directory. The example trace ships inside the wheel.

```python
from importlib.resources import files
from resolvewhy.verification import verify_serialized

trace = files("resolvewhy").joinpath("production_trace.json").read_bytes()
result = verify_serialized(trace)
print(result.status.value)
```

The example prints `VERIFIED_SAT`. At least one candidate selection satisfies the requirements in the recorded environment.

**Replay the conflict above.** Save the [raw example file](https://raw.githubusercontent.com/Vaibhavs25/resolvewhy/main/examples/version-conflict.json) as `version-conflict.json`. Run this from the folder where you saved it.

```python
from pathlib import Path
from resolvewhy.verification import verify_serialized

result = verify_serialized(Path("version-conflict.json").read_bytes())
print(result.status.value)
print("Conflicting requirements:", ", ".join(result.core_ids))
print("Subset-minimal:", result.minimality_verified)
```

```text
VERIFIED_UNSAT
Conflicting requirements: c:ge, c:lt
Subset-minimal: True
```

The IDs point back to the two constraints in the JSON. To see the premises, candidates, evidence references and a readable verdict together, [render the full explanation](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/PUBLIC_API.md#render-a-report-from-a-trace).

## Who uses it?

| If you are a… | What you can do |
| --- | --- |
| Packaging or developer-tool author | Capture structured resolver events and show users which requirements explain a failed resolution. |
| Build or CI engineer | Save a trace with a failed build. A teammate can check the same version conflict later, even if the package index has changed. |
| Python library maintainer | Ask for a trace with a dependency bug report. Inspect the exact version bounds and environment before changing a requirement. |
| Researcher or educator | Construct small package graphs, change a constraint, and check how the verdict or the conflicting set changes. |

## Bring your own trace

**If you already have a ResolveWhy JSON trace**, pass its bytes to `verify_serialized`, as in the conflict example. Use `result.category.value` for decisions in code, `result.issues` for diagnostics, or `result.to_json()` to save a report. Keep the input trace as well so others can replay the check. [Trace format](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/PRODUCTION_TRACE_FORMAT.md)

**If you're building on resolvelib**, install the optional adapter and wrap your provider with the documented capture API. Supply the runtime context, package sources and evidence about which candidates were available. A plain `pip install` error message lacks the structured evidence the verifier needs. [Adapter integration guide](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/ADAPTER_PIP_RESOLVELIB.md)

```bash
python -m pip install "resolvewhy[pip-resolvelib]==0.1.0rc1"
```

| Verdict | How to read it |
| --- | --- |
| `VERIFIED_SAT` | A valid selection exists within the recorded scope. |
| `VERIFIED_UNSAT` | The requirements cannot all hold in that scope. Check `minimality_verified` before describing a reported conflict as subset-minimal. |
| `INSUFFICIENT_EVIDENCE` | A conclusion is unavailable. Inspect the diagnostic category for missing evidence, unsupported rules or a resource limit. |
| `INVALID_TRACE` | The evidence failed validation. Inspect the issue codes before retrying. |
| `INTERNAL_ERROR` | A safe verification entry point caught an unexpected implementation failure. |

## Scope and research

This release is a **Python library** for finite, explicitly recorded candidate sets and environments. It supports documented version comparisons, parent-linked dependencies, selected markers and extras, and scope-specific coverage and provenance. Full pip compatibility, arbitrary build backends, complete lockfile semantics and unbounded environment reasoning remain outside the verified scope. The published 0.1.0rc1 package exposes Python APIs. The development version also includes the pip-based Doctor command described above. [Limitations](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/LIMITATIONS.md)

The offline research harness replays 18 serialized fixtures, including two subset-minimal conflict checks, and runs 250 mutation cases and a 256-world projection experiment. These are repeatable checks over the recorded cases. Portability is partially supported in the tested cases (H2d). External maintainer validation (H2e) remains untested. [Reproducibility index](https://github.com/Vaibhavs25/resolvewhy/blob/main/research/REPRODUCIBILITY_INDEX.md) · [Research findings](https://github.com/Vaibhavs25/resolvewhy/blob/main/research/FINAL_RESEARCH_SYNTHESIS.md)

Run the research harness offline from a repository checkout.

```bash
python research/run_reproducibility.py
```

## Project resources

- **Use the library** · [Python API and diagnostics](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/PUBLIC_API.md) · [Solver and conflict extraction](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/PRODUCTION_SOLVER.md) · [Explanation format](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/PRODUCTION_EXPLANATION.md)
- **Get the release** · [PyPI](https://pypi.org/project/resolvewhy/) · [GitHub downloads and checksums](https://github.com/Vaibhavs25/resolvewhy/releases/tag/v0.1.0rc1) · [Release checklist](https://github.com/Vaibhavs25/resolvewhy/blob/main/docs/RELEASE_CHECKLIST.md)
- **Work on ResolveWhy** · [Development setup and tests](https://github.com/Vaibhavs25/resolvewhy/blob/main/CONTRIBUTING.md) · [Report a security issue](https://github.com/Vaibhavs25/resolvewhy/blob/main/SECURITY.md) · [MIT license](https://github.com/Vaibhavs25/resolvewhy/blob/main/LICENSE)
