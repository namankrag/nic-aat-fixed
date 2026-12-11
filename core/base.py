"""
Shared optimiser skeleton.

Both SSA and HHO are written as *step-wise* optimisers:
    algo.step()  -> performs exactly ONE iteration and returns a snapshot dict.
This is what lets the dashboard animate the real position updates
(no fake animation) and run both algorithms side by side.
"""
import time

import numpy as np

from .benchmarks import Objective


class BaseOptimizer:
    name = "Base"

    def __init__(self, func, dim, lb, ub, pop_size, max_iter=None, max_fes=None,
                 rng=None, init_pop=None, record_positions=False, history_limit=None):
        if max_iter is None and max_fes is None:
            raise ValueError("Give max_iter, max_fes or both.")
        self.obj = Objective(func)
        self.dim, self.pop_size = int(dim), int(pop_size)
        self.lb = np.full(self.dim, lb, dtype=float)
        self.ub = np.full(self.dim, ub, dtype=float)
        self.max_iter, self.max_fes = max_iter, max_fes
        self.rng = rng if rng is not None else np.random.default_rng()
        self.record_positions = record_positions
        if history_limit is not None and history_limit < 1:
            raise ValueError("history_limit must be at least one or None.")
        self.history_limit = history_limit
        self.t = 0
        self.elapsed = 0.0          # seconds of pure algorithm compute time
        self.history = []           # list of snapshots (positions only if record_positions)
        self.curve = []             # best fitness after each iteration (index 0 = initial)
        self.fes_curve = []         # cumulative FEs after each iteration

        if init_pop is None:
            init_pop = self.lb + self.rng.random((self.pop_size, self.dim)) * (self.ub - self.lb)
        self.X = np.array(init_pop, dtype=float, copy=True)
        start = time.perf_counter()
        self.fit = self.obj(self.X)
        self._initialise()
        self.elapsed += time.perf_counter() - start
        self._record({})

    # ---- helpers -----------------------------------------------------------
    @property
    def fes(self):
        return self.obj.fes

    @property
    def remaining_fes(self):
        """FEs left before max_fes is reached (inf when iteration-budgeted).
        The per-step guards in the optimisers use this so a step never evaluates
        past the budget: fes <= max_fes always holds once the initial population
        (N FEs, part of the budget by construction) has been evaluated."""
        if self.max_fes is None:
            return float("inf")
        return max(0, self.max_fes - self.fes)

    def progress(self):
        """Fraction of the schedule (0 → 1) at the current iteration t. Drives c1 (SSA) and E1 (HHO).
        Same endpoint in both modes: iteration t of T gives t/T. In FE mode the initial population's N FEs
        are excluded from the denominator, so SSA (N FEs per iteration) gets exactly t/T there too."""
        if self.max_fes is not None:
            return min(self.fes / max(self.max_fes - self.pop_size, 1), 1.0)
        return min(self.t / self.max_iter, 1.0)

    def done(self):
        if self.max_fes is not None and self.fes >= self.max_fes:
            return True
        return self.max_iter is not None and self.t >= self.max_iter

    def clip(self, X):
        return np.clip(X, self.lb, self.ub)

    def _record(self, extra):
        self.curve.append(float(self.best_fit))
        self.fes_curve.append(int(self.fes))
        snap = {"iteration": self.t, "best_fit": float(self.best_fit),
                "best_pos": self.best_pos.copy(), "fes": int(self.fes),
                "elapsed": self.elapsed, **extra}
        if self.record_positions:
            snap["positions"] = self.X.copy()
        self.history.append(snap)
        if self.history_limit is not None and len(self.history) > self.history_limit:
            del self.history[:-self.history_limit]
        return snap

    def step(self):
        start = time.perf_counter()
        self.t += 1
        extra = self._iterate()
        self.elapsed += time.perf_counter() - start
        return self._record(extra)

    def run(self):
        while not self.done():
            self.step()
        return self

    # ---- to implement --------------------------------------------------------
    def _initialise(self):
        raise NotImplementedError

    def _iterate(self):
        raise NotImplementedError
