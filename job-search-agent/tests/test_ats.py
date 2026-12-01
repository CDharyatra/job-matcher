"""Company-portal collector mapping/filters (no network — fixture payloads)."""

import urllib.parse

from jobagent.ats import (
    _age_ok,
    _boards,
    _in_scope,
    _iso,
    _map_item,
    _normalize_location,
    _smartrecruiters_jobs,
    _strip_html,
    _title_relevant,
    _workday_india_facets,
)


def _gh_item(**kw):
    base = {
        "id": 4241380009,
        "title": "Machine Learning Engineer - L3",
        "location": {"name": "Bengaluru"},
        "absolute_url": "https://job-boards.greenhouse.io/rzr/jobs/4241380009",
        "company_name": "RZR",
        "first_published": "2026-10-10T09:00:00-04:00",
    }
    base.update(kw)
    return base


def test_greenhouse_maps_to_external_job():
    job = _map_item("greenhouse", "rzr", "RZR", _gh_item())
    assert job is not None
    assert job.source == "ats"
    assert job.apply_type == "external_ats"
    assert job.title == "Machine Learning Engineer - L3"
    assert job.company == "RZR"
    assert job.location == "Bengaluru"
    assert job.canonical_url.startswith("https://job-boards.greenhouse.io/")
    assert job.posted_at and job.posted_at.startswith("2026-10-10")
    assert job.source_job_id == "greenhouse:rzr:4241380009"


def test_lever_bangalore_in_title_repairs_location():
    item = {
        "id": "abc-123", "text": "Senior Machine Learning Engineer (Bangalore/Noida Location)",
        "categories": {"location": "Noida"},
        "hostedUrl": "https://jobs.lever.co/levelai/abc-123",
        "createdAt": 1791500000000,
    }
    job = _map_item("lever", "levelai", "Level AI", item)
    assert job is not None
    assert "Bengaluru" in job.location
    assert _in_scope(job.location)


def test_lever_single_city_outside_scope_dropped():
    item = {
        "id": "xyz", "text": "Senior Machine Learning Engineer",
        "categories": {"location": "Noida"},
        "hostedUrl": "https://jobs.lever.co/levelai/xyz",
        "createdAt": 1791500000000,
    }
    assert _map_item("lever", "levelai", "Level AI", item) is None


def test_ashby_maps():
    item = {
        "id": "2aae524c", "title": "Machine Learning Engineer",
        "location": "Bengaluru",
        "jobUrl": "https://jobs.ashbyhq.com/spector-ai/2aae524c",
        "publishedAt": "2026-10-09T12:00:00.000Z",
        "descriptionPlain": "Build ML models with Python and PyTorch in Bengaluru.",
    }
    job = _map_item("ashby", "spector-ai", "Spector.ai", item)
    assert job is not None
    assert (job.company, job.location) == ("Spector.ai", "Bengaluru")
    assert "Python" in job.description_text
    assert "<" not in job.description_text


def test_ashby_maps_secondary_locations_and_compensation():
    item = {
        "id": "aiprise-2", "title": "Software Engineer II",
        "location": "Pune",
        "secondaryLocations": [{"location": "Bangalore"}],
        "jobUrl": "https://jobs.ashbyhq.com/aiprise/aiprise-2",
        "publishedAt": "2026-11-20T00:00:00.000Z",
        "descriptionPlain": "Python backend and AI systems.",
        "compensation": {
            "compensationTierSummary": "₹30L – ₹50L • Offers Bonus",
            "compensationTiers": [{"components": [{
                "compensationType": "Salary", "currencyCode": "INR",
                "minValue": 3000000, "maxValue": 5000000,
            }]}],
        },
    }
    job = _map_item("ashby", "aiprise", "AiPrise", item)
    assert job is not None
    assert "Bangalore" in job.location
    assert (job.salary_min, job.salary_max, job.salary_currency) == (
        3000000, 5000000, "INR")
    assert job.salary_raw == "₹30L – ₹50L • Offers Bonus"


