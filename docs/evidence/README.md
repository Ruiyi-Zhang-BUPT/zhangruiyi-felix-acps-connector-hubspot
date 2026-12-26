# Evidence — TDD red → green

- `red.txt` — the test suite written before `src/` and `acps-connector.json` existed; pytest fails at
  collection with `ModuleNotFoundError` for the connector module.
- `green.txt` — the same suite after the implementation and manifest were added; includes
  `tests/test_runtime_contract.py`, which loads `acps-connector.json` through the shared
  `acps_refactored.native_runtime.connector_contract.load_manifests` when `acps-refactored/src`
  is on `PYTHONPATH` (the test is skipped otherwise).

The tests use a loopback `http.server` fixture (or a temporary SQLite file for the database
connector). They are offline and never use real credentials. Passing them is contract evidence,
not a real external call: see `docs/acceptance/README.md` for the G4 credential gap.
