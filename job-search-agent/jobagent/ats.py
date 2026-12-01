"""Company-portal collector using public ATS/job APIs.

Providers: Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable,
TalentBrew/Radancy RSS, Amazon Jobs, and Netflix (Phenom). No auth and no
browser for collection.

Every job maps to the shared Job model with ``apply_type="external_ats"`` so
routing always sends qualifying jobs to the inbox with a direct link. Company
portals are never auto-applied. Salary is usually absent, so the ~20 LPA bar
stays a human call at inbox review.
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import yaml
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from . import paths
from .logging_setup import get_logger
from .models import Job
from .textutil import normalize_ws, parse_relative_date, parse_years

log = get_logger("jobagent.ats")

UA = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

_TITLE_KEEP = (
    "machine learning", "artificial intelligence", "ai engineer", "ai/ml",
    "ml engineer", "applied scientist", "research scientist", "research engineer",
    "data scientist", "data science", "deep learning", "computer vision",
    "natural language", "generative ai", "ml platform", "ml infrastructure",
    "ai infrastructure", "ai platform", "ai research", "ai software",
    "ai scientist", "ai developer", "ml developer", "member of technical staff",
    "founding engineer", "forward deployed", "python", "backend", "back end",
    "full stack", "fullstack", "data engineer", "pytorch", "tensorflow",
)

_TITLE_DROP_RE = re.compile(
    r"\b(intern|internship|sales|account executive|account manager|recruiter|"
    r"talent|marketing|customer success|customer support|solutions consultant|"
    r"solutions architect|consultant|legal|finance|accountant|people operations|"
    r"executive assistant|manager|designer|tutor|teacher|annotator|labeler|"
    r"linguist|transcription)\b", re.I)


def _title_relevant(title: str, detail: str = "") -> bool:
    low = f" {(title or '').lower()} "
    if _TITLE_DROP_RE.search(low):
        return False
    if any(k in low for k in _TITLE_KEEP):
        return True
    if re.search(r"(?<![a-z0-9])(ai|ml|nlp|llm|rag|genai|mlops)(?![a-z0-9])", low):
        return True
    # Ashby/Workable/Amazon include descriptions in the list response. Use them
    # to retain generic SDE titles whose actual work is Python/ML/backend; a
    # generic title without that evidence stays out of the expensive pipeline.
    generic = re.search(
        r"\b(software engineer|software developer|software development engineer|sde\s*\d*)\b",
        low)
    evidence = re.search(
        r"\b(python|fastapi|machine learning|artificial intelligence|ml|ai|genai|"
        r"llm|rag|langchain|langgraph|backend|data engineering)\b", detail.lower())
    return bool(generic and evidence)


_AMAZON_QUERIES = ("machine learning", "Python")
_MAX_RETRIES = 2


def _load_registry(cfg) -> list[dict]:
    ats_cfg = (cfg.platforms or {}).get("ats", {}) or {}
    inline = ats_cfg.get("companies")
    if inline:
        return [e for e in inline if isinstance(e, dict)]
    raw_path = ats_cfg.get("registry") or paths.COMPANIES_PATH
    path = Path(raw_path)
    if not path.is_absolute():
        path = paths.HOME / path
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        log.error("ats: cannot read registry %s: %s", path, e)
        return []
    if isinstance(data, dict):
        data = data.get("companies", [])
    if not isinstance(data, list):
        log.error("ats: registry %s must contain a list", path)
        return []
    return [e for e in data if isinstance(e, dict)]


def _boards(cfg) -> list[dict]:
    boards = [e for e in _load_registry(cfg) if e.get("enabled", True) is not False]
    if not boards:
        log.warning("ats: no company boards configured")
    return boards


def _ats_cfg(cfg) -> dict:
    return (cfg.platforms or {}).get("ats", {}) or {}


def _max_age_hours(cfg) -> float:
    try:
        return float(_ats_cfg(cfg).get("max_age_days", 30)) * 24
    except (TypeError, ValueError):  # noqa: BLE001
        return 30 * 24


def _max_jobs(cfg) -> int:
    try:
        return int(_ats_cfg(cfg).get("max_jobs_per_run", 300))
    except (TypeError, ValueError):  # noqa: BLE001
        return 300


def _max_detail_jobs(cfg) -> int:
    try:
        return int(_ats_cfg(cfg).get("max_detail_jobs", 150))
    except (TypeError, ValueError):  # noqa: BLE001
        return 150


def _locations(cfg) -> list[str]:
    raw = list(getattr(getattr(cfg, "search", None), "locations", []) or [])
    if not raw:
        raw = ["Bengaluru", "Bangalore"]
    out: list[str] = []
    for loc in raw:
        token = normalize_ws(str(loc)).lower()
        if token and token not in out:
            out.append(token)
        if "bengaluru" in token and "bangalore" not in out:
            out.append("bangalore")
    return out


def _normalize_location(title: str, loc: str, cfg=None) -> str:
    loc = normalize_ws(loc or "")
    low = loc.lower()
    title_low = (title or "").lower()
    for city in _locations(cfg):
        if city in low:
            return loc
        if city in title_low:
            canonical = "Bengaluru" if city in {"bengaluru", "bangalore"} else city.title()
            return f"{loc} / {canonical}" if loc else canonical
    return loc


def _remote_in_scope(low: str) -> bool:
    if "india" in low or "apac" in low or "asia" in low:
        return True
    foreign = (
        "united states", "usa", "u.s.", " us ", "canada", "europe", "emea",
        "united kingdom", " uk ", "germany", "france", "australia", "singapore",
        "japan", "korea", "brazil", "mexico", "poland", "spain", "netherlands",
        "ireland", "israel", "dubai", "uae",
    )
    return not any(f in f" {low} " for f in foreign)


def _in_scope(loc: str, cfg=None) -> bool:
    low = (loc or "").lower()
    if not low.strip():
        return True
    if any(city in low for city in _locations(cfg)):
        return True
    if "remote" in low:
        return _remote_in_scope(low)
    return False


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]*>", " ", text)
    return normalize_ws(html.unescape(text))


def _iso(value) -> str | None:
    """Epoch-ms, epoch-s, or ISO string -> ISO UTC. None when unparseable."""
    try:
        if value is None or value == "":
            return None
        if isinstance(value, (int, float)):
            ts = float(value)
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
        text = str(value).strip()
        date_only = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
        if date_only:
            text = "-".join((date_only.group(1), date_only.group(2).zfill(2),
                             date_only.group(3).zfill(2)))
        text = text.replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return None


def _request_json(url: str, payload: dict | None = None):
    body = None
    headers = dict(UA)
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        url, data=body, headers=headers,
        method="POST" if body is not None else "GET")
    last: Exception | None = None
    for attempt in range(_MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8", "ignore"))
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < _MAX_RETRIES:
                continue
    raise last  # type: ignore[misc]


def _request_text(url: str, max_bytes: int, content_types: tuple[str, ...]) -> str:
    """Read a bounded public text response and validate its declared type."""
    headers = {**UA, "Accept": ", ".join(content_types) + ", */*;q=0.1"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        declared = resp.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if declared not in content_types:
            raise ValueError(f"unexpected content type {declared or 'missing'}")
        raw = resp.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"response too large (> {max_bytes} bytes)")
    return raw.decode("utf-8", "ignore")


def _remote_type(loc: str) -> str:
    low = (loc or "").lower()
    if "remote" in low:
        return "remote"
    if "hybrid" in low:
        return "hybrid"
    if "on-site" in low or "onsite" in low or "on site" in low:
        return "onsite"
    return ""


def _age_ok(job: Job, max_age_hours: float) -> bool:
    age = job.age_hours()
    return age is not None and age <= max_age_hours


# ---- Greenhouse / Lever / Ashby -------------------------------------------

def _greenhouse_jobs(board: str) -> list[dict]:
    data = _request_json(
        f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(board)}/jobs")
    return data.get("jobs", []) if isinstance(data, dict) else []


def _greenhouse_detail(board: str, job_id) -> str:
    try:
        data = _request_json(
            "https://boards-api.greenhouse.io/v1/boards/"
            f"{urllib.parse.quote(board)}/jobs/{urllib.parse.quote(str(job_id))}?content=true")
        return _strip_html(data.get("content", "") if isinstance(data, dict) else "")
    except Exception:  # noqa: BLE001
        return ""


def _lever_jobs(board: str) -> list[dict]:
    data = _request_json(f"https://api.lever.co/v0/postings/{urllib.parse.quote(board)}")
    return data if isinstance(data, list) else []


def _lever_detail(board: str, posting_id: str) -> str:
    try:
        data = _request_json(
            f"https://api.lever.co/v0/postings/{urllib.parse.quote(board)}/"
            f"{urllib.parse.quote(str(posting_id))}")
        if not isinstance(data, dict):
            return ""
        parts = [data.get("description", "")]
        for lst in data.get("lists", []) or []:
            if not isinstance(lst, dict):
                continue
            parts.append(lst.get("text", "") or "")
            content = lst.get("content", [])
            if isinstance(content, str):
                parts.append(content)
            else:
                for c in content or []:
                    parts.append(c.get("text", "") or "" if isinstance(c, dict) else str(c))
        return _strip_html("\n".join(p for p in parts if p))
    except Exception:  # noqa: BLE001
        return ""


def _ashby_jobs(board: str) -> list[dict]:
    data = _request_json(
        "https://api.ashbyhq.com/posting-api/job-board/"
        f"{urllib.parse.quote(board)}?includeCompensation=true")
    return data.get("jobs", []) if isinstance(data, dict) else []


def _ashby_location(item: dict) -> str:
    loc = item.get("locationName") or item.get("location") or ""
    if isinstance(loc, dict):
        loc = loc.get("name", "") or ""
    locations = [loc] if isinstance(loc, str) and loc else []
    for secondary in item.get("secondaryLocations") or []:
        if not isinstance(secondary, dict):
            continue
        name = secondary.get("location") or secondary.get("locationName") or ""
        if isinstance(name, dict):
            name = name.get("name", "") or ""
        if isinstance(name, str) and name and name not in locations:
            locations.append(name)
    return " | ".join(locations)


def _ashby_compensation(item: dict) -> tuple[str, float | None, float | None, str]:
    comp = item.get("compensation") or {}
    if not isinstance(comp, dict):
        return "", None, None, ""
    raw = (comp.get("compensationTierSummary")
           or comp.get("scrapeableCompensationSalarySummary") or "")
    components = list(comp.get("summaryComponents") or [])
    for tier in comp.get("compensationTiers") or []:
        if isinstance(tier, dict):
            components.extend(tier.get("components") or [])
    for component in components:
        if not isinstance(component, dict) or component.get("compensationType") != "Salary":
            continue
        return (raw, component.get("minValue"), component.get("maxValue"),
                component.get("currencyCode") or "")
    return raw, None, None, ""


def _ashby_description(item: dict) -> str:
    plain = (item.get("descriptionPlain") or "").strip()
    if plain:
        return normalize_ws(plain)
    return _strip_html(item.get("descriptionHtml", ""))


# ---- SmartRecruiters ------------------------------------------------------

def _smartrecruiters_jobs(board: str, cfg) -> list[dict]:
    out: list[dict] = []
    limit = 100
    india_scope = any(loc in {"bengaluru", "bangalore"} for loc in _locations(cfg))
    max_pages = 10 if india_scope else 5
    for page in range(max_pages):
        params = {"limit": limit, "offset": page * limit}
        if india_scope:
            # Large global boards otherwise exhaust the page cap before India.
            params["country"] = "in"
        url = ("https://api.smartrecruiters.com/v1/companies/"
               f"{urllib.parse.quote(board)}/postings?"
               + urllib.parse.urlencode(params))
        data = _request_json(url)
        content = data.get("content", []) if isinstance(data, dict) else []
        if not content:
            break
        out.extend(content)
        total = int(data.get("totalFound") or 0)
        if len(out) >= total:
            break
    return out


def _smartrecruiters_detail(board: str, job_id: str) -> tuple[str, str]:
    data = _request_json(
        "https://api.smartrecruiters.com/v1/companies/"
        f"{urllib.parse.quote(board)}/postings/{urllib.parse.quote(str(job_id))}")
    if not isinstance(data, dict):
        return "", ""
    sections = ((data.get("jobAd") or {}).get("sections") or {})
    parts = []
    for section in sections.values():
        if isinstance(section, dict):
            parts.append(section.get("text", "") or "")
    return _strip_html("\n".join(parts)), data.get("postingUrl", "") or ""


# ---- Workable -------------------------------------------------------------

def _workable_jobs(board: str) -> list[dict]:
    url = (f"https://apply.workable.com/api/v1/widget/accounts/"
           f"{urllib.parse.quote(board)}?details=true")
    req = urllib.request.Request(url, headers={
        **UA, "Referer": f"https://apply.workable.com/{board}/"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8", "ignore"))
    return data.get("jobs", []) if isinstance(data, dict) else []


def _workable_location(item: dict) -> str:
    parts = []
    for loc in item.get("locations") or []:
        if not isinstance(loc, dict):
            continue
        city = normalize_ws(loc.get("city", "") or "")
        country = normalize_ws(loc.get("country", "") or "")
        label = ", ".join(x for x in (city, country) if x)
        if label and label not in parts:
            parts.append(label)
    if parts:
        return " | ".join(parts)
    if item.get("telecommuting"):
        return "Remote"
    return ""


# ---- Amazon Jobs ----------------------------------------------------------

def _amazon_jobs(cfg) -> list[dict]:
    out: list[dict] = []
    for query in _AMAZON_QUERIES:
        for page in range(3):
            params = {
                "base_query": query, "country": "IND", "result_limit": 100,
                "offset": page * 100, "sort": "recent",
            }
            url = "https://www.amazon.jobs/en/search.json?" + urllib.parse.urlencode(params)
            data = _request_json(url)
            jobs = data.get("jobs", []) if isinstance(data, dict) else []
            if not jobs:
                break
            out.extend(jobs)
    return out


# ---- Workday --------------------------------------------------------------

def _walk_facet_values(values, parent_param: str = ""):
    for value in values or []:
        if not isinstance(value, dict):
            continue
        param = value.get("facetParameter") or parent_param
        yield value, param
        yield from _walk_facet_values(value.get("values"), param)


def _workday_india_facets(facets) -> dict:
    city: dict[str, list[str]] = {}
    country: dict[str, list[str]] = {}
    for facet in facets or []:
        if not isinstance(facet, dict):
            continue
        root = facet.get("facetParameter") or ""
        for value, param in _walk_facet_values(facet.get("values"), root):
            desc = normalize_ws(value.get("descriptor", "") or "").lower()
            fid = value.get("id")
            if not param or not fid:
                continue
            if desc in {"bengaluru", "bangalore"} or desc.startswith(("bengaluru,", "bangalore,")):
                city.setdefault(param, []).append(str(fid))
            elif desc == "india" or desc.startswith("india,"):
                country.setdefault(param, []).append(str(fid))
    return city or country


def _workday_page(host: str, tenant: str, site: str, offset: int,
                  applied: dict | None = None) -> dict:
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    payload = {
        "appliedFacets": applied or {},
        "limit": 20,
        "offset": offset,
        "searchText": "",
    }
    return _request_json(url, payload)


def _workday_jobs(entry: dict, cfg) -> list[dict]:
    host = entry.get("host", "") or ""
    tenant = entry.get("tenant", "") or ""
    site = entry.get("board") or entry.get("site") or ""
    if not host or not tenant or not site:
        raise ValueError("workday entry needs host, tenant, and board/site")
    first = _workday_page(host, tenant, site, 0)
    applied = _workday_india_facets(first.get("facets") or [])
    if not applied:
        log.warning("workday %s/%s: no India facet; skipping", tenant, site)
        return []
    page = _workday_page(host, tenant, site, 0, applied)
    total = int(page.get("total") or 0) if isinstance(page, dict) else 0
    jobs: list[dict] = []
    for offset in range(0, max(total, 20), 20):
        if offset:
            page = _workday_page(host, tenant, site, offset, applied)
        batch = page.get("jobPostings", []) if isinstance(page, dict) else []
        if not batch:
            break
        jobs.extend(batch)
        if len(jobs) >= total:
            break
    return jobs


def _workday_detail(host: str, tenant: str, site: str, path: str) -> tuple[str, str]:
    url = f"https://{host}/wday/cxs/{tenant}/{site}{path}"
    data = _request_json(url)
    info = data.get("jobPostingInfo", {}) if isinstance(data, dict) else {}
    desc = _strip_html(info.get("jobDescription", "") or "")
    return desc, info.get("externalUrl", "") or ""


# ---- Netflix / Phenom -----------------------------------------------------

def _netflix_jobs() -> list[dict]:
    params = {"domain": "netflix.com", "start": 0, "num": 100, "location": "India"}
    url = "https://explore.jobs.netflix.net/api/apply/v2/jobs?" + urllib.parse.urlencode(params)
    data = _request_json(url)
    return data.get("positions", []) if isinstance(data, dict) else []


def _netflix_detail(job_id: str) -> str:
    params = {"domain": "netflix.com"}
    url = ("https://explore.jobs.netflix.net/api/apply/v2/jobs/"
           f"{urllib.parse.quote(str(job_id))}?" + urllib.parse.urlencode(params))
    data = _request_json(url)
    return _strip_html(data.get("job_description", "") if isinstance(data, dict) else "")


# ---- TalentBrew / Radancy -------------------------------------------------

_TALENTBREW_MAX_FEED_BYTES = 2_000_000
_TALENTBREW_MAX_DETAIL_BYTES = 2_000_000
_TALENTBREW_MAX_ITEMS = 200
# Detail fetches are bounded per board: the JSON-LD is the only source of a
# real datePosted and multi-city jobLocation, but one page view per posting
# must stay a small, predictable read load.
_TALENTBREW_MAX_DETAILS = 60


def _rss_epoch(value: str) -> float | None:
    """RFC-2822 pubDate -> epoch seconds. Coarse prefilter only, never stored."""
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(value or "")
        if dt is None:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (TypeError, ValueError, IndexError):
        return None


def _talentbrew_jobs(entry: dict, cfg) -> list[dict]:
    """Read one location-filtered public RSS result set, never an apply form."""
    if not any(loc in {"bengaluru", "bangalore"} for loc in _locations(cfg)):
        return []
    host = str(entry.get("host") or "").strip()
    board = str(entry.get("board") or "").strip("/")
    if not host or not board:
        raise ValueError("talentbrew entry needs host and board")
    location = str(entry.get("location") or "Bengaluru, Karnataka")
    params = {
        "l": location,
        "lat": str(entry.get("lat") or "12.97194"),
        "lon": str(entry.get("lon") or "77.59369"),
        "lt": str(entry.get("lt") or "4"),
        "lp": str(entry.get("lp") or "1269750-1267701-1277331-1277333"),
    }
    url = (f"https://{host}/{urllib.parse.quote(board, safe='/')}/rss?"
           + urllib.parse.urlencode(params))
    text = _request_text(
        url, _TALENTBREW_MAX_FEED_BYTES,
        ("application/rss+xml", "application/xml", "text/xml"))
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ValueError(f"invalid TalentBrew RSS: {e}") from e
    if root.tag.casefold() != "rss" or root.find("channel") is None:
        raise ValueError("TalentBrew response is not an RSS channel")
    nodes = root.findall("./channel/item")
    if len(nodes) > _TALENTBREW_MAX_ITEMS:
        # A malformed Optum facet can otherwise return a huge global feed.
        raise ValueError(f"TalentBrew feed has too many items ({len(nodes)})")
    company_filter = str(entry.get("company_filter") or "").casefold()
    feed_location = str(entry.get("feed_location") or "Bengaluru, Karnataka, India")
    jobs: list[dict] = []
    for node in nodes:
        item = {}
        for field in ("title", "description", "link", "guid", "pubDate", "category"):
            value = node.findtext(field)
            if value is None:
                raise ValueError(f"TalentBrew item missing {field}")
            item[field] = value
        if company_filter and company_filter not in (
                f"{item['title']} {item['description']}").casefold():
            continue
        item["_host"] = host
        item["_feed_location"] = feed_location
        jobs.append(item)
    return jobs


def _talentbrew_detail(url: str) -> tuple[str | None, str, str]:
    """Read original date and authoritative locations from JobPosting JSON-LD."""
    text = _request_text(
        url, _TALENTBREW_MAX_DETAIL_BYTES, ("text/html", "application/xhtml+xml"))
    scripts = re.findall(
        r"(?is)<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        text)

    def nodes(value):
        if isinstance(value, dict):
            yield value
            yield from nodes(value.get("@graph"))
        elif isinstance(value, list):
            for child in value:
                yield from nodes(child)

    for script in scripts:
        try:
            data = json.loads(script.strip())
        except (TypeError, ValueError):
            continue
        for info in nodes(data):
            kind = info.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if "JobPosting" not in kinds:
                continue
            locations = []
            raw_locations = info.get("jobLocation") or []
            if isinstance(raw_locations, dict):
                raw_locations = [raw_locations]
            for place in raw_locations:
                if not isinstance(place, dict):
                    continue
                address = place.get("address") or {}
                if not isinstance(address, dict):
                    continue
                locality = str(address.get("addressLocality") or "").strip()
                if not locality:
                    # Some tenants (verified: Radancy) publish only "KA, IN"
                    # here. That is not a city, so fall back to the feed
                    # location instead of dropping the posting.
                    continue
                region = str(address.get("addressRegion") or "").strip()
                country = address.get("addressCountry") or ""
                if isinstance(country, dict):
                    country = country.get("name") or ""
                label = ", ".join(part for part in (locality, region,
                                                   str(country).strip()) if part)
                if label and label not in locations:
                    locations.append(label)
            return (_iso(info.get("datePosted")), " | ".join(locations),
                    _strip_html(info.get("description") or ""))
    raise ValueError("TalentBrew detail has no JobPosting JSON-LD")


# ---- Mapping --------------------------------------------------------------

def _map_item(provider: str, board: str, label: str, item: dict,
              cfg=None) -> Job | None:
    try:
        detail = ""
        salary_raw = ""
        salary_min = None
        salary_max = None
        salary_currency = ""
        if provider == "greenhouse":
            title = item.get("title", "") or ""
            loc = (item.get("location") or {}).get("name", "") or ""
            url = item.get("absolute_url", "") or ""
            jid = str(item.get("id", ""))
            company = label
            posted = _iso(item.get("first_published") or item.get("updated_at"))
        elif provider == "lever":
            cats = item.get("categories", {}) or {}
            title = item.get("text", "") or ""
            loc = cats.get("location", "") or ""
            url = item.get("hostedUrl", "") or ""
            jid = str(item.get("id", "") or "")
            company = label
            posted = _iso(item.get("createdAt"))
        elif provider == "ashby":
            title = item.get("title", "") or ""
            loc = _ashby_location(item)
            url = item.get("jobUrl", "") or item.get("applyUrl", "") or ""
            jid = str(item.get("id", "") or "")
            company = label
            posted = _iso(item.get("publishedAt"))
            detail = _ashby_description(item)
            salary_raw, salary_min, salary_max, salary_currency = _ashby_compensation(item)
        elif provider == "smartrecruiters":
            title = item.get("name", "") or ""
            loc = ((item.get("location") or {}).get("fullLocation", "")
                   or (item.get("location") or {}).get("city", "") or "")
            jid = str(item.get("id", "") or "")
            url = (f"https://jobs.smartrecruiters.com/{urllib.parse.quote(board)}/{jid}")
            company = label
            posted = _iso(item.get("releasedDate"))
        elif provider == "workable":
            title = item.get("title", "") or ""
            loc = _workable_location(item)
            url = item.get("url", "") or item.get("shortlink", "") or ""
            jid = str(item.get("shortcode", "") or "")
            company = label
            posted = _iso(item.get("published_on") or item.get("created_at"))
            detail = _strip_html(item.get("description", "") or "")
        elif provider == "amazon":
            title = item.get("title", "") or ""
            loc = item.get("normalized_location", "") or item.get("location", "") or ""
            jid = str(item.get("id_icims", "") or "")
            path = item.get("job_path", "") or ""
            url = f"https://www.amazon.jobs{path}" if path else ""
            company = label
            posted = parse_relative_date(item.get("posted_date", "") or "")
            detail = _strip_html(
                f"{item.get('description', '')}\n{item.get('basic_qualifications', '')}")
        elif provider == "netflix":
            title = item.get("name", "") or ""
            locs = item.get("locations") or []
            loc = item.get("location", "") or (locs[0] if locs else "")
            jid = str(item.get("id", "") or "")
            url = item.get("canonicalPositionUrl", "") or ""
            company = label
            posted = _iso(item.get("t_create"))
            detail = _strip_html(item.get("job_description", ""))
        elif provider == "talentbrew":
            title = item.get("title", "") or ""
            loc = (item.get("_detail_location") or item.get("_feed_location", "")
                   or "")
            url = item.get("link", "") or ""
            parsed = urllib.parse.urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc.casefold() != str(
                    item.get("_host", "")).casefold():
                return None
            jid = parsed.path.rstrip("/").rsplit("/", 1)[-1]
            if not jid.isdigit():
                return None
            company = label
            # RSS pubDate is an update timestamp. Only the detail JSON-LD
            # supplies datePosted; a posting without it is left undated and
            # then dropped by the freshness check rather than guessed.
            posted = item.get("_detail_posted")
            detail = (item.get("_detail_description")
                      or _strip_html(item.get("description", "")))
        elif provider == "workday":
            title = item.get("title", "") or ""
            loc = item.get("locationsText", "") or ""
            path = item.get("externalPath", "") or ""
            if re.match(r"^\d+\s+locations?$", loc.strip(), re.I):
                # Workday collapses multi-city roles to "3 Locations"; the path
                # still carries the primary location (e.g. India-Bengaluru).
                m = re.search(r"/job/([^/]+)/", path)
                if m:
                    # Multi-city paths encode as "India---Bangalore"; keep only
                    # real segments so the location reads "India, Bangalore".
                    loc = ", ".join(part for part in m.group(1).split("-")
                                    if part.strip())
            jid = path
            host = (item.get("_host") or "")
            tenant = (item.get("_tenant") or "")
            site = board
            url = f"https://{host}/{site}{path}" if host and path else ""
            company = label
            posted = parse_relative_date(item.get("postedOn", "") or "")
        else:
            return None

        if not title or not url or not jid:
            return None
        if not _title_relevant(title, detail):
            return None
        loc = _normalize_location(title, loc, cfg)
        if not _in_scope(loc, cfg):
            return None
        exp_min, exp_max = parse_years(title)
        source_id = f"{provider}:{board}:{jid}"
        if provider == "workday":
            source_id = (f"workday:{item.get('_host', '')}:{item.get('_tenant', '')}:"
                         f"{board}:{jid}")
        elif provider == "talentbrew":
            source_id = f"talentbrew:{item.get('_host', '')}:{board}:{jid}"
        elif provider == "netflix":
            source_id = f"netflix:{jid}"
        return Job(
            source="ats", source_job_id=source_id,
            canonical_url=url, title=title, company=company, location=loc,
            remote_type=_remote_type(loc), posted_at=posted,
            description_text=detail, apply_type="external_ats",
            salary_raw=salary_raw, salary_min=salary_min, salary_max=salary_max,
            salary_currency=salary_currency,
            experience_min=exp_min, experience_max=exp_max,
        )
    except Exception as e:  # noqa: BLE001
        log.debug("ats item skipped: %s", e)
        return None


def _priority(job: Job):
    title = (job.title or "").lower()
    loc = (job.location or "").lower()
    ml = any(k in title for k in (
        "machine learning", "ml engineer", "ai engineer", "research scientist",
        "applied scientist", "data scientist", "deep learning", "llm", "genai",
        "computer vision", "nlp", "pytorch", "tensorflow"))
    local = "bengaluru" in loc or "bangalore" in loc
    age = job.age_hours()
    return (0 if local else 1, 0 if ml else 1, age if age is not None else 1e9)


def collect_ats(cfg, run_id: str = "") -> list[Job]:
    companies = _boards(cfg)
    max_age = _max_age_hours(cfg)
    jobs: list[Job] = []

    def fetch(entry: dict) -> list[Job]:
        provider = (entry.get("provider") or "").lower()
        board = entry.get("board") or entry.get("site") or ""
        label = entry.get("company") or board
        if provider not in {
            "greenhouse", "lever", "ashby", "workday", "smartrecruiters",
            "workable", "talentbrew", "amazon", "netflix",
        }:
            log.warning("ats: unsupported entry %r", entry)
            return []
        try:
            if provider == "greenhouse":
                raw = _greenhouse_jobs(board)
            elif provider == "lever":
                raw = _lever_jobs(board)
            elif provider == "ashby":
                raw = _ashby_jobs(board)
            elif provider == "smartrecruiters":
                raw = _smartrecruiters_jobs(board, cfg)
            elif provider == "workable":
                raw = _workable_jobs(board)
            elif provider == "amazon":
                raw = _amazon_jobs(cfg)
            elif provider == "netflix":
                raw = _netflix_jobs()
            elif provider == "talentbrew":
                raw = _talentbrew_jobs(entry, cfg)
            else:
                raw = _workday_jobs(entry, cfg)
        except Exception as e:  # noqa: BLE001
            log.warning("ats %s/%s fetch failed: %s", provider, board, e)
            return []
        kept: list[Job] = []
        cutoff = datetime.now(timezone.utc).timestamp() - max_age * 3600
        details = 0
        for item in raw:
            if provider == "workday" and isinstance(item, dict):
                item = {**item, "_host": entry.get("host", ""),
                        "_tenant": entry.get("tenant", "")}
            elif provider == "talentbrew":
                # pubDate is an update stamp, so it can only ever be a coarse
                # skip hint; never copy it into posted_at.
                published = _rss_epoch(item.get("pubDate", ""))
                if published is not None and published < cutoff:
                    continue
                if details < _TALENTBREW_MAX_DETAILS:
                    try:
                        posted, where, desc = _talentbrew_detail(item["link"])
                    except Exception as e:  # noqa: BLE001
                        log.debug("talentbrew detail failed for %s: %s",
                                  item.get("link", ""), e)
                        posted, where, desc = None, "", ""
                    details += 1
                    item = {**item, "_detail_posted": posted,
                            "_detail_location": where,
                            "_detail_description": desc}
            job = _map_item(provider, board, label, item, cfg)
            if job is None or not _age_ok(job, max_age):
                continue
            kept.append(job)
        log.info("ats %s/%s -> %d jobs (%d kept)", provider, board, len(raw), len(kept))
        return kept

    workers = min(10, max(1, len(companies)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch, entry) for entry in companies]
        for future in as_completed(futures):
            try:
                jobs.extend(future.result())
            except Exception as e:  # noqa: BLE001
                log.warning("ats worker failed: %s", e)

    jobs.sort(key=_priority)
    deduped: list[Job] = []
    seen: set[str] = set()
    for job in jobs:
        key = job.source_job_id or job.dedup_key
        if key in seen:
            continue
        seen.add(key)
        deduped.append(job)
    jobs = deduped
    cap = _max_jobs(cfg)
    if len(jobs) > cap:
        log.info("ats: capping %d jobs to %d", len(jobs), cap)
        jobs = jobs[:cap]
    log.info("ats: total %d fresh jobs from %d boards", len(jobs), len(companies))
    return jobs


def enrich_ats(jobs: list[Job], limit: int | None = None) -> None:
    """Fill descriptions in place, only for kept jobs and only up to ``limit``."""
    if limit is None:
        limit = 150
    pending = [j for j in jobs
               if not (j.description_text and len(j.description_text) >= 100)]
    for job in pending[:limit]:
        try:
            parts = (job.source_job_id or "").split(":")
            provider = parts[0] if parts else ""
            if provider == "greenhouse" and len(parts) >= 3:
                job.description_text = _greenhouse_detail(parts[1], parts[2])
            elif provider == "lever" and len(parts) >= 3:
                job.description_text = _lever_detail(parts[1], parts[2])
            elif provider == "smartrecruiters" and len(parts) >= 3:
                desc, posting_url = _smartrecruiters_detail(parts[1], parts[2])
                job.description_text = desc
                if posting_url:
                    job.canonical_url = posting_url
            elif provider == "workday" and len(parts) >= 5:
                desc, external = _workday_detail(parts[1], parts[2], parts[3], ":".join(parts[4:]))
                job.description_text = desc
                if external:
                    job.canonical_url = external
            elif provider == "netflix" and len(parts) >= 2:
                job.description_text = _netflix_detail(parts[1])
        except Exception as e:  # noqa: BLE001
            log.debug("ats detail failed for %s: %s", job.canonical_url, e)
