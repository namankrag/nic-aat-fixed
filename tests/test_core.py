"""Validation tests: run with  python -m pytest -q"""
import numpy as np
import pandas as pd
import pytest

from core.benchmarks import BENCHMARKS
from core.experiment import ExperimentConfig, initial_population, make_algorithm, run_experiment
from core.hho import HHO
from core.ssa import SSA
from core.stats import determine_winners, wilcoxon_test


@pytest.mark.parametrize("key", list(BENCHMARKS))
def test_global_minimum_is_zero(key):
    b = BENCHMARKS[key]
    for d in (2, 5, 30):
        assert abs(b.func(b.optimum(d)[None, :])[0] - b.f_min) < 1e-12


@pytest.mark.parametrize("algo", [SSA, HHO])
def test_converges_on_sphere(algo):
    b = BENCHMARKS["sphere"]
    a = algo(b.func, 10, b.lb, b.ub, 30, max_iter=500, rng=np.random.default_rng(0)).run()
    assert a.best_fit < 1e-3          # starts around 1e4


@pytest.mark.parametrize("algo", [SSA, HHO])
def test_bounds_budget_and_monotone_curve(algo):
    b = BENCHMARKS["rastrigin"]
    a = algo(b.func, 5, b.lb, b.ub, 20, max_fes=2000, rng=np.random.default_rng(1),
             record_positions=True).run()
    assert a.fes >= 2000 and a.fes < 2000 + 3 * 20      # stops at budget (HHO may overshoot by < 2N)
    assert np.all(np.diff(a.curve) <= 0)                # best-so-far never gets worse
    for h in a.history:
        assert h["positions"].min() >= b.lb and h["positions"].max() <= b.ub
    assert a.best_fit == pytest.approx(b.func(a.best_pos[None])[0])


def test_ssa_c1_schedule():
    b = BENCHMARKS["sphere"]
    a = SSA(b.func, 2, b.lb, b.ub, 10, max_iter=10, rng=np.random.default_rng(0))
    a.step()
    assert a.c1 == pytest.approx(2 * np.exp(-(4 * 1 / 10) ** 2))


def test_hho_energy_and_strategies():
    b = BENCHMARKS["sphere"]
    a = HHO(b.func, 2, b.lb, b.ub, 30, max_iter=100, rng=np.random.default_rng(0))
    snaps = [a.step() for _ in range(100)]
    assert snaps[0]["E1"] == pytest.approx(2 * (1 - 1 / 100))
    assert all(np.all(np.abs(s["energy"]) <= s["E1"] + 1e-12) for s in snaps)
    used = set(np.concatenate([s["strategy"] for s in snaps]))
    assert used == {0, 1, 2, 3, 4}                      # all five behaviours occur


def test_paired_initial_population_and_reproducibility():
    c = ExperimentConfig(dim=4, max_iter=20, runs=3)
    s, h = make_algorithm("SSA", c, 0, True), make_algorithm("HHO", c, 0, True)
    assert np.array_equal(s.history[0]["positions"], h.history[0]["positions"])
    assert np.array_equal(initial_population(c, 1), initial_population(c, 1))
    d1, _ = run_experiment(c)
    d2, _ = run_experiment(c)
    assert np.array_equal(d1.final_best, d2.final_best)


def test_equal_fe_budget():
    c = ExperimentConfig(dim=5, max_iter=50, runs=2, budget_mode="fe")
    df, _ = run_experiment(c)
    assert (df.fes >= c.fe_budget).all() and (df.fes < c.fe_budget + 2 * c.pop_size + 1).all()


def test_wilcoxon_and_winner_are_data_driven():
    c = ExperimentConfig(func_key="sphere", dim=5, max_iter=100, runs=12)
    df, _ = run_experiment(c)
    w = wilcoxon_test(df)
    assert 0 <= w["p_value"] <= 1
    swapped = df.copy()
    swapped["algorithm"] = swapped.algorithm.map({"SSA": "HHO", "HHO": "SSA"})
    v1, _, _ = determine_winners(df)
    v2, _, _ = determine_winners(swapped)
    flip = {"SSA": "HHO", "HHO": "SSA"}
    assert v2["Better fitness"] == flip.get(v1["Better fitness"], v1["Better fitness"])


def _synthetic_df(ssa_finals, hho_finals, ssa_time=0.5, hho_time=0.5,
                  ssa_fes99=100.0, hho_fes99=100.0):
    """DataFrame shaped like run_experiment output, for winner-logic tests."""
    rows = []
    for i, v in enumerate(ssa_finals):
        rows.append({"algorithm": "SSA", "run": i, "final_best": v, "time_s": ssa_time,
                     "fes": 100, "iterations": 10, "fes_to_99pct": ssa_fes99,
                     "success": True, "improvement_pct": 99.0, "initial_best": v + 10.0})
    for i, v in enumerate(hho_finals):
        rows.append({"algorithm": "HHO", "run": i, "final_best": v, "time_s": hho_time,
                     "fes": 100, "iterations": 10, "fes_to_99pct": hho_fes99,
                     "success": True, "improvement_pct": 99.0, "initial_best": v + 10.0})
    return pd.DataFrame(rows)


