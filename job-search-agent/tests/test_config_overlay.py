"""Config layering: generic config.yaml + machine-local config.local.yaml."""

from __future__ import annotations

from jobagent.config import _deep_merge, load_config, write_local_template


def test_deep_merge_keeps_base_keys_and_replaces_lists():
    base = {
        "search": {"target_titles": ["Base"], "locations": ["Berlin"]},
        "apply": {"live_submit_enabled": False},
    }
    overlay = {"search": {"target_titles": ["Mine"], "locations": ["Paris", "Lyon"]}}

    merged = _deep_merge(base, overlay)

    assert merged["search"]["target_titles"] == ["Mine"]
    assert merged["search"]["locations"] == ["Paris", "Lyon"]
    # untouched base keys survive
    assert merged["apply"]["live_submit_enabled"] is False


def test_load_config_applies_local_overlay(tmp_path):
    base = tmp_path / "config.yaml"
    local = tmp_path / "config.local.yaml"
    base.write_text(
        "search:\n"
        "  target_titles: [Base Role]\n"
        "  locations: [Berlin]\n"
        "routing:\n"
        "  min_pay_lpa: 0\n",
        encoding="utf-8",
    )
    local.write_text(
        "search:\n"
        "  target_titles: [My Role]\n"
        "routing:\n"
        "  min_pay_lpa: 19.5\n",
        encoding="utf-8",
    )

    cfg = load_config(base, local)

    assert cfg.search.target_titles == ["My Role"]
    assert cfg.search.locations == ["Berlin"]       # base list preserved
    assert cfg.routing.min_pay_lpa == 19.5          # overlay scalar wins


def test_explicit_base_config_ignores_local_overlay(tmp_path):
    base = tmp_path / "config.yaml"
    base.write_text("search:\n  target_titles: [Base Role]\n", encoding="utf-8")

    cfg = load_config(base)

    assert cfg.search.target_titles == ["Base Role"]


def test_missing_config_falls_back_to_code_defaults(tmp_path):
    cfg = load_config(tmp_path / "does-not-exist.yaml")
    assert cfg.routing.discard_below == 70.0
    assert cfg.apply.live_submit_enabled is False


def test_write_local_template_only_when_missing(tmp_path):
    template = tmp_path / "template.yaml"
    template.write_text("search:\n  target_titles: [Template Role]\n", encoding="utf-8")
    target = tmp_path / "config.local.yaml"

    write_local_template(target, template)
    assert target.exists()

    target.write_text("search:\n  target_titles: [Already Mine]\n", encoding="utf-8")
    write_local_template(target, template)
    assert "Already Mine" in target.read_text(encoding="utf-8")