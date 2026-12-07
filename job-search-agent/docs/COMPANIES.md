# COMPANIES.md

The company-portal collector reads **242 curated boards**. The source of truth is
[`companies.yaml`](../companies.yaml); this page explains how it works and how to extend it.

Company-portal jobs are always **read-only and external apply**. They never enter the
auto-apply path; at 70+ they go to the inbox with a direct link.

## Registry

| Provider | Boards | Endpoint shape |
|---|---:|---|
| Greenhouse | 113 | `boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` |
| Ashby | 79 | `api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true` |
| Lever | 20 | `api.lever.co/v0/postings/{board}?mode=json` |
| Workday | 10 | `{host}/wday/cxs/{tenant}/{site}/jobs` |
| TalentBrew / Radancy | 8 | `{host}/{site}/rss?l=Bengaluru…&lat=…&lon=…&lt=4&lp=…` |
| SmartRecruiters | 7 | `api.smartrecruiters.com/v1/companies/{board}/postings?country=in` |
| Workable | 3 | `apply.workable.com/api/v1/widget/accounts/{board}?details=true` |
| Amazon | 1 | `amazon.jobs/en/search.json?country=IND` |
| Netflix | 1 | `explore.jobs.netflix.net/api/apply/v2/jobs` |
| **Total** | **242** | |

Verification dates:

- **2026-10-26** — the original 142 boards. Every Greenhouse, Lever, Ashby, Workable, and
  SmartRecruiters board returned at least one live job; Workday, Amazon, and Netflix were
  verified separately.
- **2026-11-30** — the 100 added boards. Each Greenhouse/Lever/Ashby/Workable/
  SmartRecruiters board returned a live **Bengaluru/Bangalore** posting in a read-only
  probe; Workday (Postman) exposed a live Bengaluru facet; each TalentBrew board served a
  Bengaluru-filtered RSS feed **and** a `JobPosting` JSON-LD block on its detail pages.

Nine added boards are flagged `watchlist: true`. They are live boards that returned
Bengaluru locations but **no current technical/ML title** in the probe snapshot. The flag is
documentation only — they are collected like every other board and will start matching when
they post a relevant role.

## What gets kept

- **Age:** posted within **30 days**. Missing or unparseable dates are dropped.
- **Location:** Bengaluru/Bangalore, India, or generic remote. Clearly foreign remote and
  other Indian cities are dropped unless they are in `search.locations`.
- **Title:** ML/AI/data/backend/Python/software-engineering roles. Recruiting, sales,
  marketing, support, management, design, tutoring, and annotation roles are dropped.
- **Caps:** 300 jobs per ATS run, detail descriptions fetched for the first 150.
- **Dedup:** repeated postings across boards/queries are removed by `source_job_id`.
- **Naukri (separate policy):** hard freshness ceiling — a `jobAge` hint plus a
  post-parse filter that drops anything older or undated. Defaults to **24h**
  (`freshness_days: [1]`, `max_age_hours: 24`). For a wider pool, set a ladder
  such as `freshness_days: [1, 3]` + `max_age_hours: 72` and enable
  `combine_freshness_rungs: true`; the collector then keeps the deduped union of
  every rung instead of stopping at the first one.

Workday multi-city postings often display `3 Locations`; the collector reads the primary
city from the URL path (for example `India-Bengaluru`) so an India role is not lost.

## Provider notes

### SmartRecruiters — India filter

Large global boards otherwise spend the whole page budget before reaching India. When
Bengaluru/Bangalore is in `search.locations`, the collector adds `country=in` and pages up to
10 × 100 postings. Verified live on `ServiceNow` (0 technical matches in an unfiltered
300-job global sample, 34 Bengaluru roles once filtered), `BoschGroup`, and `Wabtec`.

### Ashby — employer-posted compensation

Ashby is the one provider that publishes structured pay. The collector reads
`compensationTiers`/`summaryComponents` and stores `salary_raw`, `salary_min`, `salary_max`,
and `salary_currency` (verified live on `AiPrise`: ₹30L–₹50L INR). It also joins
`secondaryLocations`, so a Pune-primary role that also hires in Bangalore is kept.

Every other provider leaves pay **undisclosed**. Nothing is estimated, and an undisclosed
salary is never treated as passing or failing the pay bar — it stays a human call at inbox
review.

### TalentBrew / Radancy — RSS discovery, external apply only

Employers on the TalentBrew (Radancy) platform expose a location-filtered public RSS result
set at `{host}/{site}/rss`. Optum (UnitedHealth Group) is the case that motivated support:
its `careers.unitedhealthgroup.com` feed returns 50+ Bengaluru postings including
`Senior AI/ML Engineer - Bangalore`, while its application form lives on Oracle Taleo
(`uhg.taleo.net`). Collection is RSS + detail-page JSON-LD only; the Taleo form is never
touched.

