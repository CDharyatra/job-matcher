"""Naukri card parsing against the live markup observed 2026-09-28."""

from datetime import datetime, timedelta, timezone

from jobagent.browser.naukri import (
    _job_from_card, _max_age_hours, _within_max_age,
)
from jobagent.models import Job


class El:
    def __init__(self, text="", attrs=None):
        self._text = text
        self._attrs = attrs or {}

    def inner_text(self):
        return self._text

    def get_attribute(self, name):
        return self._attrs.get(name)


class LiveCard:
    """Mirrors the observed live structure (row1..row6, title attrs, tags)."""

    def query_selector(self, selector):
        if selector.startswith("a.title"):
            return El("", {"href": "https://www.naukri.com/job-listings-x-040926021073",
                           "title": "Lead/Senior Domino Data Lab with Python"})
        if "comp-name" in selector:
            return El("Epam", {"title": "Epam Systems"})
        if "locWdth" in selector or selector == ".location":
            return El("Bengaluru, Hyderabad, Chennai")
        if "job-post-day" in selector:
            return El("1 day ago")
        if "expwdth" in selector or selector == ".experience":
            return El("8-12 Yrs")
        if selector == "span.job-desc":
            return El("5-14 years of professional software experience.")
        return None

    def query_selector_all(self, selector):
        if "tag-li" in selector:
            return [El("Python"), El("Machine Learning"), El("")]
        return []

    def get_attribute(self, name):
        return "040926021073" if name == "data-job-id" else None


def test_live_card_fields():
    job = _job_from_card(LiveCard())
    assert job is not None
    assert job.title == "Lead/Senior Domino Data Lab with Python"
    assert job.company == "Epam Systems"
    assert job.location == "Bengaluru, Hyderabad, Chennai"
    assert job.source_job_id == "040926021073"  # data-job-id, leading zero kept
    assert (job.experience_min, job.experience_max) == (8.0, 12.0)
    assert "Python" in job.requirements and "Machine Learning" in job.requirements
    assert job.description_text != ""  # card snippet captured


class _NaukriCfg:
    def __init__(self, hours=None):
        naukri = {} if hours is None else {"max_age_hours": hours}
        self.platforms = {"naukri": naukri}


def _posted_hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(
        timespec="seconds")


def test_naukri_max_age_defaults_to_24h():
    assert _max_age_hours(_NaukriCfg()) == 24.0


def test_naukri_max_age_is_configurable():
    assert _max_age_hours(_NaukriCfg(6)) == 6.0


def test_naukri_keeps_job_within_24h():
    assert _within_max_age(Job(posted_at=_posted_hours_ago(23)), 24)


def test_naukri_drops_job_older_than_24h():
    assert not _within_max_age(Job(posted_at=_posted_hours_ago(25)), 24)


def test_naukri_drops_undated_job_as_strict():
    assert not _within_max_age(Job(posted_at=None), 24)