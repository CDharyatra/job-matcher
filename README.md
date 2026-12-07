# jobagent — a local, $0.00 job-search operating system

A single-user tool that collects fresh jobs from **242 company career sites** and
**Naukri**, scores them against your resume, **emails a ranked shortlist**, and can
**auto-apply on Naukri** when your own 70/90 rules say apply. It runs on your machine,
in your own logged-in browser, on your own accounts, and costs **nothing**.

Company portals are **read-only**: the tool never submits Greenhouse, Lever, Ashby,
Workday, SmartRecruiters, Workable, TalentBrew/Radancy, Amazon, or Netflix forms.
Matches there are emailed to you with direct links so you can submit manually.

> **Read [`job-search-agent/docs/USER_GUIDE.md`](job-search-agent/docs/USER_GUIDE.md)
> before enabling live submit.** Naukri prohibits automation. Volume is kept low and
> human-paced, but account risk is real and this tool is **not** undetectable or
> "ToS-safe". Use your own account and your own judgement.

---

## What it does

1. **Collect** — public ATS APIs for 242 boards (last **30 days**) and Naukri search
   pages through your own logged-in Chrome (hard **freshness ceiling**, 24h by default
   and configurable).
2. **Score** — deterministic rules + a cross-encoder reranker + an LLM judge only for
   borderline cases. All models are **free tier**; paid model ids are refused.
3. **Route** — `< 70` discard, `70–90` apply band, `> 90` inbox. Company-portal jobs
   always go to your email, never auto-submitted.
4. **Report** — one daily HTML digest; no double emails, no double applies.
5. **Remember** — a local SQLite ledger, logs, and a golden set for precision checks.

Everything runs locally. Only the model/rerank providers and SMTP see network calls,
and PII is redacted before any hosted model sees it.

---

## Requirements

- **Windows 10/11** (Task Scheduler integration; collection and scoring also work on
  macOS/Linux, but the `schedule` command is Windows-only).
- **Python 3.11+** (tested on 3.13).
- **Google Chrome** installed.
- A **Gmail** account with 2-Step Verification (for the app password / digest).
- Free API keys are **optional**. With none, the tool still runs deterministic-only.

---

## Quick start

```powershell
git clone https://github.com/CDharyatra/job-matcher.git
cd job-matcher\job-search-agent

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# Optional: local cross-encoder reranker (no key, runs on CPU).
# Install CPU torch first, then the local extras:
# .\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
# .\.venv\Scripts\python.exe -m pip install -e ".[local]"

.\.venv\Scripts\python.exe -m jobagent.cli init
```

`init` creates two files from templates:

- `candidate_facts.yaml` — your private form facts (gitignored).
- `config.local.yaml` — your personal search overrides (gitignored).

If Playwright ever asks for a browser binary, run
`.\.venv\Scripts\python.exe -m playwright install chromium`.

---

## Configuration model (important)

The repo ships a **generic** `config.yaml`; your personal choices live in a
**gitignored** `config.local.yaml` that is deep-merged on top of it.

| File | What goes there |
|---|---|
| `job-search-agent/config.yaml` | Generic defaults: model chains, thresholds, caps |
| `job-search-agent/config.local.yaml` | Your titles, skills, cities, pay floor, schedule (gitignored) |
| `job-search-agent/candidate_facts.yaml` | Name, phone, CTC, notice, resume path (gitignored) |
| `job-search-agent/.env` | API keys and Gmail app password (gitignored) |
| `job-search-agent/resumes/` | Your resume files (gitignored) |
| `job-search-agent/data/`, `.browser/` | SQLite DB, logs, Chrome profile (gitignored) |

Lists **replace** the base list; they are not appended. So overriding one city does not
leave the base city behind.

Minimal `config.local.yaml`:

