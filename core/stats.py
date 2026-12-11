"""
Statistical analysis and automatic, data-driven winner determination (module 8).
Nothing here knows in advance which algorithm is better: every verdict comes from the
measured DataFrame produced by core.experiment.run_experiment.
"""
import numpy as np
import pandas as pd
from scipy import stats


def summary_table(df):
    g = df.groupby("algorithm")
    out = pd.DataFrame({
        "Best": g.final_best.min(), "Mean": g.final_best.mean(), "Worst": g.final_best.max(),
        "Median": g.final_best.median(), "Std": g.final_best.std(ddof=1),
        "Mean time (s)": g.time_s.mean(), "Mean FEs": g.fes.mean(),
        "Mean iterations": g.iterations.mean(),
        "Median FEs to 99% of improvement": g.fes_to_99pct.median(),
        "Success rate (%)": 100 * g.success.mean(),
        "Mean improvement vs initial best (%)": g.improvement_pct.mean(),
    })
    return out


def wilcoxon_test(df, alpha=0.05):
    """Paired Wilcoxon signed-rank test on final fitness (run r of SSA vs run r of HHO,
    which started from the same initial population)."""
    s, h = df[df.algorithm == "SSA"], df[df.algorithm == "HHO"]
    if set(s.run) != set(h.run):
        raise ValueError("SSA and HHO runs are not paired (different run indices).")
    p = s.merge(h, on="run", suffixes=("_s", "_h"))
    a, b = p.final_best_s.to_numpy(), p.final_best_h.to_numpy()
    n = len(a)
    diff = a - b
    # SciPy drops zero differences, so the test effectively uses n_effective pairs
    res = {"n_pairs": n, "n_effective": int(np.count_nonzero(diff)), "alpha": alpha,
           "median_diff (SSA-HHO)": float(np.median(diff)) if n else np.nan}
    if n < 6:
        res.update(statistic=np.nan, p_value=np.nan, significant=False,
                   interpretation=f"Only {n} paired runs: too few for a meaningful Wilcoxon test (use ≥ 6, ideally 30).")
        return res
    if np.all(diff == 0):
        res.update(statistic=np.nan, p_value=1.0, significant=False,
                   interpretation="Both algorithms produced identical final values in every run, so there is no difference to test.")
        return res
    stat, p = stats.wilcoxon(a, b, zero_method="wilcox", alternative="two-sided")
    sig = bool(p < alpha)
    better = "SSA" if np.median(diff) < 0 else "HHO"
    if np.median(diff) == 0:                        # tie-break on the mean when the median difference is 0
        better = "SSA" if np.mean(diff) < 0 else "HHO"
    if sig:
        text = (f"p = {p:.3g} < α = {alpha}: the difference is statistically significant. "
                f"{better} reached lower (better) final fitness in paired runs.")
    else:
        text = (f"p = {p:.3g} ≥ α = {alpha}: no statistically significant difference was detected; "
                f"any gap in the means may be due to chance.")
    res.update(statistic=float(stat), p_value=float(p), significant=sig,
               better=better if sig else None, interpretation=text)
    return res


def _lower(a_val, b_val, rel_tol=1e-9):
    """Return the algorithm with the lower value or 'Tie'."""
    if np.isnan(a_val) and np.isnan(b_val):
        return "Tie"
    if np.isnan(a_val):
        return "HHO"
    if np.isnan(b_val):
        return "SSA"
    if abs(a_val - b_val) <= rel_tol * max(abs(a_val), abs(b_val), 1e-300):
        return "Tie"
    return "SSA" if a_val < b_val else "HHO"


def determine_winners(df, alpha=0.05):
    s = summary_table(df)
    w = wilcoxon_test(df, alpha)
    ssa, hho = s.loc["SSA"], s.loc["HHO"]
    fitness = w.get("better") if w["significant"] else "No significant difference"
    verdict = {
        "Better fitness": fitness,
        "Fewer FEs to 99% of improvement": _lower(ssa["Median FEs to 99% of improvement"],
                                     hho["Median FEs to 99% of improvement"]),
        "More consistent (lower std)": _lower(ssa["Std"], hho["Std"]),
        "Less execution time": _lower(ssa["Mean time (s)"], hho["Mean time (s)"]),
    }
    score = {"SSA": 0, "HHO": 0}
    weights = {"Better fitness": 2, "Fewer FEs to 99% of improvement": 1,
               "More consistent (lower std)": 1, "Less execution time": 1}
    for k, v in verdict.items():
        if v in score:
            score[v] += weights[k]
    # P1-6: the overall headline must never contradict the Wilcoxon fitness
    # verdict. When fitness is not significant (including n < 6, where the
    # test is not computable), no overall winner is declared, whatever the
    # secondary criteria say. When fitness IS significant, the fitness
    # winner is the headline -- the weighted score can no longer crown the
    # other algorithm on secondary criteria alone. The per-criterion scores
    # are unchanged and stay visible; only the headline is gated.
    if not w["significant"]:
        overall = "Not determined"
    else:
        overall = w["better"]
    verdict["Overall (weighted: fitness ×2)"] = overall
    return verdict, score, w
