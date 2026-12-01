# Release checklist

Complete every item before publishing a release. Record command output and
tool versions in the release notes or audit report.

## CI-enforced gates

For a proposed commit, GitHub Actions runs on every push and pull request:

- pinned Ruff and mypy checks on Linux Python 3.12;
- production/adapter tests, research tests, the network-free reproducibility
  harness, and bounded-performance regression coverage on Linux and Windows
  Python 3.10, 3.11, and 3.12;
- Bandit and strict dependency audits, including base and optional adapter
  environments; and
- wheel/sdist builds, metadata validation, isolated external artifact smoke
  tests, and `pip check` on Python 3.10, 3.11, and 3.12.

CI success is evidence only for the commit tested. It does not create a tag,
publish a package, establish an SLO, add a wall-clock timeout or telemetry
guarantee, establish universal resolver compatibility, or change H2e from
**NOT TESTED**.

## Release-candidate decision

Before proposing a release candidate, require a successful CI run for the
candidate commit, every mandatory production-readiness row to be `PASS`, this
checklist to remain accurate, a clean reviewed tree, and explicit approval.
Release tags and package publication require separate authorization.

For `0.1.0rc1`, confirm that package metadata declares Python
`>=3.10,<3.13`, public documentation names Python 3.10–3.12 as the supported
range, and artifact builds use `setuptools==84.0.0` plus the exact versions in
`packaging-requirements.txt`. Record artifact filenames, sizes, SHA-256 hashes,
and the actual tool versions. These pins make the build toolchain repeatable;
they do not by themselves establish bit-for-bit reproducible artifacts.

- [ ] Review the production-readiness contract; every mandatory row is PASS.
- [ ] Run production unit and adapter tests on Linux and Windows for Python
      3.10, 3.11, and 3.12.
- [ ] Run research tests and the network-free reproducibility harness.
- [ ] Run configured linting, type checking, Bandit static analysis, and
      pip-audit dependency scans for both base and optional adapter environments.
- [ ] Build both wheel and source distribution from a clean checkout.
- [ ] Confirm candidate version, Python support range, pinned backend, and
      pinned artifact-validation toolchain in built metadata and CI.
- [ ] Install the wheel in an isolated environment outside the repository and
      run the documented public-API smoke test.
- [ ] Verify optional adapter dependencies and unsupported-semantics failures.
- [ ] Review trace size/depth/node and solver evaluation limits.
- [ ] Review README, limitations, SECURITY.md, and H2e wording for claims.
- [ ] Inspect the final diff for unrelated changes and confirm the working tree
      is clean.
- [ ] Obtain explicit approval before pushing release commits or tags.

## Verification record for v0.1.0rc1

The tagged revision is `06169d056037b5c44eae0e0d6ff8c66af18b3ab1`.
The checklist above is reusable for future candidates. The results below apply
to this revision.

- [x] All 11 [CI jobs](https://github.com/Vaibhavs25/resolvewhy/actions/runs/46364071327) passed, including Linux and Windows tests on Python 3.10–3.12, research reproducibility, quality and security checks, and isolated wheel and sdist installation tests.
- [x] Reviewed the production-readiness contract, README, security policy, documented limitations, candidate merge diff and clean tagged checkout. The release covers the documented finite fragment. H2e remains untested.
- [x] Confirmed the documented limits in the implementation: 2 MiB, depth 64, 200,000 JSON values, a default 100,000 search states and 128 core solver invocations.
- [x] Verified the original Python 3.12 CI artifact archive (ID `15351253369`), both distribution digests and the build commit. The wheel metadata declares version `0.1.0rc1`, Python `>=3.10,<3.13` and the `pip-resolvelib` extra.
- [x] Installed the original wheel in a fresh Python 3.12.14 environment outside the source checkout. The README example returned `VERIFIED_SAT` and `pip check` reported no broken requirements.

The original build recorded Python 3.12.16, pip 26.2.1, build 1.6.1 and twine 7.0.0. The sdist pins setuptools 84.0.0.

| Distribution | Bytes | SHA-256 |
| --- | ---: | --- |
| `resolvewhy-0.1.0rc1-py3-none-any.whl` | 69,860 | `326c7b4ef091f01308e0446f289be546ad92abd750929e26182ef9bfe295ceca` |
| `resolvewhy-0.1.0rc1.tar.gz` | 88,377 | `7ace91c77c52c4c93c7545543859b03802bd83cdd3060c7d3a983bdb107168df` |

- [x] Published the wheel and sdist to [PyPI](https://pypi.org/project/resolvewhy/0.1.0rc1/) in [the release workflow](https://github.com/Vaibhavs25/resolvewhy/actions/runs/46365704261/attempts/2). Both public SHA-256 digests matched the table above.
- [x] Installed `resolvewhy==0.1.0rc1` from public PyPI in a fresh Python 3.12.14 environment. `pip check` passed and the README example returned `VERIFIED_SAT`.
- [x] Added the verified PyPI installation command to the README.
- [x] Published the [GitHub pre-release](https://github.com/Vaibhavs25/resolvewhy/releases/tag/v0.1.0rc1) with the original wheel, sdist, SHA256SUMS and BUILD-INFO.txt. Both distribution digests on GitHub match the table above. Downloaded the public wheel and verified it in a fresh Python 3.12 environment. The README example returned `VERIFIED_SAT` and `pip check` passed.
