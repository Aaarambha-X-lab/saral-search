# Security Policy — Anvi Search (`csearch`)

## Supported Versions

| Version | Supported | Notes |
|---|---|---|
| `0.1.x` (`master`) | Yes | Active self-hosted In-VPC release line |

## Security Architecture Highlights

- **Zero Outbound Telemetry / In-VPC Isolation:** Anvi Search makes zero outbound network requests at runtime (verified by `tests/workbench/test_web_design_system.py` and `tests/workbench/test_design_system.py`). Even commercial license verification (`src/csearch/auth/licensing.py`) executes 100% offline via RSA-2048 public-key cryptography.
- **Non-Spoofable Tenant Credentials:** API tenancy derives exclusively from `Authorization: Bearer sk_live_<key_id>_<secret>` (or session-bound `WorkbenchProfile` in `/workbench/`). Every route is classified and verified in `tests/api/test_isolation_boundary.py`.
- **Atomic Audit Trail:** Every merchandising rule, synonym, page, and API key mutation writes an immutable `audit_log` row inside the exact same PostgreSQL transaction.
- **CycloneDX 1.6 SBOM & Continuous CVE Auditing:** Generated on every push and weekly via `.github/workflows/security.yml` and `./ops/bin/sbom.sh`.

For the full threat model, SIG/CAIQ gap analysis, and In-VPC deployment hardening checklist, see:
- [docs/SECURITY.md](docs/SECURITY.md)
- [docs/HARDENING.md](docs/HARDENING.md)
- [docs/PRIVACY.md](docs/PRIVACY.md)

## Reporting a Vulnerability

**Please do NOT report security vulnerabilities through public GitHub issues.**

Instead, report suspected vulnerabilities privately via GitHub's **Private Vulnerability Reporting** ("Report a vulnerability" under the **Security** tab of [Aaarambha-X-lab/saral-search](https://github.com/Aaarambha-X-lab/saral-search/security)).

Include:
1. The affected endpoint, module, or configuration setting.
2. Minimal reproduction steps or proof-of-concept request.
3. Assessment of tenant-isolation, authentication, or data-integrity impact.

We acknowledge valid reports within **48 hours** and target patch releases within **72 hours** for Critical (`CVSS >= 9.0`) findings reachable in supported In-VPC configurations.