Two rules make the feed trustworthy:

1. **`pubDate` is not `datePosted`.** RSS `pubDate` is an update timestamp and is never
   stored as `posted_at`. It is used only as a coarse skip hint, so an item clearly older
   than the window costs no detail fetch. A posting with no `JobPosting` `datePosted` is
   left undated and dropped by the freshness filter rather than guessed.
2. **`jobLocation` beats the URL slug.** Multi-city postings can sit under another city's
   slug (verified: a Gurgaon-slugged role listing Bengaluru). The detail page's
   `jobLocation` is authoritative; the feed location is used only when the JSON-LD carries
   no city (verified: Radancy publishes only `KA, IN`).

Guards: the feed response is size-capped (2 MB), items are capped at 200 (a malformed
company facet can otherwise return a multi-megabyte global feed), and detail fetches are
capped at 60 per board. Optum uses `company_filter: Optum` because the UHG feed is shared
with UnitedHealthcare, and its `ascf` Optum facet is deliberately **not** used — it drops the
location filter and returns ~87.6 MB / ~6,485 global jobs.

## Workday sites

| Company | Host | Tenant | Site |
|---|---|---|---|
| Adobe | `adobe.wd5.myworkdayjobs.com` | `adobe` | `external_experienced` |
| CrowdStrike | `crowdstrike.wd5.myworkdayjobs.com` | `crowdstrike` | `crowdstrikecareers` |
| Mastercard | `mastercard.wd1.myworkdayjobs.com` | `mastercard` | `CorporateCareers` |
| NVIDIA | `nvidia.wd5.myworkdayjobs.com` | `nvidia` | `NVIDIAExternalCareerSite` |
| Postman | `postman.wd108.myworkdayjobs.com` | `postman` | `careers` |
| Salesforce | `salesforce.wd12.myworkdayjobs.com` | `salesforce` | `External_Career_Site` |
| Target | `target.wd5.myworkdayjobs.com` | `target` | `targetcareers` |
| Uniphore | `uniphore.wd503.myworkdayjobs.com` | `uniphore` | `Uniphore` |
| Visa | `visa.wd5.myworkdayjobs.com` | `visa` | `Visa` |
| Workday | `workday.wd5.myworkdayjobs.com` | `workday` | `Workday` |

`Uniphore` currently exposes no India facet and will log a skip. That is expected until the
tenant publishes one.

## Adding a board

1. Probe the provider's public endpoint with a browser/curl and confirm it returns a
   Bengaluru (or in-scope remote) posting.
2. Add one line to `companies.yaml`:
   ```yaml
   - {company: Example, provider: ashby, board: example}
   ```
3. For Workday include `host`, `tenant`, and `board` (the site):
   ```yaml
   - {company: Example, provider: workday, host: example.wd5.myworkdayjobs.com,
      tenant: Example, board: External}
   ```
4. For TalentBrew include `host` and keep `board: search-jobs`:
   ```yaml
   - {company: Example, provider: talentbrew, board: search-jobs,
      host: careers.example.com}
   ```
   Add `company_filter` only when the feed is shared between employers.
5. Run `python -m jobagent.cli collect --platform ats` and confirm
   `ats/<provider>/<board> -> N jobs` in the log.

## Known exclusions

- **Google, Meta, Apple:** no stable public per-company job JSON API usable without
  employer credentials or scraping.
- **Microsoft:** public endpoint failed hostname verification from this environment.
- **Snowflake:** the Workday tenant returned HTTP 401, so the Ashby board is used instead
  (kept as a watchlist board — its probe snapshot had no current technical match).
- **Groq:** public board API/HTML inaccessible from this network.
- **BrowserStack:** verified board returned zero ML jobs; omitted rather than adding a
  permanently empty board.
- **Veeam:** the TalentBrew RSS feed is live, but its detail pages expose no `JobPosting`
  JSON-LD, so `datePosted` cannot be verified. Excluded rather than keeping undated jobs.
- **McKesson:** live TalentBrew feed but one posting, a Manager role outside the title
  filter. Excluded as permanently empty for this search.
- **Cisco, Guidewire, Omnissa, Flexera, Automation Anywhere, JLL:** Workday boards that
  only returned HTTP 429 (rate limiting) or a closed connection across serial 12-second
  retries. The mappings were never confirmed, so none were added; 429 is a transport
  failure, not evidence that the board is absent.
- **Snowflake / Airwallex / Applied Intuition / FalconX / Refold AI / Reltio / Swiggy /
  Talkdesk / Dun & Bradstreet:** added only as `watchlist: true` — see above.

## Coverage note

242 boards is a scan set, not a promise of daily volume. The 30-day window, Bengaluru/remote
scope, and title filter are deliberately strict. Quiet days can return very few fresh
in-scope jobs even across 242 boards.