def test_smartrecruiters_maps_and_builds_posting_url():
    item = {
        "id": "744000157728799", "name": "Machine Learning Engineer",
        "location": {"city": "Bengaluru", "country": "in",
                     "fullLocation": "Bengaluru, , India"},
        "releasedDate": "2026-10-26T06:47:08.354Z",
    }
    job = _map_item("smartrecruiters", "freshworks", "Freshworks", item)
    assert job is not None
    assert job.source_job_id == "smartrecruiters:freshworks:744000157728799"
    assert job.canonical_url == (
        "https://jobs.smartrecruiters.com/freshworks/744000157728799")


def test_workday_maps_and_builds_url():
    item = {
        "title": "Machine Learning Engineer",
        "locationsText": "Bengaluru, India",
        "externalPath": "/job/Bengaluru-India/ML-Engineer_JR123",
        "postedOn": "Posted 3 Days Ago",
        "_host": "nvidia.wd5.myworkdayjobs.com",
        "_tenant": "nvidia",
    }
    job = _map_item("workday", "NVIDIAExternalCareerSite", "NVIDIA", item)
    assert job is not None
    assert job.source_job_id.startswith(
        "workday:nvidia.wd5.myworkdayjobs.com:nvidia:NVIDIAExternalCareerSite:")
    assert job.canonical_url.startswith(
        "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/")
    assert job.posted_at is not None


def test_workday_multi_location_uses_primary_city_from_path():
    item = {
        "title": "Research Scientist - Nemotron India",
        "locationsText": "3 Locations",
        "externalPath": "/job/India-Bengaluru/Research-Scientist_JR2028483",
        "postedOn": "Posted 2 Days Ago",
        "_host": "nvidia.wd5.myworkdayjobs.com",
        "_tenant": "nvidia",
    }
    job = _map_item("workday", "NVIDIAExternalCareerSite", "NVIDIA", item)
    assert job is not None
    assert job.location == "India, Bengaluru"


def test_workday_hyphen_padded_path_has_no_empty_segments():
    item = {
        "title": "Lead AI/ML Engineer",
        "locationsText": "3 Locations",
        "externalPath": "/job/India---Bangalore/LMTS-Lead-AI-ML_JR1",
        "postedOn": "Posted 1 Day Ago",
        "_host": "salesforce.wd12.myworkdayjobs.com",
        "_tenant": "salesforce",
    }
    job = _map_item("workday", "External_Career_Site", "Salesforce", item)
    assert job is not None
    assert job.location == "India, Bangalore"


def test_workday_facets_find_bangalore_before_country():
    facets = [
        {"facetParameter": "locationMainGroup", "values": [
            {"facetParameter": "locationHierarchy1", "descriptor": "India",
             "id": "country-1", "values": [
                 {"facetParameter": "locations", "descriptor": "Bangalore",
                  "id": "city-1"},
             ]},
        ]},
    ]
    assert _workday_india_facets(facets) == {"locations": ["city-1"]}


def test_amazon_maps_india_location_and_date():
    item = {
        "id_icims": "10586334",
        "title": "Research Scientist III, Last Mile Science",
        "normalized_location": "Bengaluru, Karnataka, IND",
        "posted_date": "October 22, 2026",
        "job_path": "/en/jobs/10586334/research-scientist-iii-last-mile-science",
        "description": "Build machine learning models with Python.",
    }
    job = _map_item("amazon", "amazon", "Amazon", item)
    assert job is not None
    assert job.canonical_url.startswith("https://www.amazon.jobs/en/jobs/")
    assert job.posted_at and job.posted_at.startswith("2026-10-22")


def test_workable_inline_description_is_used():
    item = {
        "title": "Machine Learning Engineer",
        "shortcode": "ABC123",
        "url": "https://apply.workable.com/huggingface/j/ABC123/",
        "published_on": "2026-10-24",
        "locations": [{"city": "Bengaluru", "country": "India"}],
        "telecommuting": False,
        "description": "<p>Build Python and PyTorch services.</p>",
    }
    job = _map_item("workable", "huggingface", "Hugging Face", item)
    assert job is not None
    assert "PyTorch" in job.description_text


