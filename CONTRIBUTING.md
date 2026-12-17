# Contributing to Anvi Search

Thank you for evaluating and contributing to **Anvi Search** (`csearch`).

## Licensing & Contribution Terms

Anvi Search is published under the [Anvi Search Source-Available Evaluation & Commercial License](LICENSE):
- **Demo, Evaluation & Benchmarking:** Free for anyone to clone, build, test, and evaluate in non-production environments.
- **Commercial / Production Use:** Requires a Commercial License from **AarambhaX Lab**.
- By submitting a Pull Request, you agree that AarambhaX Lab may incorporate and distribute your contribution under both the Source-Available Evaluation License and AarambhaX Lab Commercial Licenses.

## Non-Negotiable Engineering Rules

Every PR is checked against strict automated architectural invariants:

1. **No Mocks Against Core Datastores:** Integration tests run against real PostgreSQL 17 and real Apache Solr 10.0.
2. **AST-Enforced Hexagonal Layering (`tests/test_layering.py`):**
   - `csearch.model` is pure zero-I/O Pydantic data.
   - `csearch.index` is the **only** package allowed to know Solr syntax.
   - Core packages must never import optional capabilities (`rules`, `experience`, `workbench`, `events`, `recommend`, `migrate`).
3. **Every Route Must Be Classified for Tenancy (`tests/api/test_isolation_boundary.py`):**
   - Any new FastAPI endpoint must either be added to `NO_TENANT_DATA` (with proof it carries zero tenant content) or `ISOLATION_TESTED` with a cross-tenant isolation test.
4. **Every Module Must Be Reachable (`tests/test_module_reachability.py`):**
   - Dead modules with zero production callers fail the test suite.
5. **100% Centralized Design Tokens (`tests/workbench/test_web_design_system.py`):**
   - Light Mode (`#faf7f0` Warm Paper) is default, harmonized with Dark Mode (`#161614` OLED Night).
   - Zero hardcoded `#hex` / `rgb()` / Tailwind palette classes (`indigo-*`, `gray-*`, `slate-*`) in `.tsx` components; all tokens live in `web/app/css/style.css` and must pass WCAG 2.2 AA and W3 APCA `Lc` floors.

## Local Verification Before Opening a PR

```bash
make lint
make build-web
make test
```
