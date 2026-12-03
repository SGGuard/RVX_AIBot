# RVX_AIBot — Documentation Hub

> **Documentation status:** This hub replaces the legacy instructions previously published in this file. Older setup commands, configuration examples, API descriptions and feature lists in archived or historical documents must not be assumed to match the current implementation.

## Current technical status

RVX-010 was accepted with conditions (**ACCEPT WITH CONDITIONS**) on commit [`b436f85e291f`](https://github.com/SGGuard/RVX_AIBot/commit/b436f85e291f5fa92c523292150dd1584d5546f6).

This is not a production-readiness declaration and does not authorize production deployment or merging [PR #27](https://github.com/SGGuard/RVX_AIBot/pull/27).

## Current RVX-010 records

- [Known Issues](../KNOWN_ISSUES.md) — five accepted limitations and their closure conditions.
- [RVX-010 Validation Record](../RVX-010_VALIDATION.md) — acceptance status, SHA, test results, scope and caveats.
- [Project README](../README.md) — project overview and current status.

## Historical documentation warning

The former contents of this page included an old version number, a placeholder repository clone URL, a `main.py` launch instruction, an outdated single-provider description, and configuration/API examples that were not verified against the RVX-010 commit.

Those instructions are historical and must not be used as authoritative setup or API guidance without revalidation against the relevant source files and configuration at the intended commit.

In particular:

- Do not assume `python main.py` is a supported launch command.
- Do not assume all AI providers are active in every execution path.
- Do not assume Swagger UI or ReDoc are enabled in every environment.
- Do not treat example environment variables as a complete or authoritative configuration inventory.
- Do not infer runtime success from static configuration validation.

## Documentation evidence policy

Every material technical statement should identify the applicable commit or version and its evidence source. Distinguish static inspection, automated tests, runtime checks, external integration checks and production observations.

A successful test run applies only to its recorded commit, environment and scope. Unknown or untested behavior must remain explicitly marked as unknown or unverified.
