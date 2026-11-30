# Live pip and uv comparison

Can a downstream verifier explain the same failure observed with pip and uv?
This experiment runs both CLIs against one freshly created directory containing
only two pure-Python wheels, a 1.0 and a 2.0. Neither has dependencies or
environment markers. The input requirements are exact pins. There are no
indexes, installed-package inputs, builds, or resolver caches in the comparison.

## Reproduce

From the checkout, run `python research/run_live_pip_uv.py` with Python 3.11+
and uv on PATH. The recorded run used Linux, CPython 3.12.14, pip 26.2.2 and
uv 0.13.9. Once the tools are installed the experiment runs offline. It prints
JSON and exits nonzero if a resolver exit code, successful selection, proof,
minimality check, or incomplete-coverage control disagrees with expectation.

| Input pins for a | pip dry-run install report | uv compile pylock.toml | Independent result |
| --- | --- | --- | --- |
| 1.0 | Selected 1.0 | Selected 1.0 | VERIFIED_SAT |
| 2.0 | Selected 2.0 | Selected 2.0 | VERIFIED_SAT |
| 1.0 and 2.0 | Exit 1, no report | Exit 1, no lock | VERIFIED_UNSAT, both pins form a subset-minimal core |
| 3.0 | Exit 1, no report | Exit 1, no lock | VERIFIED_UNSAT, the unavailable pin alone forms a subset-minimal core |

The first two runs also exercise both one-pin deletions of the two-pin
conflict with the real CLIs. For the missing-version conflict, the verifier
independently checks the empty-premise deletion. It reads wheel metadata and
the input pins, with complete coverage attested by the experiment's exclusive
control of the directory. The verifier receives no resolver exit code,
diagnostic text, or selected-package output. With the same inventory and
unknown coverage it returns INSUFFICIENT_EVIDENCE in all four cases.

This demonstrates agreement for direct exact pins in one closed wheel
directory. In particular, the missing-version explanation requires knowing
that discovery was complete. Neither tested failure command produced a report
or lockfile from which to recover that fact. The experiment makes no inference
about other evidence interfaces, remote indexes, or transitive conflicts.
H2d remains partially supported.

## Maintainer requests (drafts)

The [outreach log](H2E_RESPONSE_LOG.md) records earlier contact with pip and
resolvelib maintainers and no successful uv contact. At the time of this
experiment, the [project RFC](https://github.com/Vaibhavs25/resolvewhy/issues/2)
had no comments. The mailbox was last checked in the recorded September
review. Check the original thread for a later reply before using the pip
follow-up. H2e remains untested.

### pip / resolvelib follow-up for the existing thread

Subject — Which layer can attest that candidate discovery finished?

Hi Damian,

I reduced my earlier question to an offline example. With only a 1.0 and a 2.0
wheel available, pip 26.2.2 selects either version when requested alone. Asking
for 3.0 exits 1 and produces no JSON install report. Our independent verifier
can explain the missing version because our experiment owns the complete
directory. If we remove that attestation, it declines to verify the conflict.

At the boundary between pip's finder and the resolvelib provider, is there a
supported way to tell a downstream consumer that discovery completed for a
specific package, source, environment and policy? If that distinction is only
available inside pip, which layer could accurately expose it? A pointer to an
existing interface or a case where such a claim would be unsound would answer
the question.

Vaibhav

### uv initial inquiry

Subject — Can a downstream consumer distinguish an exhausted candidate source from incomplete discovery?

Hi uv maintainers,

I ran uv 0.13.9 offline against a directory containing only a 1.0 and a 2.0
wheel. Compiling either exact pin produced a pylock.toml with the expected
version. Requesting 3.0 exited 1 without a lockfile. Our verifier could explain
that failure using the directory inventory. On a remote index, it would need
to distinguish a complete candidate list from a partial fetch.

Does uv expose that distinction in structured form for a failed resolution,
scoped to the applicable source and environment? If it is internal, is there a
specific case, such as index priority or authentication failure, where exporting
a simple completeness flag would be misleading? A code pointer or a
counterexample would help us define the boundary.

Vaibhav
