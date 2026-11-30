"""Ground-truth URL handling, from real links observed in the user's browser."""

from jobagent.browser import naukri as nk


class FakeEl:
    def __init__(self, text="", attrs=None):
        self._text = text
        self._attrs = attrs or {}

    def inner_text(self):
        return self._text

    def get_attribute(self, name):
        return self._attrs.get(name)


class FakeCard:
    def __init__(self, mapping):
        self._mapping = mapping

    def query_selector(self, selector):
        for key, el in self._mapping.items():
            if key in selector:
                return el
        return None


class FakeApplyPage:
    def __init__(self, present):
        self._present = set(present)

    def query_selector(self, selector):
        return object() if selector in self._present else None


def test_naukri_find_control(monkeypatch):
    from jobagent.browser import naukri as nk
    monkeypatch.setattr(nk, "wait_for_any_selector", lambda *a, **k: None)
    assert nk._find_apply_control(
        FakeApplyPage({nk.S.NAUKRI["company_site_apply"]})) == "external"
    assert nk._find_apply_control(
        FakeApplyPage({nk.S.NAUKRI["in_platform_apply"]})) == "apply"
    assert nk._find_apply_control(FakeApplyPage(set())) == "none"


def test_naukri_already_applied_wins(monkeypatch):
    from jobagent.browser import naukri as nk
    monkeypatch.setattr(nk, "wait_for_any_selector", lambda *a, **k: None)
    # badge present alongside (stale) button markup -> still "applied"
    assert nk._find_apply_control(FakeApplyPage(
        {nk.S.NAUKRI["already_applied"],
         nk.S.NAUKRI["in_platform_apply"]})) == "applied"


def test_detail_selectors_use_stable_hooks():
    # Regression: hashed CSS-module classes and tag-specific #ids both failed
    # on live pages. Selectors must use [class*=] / bare #id.
    from jobagent.browser import selectors as S
    assert "[class*='dang-inner-html']" in S.NAUKRI["detail_description"]
    assert S.NAUKRI["company_site_apply"] == "#company-site-button"
    assert S.NAUKRI["in_platform_apply"] == "#apply-button"


USER_NAUKRI_URLS = [
    ("https://www.naukri.com/job-listings-data-scientist-valuelabs-mumbai-all-areas-4-to-9-years-270926003553?src=sortby&sid=17905889603971727_2&xp=1&px=1&nignbevent_src=jobsearchDeskGNB",
     "270926003553", 4.0, 9.0),
    ("https://www.naukri.com/job-listings-generative-ai-engineer-n-infosys-noida-pune-bengaluru-5-to-7-years-230926006807?src=sortby&sid=17905889603971727_2&xp=2&px=1&nignbevent_src=jobsearchDeskGNB",
     "230926006807", 5.0, 7.0),
    ("https://www.naukri.com/job-listings-gen-ai-infosys-hyderabad-bengaluru-mumbai-all-areas-2-to-7-years-220926048634?src=sortby&sid=17905889603971727_2&xp=3&px=1&nignbevent_src=jobsearchDeskGNB",
     "220926048634", 2.0, 7.0),
    ("https://www.naukri.com/job-listings-senior-data-scientist-cyient-hyderabad-7-to-12-years-280926007971",
     "280926007971", 7.0, 12.0),
]


def _nk_card(href):
    return FakeCard({
        "a.title": FakeEl("Data Scientist", {"href": href}),
    })


def test_naukri_job_ids_from_user_links():
    for href, jid, _lo, _hi in USER_NAUKRI_URLS:
        job = nk._job_from_card(_nk_card(href))
        assert job is not None, href
        assert job.source_job_id == jid, href


def test_naukri_experience_band_from_url():
    for href, _jid, lo, hi in USER_NAUKRI_URLS:
        job = nk._job_from_card(_nk_card(href))
        assert (job.experience_min, job.experience_max) == (lo, hi), href
