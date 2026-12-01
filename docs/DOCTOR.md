# Dependency Doctor

Run `resolvewhy doctor -r requirements.txt` when a pinned Python install fails. Doctor maps pip's reported causes to your file and looks for one exact pin you could change. It never writes to the input file. Its results describe pip resolution for the current interpreter, platform and package source. The independent [trace verifier](PUBLIC_API.md) is a separate API.

## Install and try it

Doctor is in the GitHub development version (Python 3.10–3.12). Install it into a virtual environment that uses the same Python version as your project. The runner needs pip 23 or newer in that environment.

```shell
python -m pip install --upgrade "pip>=23"
python -m pip install https://github.com/Vaibhavs25/resolvewhy/archive/refs/heads/main.zip
```

Save these two lines as `requirements.txt`:

```text
fastapi==0.115.6
starlette==0.45.2
```

Run `resolvewhy doctor -r requirements.txt`. The original pins conflict. On Linux with Python 3.12, pip selected `starlette==0.41.3` when the Starlette pin was relaxed, and a fresh dry run with that exact pin succeeded. Candidate versions can change as the index changes.

## What the command checks

1. Read UTF-8 requirements, preserving original line numbers. Blank lines, comments and ordinary exact pins such as `my-package==1.2.3` are supported. Includes, options, ranges, extras, markers, local paths, URLs and wildcard pins stop the check at the first unsupported line.
2. Run pip in a temporary directory with `--dry-run --ignore-installed --only-binary=:all:`. A successful baseline needs no edit. A missing wheel, unsupported pip report or failed index lookup can leave the check inconclusive.
3. For a dependency conflict, try relaxing one direct pin at a time. Doctor prioritizes packages named in pip's conflict description, then tries other input lines within the budget. All other direct pins stay fixed. If pip produces a candidate, Doctor pins that exact version and resolves the full file again before printing the diff.
4. Review a suggested change before applying it. Pip can pick a major upgrade or downgrade. A change in the public-case checks moved one package from 9.1.0 to 4.1.0. That resolved the dependency constraints, but its effect on application behavior is unknown. Transitive versions can change, too. Run your own tests after editing. Baseline and trial dry runs do not install packages into your project.

The default source is public PyPI. Package names are sent to that index. Pip configuration files and `PIP_*` environment overrides are ignored so settings such as `PIP_NO_DEPS` cannot turn off the dependency check. For private or offline projects, provide a trusted local directory containing the required wheels and their dependencies:

```shell
resolvewhy doctor -r requirements.txt --wheelhouse ./wheels
```

This selects pip's `--no-index --find-links` mode. Supply self-contained wheels without external direct references for a fully offline run. Source builds, arbitrary requirements-file syntax, and reproducing a remote machine's environment are outside this command's scope.

## Budgets and exit codes

`--max-pins 8` limits the number of direct pins tried. `--timeout 180` sets a total budget in seconds across all pip runs. If the search ends without a suggestion, other versions or a multi-line change may still resolve.

| Exit | Meaning |
| --- | --- |
| 0 | Pip resolved the original file. |
| 1 | Pip reported a conflict in the original file. Read the output for a tested suggestion or an unsuccessful search. |
| 2 | Invalid input, a timeout, or another problem prevented a complete diagnosis. |

## Field checks

See the [public case results](DOCTOR_CASES.md) for exact inputs, outcomes, and the limits of the comparison.
