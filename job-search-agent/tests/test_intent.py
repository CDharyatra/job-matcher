from jobagent.config import Config
from jobagent.intent import build_queries


def make_cfg(*titles, expand=True):
    cfg = Config()
    cfg.search.target_titles = list(titles)
    cfg.search.must_have_skills = ["Python"]
    cfg.search.locations = ["Bengaluru"]
    cfg.search.expand_titles = expand
    cfg.search.remote_ok = False
    return cfg


def test_backend_synonyms_expand_by_default():
    titles = [q.title for q in build_queries(make_cfg("Backend Developer"))]
    assert "backend developer" in titles
    assert "backend engineer" in titles
    assert len(titles) > 1


def test_expand_titles_false_searches_verbatim():
    titles = [q.title for q in build_queries(
        make_cfg("Backend Developer", "Gen AI Engineer", expand=False))]
    assert titles == ["backend developer", "gen ai engineer"]


def test_query_cap_holds_without_expansion():
    titles = [q.title for q in build_queries(make_cfg(
        *[f"Role {i}" for i in range(12)], expand=False))]
    assert len(titles) == 8