def test_netflix_uses_name_field():
    item = {
        "id": 790318948448,
        "name": "Machine Learning Engineer",
        "location": "Bengaluru, India",
        "canonicalPositionUrl": "https://explore.jobs.netflix.net/careers/job/790318948448",
        "t_create": 1791936000,
        "job_description": "",
    }
    job = _map_item("netflix", "netflix", "Netflix", item)
    assert job is not None
    assert job.title == "Machine Learning Engineer"


def test_irrelevant_title_dropped():
    assert _map_item("greenhouse", "rzr", "RZR",
                     _gh_item(title="Sales Manager")) is None


def test_missing_title_or_url_dropped():
    assert _map_item("greenhouse", "rzr", "RZR", _gh_item(title="")) is None
    assert _map_item("greenhouse", "rzr", "RZR", _gh_item(absolute_url="")) is None


def test_title_relevance():
    assert _title_relevant("Software Engineer, Backend")
    assert _title_relevant("Senior Machine Learning Engineer (GenAI)")
    assert _title_relevant("AI Engineer")
    assert not _title_relevant("Technical Recruiter")
    assert not _title_relevant("Account Executive")
    assert not _title_relevant("Software Engineering Intern")
    assert not _title_relevant("Senior Engineering Manager, Backend")
    assert not _title_relevant("AI Tutor - Uzbek")
    assert not _title_relevant("Software Engineer - Storage")


def test_location_scope():
    assert _in_scope("Bengaluru")
    assert _in_scope("Bengaluru, Hyderabad, Delhi NCR")
    assert _in_scope("Remote - India")
    assert _in_scope("Remote")
    assert _in_scope("")
    assert not _in_scope("Noida")
    assert not _in_scope("Hyderabad")
    assert not _in_scope("Remote - US")


def test_normalize_location_appends_bangalore():
    assert _normalize_location("ML Engineer (Bangalore/Noida)", "Noida") == "Noida / Bengaluru"
    assert _normalize_location("ML Engineer", "Bengaluru") == "Bengaluru"


def test_iso_parses_epoch_ms_and_iso():
    assert _iso(1791500000000).startswith("2026-10-")
    assert _iso("2026-10-10T09:00:00-04:00").startswith("2026-10-10")
    assert _iso("") is None
    assert _iso(None) is None


def test_strip_html():
    assert _strip_html("<p>Hello <b>World</b></p>") == "Hello World"


def test_strip_html_unescapes_first():
    assert _strip_html("&lt;p&gt;Hello&lt;/p&gt;") == "Hello"
    assert _strip_html("R&amp;D") == "R&D"


def test_lever_detail_handles_string_content(monkeypatch):
    import jobagent.ats as ats_mod
    response = {
        "description": "<p>ML role</p>",
        "lists": [{"text": "Requirements", "content": "<li>Python and PyTorch</li>"}],
    }
    monkeypatch.setattr(ats_mod, "_request_json", lambda url, payload=None: response)
    text = ats_mod._lever_detail("levelai", "abc")
    assert "Python" in text
    assert "<" not in text


def test_freshness_requires_a_parseable_recent_date():
    import jobagent.ats as ats_mod
    assert not _age_ok(ats_mod.Job(posted_at=None), 168)
    assert _age_ok(ats_mod.Job(posted_at="2026-10-24T00:00:00+00:00"), 10_000)
    assert not _age_ok(ats_mod.Job(posted_at="2020-01-01T00:00:00+00:00"), 168)


class _Cfg:
    def __init__(self, companies=None, registry=None):
        ats = {}
        if companies is not None:
            ats["companies"] = companies
        if registry is not None:
            ats["registry"] = str(registry)
        self.platforms = {"ats": ats}
        self.search = type("S", (), {"locations": ["Bengaluru", "Bangalore"]})()


def test_ats_max_age_defaults_to_30_days():
    import jobagent.ats as ats_mod
    assert ats_mod._max_age_hours(_Cfg()) == 30 * 24


