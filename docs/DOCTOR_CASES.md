# Doctor field checks

Ten reduced inputs from public dependency-conflict reports were checked on Linux x86_64, CPython 3.12.14, with pip 26.2.1 on 1 December 2026. Each input contains the published pins involved in the reported disagreement. Other application dependencies were omitted. The Home Assistant constraint was represented as a direct pin. These runs used public PyPI wheels and today's package metadata for that environment.

For the comparison, plain pip ran with `install --dry-run --ignore-installed --only-binary=:all:` on each input. Doctor ran against the same index, pins and interpreter with a 300-second budget. Plain pip reported a dependency conflict in nine cases. In all nine, Doctor printed a line-numbered edit and pip resolved the complete reduced input with that exact replacement. Both tools stopped on an unavailable wheel in the tenth case. The input files stayed byte-for-byte identical.

| Public report | Input pins in file order | Doctor result |
| --- | --- | --- |
| [pip-9818](https://github.com/pypa/pip/issues/9818) | `botocore==1.20.52`, `urllib3==1.24.2` | Replace line 2 with `urllib3==1.26.20` |
| [pip-14193](https://github.com/pypa/pip/issues/14193) | `botocore==1.29.0`, `urllib3==2.7.0` | Replace line 2 with `urllib3==1.26.20` |
| [fastapi-13246](https://github.com/fastapi/fastapi/discussions/13246) | `fastapi==0.115.6`, `starlette==0.45.2` | Replace line 2 with `starlette==0.41.3` |
| [spotifyte-5](https://github.com/rohankishore/Spotifyte/issues/5) | `fastapi==0.109.2`, `starlette==0.37.1` | Replace line 2 with `starlette==0.36.3` |
| [stability-829](https://github.com/LykosAI/StabilityMatrix/issues/829) | `fastapi==0.104.1`, `gradio==4.40.0`, `pydantic==1.10.15` | Replace line 3 with `pydantic==2.14.4` |
| [stability-787](https://github.com/LykosAI/StabilityMatrix/issues/787) | `fastapi==0.104.1`, `gradio==4.39.0`, `pydantic==1.10.15` | Replace line 3 with `pydantic==2.14.4` |
| [hunyuan-95](https://github.com/Tencent-Hunyuan/HunyuanVideo/issues/95) | `gradio==4.43.0`, `urllib3==1.26.6` | Replace line 2 with `urllib3==2.8.0` |
| [ha-101948](https://github.com/home-assistant/core/issues/101948) | `pydantic-extra-types==2.1.0`, `pydantic==1.10.12` | Replace line 2 with `pydantic==2.14.4` |
| [gptvup-2](https://github.com/jiran214/GPT-vup/issues/2) | `bilibili-api==9.1.0`, `urllib3==1.25.11` | Replace line 1 with `bilibili-api==4.1.0` |
| [mobsf-2215](https://github.com/MobSF/Mobile-Security-Framework-MobSF/issues/2215) | `mitmproxy==6.0.2`, `click==8.0.1` | Incomplete. Pip could not find an eligible wheel for `blinker>=1.4,<1.5`. |

To repeat a row, write its input pins to a new file, one pin per line, and run `resolvewhy doctor -r requirements.txt --timeout 300`. Selected versions can change with Python, platform and index contents. Some reports describe the same conflict in different projects or releases. Application tests, original deployment environments and developer completion times were outside this check.
