"""Keep a planning estimate distinct from actual target-machine acceptance."""

import pytest

from search.search_engine import SearchEngine

# The user keeps this machine-specific benchmark local; source-only clones
# should report that optional check as skipped, rather than fail collection.
run_profile = pytest.importorskip("benchmark_minimum_profile").run_profile


def test_quick_profile_checks_results_without_claiming_target_measurement() -> None:
    report = run_profile(repeats=1)
    assert report["target"]["measured_on_target"] is False
    assert report["worker_memory"]["limit_bytes"] == 512 * 1024 * 1024
    assert all(item["functional_check"] == "PASS" for item in report["cases"].values())
    assert set(report["cases"]) == {"literal_find", "regex_find", "regex_replace", "unicode_replace"}


@pytest.mark.parametrize(("repeats", "low", "high"), [(0, 2, 4), (101, 2, 4), (1, 4, 2)])
def test_invalid_profile_cannot_launch_a_large_or_inverted_run(repeats: int, low: int, high: int) -> None:
    with pytest.raises(ValueError):
        run_profile(repeats=repeats, scale_low=low, scale_high=high)


def test_incorrect_results_cannot_be_reported_as_a_fast_success(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SearchEngine, "find_all", lambda *args, **kwargs: [])
    with pytest.raises(RuntimeError, match="result mismatch"):
        run_profile(repeats=1)