def test_ats_max_age_reads_config():
    import jobagent.ats as ats_mod
    cfg = _Cfg()
    cfg.platforms["ats"]["max_age_days"] = 14
    assert ats_mod._max_age_hours(cfg) == 14 * 24


def test_smartrecruiters_india_scope_filters_and_paginates(monkeypatch):
    import jobagent.ats as ats_mod
    urls = []

    def response(url, payload=None):
        urls.append(url)
        offset = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["offset"][0])
        count = 100 if offset == 0 else 1
        return {"totalFound": 101, "content": [{"id": str(offset + i)}
                                               for i in range(count)]}

    monkeypatch.setattr(ats_mod, "_request_json", response)
    jobs = _smartrecruiters_jobs("BoschGroup", _Cfg())
    assert len(jobs) == 101
    assert len(urls) == 2
    assert all("country=in" in url for url in urls)
    assert "offset=100" in urls[1]


def test_custom_companies_used_as_is():
    custom = [{"provider": "lever", "board": "x", "company": "X"}]
    assert _boards(_Cfg(custom)) == custom


def test_disabled_boards_are_skipped():
    custom = [
        {"provider": "lever", "board": "x", "company": "X"},
        {"provider": "lever", "board": "y", "company": "Y", "enabled": False},
    ]
    assert _boards(_Cfg(custom)) == [custom[0]]


def test_registry_file_is_loaded(tmp_path, monkeypatch):
    import jobagent.ats as ats_mod
    path = tmp_path / "companies.yaml"
    path.write_text(
        "companies:\n"
        "  - {company: X, provider: ashby, board: x}\n",
        encoding="utf-8")
    monkeypatch.setattr(ats_mod.paths, "HOME", tmp_path)
    assert _boards(_Cfg(registry=path)) == [
        {"company": "X", "provider": "ashby", "board": "x"}]


def test_checked_in_registry_has_100_plus_boards():
    from jobagent.config import load_config
    boards = _boards(load_config())
    assert len(boards) >= 100
    assert {b["provider"] for b in boards} >= {
        "greenhouse", "lever", "ashby", "workday", "smartrecruiters",
        "workable", "talentbrew", "amazon", "netflix",
    }


def test_checked_in_registry_entries_are_unique_and_complete():
    from jobagent.config import load_config
    boards = _boards(load_config())
    companies = [b.get("company", "").strip().casefold() for b in boards]
    assert all(companies)
    assert len(companies) == len(set(companies))

    identities = []
    for board in boards:
        provider = board.get("provider")
        assert provider
        assert board.get("board") or board.get("site")
        if provider == "workday":
            assert board.get("host") and board.get("tenant")
        if provider == "talentbrew":
            assert board.get("host")
        identities.append((provider, board.get("host", ""),
                           board.get("board") or board.get("site")))
    assert len(identities) == len(set(identities))


# ---- TalentBrew / Radancy -------------------------------------------------

_BREW_RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Senior AI/ML Engineer - Bangalore</title>
    <description>Optum is hiring for Python, RAG and LangChain in Bengaluru.</description>
    <link>https://careers.example.com/job/bengaluru/senior-ai-ml-engineer/1/9001</link>
    <guid>9001</guid>
    <pubDate>Mon, 30 Nov 2026 06:00:00 GMT</pubDate>
    <category>Optum</category>
  </item>
  <item>
    <title>Machine Learning Engineer</title>
    <description>Other employer posting.</description>
    <link>https://careers.example.com/job/bengaluru/ml-engineer/1/9002</link>
    <guid>9002</guid>
    <pubDate>Mon, 30 Nov 2026 06:00:00 GMT</pubDate>
    <category>OtherCo</category>
  </item>