```yaml
search:
  target_titles: ["Software Engineer", "Backend Engineer"]
  must_have_skills: [Python]
  nice_to_have_skills: [SQL, Docker, AWS]
  locations: [Berlin, Munich]
  remote_ok: false
routing:
  min_pay_lpa: 0.0
apply:
  daily_auto_apply_cap_per_platform: 3
scheduler:
  run_times: ["09:00"]
```

Leave `search.locations` empty for **no location filter** (global/remote search).
`routing.min_pay_lpa: 0` means **no pay filter**.

---

## Where to add your resume

1. Put the PDF/DOCX anywhere you like, preferably `job-search-agent/resumes/`
   (gitignored).
2. Point `candidate_facts.yaml` at it with an **absolute path**:

```yaml
application:
  resume_files:
    - path: "C:/Users/you/Documents/resume.pdf"
      label: "default"
  default_resume: "default"
```

3. Verify parsing:

```powershell
.\.venv\Scripts\python.exe -m jobagent.cli resume
```

The resume is the source of truth for **skills and work history**; `candidate_facts.yaml`
is the source of truth for **form answers**. The tool never invents a blank fact — it
stops that application and emails you the missing field.

---

## Credentials: what to get and where

Copy the template, then fill only what you need:

```powershell
Copy-Item .env.example .env
notepad .env
```

| Variable | Where to get it | Needed? |
|---|---|---|
| `NVIDIA_API_KEY` | <https://build.nvidia.com/> → sign in → API key (free credits) | Recommended |
| `GROQ_API_KEY` | <https://console.groq.com/keys> | Optional (fast judge) |
| `OPENCODE_ZEN_API_KEY` | <https://opencode.ai/zen> | Optional |
| `OPENROUTER_API_KEY` | <https://openrouter.ai/keys> (`:free` models only) | Optional |
| `MISTRAL_API_KEY` | <https://console.mistral.ai/> → API Keys | Optional |
| `JINA_API_KEY` | <https://jina.ai/> (free rerank tokens) | Recommended for speed |
| `VOYAGE_API_KEY` | <https://dashboard.voyageai.com/> (free one-time tokens) | Optional |
| `COHERE_API_KEY` | <https://dashboard.cohere.com/api-keys> (trial) | Optional |
| `GMAIL_ADDRESS` | Your Gmail address | Required for email |
| `GMAIL_APP_PASSWORD` | <https://myaccount.google.com/apppasswords> (needs 2-Step Verification) | Required for email |
| `HF_TOKEN` | <https://huggingface.co/settings/tokens> | Optional (silences a download warning) |

Never commit `.env`. It is gitignored in this repo.

> Free tiers change. If a provider 404s or rate-limits, the tool fails over or falls
> back to deterministic scoring; it never silently switches to a paid model.

Check what your keys actually expose:

```powershell
.\.venv\Scripts\python.exe -m jobagent.cli doctor
.\.venv\Scripts\python.exe -m jobagent.cli models
```

---

## Naukri: dedicated Chrome profile

Chrome 136+ ignores remote debugging on your **default** profile. Create a dedicated
profile, log into Naukri there **once**, and leave that window running for collection:

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" `
  --remote-debugging-port=9222 `
  --user-data-dir="C:\path\to\job-search-agent\.browser\profile"
```

Company career sites are public HTTP APIs and need no login. The tool never stores your
Naukri password; it attaches to the session you already opened.

---

## Run it

```powershell
.\.venv\Scripts\python.exe -m jobagent.cli doctor     # cost + secret + config audit
.\.venv\Scripts\python.exe -m jobagent.cli resume     # parse resume -> profile
.\.venv\Scripts\python.exe -m jobagent.cli intent     # preview search queries
.\.venv\Scripts\python.exe -m jobagent.cli collect    # read-only collection
.\.venv\Scripts\python.exe -m jobagent.cli run        # full pipeline, DRY RUN by default
.\.venv\Scripts\python.exe -m jobagent.cli eval       # golden-set precision gate
```

`run` is a **dry run** until you set `apply.live_submit_enabled: true` (in
`config.local.yaml`). Only do that after `eval` shows precision **≥ 0.80** on a 50+ job
golden set (`labels/golden_set.yaml`).