def test_overall_not_determined_when_too_few_runs():
    # P1-6 regression: at n=5 the Wilcoxon test is skipped, so the weighted
    # score must not crown a winner (before the fix it crowned HHO 2:1 on
    # secondary criteria alone).
    df = _synthetic_df([5.0, 5.1, 4.9, 5.2, 5.0], [9.0, 9.1, 8.9, 9.2, 9.0],
                       ssa_time=0.5, hho_time=0.4, ssa_fes99=200.0, hho_fes99=100.0)
    v, score, w = determine_winners(df)
    assert w["significant"] is False
    assert v["Better fitness"] == "No significant difference"
    assert score == {"SSA": 0, "HHO": 2}  # weights unchanged, headline gated
    assert v["Overall (weighted: fitness ×2)"] == "Not determined"


def test_overall_not_determined_when_fitness_not_significant():
    # P1-6 regression: 30 runs with exactly balanced paired differences
    # (p = 1.0) must not crown a winner.
    base = np.linspace(1.0, 2.0, 30)
    delta = np.array([0.01 if i % 2 == 0 else -0.01 for i in range(30)])
    df = _synthetic_df(list(base), list(base + delta))
    v, _, w = determine_winners(df)
    assert w["significant"] is False
    assert w["p_value"] == pytest.approx(1.0)
    assert v["Overall (weighted: fitness ×2)"] == "Not determined"


def test_overall_never_contradicts_significant_fitness():
    # P1-6 regression: HHO wins fitness decisively, but SSA wins all three
    # secondary criteria (faster, more consistent, quicker to 99%). Before
    # the fix the weighted score crowned SSA 3:2 against a significant
    # fitness verdict for HHO.
    df = _synthetic_df([100.0] * 30, [1.0 + 0.01 * i for i in range(30)],
                       ssa_time=0.01, hho_time=1.0,
                       ssa_fes99=10.0, hho_fes99=500.0)
    v, score, w = determine_winners(df)
    assert w["significant"] is True and w["better"] == "HHO"
    assert score == {"SSA": 3, "HHO": 2}  # weights unchanged
    assert v["Overall (weighted: fitness ×2)"] == "HHO"


def test_schedule_identical_in_both_budget_modes():
    c = ExperimentConfig(dim=2, pop_size=10, max_iter=20)
    fe, it = make_algorithm("SSA", c, 0), make_algorithm("SSA", c.with_(budget_mode="iter"), 0)
    for _ in range(20):
        fe.step(), it.step()
        assert fe.c1 == pytest.approx(it.c1)
    assert fe.progress() == it.progress() == 1.0


def test_ssa_random_food_stays_on_budget():
    c = ExperimentConfig(dim=2, pop_size=10, max_iter=20,
                         ssa_params={"n_leaders": None, "c1_a": 2.0, "c1_b": 4.0, "food_init": "random"})
    assert make_algorithm("SSA", c, 0).run().fes == c.fe_budget == 210


def test_wilcoxon_pairs_by_run():
    c = ExperimentConfig(dim=3, max_iter=20, runs=8)
    df, _ = run_experiment(c)
    w = wilcoxon_test(df.sample(frac=1, random_state=0))       # row order must not matter
    assert w == wilcoxon_test(df) and w["n_effective"] <= w["n_pairs"] == 8
    with pytest.raises(ValueError):
        wilcoxon_test(df[~((df.algorithm == "HHO") & (df.run == 1))])


def test_report_builds_from_degenerate_results():
    from report.pdf_report import build_report
    c = ExperimentConfig(dim=2, pop_size=6, max_iter=5, runs=1)
    df, curves = run_experiment(c)
    df["final_best"] = 1.0                                     # identical fitness everywhere
    pdf = build_report(c, {"sphere": (df, curves)})
    assert pdf[:5] == b"%PDF-"


def test_sensitivity_cells_are_reused():
    from core.experiment import _cell, sensitivity_grid
    c = ExperimentConfig(dim=2, runs=2)
    a = sensitivity_grid(c, [6, 8], [5, 10], 2)
    misses = _cell.cache_info().misses
    b = sensitivity_grid(c, [6, 8, 10], [5, 10], 2)               # 2 new cells, 4 reused
    assert _cell.cache_info().misses == misses + 2
    assert a.equals(b[b.pop_size != 10].reset_index(drop=True))
