"""
Experimental comparison engine (module 4).

Fairness rules enforced here:
  * Both algorithms get the SAME benchmark, dimension, bounds and population size.
  * Run r uses seed (base_seed + r) to create ONE initial population that is given to
    BOTH algorithms -> paired samples, suitable for the Wilcoxon signed-rank test.
  * Budget mode "fe" (default): both stop at exactly the same number of objective-function
    evaluations (FEs) — the budget is enforced inside each iteration, so neither
    algorithm ever exceeds it (fes <= max_fes always). HHO spends extra FEs on rapid
    dives, so with an equal FE budget it performs fewer iterations than SSA.
    Budget mode "iter": equal iterations (HHO then uses more FEs than SSA — up to ~31%
    more — because of the dives; the actual FE totals are recorded and reported per run,
    never presented as equal).
"""
import json
from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache

import numpy as np
import pandas as pd

from .benchmarks import BENCHMARKS
from .hho import HHO
from .ssa import SSA

ALGORITHMS = {"SSA": SSA, "HHO": HHO}


@dataclass
class ExperimentConfig:
    func_key: str = "sphere"
    dim: int = 10
    pop_size: int = 30
    max_iter: int = 300
    runs: int = 30
    seed: int = 42
    budget_mode: str = "fe"            # "fe" or "iter"
    lb: float = None                   # None -> benchmark default
    ub: float = None
    success_tol: float = 1e-6          # run is a "success" if final error <= tol
    ssa_params: dict = field(default_factory=lambda: {"n_leaders": None, "c1_a": 2.0,
                                                      "c1_b": 4.0, "food_init": "best"})
    hho_params: dict = field(default_factory=lambda: {"e1_max": 2.0, "decay": "linear",
                                                      "levy_beta": 1.5, "rapid_dives": True})

    @property
    def bench(self):
        return BENCHMARKS[self.func_key]

    @property
    def bounds(self):
        b = self.bench
        return (b.lb if self.lb is None else self.lb, b.ub if self.ub is None else self.ub)

    @property
    def fe_budget(self):
        return self.pop_size * (self.max_iter + 1)   # initial population + max_iter iterations

    def with_(self, **kw):
        return replace(self, **kw)

    def as_dict(self):
        return asdict(self)


def initial_population(cfg, run_idx):
    lb, ub = cfg.bounds
    rng = np.random.default_rng(cfg.seed + run_idx)
    return lb + rng.random((cfg.pop_size, cfg.dim)) * (ub - lb)


def make_algorithm(name, cfg, run_idx, record_positions=False, history_limit=None):
    lb, ub = cfg.bounds
    params = cfg.ssa_params if name == "SSA" else cfg.hho_params
    budget = ({"max_fes": cfg.fe_budget} if cfg.budget_mode == "fe" else {"max_iter": cfg.max_iter})
    # algorithm-internal randomness gets its own, different but reproducible stream
    rng = np.random.default_rng([cfg.seed, run_idx, 1 if name == "SSA" else 2])
    return ALGORITHMS[name](cfg.bench.func, cfg.dim, lb, ub, cfg.pop_size, rng=rng,
                            init_pop=initial_population(cfg, run_idx),
                            record_positions=record_positions, history_limit=history_limit,
                            **budget, **params)


def _convergence_metrics(curve, fes_curve, f_min, tol):
    curve, fes_curve = np.asarray(curve), np.asarray(fes_curve)
    err = curve - f_min
    hit = np.where(err <= tol)[0]
    total = curve[0] - curve[-1]
    if total > 0:
        it99 = int(np.argmax(curve[0] - curve >= 0.99 * total))
    else:
        it99 = 0
    return {"fes_to_target": float(fes_curve[hit[0]]) if hit.size else np.nan,
            "iter_to_99pct": it99, "fes_to_99pct": int(fes_curve[it99])}


