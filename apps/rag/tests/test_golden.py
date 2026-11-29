import json
from datetime import date

from rag.evals.metrics import contains_phrase
from rag.evals.runner import declines, fact_check, load_golden, stale_in_top
from rag.seed import GOLDEN_PATH, POLICIES, golden_cases, section_paths


def _current_sections():
    return {path: section for policy in POLICIES for path, section in section_paths(policy.title, policy.current)}


def test_golden_file_matches_seed():
    assert json.loads(GOLDEN_PATH.read_text()) == golden_cases()


def test_golden_labels_point_at_real_sections():
    sections = _current_sections()
    cases = load_golden()
    assert len({case["id"] for case in cases}) == len(cases)
    for case in cases:
        answerable = case.get("answerable", True)
        assert bool(case["relevant"]) == answerable, case["id"]
        assert case["reference_answer"] and case["description"], case["id"]
        for label in case["relevant"]:
            assert label["header_path"] in sections, case["id"]
            assert label["header_path"].startswith(label["title"]), case["id"]
            if "contains" in label:
                assert contains_phrase(sections[label["header_path"]].body, label["contains"]), case["id"]


def test_golden_covers_every_kind():
    kinds = {case["kind"] for case in load_golden()}
    assert kinds == {"single_section", "versioned", "paraphrase", "multi_section", "unanswerable"}


def test_changed_sections_carry_markers_that_tell_versions_apart():
    for policy in POLICIES:
        current = dict(section_paths(policy.title, policy.current))
        current_text = " ".join(section.body for section in current.values())
        for version in policy.history:
            for path, old in section_paths(policy.title, version):
                new = current.get(path)
                if new is not None and new.body != old.body:
                    assert new.marker, (policy.filename, path)
                    assert not contains_phrase(old.body, new.marker), (policy.filename, version.label, path)
                if old.marker:
                    assert contains_phrase(old.body, old.marker), (policy.filename, version.label, path)
                    assert not contains_phrase(current_text, old.marker), (policy.filename, version.label, path)


def test_seed_labels_are_upload_dates_that_increase_to_the_current_file():
    for policy in POLICIES:
        dates = [date.fromisoformat(version.label) for version in policy.versions()]
        assert dates == sorted(dates) and len(set(dates)) == len(dates), policy.filename


def test_versioned_cases_have_stale_markers():
    for case in load_golden():
        if case["kind"] == "versioned":
            assert case.get("stale"), case["id"]


def test_reference_answers_satisfy_their_own_fact_checks():
    for case in load_golden():
        checked = fact_check(case["reference_answer"], case.get("answer_facts") or [], case.get("forbidden_facts") or [])
        assert not checked["missing_facts"], case["id"]
        assert not checked["stale_facts_in_answer"], case["id"]


def test_stale_in_top_matches_title_and_phrase():
    stale = [{"title": "Refunds", "contains": "minus a 15% restocking fee"}]
    old = {"title": "Refunds", "content": "## Restocking fee\n\nOpened electronics are refunded\nminus a 15% restocking fee."}
    other = {"title": "Shipping", "content": "minus a 15% restocking fee"}
    assert stale_in_top([old], stale)
    assert not stale_in_top([other], stale)
    assert not stale_in_top([other, other, other, other, other, old], stale)


def test_fact_check_accepts_spellings_and_flags_stale_values():
    checked = fact_check("It is a ten percent fee, not 15%.", [["10%", "ten percent"]], ["15%"])
    assert checked["fact_recall"] == 1.0
    assert checked["stale_facts_in_answer"] == ["15%"]
    assert fact_check("No fee.", ["$6.95"], [])["missing_facts"] == ["$6.95"]


def test_declines_spots_dont_know_but_not_negative_policy_facts():
    assert declines("I don't know. The context doesn't mention gift cards.", False)
    assert declines("The policy doesn\u2019t specify a price for overnight delivery.", False)
    assert declines("anything", True)
    assert not declines("Accidental damage is not covered by the warranty [1].", False)
    assert not declines("Cash on delivery is not available [1].", False)
    assert not declines("No. Express shipping is unavailable for P.O. boxes [1].", False)
    assert not declines("The fee is 10% [1]. An older document says otherwise.", False)
