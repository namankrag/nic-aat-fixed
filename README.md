# NIC Lab — SSA vs HHO

An interactive research workspace for comparing the Salp Swarm Algorithm (SSA) and Harris Hawks Optimization (HHO). The interface is built with plain HTML, CSS and JavaScript; FastAPI serves page routes and the versioned JSON API while Python runs the numerical algorithms.

## Run locally

From this directory:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open [http://localhost:8502](http://localhost:8502). No Node.js build step is required.

Workspace routes can also be opened directly: `/overview`, `/experiment`, `/simulation`, `/benchmarks`, `/results`, `/methods` and `/reports`. The FastAPI docs are at `/api/docs`; JSON endpoints use the `/api/v1` prefix.

To use another port, set `NIC_PORT` before starting the server:

```powershell
$env:NIC_PORT = "8503"
python app.py
```

## Workspace

- **Overview** — study workflow and latest measured outcome.
- **Experiment lab** — configure benchmark, dimensions, population, budget, paired runs and algorithm parameters.
- **Live simulation** — inspect real SSA or HHO population updates on a two-dimensional projection. Play batches iterations over one API request and reuses a cached landscape for smooth, low-latency movement.
- **Benchmarks** — compare the Sphere, Rastrigin, Rosenbrock and Ackley landscapes.
- **Results & insights** — convergence curves, summary statistics, per-run data and Wilcoxon signed-rank interpretation.
- **Methods** — concise notes on the update rules and budget choices.
- **Reports** — export run-level CSV data and generate a PDF from the measured results.

## Project structure

```text
app.py             FastAPI page routes and versioned JSON API
frontend/          HTML, CSS and JavaScript interface
core/              SSA, HHO, benchmarks, experiments and statistical analysis
viz/               Plot and landscape helpers used by reporting
report/            PDF report generation
tests/             Core validation suite
```

## Fair comparison protocol

- Both optimizers use the same benchmark, dimension, boundaries and population size.
- Paired run \(r\) gives both optimizers the same initial population.
- Random streams are seeded and reproducible.
- Equal-evaluation mode is the default; HHO may use extra evaluations for rapid dives, and actual counts are shown.
- Fitness winners are called significant only when the paired Wilcoxon test meets \(\alpha = 0.05\).
- All result values and curves come from the simulations. Landscape thumbnails are illustrative two-dimensional slices.

The default configuration uses Sphere, 10 dimensions, 30 agents, 300 iterations, 30 paired runs and seed 42.

## Validation

Run the core checks from this directory:

```powershell
python -m pytest -q
```

The suite checks benchmark minima, bounds, evaluation budgets, convergence, reproducibility, paired populations, strategy usage and statistical comparisons.