def run_experiment(cfg, progress_cb=None, keep_curves=True):
    """Run cfg.runs paired runs of SSA and HHO. Returns (DataFrame, curves dict)."""
    rows, curves = [], {"SSA": [], "HHO": []}
    total = cfg.runs * 2
    for r in range(cfg.runs):
        for name in ALGORITHMS:
            algo = make_algorithm(name, cfg, r).run()
            initial = algo.curve[0]
            final = algo.best_fit
            rows.append({
                "function": cfg.bench.name, "algorithm": name, "run": r + 1, "seed": cfg.seed + r,
                "dim": cfg.dim, "pop_size": cfg.pop_size, "budget_mode": cfg.budget_mode,
                "final_best": final, "error": final - cfg.bench.f_min,
                "initial_best": initial,
                "improvement_pct": 100.0 * (initial - final) / initial if initial != 0 else 0.0,
                "time_s": algo.elapsed, "fes": algo.fes, "iterations": algo.t,
                "success": bool(final - cfg.bench.f_min <= cfg.success_tol),
                **_convergence_metrics(algo.curve, algo.fes_curve, cfg.bench.f_min, cfg.success_tol),
            })
            if keep_curves:
                curves[name].append((np.array(algo.fes_curve), np.array(algo.curve)))
            if progress_cb:
                progress_cb(len(rows) / total, f"{cfg.bench.name}: {name} run {r + 1}/{cfg.runs}")
    return pd.DataFrame(rows), curves


def curve_matrix(curve_list, grid=None, points=200):
    """Best-so-far curves of several runs on a common FE grid (step interpolation).
    Returns (grid, matrix runs × points)."""
    if grid is None:
        hi = min(c[0][-1] for c in curve_list)
        lo = max(c[0][0] for c in curve_list)
        grid = np.linspace(lo, hi, points)
    vals = []
    for fes, best in curve_list:
        idx = np.searchsorted(fes, grid, side="right") - 1
        vals.append(best[np.clip(idx, 0, len(best) - 1)])
    return grid, np.array(vals)


def _key(cfg):
    return json.dumps(cfg.as_dict(), sort_keys=True)


@lru_cache(maxsize=256)          # results are deterministic per config, so a repeated cell is never re-run
def _cell(key):
    return run_experiment(ExperimentConfig(**json.loads(key)), keep_curves=False)[0]


def run_cell(cfg):
    """run_experiment without curves, memoised per configuration: re-running a grid only computes new cells."""
    return _cell(_key(cfg)).copy()


@lru_cache(maxsize=256)
def _sweep_point(key, algorithm, runs):
    c = ExperimentConfig(**json.loads(key))
    algos = [make_algorithm(algorithm, c, r).run() for r in range(runs)]
    best = np.array([a.best_fit for a in algos])
    return best.mean(), best.std(ddof=1) if runs > 1 else np.nan, float(np.mean([a.elapsed for a in algos]))


def sensitivity_grid(cfg, pop_sizes, iter_counts, runs=5, progress_cb=None):
    """Mean final fitness/time/std for every (population, iterations) combination."""
    rows, n, k = [], len(pop_sizes) * len(iter_counts), 0
    for p in pop_sizes:
        for t in iter_counts:
            df = run_cell(cfg.with_(pop_size=p, max_iter=t, runs=runs))
            for name, g in df.groupby("algorithm"):
                rows.append({"algorithm": name, "pop_size": p, "max_iter": t,
                             "mean_fitness": g.final_best.mean(), "std_fitness": g.final_best.std(),
                             "mean_time": g.time_s.mean(), "mean_fes_99": g.fes_to_99pct.mean()})
            k += 1
            if progress_cb:
                progress_cb(k / n, f"pop={p}, iterations={t}")
    return pd.DataFrame(rows)


def param_sweep(cfg, algorithm, param, values, runs=5, progress_cb=None):
    """1-D sweep of one algorithm-specific parameter. Only the swept algorithm is run."""
    key = "ssa_params" if algorithm == "SSA" else "hho_params"
    rows = []
    for k, v in enumerate(values):
        c = cfg.with_(**{key: {**getattr(cfg, key), param: v}})
        mean, std, t = _sweep_point(_key(c), algorithm, runs)
        rows.append({"algorithm": algorithm, "param": param, "value": "N/2" if v is None else v,
                     "mean_fitness": mean, "std_fitness": std, "mean_time": t})
        if progress_cb:
            progress_cb((k + 1) / len(values), f"{param}={v}")
    return pd.DataFrame(rows)


def scalability(cfg, dims, runs=10, progress_cb=None):
    frames = []
    for k, d in enumerate(dims):
        df = run_cell(cfg.with_(dim=int(d), runs=runs))
        frames.append(df)
        if progress_cb:
            progress_cb((k + 1) / len(dims), f"dimension {d}")
    return pd.concat(frames, ignore_index=True)


def log_floor(*arrays):
    """Value used to draw exact zeros on a log axis: 1e-16 or one decade below the smallest positive
    value in the data, whichever is lower. Plots say 'zeros drawn at floor'."""
    pos = [np.min(a[a > 0]) for a in map(np.asarray, arrays) if np.any(np.asarray(a) > 0)]
    return min(min(pos) / 10, 1e-16) if pos else 1e-16
