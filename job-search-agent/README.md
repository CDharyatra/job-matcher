# jobagent (package)

The full setup guide — install, credentials, resume, running, scheduling — is in the
repository root [README](../README.md).

This folder contains the Python package, the 242-board registry, tests, docs, and the
Windows scheduler wrapper.

## Configuration

| File | Contents |
|---|---|
| `config.yaml` | Generic defaults (model chains, thresholds, caps) |
| `config.local.yaml` | Your titles, skills, cities, pay floor, schedule (gitignored) |
| `.env` | API keys and Gmail app password (gitignored) |
| `candidate_facts.yaml` | Private form facts and resume path (gitignored) |
| `companies.yaml` | Company registry; edit to add or remove boards |

`config.local.yaml` is deep-merged over `config.yaml` at load time. Lists replace
wholesale. `jobagent init` creates it from `templates/config.local.example.yaml`.

## Developer commands

```powershell
python -m pip install -e ".[dev]"
python -m pytest
python -m jobagent.cli doctor
python -m jobagent.cli resume
python -m jobagent.cli intent
python -m jobagent.cli collect
python -m jobagent.cli run
python -m jobagent.cli eval
```

## Docs

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — layers, data flow, invariants
- [`docs/MODELS.md`](docs/MODELS.md) — free model ids, routing, privacy gate
- [`docs/COMPANIES.md`](docs/COMPANIES.md) — provider adapters and the registry
- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) — 70/90 rules and account risk
- [`docs/RUNBOOK.md`](docs/RUNBOOK.md) — failure playbooks
- [`docs/EVALUATION.md`](docs/EVALUATION.md) — precision gate and test coverage
- [`docs/COST.md`](docs/COST.md) — the $0 proof