</channel></rss>"""


def _brew_entry(**kw):
    base = {"provider": "talentbrew", "board": "search-jobs",
            "company": "Optum", "host": "careers.example.com"}
    base.update(kw)
    return base


def _brew_item(**kw):
    base = {
        "title": "Senior AI/ML Engineer - Bangalore",
        "description": "Feed summary: Python and RAG.",
        "link": "https://careers.example.com/job/gurgaon/senior-ai-ml-engineer/1/9001",
        "guid": "9001",
        "pubDate": "Mon, 30 Nov 2026 06:00:00 GMT",
        "category": "Optum",
        "_host": "careers.example.com",
        "_feed_location": "Bengaluru, Karnataka, India",
    }
    base.update(kw)
    return base


def _brew_html(locality="Bengaluru", region="Karnataka", country="India",
               posted="2026-11-29"):
    place = {"@type": "Place", "address": {
        "@type": "PostalAddress", "addressLocality": locality,
        "addressRegion": region, "addressCountry": country}}
    payload = {"@context": "https://schema.org", "@type": "JobPosting",
               "datePosted": posted, "jobLocation": [place],
               "description": "<p>Build Python RAG services with LangGraph.</p>"}
    return ("<html><head><script type=\"application/ld+json\">"
            + __import__("json").dumps(payload) + "</script></head></html>")


def test_iso_zero_pads_single_digit_months_and_days():
    assert _iso("2026-1-5").startswith("2026-01-05")
    assert _iso("2026-11-1").startswith("2026-11-01")


def test_talentbrew_feed_filters_company_and_sets_host(monkeypatch):
    import jobagent.ats as ats_mod
    calls = {}

    def fake_text(url, max_bytes, content_types):
        calls["url"] = url
        calls["content_types"] = content_types
        calls["max_bytes"] = max_bytes
        return _BREW_RSS

    monkeypatch.setattr(ats_mod, "_request_text", fake_text)
    jobs = ats_mod._talentbrew_jobs(_brew_entry(company_filter="Optum"), _Cfg())
    assert len(jobs) == 1
    assert jobs[0]["guid"] == "9001"
    assert jobs[0]["_host"] == "careers.example.com"
    assert jobs[0]["_feed_location"] == "Bengaluru, Karnataka, India"
    assert "search-jobs/rss" in calls["url"]
    assert "l=Bengaluru%2C+Karnataka" in calls["url"]
    assert "application/rss+xml" in calls["content_types"]
    assert calls["max_bytes"] > 0


def test_talentbrew_feed_requires_bengaluru_scope(monkeypatch):
    import jobagent.ats as ats_mod
    monkeypatch.setattr(ats_mod, "_request_text",
                        lambda *a, **k: pytest_fail("must not fetch"))
    cfg = _Cfg()
    cfg.search = type("S", (), {"locations": ["Pune"]})()
    assert ats_mod._talentbrew_jobs(_brew_entry(), cfg) == []


def pytest_fail(message):
    raise AssertionError(message)


def test_talentbrew_feed_rejects_oversized_feed(monkeypatch):
    import jobagent.ats as ats_mod
    item = ("<item><title>ML Engineer</title><description>x</description>"
            "<link>https://careers.example.com/job/bengaluru/x/1/2</link>"
            "<guid>2</guid><pubDate>Mon, 30 Nov 2026 06:00:00 GMT</pubDate>"
            "<category>Optum</category></item>")
    huge = ("<?xml version=\"1.0\"?><rss><channel>"
            + item * (ats_mod._TALENTBREW_MAX_ITEMS + 1) + "</channel></rss>")
    monkeypatch.setattr(ats_mod, "_request_text", lambda *a, **k: huge)
    try:
        ats_mod._talentbrew_jobs(_brew_entry(), _Cfg())
    except ValueError as e:
        assert "too many items" in str(e)
    else:  # pragma: no cover - the guard must fire
        raise AssertionError("oversized feed was accepted")


def test_talentbrew_detail_reads_date_posted_and_description(monkeypatch):
    import jobagent.ats as ats_mod
    monkeypatch.setattr(ats_mod, "_request_text", lambda *a, **k: _brew_html())
    posted, where, desc = ats_mod._talentbrew_detail(
        "https://careers.example.com/job/gurgaon/x/1/9001")
    assert posted.startswith("2026-11-29")
    assert where == "Bengaluru, Karnataka, India"
    assert "LangGraph" in desc
    assert "<" not in desc


def test_talentbrew_detail_ignores_address_without_city(monkeypatch):
    import jobagent.ats as ats_mod
    monkeypatch.setattr(ats_mod, "_request_text",
                        lambda *a, **k: _brew_html(locality="", region="KA",
                                                   country="IN"))
    _posted, where, _desc = ats_mod._talentbrew_detail(
        "https://careers.example.com/job/bengaluru/x/1/9001")
    assert where == ""


def test_talentbrew_detail_requires_jobposting_json_ld(monkeypatch):
    import jobagent.ats as ats_mod
    monkeypatch.setattr(ats_mod, "_request_text",
                        lambda *a, **k: "<html><head></head><body>nope</body></html>")
    try:
        ats_mod._talentbrew_detail("https://careers.example.com/job/x/1/2")
    except ValueError as e:
        assert "JobPosting" in str(e)
    else:  # pragma: no cover
        raise AssertionError("missing JSON-LD was accepted")


def test_talentbrew_mapping_rejects_offhost_link():
    item = _brew_item(link="https://evil.example.net/job/x/1/9001")
    assert _map_item("talentbrew", "search-jobs", "Optum", item, _Cfg()) is None


def test_talentbrew_mapping_requires_numeric_job_id():
    item = _brew_item(link="https://careers.example.com/job/bengaluru/x/1/not-a-number")
    assert _map_item("talentbrew", "search-jobs", "Optum", item, _Cfg()) is None


def test_collect_ats_talentbrew_uses_detail_date_and_multi_city_location(monkeypatch):
    import jobagent.ats as ats_mod
    monkeypatch.setattr(ats_mod, "_boards", lambda cfg: [_brew_entry()])
    monkeypatch.setattr(ats_mod, "_talentbrew_jobs",
                        lambda entry, cfg: [_brew_item()])

    def fake_detail(url):
        # The slug says Gurgaon; only the detail page reveals Bengaluru.
        return ("2026-11-29T00:00:00+00:00", "Bengaluru, Karnataka, India",
                "Build Python RAG services with LangGraph and pgvector.")

    monkeypatch.setattr(ats_mod, "_talentbrew_detail", fake_detail)
    jobs = ats_mod.collect_ats(_Cfg())
    assert len(jobs) == 1
    assert jobs[0].location == "Bengaluru, Karnataka, India"
    assert jobs[0].posted_at.startswith("2026-11-29")
    assert jobs[0].apply_type == "external_ats"
    assert jobs[0].source_job_id == (
        "talentbrew:careers.example.com:search-jobs:9001")
    assert "LangGraph" in jobs[0].description_text


def test_collect_ats_talentbrew_drops_undated_postings(monkeypatch):
    import jobagent.ats as ats_mod
    monkeypatch.setattr(ats_mod, "_boards", lambda cfg: [_brew_entry()])
    monkeypatch.setattr(ats_mod, "_talentbrew_jobs",
                        lambda entry, cfg: [_brew_item()])
    monkeypatch.setattr(ats_mod, "_talentbrew_detail",
                        lambda url: (None, "Bengaluru, India", "Python role."))
    assert ats_mod.collect_ats(_Cfg()) == []


def test_collect_ats_talentbrew_skips_old_pubdate_without_fetching(monkeypatch):
    import jobagent.ats as ats_mod
    monkeypatch.setattr(ats_mod, "_boards", lambda cfg: [_brew_entry()])
    monkeypatch.setattr(
        ats_mod, "_talentbrew_jobs",
        lambda entry, cfg: [_brew_item(pubDate="Mon, 01 Jan 2024 06:00:00 GMT")])
    monkeypatch.setattr(ats_mod, "_talentbrew_detail",
                        lambda url: pytest_fail("stale item must not fetch detail"))
    assert ats_mod.collect_ats(_Cfg()) == []
