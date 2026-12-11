"""
Landscape grids (module 6, reduced).

P2-72: the 13 Plotly figure functions that used to live here were dead code
— no live code path ever drew a Plotly figure (the frontend draws its own
canvas/SVG charts and the PDF uses Matplotlib), so `plotly` was a zombie
dependency. The only live function was `landscape_grid`, a pure-NumPy 2-D
slice through a benchmark; it is kept here so `report/pdf_report.py` can
keep importing it.
"""
import numpy as np


# ---------- landscapes --------------------------------------------------------
def landscape_grid(bench, lb, ub, dim=2, res=150):
    """f on a 2-D grid of (x1, x2). For dim > 2 the remaining coordinates are fixed at the
    global optimum, i.e. a 2-D *slice* through x*."""
    xs = np.linspace(lb, ub, res)
    X1, X2 = np.meshgrid(xs, xs)
    pts = np.tile(bench.optimum(dim), (res * res, 1))
    pts[:, 0], pts[:, 1] = X1.ravel(), X2.ravel()
    return xs, bench.func(pts).reshape(res, res)