### Schedule it (Windows)

```powershell
.\.venv\Scripts\python.exe -m jobagent.cli schedule            # show the commands
.\.venv\Scripts\python.exe -m jobagent.cli schedule --install  # create the tasks
```

The task runs `run_jobagent.cmd`, which cds to the project and calls the venv Python.
It stays a dry run unless you explicitly enable live submit.

Run more than once a day by listing times in `config.local.yaml`, then reinstall:

```yaml
scheduler:
  run_times: ["11:30", "17:00"]
```

```powershell
.\.venv\Scripts\python.exe -m jobagent.cli schedule --install
```

---

## How scoring works

| Layer | Role |
|---|---|
| Deterministic | Title, must/nice skills, years, location, recency, pay. Hard-caps missing must-haves and negative keywords. |
| Cross-encoder rerank | Primary relevance signal; free providers (Jina → Voyage → local BGE → Cohere). |
| LLM judge | Only for preliminary scores in `[60, 93]`; must return evidence-backed JSON. |

Fusion: `0.5·LLM + 0.3·rerank + 0.2·deterministic` when the judge runs; otherwise
`0.55·rerank + 0.45·deterministic`; no reranker falls back to
`0.35·deterministic + 0.65·LLM`. The LLM can refine borderline cases but cannot override
a hard deterministic cap.

---

## Tests

```powershell
cd job-search-agent
.\.venv\Scripts\python.exe -m pytest
```

All tests are mocked: no network, no browser, no paid calls.

---

## Repo layout

```
.
├── README.md                  # this file
├── .gitignore                 # personal documents are never committed
└── job-search-agent/
    ├── config.yaml            # generic, committed defaults
    ├── config.local.yaml      # yours, gitignored (created by `init`)
    ├── candidate_facts.yaml   # yours, gitignored (created by `init`)
    ├── companies.yaml         # 242-board registry (editable)
    ├── jobagent/              # the package
    ├── tests/                 # 260+ mocked tests
    ├── docs/                  # architecture, models, companies, runbook, user guide
    └── run_jobagent.cmd       # scheduler wrapper
```

---

## Safety and privacy

- Your own accounts, your own machine. No credential sharing, no fake profiles.
- Company portals are read-only; the tool never submits those forms.
- Never bypasses CAPTCHAs or checkpoints — it stops and emails.
- Redacts name, email, phone, links, employer, CTC, PAN/Aadhaar before any cloud call.
- Never uses a paid model or service; `doctor` audits the config for one.
- `.env`, facts, resumes, browser profile, database, and logs are all gitignored.

## Cost

**$0.00/month. One-time: $0.00. Credit card: no.** See
[`job-search-agent/docs/COST.md`](job-search-agent/docs/COST.md).

## Docs

| File | What |
|---|---|
| [`docs/USER_GUIDE.md`](job-search-agent/docs/USER_GUIDE.md) | 70/90 rules, account risk, raising caps |
| [`docs/ARCHITECTURE.md`](job-search-agent/docs/ARCHITECTURE.md) | layers, data flow, module map |
| [`docs/COMPANIES.md`](job-search-agent/docs/COMPANIES.md) | the 242-board registry |
| [`docs/MODELS.md`](job-search-agent/docs/MODELS.md) | free model ids, routing, privacy gate |
| [`docs/RUNBOOK.md`](job-search-agent/docs/RUNBOOK.md) | failures, 429s, empty feeds |
| [`docs/EVALUATION.md`](job-search-agent/docs/EVALUATION.md) | precision gate and test coverage |
| [`docs/COST.md`](job-search-agent/docs/COST.md) | the $0 proof |
| [`docs/RESEARCH.md`](job-search-agent/docs/RESEARCH.md) | primary-source research |

## License

No license file yet. If you want others to reuse this, add an MIT or Apache-2.0
`LICENSE` before advertising the repo as a template.