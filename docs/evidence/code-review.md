# Two-axis code review — zhangruiyi-felix-acps-connector-hubspot

Fixed point: the initial commit (`HEAD`), so the reviewed change set is the whole tree. This pass ran after the TDD green state.
Method: two fresh-context reviewers, Standards axis and Spec axis, reviewed independently; findings were aggregated here without reranking across axes. Both reviewers verified the manifests load through `load_manifests(..., aic_salt="0x1234")`, `capabilities()` equals the manifest, the test counts, and the clean tree.

## Standards

- Hard violations: none.
- Cross-cutting (J13): `_NoRedirect`, the urllib request block, `_LOOPBACK_HOSTS` and the three exception classes are near-verbatim across the HTTP repos. Accepted trade-off: independent repos must be installable/versioned alone; the safety logic is small and covered by the same tests in each repo.
- Low real bug (fixed): `_limit` accepted an arbitrarily long digit string and `int(raw)` raised a bare `ValueError` instead of `ConnectorInputError`. Fixed with a 6-digit cap and a regression test (TDD slice: `docs/evidence/red-limit-edge.txt` -> 36 passed).
- Judgement calls: J3 validation is looser than the schema (numeric string and explicit `null` accepted for `limit`; `after: null` accepted); J4 numeric-string tolerance has no schema basis (documented in spec for compatibility). Left as-is.
- Verdict: **PASS** (0 hard violations, 1 low real bug fixed).

## Spec

- Missing/partial requirements: none.
- Scope creep: optional `HUBSPOT_BASE_URL` (documented for loopback fixtures / controlled proxies; not a credential) — accepted as benign.
- Implemented wrong: none; `limit` accepting digit strings is documented in spec.
- Doc-accuracy findings fixed: loader command path; ticket 03 mentioned HTTP 500 untested (now says HTTP 401 与 302); fixture/auth wording.
- Verdict: **PASS**.

## Summary

Standards: 0 hard violations; 2 low real bugs across the five repos (hubspot, github `_limit`), both fixed with regression tests. Spec: 0 missing mandatory requirements; only documentation/verification-command accuracy findings, all fixed.
