"""
Harris Hawks Optimization (module 2).

Reference: A. A. Heidari et al., "Harris hawks optimization: Algorithm and applications",
Future Generation Computer Systems 97 (2019) 849-872.

Equations (numbers follow the paper):
  Escape energy      E = 2 E0 (1 - t/T),   E0 ~ U(-1, 1)                       (Eq. 3)
  Exploration |E|>=1:
      q >= 0.5:  X = X_rand - r1 |X_rand - 2 r2 X|                              (Eq. 1)
      q <  0.5:  X = (X_rabbit - X_m) - r3 (LB + r4 (UB - LB))
  Exploitation |E|<1, r = escape chance, J = 2(1 - r5) = rabbit jump strength:
      Soft besiege            r>=0.5, |E|>=0.5: X = ΔX - E|J X_rabbit - X|      (Eq. 4)
      Hard besiege            r>=0.5, |E|< 0.5: X = X_rabbit - E|ΔX|            (Eq. 6)
      Soft + rapid dives      r< 0.5, |E|>=0.5: Y = X_rabbit - E|J X_rabbit - X| (Eq. 7)
                                                Z = Y + S * LF(D)                 (Eq. 8)
      Hard + rapid dives      r< 0.5, |E|< 0.5: Y = X_rabbit - E|J X_rabbit - X_m| (Eq. 12)
                                                Z = Y + S * LF(D)
      (a dive is kept only if it improves the hawk: Eq. 10)
  Lévy flight  LF = 0.01 u σ / |v|^(1/β),  β = 1.5                               (Eq. 9)

Implementation notes (not changes to the maths):
  * Y and Z are clipped to the bounds before being evaluated, and every evaluation of
    Y and Z is counted as an FE (the paper's budget counting).
  * X_m (mean hawk) and X_rand are taken from the bounded population at the start of the
    iteration, X(t), as the paper defines them (not from the partly updated, unclipped one).
  * Fitness of a hawk is stored, so the comparison in Eq. 10 does not re-evaluate X.

Configurable, *clearly labelled* modifications (defaults = original):
  * e1_max (2.0) — the factor 2 in Eq. 3 ("initial escape energy" amplitude).
  * decay: "linear" (original) or "exponential" (modification: E1 = e1_max * exp(-4 t/T)).
  * levy_beta (1.5).
  * rapid_dives: True (original). False = ablation: the two dive strategies are replaced
    by the corresponding plain besiege.
"""
from math import gamma, pi, sin

import numpy as np

from .base import BaseOptimizer

STRATEGIES = ["Exploration", "Soft besiege", "Hard besiege",
              "Soft besiege + rapid dives", "Hard besiege + rapid dives"]


