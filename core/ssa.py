"""
Salp Swarm Algorithm (module 1).

Reference: S. Mirjalili et al., "Salp Swarm Algorithm: A bio-inspired optimizer for
engineering design problems", Advances in Engineering Software 114 (2017) 163-191.

Equations implemented exactly as in the paper / the authors' reference MATLAB code:

  c1 = 2 * exp(-(4 l / L)^2)                                    (Eq. 3.2)
  Leader:   x_j = F_j + c1((ub_j - lb_j) c2 + lb_j)   if c3 <  0.5
            x_j = F_j - c1((ub_j - lb_j) c2 + lb_j)   if c3 >= 0.5   (Eq. 3.1)
  Follower: x_i = (x_i + x_{i-1}) / 2                           (Eq. 3.4)

Configurable, *clearly labelled* options:
  * n_leaders: None (default) = N/2 leaders, as in the authors' published MATLAB code
    (reaches ≈1e-7 on 30-D Sphere at 500 iterations, FE budget 15,030; ≈1e-1 at the default 300
    iterations, ≈1e+3 at 100); 1 = the single-leader description in the paper's text.
  * c1_a, c1_b: the constants 2 and 4 in Eq. 3.2 (defaults = original).
  * food_init: "best" (original) or "random" (experimental: starts the food source
    at a random point, it is replaced as soon as any salp finds something better).
"""
import numpy as np

from .base import BaseOptimizer


class SSA(BaseOptimizer):
    name = "SSA"

    def __init__(self, *args, n_leaders=None, c1_a=2.0, c1_b=4.0, food_init="best", **kwargs):
        self.c1_a, self.c1_b = float(c1_a), float(c1_b)
        self.food_init = food_init
        self._n_leaders_req = n_leaders
        super().__init__(*args, **kwargs)

    def _initialise(self):
        req = self.pop_size // 2 if self._n_leaders_req is None else self._n_leaders_req
        self.n_leaders = int(np.clip(req, 1, self.pop_size))
        if self.food_init == "random":
            self.best_pos = self.lb + self.rng.random(self.dim) * (self.ub - self.lb)
            # not counted as an FE: fe_budget = N × (iterations + 1) has no slot for it (documented choice)
            self.best_fit = float(self.obj.func(self.best_pos[None])[0])
            i = int(np.argmin(self.fit))
            if self.fit[i] < self.best_fit:
                self.best_pos, self.best_fit = self.X[i].copy(), float(self.fit[i])
        else:
            i = int(np.argmin(self.fit))
            self.best_pos, self.best_fit = self.X[i].copy(), float(self.fit[i])
        self.c1 = self.c1_a

    def _iterate(self):
        # l / L expressed as fraction of the budget (iterations or FEs)
        frac = self.progress()
        self.c1 = self.c1_a * np.exp(-(self.c1_b * frac) ** 2)
        F, lb, ub = self.best_pos, self.lb, self.ub
        X0 = self.X.copy()
        X = self.X
        for i in range(self.pop_size):
            if i < self.n_leaders:                      # leader(s): move around the food source
                c2 = self.rng.random(self.dim)
                c3 = self.rng.random(self.dim)
                step = self.c1 * ((ub - lb) * c2 + lb)
                X[i] = np.where(c3 < 0.5, F + step, F - step)
            else:                                       # followers: chain behind the previous salp
                X[i] = (X[i] + X[i - 1]) / 2.0
        self.X = self.clip(X)
        # SSA costs exactly N FEs per iteration, so with the app's budgets
        # (fe_budget = N * (max_iter + 1)) this always takes the full branch
        # and behaviour is unchanged. The guard only fires for an arbitrary
        # max_fes: then only the first remaining rows are evaluated and the
        # rest keep their previous positions, so fes <= max_fes always holds.
        rem = self.remaining_fes
        if rem >= self.pop_size:
            self.fit = self.obj(self.X)
        else:
            n_eval = int(rem)
            if n_eval:
                self.fit[:n_eval] = self.obj(self.X[:n_eval])
            self.X[n_eval:] = X0[n_eval:]
        i = int(np.argmin(self.fit))
        if self.fit[i] < self.best_fit:                 # food source = best solution so far
            self.best_pos, self.best_fit = self.X[i].copy(), float(self.fit[i])
        return {"c1": float(self.c1), "n_leaders": self.n_leaders}
