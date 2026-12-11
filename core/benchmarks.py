"""
Benchmark functions (module 3).

Every function is *vectorised*: it takes a 2-D array X of shape (n, d)
(n candidate solutions, d dimensions) and returns n fitness values.
All four functions have a known global minimum of 0, which lets us
validate the optimisers (a correct optimiser must approach 0).
"""
from dataclasses import dataclass
from typing import Callable

import numpy as np


def sphere(X):
    X = np.atleast_2d(X)
    return np.sum(X ** 2, axis=1)


def rastrigin(X):
    X = np.atleast_2d(X)
    d = X.shape[1]
    return 10.0 * d + np.sum(X ** 2 - 10.0 * np.cos(2 * np.pi * X), axis=1)


def rosenbrock(X):
    X = np.atleast_2d(X)
    return np.sum(100.0 * (X[:, 1:] - X[:, :-1] ** 2) ** 2 + (X[:, :-1] - 1) ** 2, axis=1)


def ackley(X):
    X = np.atleast_2d(X)
    d = X.shape[1]
    term1 = -20.0 * np.exp(-0.2 * np.sqrt(np.sum(X ** 2, axis=1) / d))
    term2 = -np.exp(np.sum(np.cos(2 * np.pi * X), axis=1) / d)
    return term1 + term2 + 20.0 + np.e


@dataclass(frozen=True)
class Benchmark:
    key: str
    name: str
    func: Callable
    lb: float
    ub: float
    latex: str
    description: str
    modality: str               # "Unimodal" / "Multimodal"
    optimum_value: float        # coordinate value of x* in every dimension
    f_min: float = 0.0

    def optimum(self, dim):
        return np.full(dim, self.optimum_value, dtype=float)


BENCHMARKS = {
    "sphere": Benchmark(
        key="sphere", name="Sphere", func=sphere, lb=-100.0, ub=100.0,
        latex=r"f(\mathbf{x}) = \sum_{i=1}^{d} x_i^2",
        description=("A smooth, convex, bowl-shaped function with a single minimum. "
                     "It tests pure exploitation / convergence speed: there are no traps, "
                     "so the faster an algorithm contracts around the best solution the better."),
        modality="Unimodal, separable, convex", optimum_value=0.0),
    "rastrigin": Benchmark(
        key="rastrigin", name="Rastrigin", func=rastrigin, lb=-5.12, ub=5.12,
        latex=r"f(\mathbf{x}) = 10d + \sum_{i=1}^{d}\left[x_i^2 - 10\cos(2\pi x_i)\right]",
        description=("A sphere with a cosine 'egg-box' added on top, creating a regular grid of "
                     "roughly 10ᵈ local minima. It tests exploration: an algorithm that contracts "
                     "too early gets stuck in a local pit."),
        modality="Highly multimodal, separable", optimum_value=0.0),
    "rosenbrock": Benchmark(
        key="rosenbrock", name="Rosenbrock", func=rosenbrock, lb=-30.0, ub=30.0,
        latex=r"f(\mathbf{x}) = \sum_{i=1}^{d-1}\left[100(x_{i+1}-x_i^2)^2 + (x_i-1)^2\right]",
        description=("The 'banana valley'. Finding the long curved valley is easy, but following it "
                     "to the minimum at (1, …, 1) is hard because the valley floor is almost flat "
                     "and the variables are strongly coupled (non-separable)."),
        modality="Unimodal (d ≤ 3), non-separable, narrow curved valley", optimum_value=1.0),
    "ackley": Benchmark(
        key="ackley", name="Ackley", func=ackley, lb=-32.0, ub=32.0,
        latex=(r"f(\mathbf{x}) = -20\exp\!\left(-0.2\sqrt{\tfrac{1}{d}\sum x_i^2}\right)"
               r" - \exp\!\left(\tfrac{1}{d}\sum \cos(2\pi x_i)\right) + 20 + e"),
        description=("An almost flat outer region covered in small ripples, with a deep funnel in the "
                     "centre. It tests whether an algorithm can escape the flat, noisy plateau and "
                     "then exploit the narrow central funnel."),
        modality="Multimodal, non-separable", optimum_value=0.0),
}


class Objective:
    """Wraps a benchmark function and counts objective-function evaluations (FEs)."""

    def __init__(self, func):
        self.func = func
        self.fes = 0

    def __call__(self, X):
        X = np.atleast_2d(X)
        self.fes += X.shape[0]
        return self.func(X)