class HHO(BaseOptimizer):
    name = "HHO"

    def __init__(self, *args, e1_max=2.0, decay="linear", levy_beta=1.5, rapid_dives=True, **kwargs):
        self.e1_max, self.decay = float(e1_max), decay
        self.beta, self.rapid_dives = float(levy_beta), bool(rapid_dives)
        super().__init__(*args, **kwargs)

    def _initialise(self):
        i = int(np.argmin(self.fit))
        self.best_pos, self.best_fit = self.X[i].copy(), float(self.fit[i])
        b = self.beta
        self.sigma = (gamma(1 + b) * sin(pi * b / 2) /
                      (gamma((1 + b) / 2) * b * 2 ** ((b - 1) / 2))) ** (1 / b)

    def levy(self):
        u = self.rng.standard_normal(self.dim) * self.sigma
        v = self.rng.standard_normal(self.dim)
        return 0.01 * u / np.abs(v) ** (1 / self.beta)

    def _dive(self, i, Y):
        """Rapid dive (Eq. 7-10). Returns True if the hawk moved.
        Budget-aware: never evaluates past max_fes. With 1 FE left only Y is
        tried (Z is skipped); with 0 left the dive is skipped entirely. In
        iterations where the budget is not nearly exhausted this behaves
        exactly as before, including the RNG draw order."""
        if self.remaining_fes <= 0:
            return False
        Y = self.clip(Y)
        fy = self.obj(Y)[0]
        if fy < self.fit[i]:
            self.X[i], self.fit[i] = Y, fy
            return True
        if self.remaining_fes <= 0:
            return False
        Z = self.clip(Y + self.rng.random(self.dim) * self.levy())
        fz = self.obj(Z)[0]
        if fz < self.fit[i]:
            self.X[i], self.fit[i] = Z, fz
            return True
        return False

    def _iterate(self):
        frac = self.progress()
        E1 = self.e1_max * (1 - frac) if self.decay == "linear" else self.e1_max * np.exp(-4 * frac)
        rabbit, N = self.best_pos.copy(), self.pop_size
        strategy = np.zeros(N, dtype=int)
        energy = np.zeros(N)
        dive_ok = np.zeros(N, dtype=bool)
        needs_eval = np.zeros(N, dtype=bool)
        X0 = self.X.copy()
        Xm = X0.mean(axis=0)

        evaluated = np.zeros(N, dtype=bool)
        for i in range(N):
            if self.remaining_fes <= 0:
                break                       # budget exhausted mid-iteration
            E0 = 2 * self.rng.random() - 1
            E = E1 * E0
            energy[i] = E
            x = self.X[i]
            if abs(E) >= 1:                                       # ---- exploration
                strategy[i] = 0
                q = self.rng.random()
                if q >= 0.5:
                    xr = X0[self.rng.integers(N)]
                    new = xr - self.rng.random() * np.abs(xr - 2 * self.rng.random() * x)
                else:
                    new = (rabbit - Xm) - self.rng.random() * (
                        self.lb + self.rng.random() * (self.ub - self.lb))
                self.X[i] = new
                needs_eval[i] = True
                continue
            r = self.rng.random()                                 # ---- exploitation
            J = 2 * (1 - self.rng.random())
            soft = abs(E) >= 0.5
            if r >= 0.5 or not self.rapid_dives:
                if soft:
                    strategy[i] = 1
                    self.X[i] = (rabbit - x) - E * np.abs(J * rabbit - x)
                else:
                    strategy[i] = 2
                    self.X[i] = rabbit - E * np.abs(rabbit - x)
                needs_eval[i] = True
            else:
                if soft:
                    strategy[i] = 3
                    Y = rabbit - E * np.abs(J * rabbit - x)
                else:
                    strategy[i] = 4
                    Y = rabbit - E * np.abs(J * rabbit - Xm)
                fes_before = self.fes
                dive_ok[i] = self._dive(i, Y)
                evaluated[i] = self.fes > fes_before

        idx = np.where(needs_eval)[0]
        if idx.size:
            # Batch evaluation, truncated at the budget: only the first
            # remaining FEs worth of hawks are evaluated. Unevaluated hawks
            # keep their positions from the start of the iteration, so every
            # row of X still has a matching fitness in fit.
            rem = self.remaining_fes
            n_eval = idx.size if rem == float("inf") else min(idx.size, int(rem))
            eval_idx = idx[:n_eval]
            self.X[eval_idx] = self.clip(self.X[eval_idx])
            self.fit[eval_idx] = self.obj(self.X[eval_idx])
            evaluated[eval_idx] = True
            if n_eval < idx.size:
                self.X[idx[n_eval:]] = X0[idx[n_eval:]]
        i = int(np.argmin(self.fit))
        if self.fit[i] < self.best_fit:
            self.best_pos, self.best_fit = self.X[i].copy(), float(self.fit[i])
        # strategy counts cover only hawks actually evaluated this iteration
        # (identical to before except in a budget-truncated final iteration)
        counts = np.bincount(strategy[evaluated], minlength=5)
        return {"E1": float(E1), "energy": energy, "strategy": strategy, "dive_ok": dive_ok,
                "strategy_counts": dict(zip(STRATEGIES, counts.tolist())),
                "dominant_strategy": STRATEGIES[int(np.argmax(counts))]}
