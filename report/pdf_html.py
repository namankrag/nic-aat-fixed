"""
PDF report generation for Hindi/Kannada (PDF-I18N Wave 2) — HTML + WeasyPrint.

English stays on ReportLab (report/pdf_report.py, untouched). This module mirrors
that report's structure (cover, contents, abstract, 17 numbered sections,
references, numbered figures/tables, running header/footer) as conservative
print HTML so Pango does proper Devanagari/Kannada complex-text shaping
(measured perfect in PDF-I18N-RENDERER.md; ReportLab mangles every ि-matra).

All visible text goes through t(key, params) with pdf.* catalogue keys.
Wave 1 extracts the pdf.* catalogue into frontend/i18n/*.json in parallel;
until those keys land (or if a key is missing), the clearly-marked English
stub catalogue _EN_STUB below — transcribed from pdf_report.py — is the
fallback, so this renderer always produces a complete report.

WeasyPrint is imported lazily inside build_report_html(): importing this
module (or the app) never requires WeasyPrint or its system libraries.
"""
import base64
import html as _html
import io
import os
import re
import tempfile
from datetime import date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from core.benchmarks import BENCHMARKS
from core.experiment import curve_matrix, log_floor
from core.stats import determine_winners, summary_table
from report import _figcache
from report.pdf_report import MPL, SUP, cover_art, equation_png, fig_png_bytes, fmt

NAVY, SLATE, LIGHT, RULE = "#0f172a", "#475569", "#f1f5f9", "#cbd5e1"
SSA_HEX, HHO_HEX = MPL["SSA"], MPL["HHO"]
TINT = {"SSA": ("#cffafe", "#0e7490"), "HHO": ("#ffedd5", "#c2410c"),
        None: ("#e2e8f0", "#334155")}
_FONT_DIRS = [os.environ.get("NIC_FONT_DIR", ""), "/usr/share/fonts/truetype/noto",
              os.path.join(os.path.dirname(__file__), "..", "fonts")]

# ---------------------------------------------------------------------------
# STUB English catalogue (Wave 1 replaces this with pdf.* keys in
# frontend/i18n/en.json; hi/kn packs then supply the translations).
# Transcribed verbatim from report/pdf_report.py. {param} placeholders.
# ---------------------------------------------------------------------------
_EN_STUB = {
    "pdf.cover.eyebrow": "NATURE-INSPIRED COMPUTING · ACADEMIC ASSESSMENT TASK",
    "pdf.cover.title": "Comparative Performance Analysis of Salp Swarm Algorithm and Harris Hawks Optimization",
    "pdf.cover.subtitle": "for Numerical Optimization Problems",
    "pdf.cover.artCaption": "Background: actual SSA (cyan) and HHO (orange) populations on the Rastrigin landscape",
    "pdf.cover.factBenchmarks": "benchmark functions",
    "pdf.cover.factRuns": "paired runs each",
    "pdf.cover.factDimensions": "dimensions",
    "pdf.cover.factFeBudget": "FE budget",
    "pdf.cover.factIterations": "iterations",
    "pdf.cover.measured": "All results in this report were measured by the accompanying dashboard; no value is hard-coded.",
    "pdf.header": "SSA vs HHO · Comparative Performance Analysis",
    "pdf.footer": "Nature-Inspired Computing · AAT",
    "pdf.toc.title": "Contents",
    "pdf.common.figure": "Figure {n}.",
    "pdf.common.table": "Table {n}.",
    "pdf.common.yes": "Yes", "pdf.common.no": "No", "pdf.common.ns": "n.s.",
    "pdf.common.date": "{day} {month} {year}",
    "pdf.abstract.title": "Abstract",
    "pdf.abstract.atGlance": "Results at a glance",
    "pdf.abstract.body": "This report compares the Salp Swarm Algorithm (SSA) and Harris Hawks Optimization (HHO) on {count} benchmark function{plural} ({names}) in {dim} dimensions. Both algorithms used a population of {pop} and were given the same budget rule ({budget} per run; {budgetNote}), and were run {runs} times from paired, seeded initial populations. Final fitness, convergence speed, consistency, CPU time and success rate were measured, and final-fitness differences were tested with the two-sided Wilcoxon signed-rank test (α = 0.05). Overall winners, determined automatically from the measured data: {winners}. The rankings are specific to these settings, as the No-Free-Lunch theorem makes clear.",
    "pdf.abstract.budgetFe": "{budget} objective-function evaluations",
    "pdf.abstract.budgetIter": "{budget} iterations",
    "pdf.abstract.budgetNoteFe": "both algorithms use exactly this many evaluations per run; actual counts are in the run tables",
    "pdf.abstract.budgetNoteIter": "actual evaluation counts are in the run tables",
    "pdf.abstract.winner": "{name}: {winner}",
    "pdf.abstract.noWinner": "<b>no overall winner</b> (fitness difference not significant)",
    "pdf.table.benchmark": "Benchmark", "pdf.table.meanSsa": "Mean SSA", "pdf.table.meanHho": "Mean HHO",
    "pdf.table.wilcoxonP": "Wilcoxon p", "pdf.table.fitness": "Fitness", "pdf.table.speed": "Speed",
    "pdf.table.std": "Std", "pdf.table.time": "Time", "pdf.table.overall": "Overall",
    "pdf.table.atGlanceCaption": "Automatically determined verdicts (n.s. = no significant difference). Colours: <font color='#0e7490'><b>SSA</b></font>, <font color='#c2410c'><b>HHO</b></font>.",
    "pdf.intro.title": "Introduction",
    "pdf.intro.p1": "Nature-Inspired Computing (NIC) designs problem-solving methods by imitating mechanisms found in nature, such as evolution, swarm behaviour and foraging. Population-based <i>metaheuristics</i> keep a set of candidate solutions and move them through the search space using simple stochastic rules. They need no gradient information, so they suit non-smooth, multimodal and black-box problems.",
    "pdf.intro.p2": "Every such algorithm must balance two forces. <b>Exploration</b> visits new regions so that the global optimum is not missed. <b>Exploitation</b> searches intensively around the best solutions found so far. The Salp Swarm Algorithm (Mirjalili et al., 2017) and Harris Hawks Optimization (Heidari et al., 2019) are two widely cited swarm-intelligence algorithms that strike this balance in very different ways, which makes them a natural pair to compare.",
    "pdf.problem.title": "Problem Statement",
    "pdf.problem.p1": "Given an objective function f and box constraints, find the point that minimises f:",
    "pdf.problem.p2": "The research question is: <i>under identical experimental conditions, which of SSA and HHO finds better solutions, converges faster and behaves more consistently, and how does the answer depend on the shape of the fitness landscape?</i>",
    "pdf.objectives.title": "Objectives",
    "pdf.objectives.b1": "Implement SSA and HHO faithfully from their original mathematical formulations.",
    "pdf.objectives.b2": "Validate both implementations on benchmark functions with known global minima.",
    "pdf.objectives.b3": "Compare them under a shared budget rule with repeated, paired, independent runs.",
    "pdf.objectives.b4": "Test the differences statistically with the Wilcoxon signed-rank test.",
    "pdf.objectives.b5": "Explain the observed differences in terms of algorithm behaviour and landscape properties.",
    "pdf.background.title": "Background and Related Work",
    "pdf.background.p1": "Swarm intelligence became a major branch of NIC with Particle Swarm Optimization (Kennedy and Eberhart, 1995), which showed that simple social rules can solve hard continuous problems. Many later algorithms model a specific animal behaviour. The Grey Wolf Optimizer (Mirjalili et al., 2014) uses a hunting hierarchy, SSA models the chains formed by salps, and HHO models the cooperative <i>surprise pounce</i> of Harris' hawks.",
    "pdf.background.p2": "The No-Free-Lunch theorem (Wolpert and Macready, 1997) proves that, averaged over all problems, no optimiser outperforms any other. Claims of superiority are therefore only meaningful for specific problem classes and must rest on repeated runs and non-parametric statistical tests (Derrac et al., 2011). This report follows that methodology.",
    "pdf.ssa.title": "Salp Swarm Algorithm (SSA)",
    "pdf.ssa.bioTitle": "Biological inspiration",
    "pdf.ssa.bio": "Salps are transparent, barrel-shaped marine animals that move by jet propulsion. They often link together into long <b>salp chains</b>, which is believed to help locomotion and foraging. SSA turns the chain into a search strategy. The salps at the front are <b>leaders</b> and the rest are <b>followers</b>, and the best position found so far is the <b>food source F</b> the swarm chases.",
    "pdf.ssa.updateTitle": "Position update",
    "pdf.ssa.update1": "The leaders explore around the food source with a step governed by the coefficient c₁, which decays over time from about 2 (large, exploratory steps) towards 0 (small, exploitative steps):",
    "pdf.ssa.update2": "Here l is the current iteration, L the maximum number of iterations, and c₂, c₃ ~ U(0, 1) are drawn independently for every dimension j. Followers obey Newton's law of motion with zero initial velocity, which reduces to moving to the midpoint between themselves and the salp ahead:",
    "pdf.ssa.algoTitle": "Algorithm",
    "pdf.ssa.noteTitle": "Implementation note",
    "pdf.ssa.note": "The paper's text describes a single leader; the authors' code uses the first N/2 salps. This study uses N/2. It reaches about 10⁻⁷ on 30-D Sphere at 500 iterations (FE budget 15,030); at 300 iterations about 10⁻¹.",
    "pdf.hho.title": "Harris Hawks Optimization (HHO)",
    "pdf.hho.bioTitle": "Biological inspiration",
    "pdf.hho.bio": "Harris' hawks are among the few raptors that hunt in cooperative groups. Several hawks perch and scan the area, then converge on a rabbit from different directions in a <i>surprise pounce</i>. As the prey tires, the hawks switch tactics in real time. In HHO the best solution is the <b>rabbit</b> and every other candidate is a hawk.",
    "pdf.hho.energyTitle": "Escape energy and exploration",
    "pdf.hho.energy": "The rabbit's escape energy decreases over the run, where E₀ ~ U(−1, 1) is redrawn for every hawk and iteration. When |E| ≥ 1 the hawks explore, otherwise they exploit:",
    "pdf.hho.strategiesTitle": "Exploitation: four hunting strategies",
    "pdf.hho.strategies1": "Two random quantities choose the strategy: r, the chance that the rabbit escapes before the pounce, and |E|. The jump strength of the rabbit is J = 2(1 − r₅), and ΔX = X<sub>rabbit</sub> − X.",
    "pdf.table.condition": "Condition", "pdf.table.strategy": "Strategy",
    "pdf.table.update": "Update", "pdf.table.idea": "Idea",
    "pdf.hho.row1": "Prey still energetic; hawks encircle gently",
    "pdf.hho.row2": "Prey exhausted; hawks close in directly",
    "pdf.hho.row3": "Zig-zag Lévy dives, kept only if better",
    "pdf.hho.row4": "Dives towards the mean of the team",
    "pdf.hho.softBesiege": "Soft besiege", "pdf.hho.hardBesiege": "Hard besiege",
    "pdf.hho.softDives": "Soft besiege + rapid dives", "pdf.hho.hardDives": "Hard besiege + rapid dives",
    "pdf.hho.strategiesCaption": "Selection of HHO's exploitation strategies.",
    "pdf.hho.strategies2": "In the two dive strategies a hawk moves to Y if Y improves its fitness, otherwise to Z if Z improves it, otherwise it stays where it is. Each trial costs one objective-function evaluation.",
    "pdf.math.title": "Mathematical Formulation",
    "pdf.math.p1": "The Lévy flight used in Eq. (9) takes mostly small steps with occasional long jumps (β = 1.5; u, v ~ N(0, 1)):",
    "pdf.math.p2": "Both algorithms treat the problem in the same way. Positions outside the bounds are clipped to the nearest bound, and the best-so-far solution (food source or rabbit) is updated greedily after every batch of evaluations, so the best-so-far curve can never get worse. When the budget is counted in evaluations, the ratios l/L and t/T are taken as the fraction of the evaluation budget used:",
    "pdf.math.p3": "HHO's dive candidates Y and Z are clipped before evaluation, and every evaluation is counted towards the budget.",
    "pdf.method.title": "Methodology",
    "pdf.method.b1": "<b>Paired design.</b> Run r uses seed {seed} + r to generate one initial population, which is given to <i>both</i> algorithms. Run r of SSA and run r of HHO are therefore a matched pair.",
    "pdf.method.b2": "<b>Independent internal randomness.</b> Each algorithm has its own reproducible random stream for its stochastic operators.",
    "pdf.method.b3fe": "<b>Budget rule.</b> Both algorithms are given the same FE budget, N × (iterations + 1). HHO spends extra evaluations on dives, so it completes fewer iterations; the budget is enforced inside each step, so neither algorithm can exceed it.",
    "pdf.method.b3iter": "<b>Budget rule.</b> Both algorithms run the same number of iterations; evaluations used are reported.",
    "pdf.method.b4": "<b>Recorded data.</b> Final best fitness, error, CPU time, evaluations, iterations and the full best-so-far curve of every run.",
    "pdf.method.b5": "<b>Convergence speed.</b> The number of evaluations needed to reach 99 % of a run's total improvement.",
    "pdf.method.b6": "<b>Statistics.</b> Descriptive statistics and a two-sided Wilcoxon signed-rank test on paired final values (α = 0.05).",
    "pdf.method.b7": "<b>Verdicts.</b> Fitness is decided by the Wilcoxon test; convergence by the median evaluations to 99 %; consistency by the standard deviation; time by mean CPU time. The overall score counts fitness twice and each other criterion once. No overall winner is declared when the fitness difference is not statistically significant.",
    "pdf.setup.title": "Experimental Setup",
    "pdf.table.setting": "Setting", "pdf.table.valueIdentical": "Value (identical for both algorithms)",
    "pdf.setup.benchmarks": "Benchmarks", "pdf.setup.dimensions": "Dimensions d",
    "pdf.setup.population": "Population size N", "pdf.setup.budget": "Budget",
    "pdf.setup.budgetFe": "FE budget: {budget} per run",
    "pdf.setup.budgetIter": "Equal iterations: {budget} per run",
    "pdf.setup.runs": "Independent paired runs", "pdf.setup.seed": "Base random seed",
    "pdf.setup.bounds": "Search bounds",
    "pdf.setup.boundsStandard": "Standard bounds of each benchmark (Table 5)",
    "pdf.setup.success": "Success criterion", "pdf.setup.successValue": "final error ≤ {tol}",
    "pdf.setup.software": "Software",
    "pdf.setup.caption": "Experimental setup.",
    "pdf.params.title": "Parameter Configuration",
    "pdf.table.algorithm": "Algorithm", "pdf.table.parameter": "Parameter",
    "pdf.table.value": "Value", "pdf.table.status": "Status",
    "pdf.params.leaders": "Leaders", "pdf.params.authorsCode": "(authors' code)",
    "pdf.params.paperText": "(paper text)", "pdf.params.c1": "c₁ constants (a, b)",
    "pdf.params.foodInit": "Initial food source", "pdf.params.escape": "Escape-energy amplitude",
    "pdf.params.decay": "Energy decay", "pdf.params.levy": "Lévy β",
    "pdf.params.strategies": "Hunting strategies", "pdf.params.allFour": "all four",
    "pdf.params.besiegesOnly": "besieges only",
    "pdf.params.original": "original", "pdf.params.modified": "modified",
    "pdf.params.caption": "Algorithm-specific parameters.",
    "pdf.bench.title": "Benchmark Functions",
    "pdf.bench.intro": "All four functions have a known global minimum f(x*) = 0, which allows the implementations to be validated. Together they cover smooth, rugged, coupled and plateau-like landscapes.",
    "pdf.table.function": "Function", "pdf.table.definition": "Definition f(x)",
    "pdf.table.bounds": "Bounds", "pdf.table.character": "Character",
    "pdf.bench.caption": "Benchmark functions (global minimum value 0 in every case).",
    "pdf.results.title": "Simulation Results",
    "pdf.results.intro": "This section reports the descriptive results measured on each benchmark. In every table the better value of each lower-is-better or higher-is-better metric is highlighted.",
    "pdf.table.metric": "Metric",
    "pdf.results.caption": "{name}: descriptive results over {runs} paired runs (better value shaded).",
    "pdf.metric.best": "Best", "pdf.metric.mean": "Mean", "pdf.metric.worst": "Worst",
    "pdf.metric.median": "Median", "pdf.metric.std": "Std",
    "pdf.metric.meanTime": "Mean CPU time (s)",
    "pdf.metric.medianFes99": "Median FEs to 99 % improvement",
    "pdf.metric.success": "Success rate (%)", "pdf.metric.meanFes": "Mean FEs used",
    "pdf.metric.meanIterations": "Mean iterations completed",
    "pdf.narrative.body": "On <b>{name}</b>, {lead} achieved the lower mean final fitness ({leadMean}, median {leadMedian}) compared with {other} ({otherMean}, median {otherMedian}). {sig} {fast} reached 99 % of its total improvement sooner (median {fastFes} vs {slowFes} evaluations). Success rates (error ≤ {tol}) were {ssaSuccess} % for SSA and {hhoSuccess} % for HHO. {cpu} used less CPU time per run ({cpuTime} s vs {otherTime} s).",
    "pdf.narrative.sigNotRun": "The paired Wilcoxon test was not run: {interpretation}",
    "pdf.narrative.sigYes": "The paired Wilcoxon signed-rank test gives p = {p}, so the difference is <b>statistically significant</b> at α = 0.05.",
    "pdf.narrative.sigNo": "The paired Wilcoxon signed-rank test gives p = {p}, so the difference is <b>not statistically significant</b> at α = 0.05.",
    "pdf.graphs.title": "Graphs and Visualisations",
    "pdf.graphs.intro": "For each benchmark, the left panel shows the median best-so-far fitness against objective-function evaluations; the shaded band covers the middle 50 % of runs (25th–75th percentile). The right panel shows the distribution of final fitness across runs. Logarithmic axes are used; exact zeros are drawn at a floor of 10⁻¹⁶ or lower.",
    "pdf.graphs.caption": "{name} (d = {dim}): convergence and final-fitness distribution.",
    "pdf.graphs.crossCaption": "Cross-benchmark comparison of mean final fitness, consistency and CPU time.",
    "pdf.graphs.scalCaption": "Scalability: final fitness and CPU time as the dimension grows.",
    "pdf.graphs.sensCaption": "Parameter sensitivity: log₁₀ of mean final fitness for each population size and iteration count.",
    "pdf.fig.convXlabel": "Objective-function evaluations (axis ends at the shortest run)",
    "pdf.fig.convYlabel": "Best fitness so far (log; 0 at floor)",
    "pdf.fig.convTitle": "Convergence: median of {runs} runs (band = 25–75 %)",
    "pdf.fig.finalTitle": "Final fitness per run (log; 0 at floor)",
    "pdf.fig.crossMean": "Mean final fitness", "pdf.fig.crossStd": "Std of final fitness",
    "pdf.fig.crossTime": "Mean CPU time per run (s)",
    "pdf.fig.scalFitness": "Median final fitness vs dimensions (band = 25–75 %)",
    "pdf.fig.scalTime": "Median CPU time vs dimensions (band = 25–75 %)",
    "pdf.fig.dimensions": "Dimensions", "pdf.fig.logFloor": "log; 0 at floor", "pdf.fig.seconds": "s",
    "pdf.fig.iterations": "Iterations", "pdf.fig.population": "Population size",
    "pdf.fig.sensTitle": "{algo}: log₁₀ mean final fitness",
    "pdf.stats.title": "Statistical Analysis",
    "pdf.stats.intro": "Final fitness values of metaheuristics are rarely normally distributed, and the runs are paired by construction. The non-parametric Wilcoxon signed-rank test is therefore used (two-sided, α = 0.05). Its null hypothesis is that the median of the paired differences (SSA − HHO) is zero. Each benchmark is tested separately at α = 0.05 with no multiple-comparison correction, so p-values near 0.05 should be read with caution.",
    "pdf.table.pairs": "Pairs", "pdf.table.pValue": "p-value",
    "pdf.table.medianDiff": "Median diff. (SSA − HHO)", "pdf.table.significant": "Significant",
    "pdf.table.better": "Better",
    "pdf.stats.caption": "Wilcoxon signed-rank test on paired final fitness values.",
    "pdf.stats.sigYes": "p = {p} &lt; α = {alpha}: the difference is statistically significant; <b>{better}</b> reached lower (better) final fitness in the paired runs.",
    "pdf.stats.sigNo": "p = {p} ≥ α = {alpha}: no statistically significant difference was detected, so the gap in means may be due to chance.",
    "pdf.stats.pFloor": "Note: with {n} pairs, the smallest two-sided p-value the exact test can produce is 2/2{sup} ≈ {floor}. A p-value at this floor means the better algorithm won <i>every</i> paired run; the p-value cannot become smaller however large the gap is.",
    "pdf.discussion.title": "Comparative Discussion",
    "pdf.discussion.sentence": "<b>{name}.</b> {note} In these experiments {overall}, with the fitness criterion decided as <i>{fitness}</i>.",
    "pdf.discussion.overallWas": "the overall verdict was <b>{overall}</b>",
    "pdf.discussion.noOverall": "no overall winner was declared",
    "pdf.discussion.whyTitle": "Why the algorithms behave differently",
    "pdf.discussion.why1": "HHO moves from global exploration to very aggressive exploitation. Its besieges pull hawks directly towards the rabbit, and its Lévy-flight dives are greedy: they are accepted only when they improve. This tends to pay off on landscapes with one dominant basin. SSA's followers average neighbouring positions, and its leaders sample around the food source with a step that shrinks as c₁ decays. The result is smooth, gradual contraction, which is cheaper per iteration but slower to reach very high precision.",
    "pdf.discussion.why2": "Two caveats apply. First, HHO uses extra evaluations for dives, so given the same FE budget it completes fewer iterations; comparisons by iteration count would favour it unfairly. Second, the literature reports that HHO has a bias towards the centre of the search space. Three of the four benchmarks here have their optimum at the origin, so the Rosenbrock result, whose optimum lies at (1, …, 1), deserves particular weight.",
    "pdf.landscape.sphere": "A single smooth basin rewards aggressive exploitation: the algorithm that contracts fastest around the best point wins, and there is no penalty for losing diversity.",
    "pdf.landscape.rastrigin": "A regular grid of local minima punishes early contraction. An algorithm needs either sustained exploration or long jumps (e.g. Lévy flights) to hop between basins.",
    "pdf.landscape.rosenbrock": "The minimum lies at (1, …, 1), not at the centre, inside a narrow curved valley with strongly coupled variables, so steady progress along the valley floor matters more than large jumps. This also makes it a useful check on any centre bias.",
    "pdf.landscape.ackley": "A nearly flat, rippled plateau surrounds a deep central funnel. Success depends on escaping the plateau quickly and then exploiting the narrow funnel precisely.",
    "pdf.adv.title": "Advantages and Limitations",
    "pdf.adv.advantages": "Advantages", "pdf.adv.limitations": "Limitations",
    "pdf.adv.ssaAdv": "• Only one adaptive coefficient (c₁)<br/>• Simple and cheap: exactly N evaluations per iteration<br/>• Smooth exploration-to-exploitation transition",
    "pdf.adv.hhoAdv": "• No algorithm-specific parameter to tune<br/>• Rich, adaptive set of strategies<br/>• Lévy dives help escape local optima; greedy acceptance gives strong exploitation",
    "pdf.adv.ssaLim": "• Followers only average neighbours, so diversity can collapse<br/>• Slow final convergence on simple problems<br/>• Sensitive to the leader/follower split",
    "pdf.adv.hhoLim": "• More complex to implement and analyse<br/>• Dives cost extra evaluations<br/>• Reported centre bias can flatter results when the optimum is at the origin",
    "pdf.adv.caption": "Qualitative strengths and weaknesses.",
    "pdf.conclusion.title": "Conclusion",
    "pdf.conclusion.p1Four": "SSA and HHO were implemented from their original formulations, validated on four benchmarks with known minima, and compared under identical, paired conditions with the same budget rule and {runs}-run statistics.",
    "pdf.conclusion.p1Some": "SSA and HHO were implemented from their original formulations, validated on {count} of the four benchmarks with known minima, and compared under identical, paired conditions with the same budget rule and {runs}-run statistics.",
    "pdf.conclusion.outcomeTitle": "Measured outcome",
    "pdf.conclusion.outcomeLine": "• <b>{name}</b>: overall {overall} (fitness: {fitness}; fewer FEs to 99% of improvement: {speed}; more consistent: {std}; less CPU time: {time})",
    "pdf.conclusion.noWinner": "no winner declared",
    "pdf.conclusion.p2": "These conclusions hold for the stated functions, dimension, population, budget and parameter values. Changing them can change the ranking, as the No-Free-Lunch theorem predicts. Natural extensions are rotated and shifted benchmarks (e.g. the CEC suites), constrained engineering problems, and hybrid variants that combine SSA's cheap chain update with HHO's greedy dives.",
    "pdf.refs.title": "References",
    "pdf.verdict.tie": "Tie",
    "pdf.verdict.noSignificant": "No significant difference",
    "pdf.verdict.notDetermined": "Not determined",
}
for _i, _m in enumerate(["January", "February", "March", "April", "May", "June", "July",
                        "August", "September", "October", "November", "December"], 1):
    _EN_STUB[f"pdf.common.month{_i}"] = _m

# Wave 2 stub key -> Wave 1 catalogue key (frontend/i18n/*.json pdf.*).
# Generated by exact English-text match against en.json (213/219 keys);
# figure/table labels + month pattern added by hand. The stub above is
# now only a last-resort fallback if a pack/key is missing.
_KEY_ALIAS = {
    "pdf.abstract.atGlance": "pdf.abstract.resultsAtGlance",
    "pdf.abstract.noWinner": "pdf.abstract.overallNoWinner",
    "pdf.abstract.title": "pdf.abstract.heading",
    "pdf.abstract.winner": "pdf.abstract.winnerLine",
    "pdf.adv.advantages": "pdf.adv.advantagesLabel",
    "pdf.adv.caption": "pdf.adv.tableCaption",
    "pdf.adv.hhoAdv": "pdf.adv.hhoAdvantages",
    "pdf.adv.hhoLim": "pdf.adv.hhoLimitations",
    "pdf.adv.limitations": "pdf.adv.limitationsLabel",
    "pdf.adv.ssaAdv": "pdf.adv.ssaAdvantages",
    "pdf.adv.ssaLim": "pdf.adv.ssaLimitations",
    "pdf.adv.title": "pdf.adv.heading",
    "pdf.background.title": "pdf.background.heading",
    "pdf.bench.caption": "pdf.bench.tableCaption",
    "pdf.bench.title": "pdf.cover.factsBenchmarks",
    "pdf.common.date": "pdf.cover.date",
    "pdf.common.figure": "pdf.common.figureLabel",
    "pdf.common.ns": "pdf.common.notSignificantShort",
    "pdf.common.table": "pdf.common.tableLabel",
    "pdf.conclusion.noWinner": "pdf.conclusion.overallNoWinner",
    "pdf.conclusion.p2": "pdf.conclusion.closing",
    "pdf.conclusion.title": "pdf.conclusion.heading",
    "pdf.cover.factBenchmarks": "pdf.cover.factsBenchmarks",
    "pdf.cover.factDimensions": "pdf.cover.factsDimensions",
    "pdf.cover.factFeBudget": "pdf.cover.factsFeBudget",
    "pdf.cover.factIterations": "pdf.cover.factsIterations",
    "pdf.cover.factRuns": "pdf.cover.factsRuns",
    "pdf.cover.measured": "pdf.cover.note",
    "pdf.discussion.noOverall": "pdf.discussion.overallNone",
    "pdf.discussion.overallWas": "pdf.discussion.overallWinner",
    "pdf.discussion.sentence": "pdf.discussion.line",
    "pdf.discussion.title": "pdf.discussion.heading",
    "pdf.discussion.why1": "pdf.discussion.whyP1",
    "pdf.discussion.why2": "pdf.discussion.whyP2",
    "pdf.discussion.whyTitle": "pdf.discussion.whyHeading",
    "pdf.fig.crossMean": "pdf.fig.crossMeanTitle",
    "pdf.fig.crossStd": "pdf.fig.crossStdTitle",
    "pdf.fig.crossTime": "pdf.fig.crossTimeTitle",
    "pdf.fig.dimensions": "pdf.cover.factsDimensions",
    "pdf.fig.finalTitle": "pdf.fig.boxTitle",
    "pdf.fig.iterations": "pdf.cover.factsIterations",
    "pdf.fig.logFloor": "pdf.fig.scalYlabelLog",
    "pdf.fig.population": "pdf.fig.sensYlabel",
    "pdf.fig.scalFitness": "pdf.fig.scalFitnessTitle",
    "pdf.fig.scalTime": "pdf.fig.scalTimeTitle",
    "pdf.footer": "pdf.chrome.footerDefault",
    "pdf.graphs.title": "pdf.graphs.heading",
    "pdf.header": "pdf.chrome.header",
    "pdf.hho.bioTitle": "pdf.ssa.bioHeading",
    "pdf.hho.energy": "pdf.hho.energyIntro",
    "pdf.hho.energyTitle": "pdf.hho.energyHeading",
    "pdf.hho.hardBesiege": "pdf.hho.rowHardBesiege",
    "pdf.hho.hardDives": "pdf.hho.rowHardDive",
    "pdf.hho.row1": "pdf.hho.ideaSoft",
    "pdf.hho.row2": "pdf.hho.ideaHard",
    "pdf.hho.row3": "pdf.hho.ideaSoftDive",
    "pdf.hho.row4": "pdf.hho.ideaHardDive",
    "pdf.hho.softBesiege": "pdf.hho.rowSoftBesiege",
    "pdf.hho.softDives": "pdf.hho.rowSoftDive",
    "pdf.hho.strategies1": "pdf.hho.exploitIntro",
    "pdf.hho.strategies2": "pdf.hho.diveNote",
    "pdf.hho.strategiesCaption": "pdf.hho.strategyTableCaption",
    "pdf.hho.strategiesTitle": "pdf.hho.exploitHeading",
    "pdf.hho.title": "pdf.hho.heading",
    "pdf.intro.title": "pdf.intro.heading",
    "pdf.landscape.ackley": "pdf.discussion.noteAckley",
    "pdf.landscape.rastrigin": "pdf.discussion.noteRastrigin",
    "pdf.landscape.rosenbrock": "pdf.discussion.noteRosenbrock",
    "pdf.landscape.sphere": "pdf.discussion.noteSphere",
    "pdf.math.p1": "pdf.math.levyIntro",
    "pdf.math.p2": "pdf.math.boundsNote",
    "pdf.math.p3": "pdf.math.diveClipNote",
    "pdf.math.title": "pdf.math.heading",
    "pdf.method.b1": "pdf.method.paired",
    "pdf.method.b2": "pdf.method.independent",
    "pdf.method.b3fe": "pdf.method.budgetFe",
    "pdf.method.b3iter": "pdf.method.budgetIter",
    "pdf.method.b4": "pdf.method.recorded",
    "pdf.method.b5": "pdf.method.convergence",
    "pdf.method.b6": "pdf.method.statistics",
    "pdf.method.b7": "pdf.method.verdicts",
    "pdf.method.title": "pdf.method.heading",
    "pdf.metric.best": "pdf.params.foodBest",
    "pdf.metric.mean": "pdf.results.metricMean",
    "pdf.metric.meanFes": "pdf.results.metricMeanFes",
    "pdf.metric.meanIterations": "pdf.results.metricMeanIterations",
    "pdf.metric.meanTime": "pdf.results.metricMeanTime",
    "pdf.metric.median": "pdf.results.metricMedian",
    "pdf.metric.medianFes99": "pdf.results.metricMedianFes",
    "pdf.metric.std": "pdf.abstract.colStd",
    "pdf.metric.success": "pdf.results.metricSuccessRate",
    "pdf.metric.worst": "pdf.results.metricWorst",
    "pdf.narrative.body": "pdf.results.narrative",
    "pdf.narrative.sigNo": "pdf.results.sigNotSignificant",
    "pdf.narrative.sigNotRun": "pdf.results.sigNotRun",
    "pdf.narrative.sigYes": "pdf.results.sigSignificant",
    "pdf.objectives.title": "pdf.objectives.heading",
    "pdf.params.authorsCode": "pdf.params.leadersAuthorsCode",
    "pdf.params.c1": "pdf.params.c1Constants",
    "pdf.params.caption": "pdf.params.tableCaption",
    "pdf.params.decay": "pdf.params.energyDecay",
    "pdf.params.escape": "pdf.params.escapeAmplitude",
    "pdf.params.foodInit": "pdf.params.foodSource",
    "pdf.params.levy": "pdf.params.levyBeta",
    "pdf.params.paperText": "pdf.params.leadersPaperText",
    "pdf.params.title": "pdf.params.heading",
    "pdf.problem.title": "pdf.problem.heading",
    "pdf.refs.title": "pdf.references.heading",
    "pdf.results.caption": "pdf.results.tableCaption",
    "pdf.results.title": "pdf.results.heading",
    "pdf.setup.benchmarks": "pdf.setup.rowBenchmarks",
    "pdf.setup.bounds": "pdf.setup.rowBounds",
    "pdf.setup.budget": "pdf.setup.rowBudget",
    "pdf.setup.budgetFe": "pdf.setup.budgetFeValue",
    "pdf.setup.budgetIter": "pdf.setup.budgetIterValue",
    "pdf.setup.caption": "pdf.setup.tableCaption",
    "pdf.setup.dimensions": "pdf.setup.rowDimensions",
    "pdf.setup.population": "pdf.setup.rowPopulation",
    "pdf.setup.runs": "pdf.setup.rowRuns",
    "pdf.setup.seed": "pdf.setup.rowSeed",
    "pdf.setup.software": "pdf.setup.rowSoftware",
    "pdf.setup.success": "pdf.setup.rowSuccess",
    "pdf.setup.title": "pdf.setup.heading",
    "pdf.ssa.algoTitle": "pdf.ssa.algorithmHeading",
    "pdf.ssa.bioTitle": "pdf.ssa.bioHeading",
    "pdf.ssa.title": "pdf.ssa.heading",
    "pdf.ssa.update1": "pdf.ssa.updateIntro",
    "pdf.ssa.update2": "pdf.ssa.updateNote",
    "pdf.ssa.updateTitle": "pdf.ssa.updateHeading",
    "pdf.stats.caption": "pdf.stats.tableCaption",
    "pdf.stats.pFloor": "pdf.stats.pFloorNote",
    "pdf.stats.sigNo": "pdf.stats.interpNotSignificant",
    "pdf.stats.sigYes": "pdf.stats.interpSignificant",
    "pdf.stats.title": "pdf.stats.heading",
    "pdf.table.algorithm": "pdf.ssa.algorithmHeading",
    "pdf.table.atGlanceCaption": "pdf.abstract.tableCaption",
    "pdf.table.benchmark": "pdf.abstract.colBenchmark",
    "pdf.table.better": "pdf.stats.colBetter",
    "pdf.table.bounds": "pdf.bench.colBounds",
    "pdf.table.character": "pdf.bench.colCharacter",
    "pdf.table.condition": "pdf.hho.colCondition",
    "pdf.table.definition": "pdf.bench.colDefinition",
    "pdf.table.fitness": "pdf.abstract.colFitness",
    "pdf.table.function": "pdf.abstract.functionSingular",
    "pdf.table.idea": "pdf.hho.colIdea",
    "pdf.table.meanHho": "pdf.abstract.colMeanHho",
    "pdf.table.meanSsa": "pdf.abstract.colMeanSsa",
    "pdf.table.medianDiff": "pdf.stats.colMedianDiff",
    "pdf.table.metric": "pdf.results.colMetric",
    "pdf.table.overall": "pdf.abstract.colOverall",
    "pdf.table.pValue": "pdf.stats.colPValue",
    "pdf.table.pairs": "pdf.stats.colPairs",
    "pdf.table.parameter": "pdf.params.colParameter",
    "pdf.table.setting": "pdf.setup.colSetting",
    "pdf.table.significant": "pdf.stats.colSignificant",
    "pdf.table.speed": "pdf.abstract.colSpeed",
    "pdf.table.status": "pdf.params.colStatus",
    "pdf.table.std": "pdf.abstract.colStd",
    "pdf.table.strategy": "pdf.hho.colStrategy",
    "pdf.table.time": "pdf.abstract.colTime",
    "pdf.table.update": "pdf.hho.colUpdate",
    "pdf.table.value": "pdf.params.colValue",
    "pdf.table.valueIdentical": "pdf.setup.colValue",
    "pdf.table.wilcoxonP": "pdf.abstract.colWilcoxonP",
    "pdf.toc.title": "pdf.chrome.contents",
    "pdf.verdict.noSignificant": "pdf.verdict.noSignificantDifference",
}
# Placeholder renames where Wave 2 call sites and Wave 1 templates differ.
_PARAM_ALIAS = {
    "pdf.abstract.budgetFe": {'budget': 'count'},
    "pdf.abstract.budgetIter": {'budget': 'count'},
    "pdf.abstract.winner": {'name': 'benchmark', 'winner': 'overall'},
    "pdf.conclusion.outcomeLine": {'name': 'benchmark', 'std': 'consistency'},
    "pdf.discussion.overallWas": {'overall': 'winner'},
    "pdf.discussion.sentence": {'name': 'benchmark'},
    "pdf.fig.sensTitle": {'algo': 'algorithm'},
    "pdf.graphs.caption": {'name': 'benchmark'},
    "pdf.narrative.body": {'name': 'benchmark', 'sig': 'significance'},
    "pdf.results.caption": {'name': 'benchmark'},
    "pdf.stats.pFloor": {'sup': 'nSup', 'floor': 'minP'},
}

_REFS = [
    "S. Mirjalili, A. H. Gandomi, S. Z. Mirjalili, S. Saremi, H. Faris and S. M. Mirjalili, “Salp Swarm "
    "Algorithm: A bio-inspired optimizer for engineering design problems,” <i>Advances in Engineering "
    "Software</i>, vol. 114, pp. 163–191, 2017.",
    "A. A. Heidari, S. Mirjalili, H. Faris, I. Aljarah, M. Mafarja and H. Chen, “Harris hawks optimization: "
    "Algorithm and applications,” <i>Future Generation Computer Systems</i>, vol. 97, pp. 849–872, 2019.",
    "D. H. Wolpert and W. G. Macready, “No free lunch theorems for optimization,” <i>IEEE Transactions on "
    "Evolutionary Computation</i>, vol. 1, no. 1, pp. 67–82, 1997.",
    "J. Kennedy and R. Eberhart, “Particle swarm optimization,” in <i>Proc. ICNN'95</i>, pp. 1942–1948, 1995.",
    "S. Mirjalili, S. M. Mirjalili and A. Lewis, “Grey Wolf Optimizer,” <i>Advances in Engineering Software</i>, "
    "vol. 69, pp. 46–61, 2014.",
    "F. Wilcoxon, “Individual comparisons by ranking methods,” <i>Biometrics Bulletin</i>, vol. 1, no. 6, "
    "pp. 80–83, 1945.",
    "J. Derrac, S. García, D. Molina and F. Herrera, “A practical tutorial on the use of nonparametric "
    "statistical tests as a methodology for comparing evolutionary and swarm intelligence algorithms,” "
    "<i>Swarm and Evolutionary Computation</i>, vol. 1, no. 1, pp. 3–18, 2011.",
]
_SSA_CODE = """Initialise N salps uniformly in [lb, ub];  evaluate;  F <- best salp
while budget not exhausted:
    c1 <- 2 * exp(-(4 l / L)^2)                                  # Eq. (1)
    for each salp i:
        if i is a leader:   move around F with Eq. (2a)/(2b)
        else:               x_i <- (x_i + x_(i-1)) / 2           # Eq. (3)
    clip to bounds;  evaluate all salps (N evaluations)
    if a salp is better than F:  F <- that salp
return F"""


class _T:
    """t(key, params) adapter: provided catalogue first, English stub fallback.

    Accepts t(key, dict), t(key, **params) or t(key); a missing key (returned
    unchanged, None, or KeyError) falls back to _EN_STUB with {param} fill.
    """

    def __init__(self, t=None):
        self._t = t

    def __call__(self, key, params=None, **kw):
        params = {**(params or {}), **kw}
        if self._t is not None:
            real_key, real_params = self._resolve(key, params)
            for call in (lambda: self._t(real_key, **real_params),
                         lambda: self._t(real_key, real_params),
                         lambda: self._t(real_key)):
                try:
                    out = call()
                except (TypeError, KeyError):
                    continue
                if isinstance(out, str) and out and out != real_key:
                    return out
                break
        text = _EN_STUB.get(key, key)
        for name, value in params.items():
            text = text.replace("{" + name + "}", str(value))
        return text

    def _resolve(self, key, params):
        """Map a Wave 2 stub key/params onto the Wave 1 catalogue."""
        if key.startswith("pdf.common.month"):
            return "pdf.cover.month" + key.rsplit("month", 1)[1], params
        if key == "pdf.abstract.body" and "plural" in params:
            # Wave 1 template takes the whole word, Wave 2 passed just "s"/"".
            params = {**params, "functions": self(
                "pdf.abstract.functionPlural" if params.pop("plural")
                else "pdf.abstract.functionSingular")}
            return key, params
        if key in ("pdf.conclusion.p1Four", "pdf.conclusion.p1Some"):
            bench = (self("pdf.conclusion.benchmarksFour") if key.endswith("Four")
                     else self("pdf.conclusion.benchmarksSome",
                               {"count": params.get("count", "")}))
            return "pdf.conclusion.intro", {"benchmarks": bench,
                                            "runs": params.get("runs", "")}
        renames = _PARAM_ALIAS.get(key, {})
        return _KEY_ALIAS.get(key, key), {renames.get(k, k): v for k, v in params.items()}


def _esc(text):
    return _html.escape(str(text), quote=True)


def _rich(text):
    """Catalogue markup -> safe HTML: keep b/i/br/sub/sup, font color -> span."""
    text = re.sub(r"<font color='(#[0-9a-fA-F]{6})'>", r'<span style="color:\1">', str(text))
    text = text.replace("</font>", "</span>")
    parts = re.split(r"(</?(?:b|i|br|sub|sup|span)(?:\s[^>]*)?/?>)", text)
    out = []
    for part in parts:
        if re.fullmatch(r"</?(?:b|i|br|sub|sup|span)(?:\s[^>]*)?/?>", part or ""):
            out.append(part.replace("<br>", "<br/>"))
        else:
            out.append(_esc(part).replace("&amp;lt;", "&lt;").replace("&amp;gt;", "&gt;")
                       .replace("&amp;amp;", "&amp;"))
    return "".join(out)


def _font_files():
    found = {}
    for d in _FONT_DIRS:
        if d and os.path.isdir(d):
            for f in os.listdir(d):
                if f.startswith(("NotoSansDevanagari-", "NotoSansKannada-")) and f.endswith(".ttf"):
                    found.setdefault(f, os.path.join(d, f))
    return found


def _register_mpl_fonts(lang):
    """Register Noto Indic fonts with Matplotlib; return rc font.family list."""
    from matplotlib import font_manager
    family = {"hi": "Noto Sans Devanagari", "kn": "Noto Sans Kannada"}.get(lang)
    if not family:
        return ["DejaVu Sans"]
    for path in _font_files().values():
        try:
            font_manager.fontManager.addfont(path)
        except Exception:
            pass
    return [family, "DejaVu Sans"]


# ---------------------------------------------------------------- figures
# Own copies of pdf_report.py figures with t() labels (originals hard-code
# English). Callers wrap in plt.rc_context with the Indic font family.
def _plain_log_ticks(ax):
    from matplotlib.ticker import FuncFormatter

    def _fmt(value, _pos):
        if value <= 0:
            return "0"
        exponent = float(np.log10(value))
        if abs(exponent - round(exponent)) < 1e-9:
            return f"10^{int(round(exponent))}"
        return f"{value:g}"
    ax.yaxis.set_major_formatter(FuncFormatter(_fmt))


def _fig_convergence_box(df, curves, runs, t):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.6, 3.0), gridspec_kw={"width_ratios": [1.9, 1]})
    data = {n: curve_matrix(curves[n]) for n in ("SSA", "HHO")}
    fl = log_floor(*(d[1].ravel() for d in data.values()), df.final_best.to_numpy())
    for n, (g, arr) in data.items():
        q1, med, q3 = np.percentile(arr, [25, 50, 75], axis=0)
        a1.fill_between(g, np.maximum(q1, fl), np.maximum(q3, fl), color=MPL[n], alpha=0.18, lw=0)
        a1.plot(g, np.maximum(med, fl), color=MPL[n], lw=2, label=n)
    a1.set_yscale("log"); _plain_log_ticks(a1)
    a1.set_xlabel(t("pdf.fig.convXlabel")); a1.set_ylabel(t("pdf.fig.convYlabel"))
    a1.set_title(t("pdf.fig.convTitle", {"runs": runs})); a1.grid(True, which="major"); a1.legend()
    vals = [np.maximum(df[df.algorithm == n].final_best.to_numpy(), fl) for n in ("SSA", "HHO")]
    bp = a2.boxplot(vals, patch_artist=True, widths=0.55, medianprops=dict(color="#0f172a", lw=1.5),
                    flierprops=dict(marker="o", markersize=3, markerfacecolor="#94a3b8", markeredgewidth=0))
    for patch, n in zip(bp["boxes"], ("SSA", "HHO")):
        patch.set_facecolor(MPL[n]); patch.set_alpha(0.75); patch.set_edgecolor(MPL[n])
    for k, (v, n) in enumerate(zip(vals, ("SSA", "HHO")), 1):
        a2.scatter(np.random.default_rng(k).normal(k, 0.06, len(v)), v, s=6, color="#0f172a", alpha=0.45, zorder=3)
    a2.set_xticks([1, 2], ["SSA", "HHO"]); a2.set_yscale("log"); _plain_log_ticks(a2)
    a2.set_title(t("pdf.fig.finalTitle")); a2.grid(True, axis="y")
    fig.tight_layout()
    return fig


def _fig_cross(summaries, t):
    keys = list(summaries)
    fig, axes = plt.subplots(1, 3, figsize=(8.6, 2.9))
    for ax, (col, title_key, log) in zip(axes, [("Mean", "pdf.fig.crossMean", True),
                                                ("Std", "pdf.fig.crossStd", True),
                                                ("Mean time (s)", "pdf.fig.crossTime", False)]):
        allv = np.concatenate([summaries[k][col].to_numpy() for k in keys])
        fl = log_floor(allv)
        x = np.arange(len(keys))
        for i, n in enumerate(("SSA", "HHO")):
            v = np.array([summaries[k].loc[n, col] for k in keys])
            ax.bar(x + (i - 0.5) * 0.38, np.maximum(v, fl) if log else v, 0.38, color=MPL[n], label=n)
        ax.set_xticks(x, [BENCHMARKS[k].name for k in keys], rotation=20)
        if log:
            ax.set_yscale("log"); _plain_log_ticks(ax)
        ax.set_title(t(title_key)); ax.grid(True, axis="y")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.07))
    fig.tight_layout()
    return fig


def _fig_scal(scal_df, t):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.6, 2.9))
    fl = log_floor(scal_df.final_best.to_numpy())
    for n, g in scal_df.groupby("algorithm"):
        for ax, col, floor in ((a1, "final_best", fl), (a2, "time_s", None)):
            q = g.groupby("dim")[col].quantile([0.25, 0.5, 0.75]).unstack()
            lo, med, hi = (q[c].to_numpy() if floor is None else np.maximum(q[c].to_numpy(), floor)
                           for c in (0.25, 0.5, 0.75))
            ax.fill_between(q.index, lo, hi, color=MPL[n], alpha=0.18, lw=0)
            ax.plot(q.index, med, "o-", color=MPL[n], label=n, lw=2)
    a1.set_yscale("log"); _plain_log_ticks(a1); a1.set_title(t("pdf.fig.scalFitness"))
    a1.set_xlabel(t("pdf.fig.dimensions")); a1.set_ylabel(t("pdf.fig.logFloor"))
    a2.set_title(t("pdf.fig.scalTime")); a2.set_xlabel(t("pdf.fig.dimensions"))
    a2.set_ylabel(t("pdf.fig.seconds"))
    for a in (a1, a2):
        a.grid(True); a.legend()
    fig.tight_layout()
    return fig


def _fig_sens(sens_df, t):
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.1))
    fl = log_floor(sens_df.mean_fitness.to_numpy())
    piv = {n: sens_df[sens_df.algorithm == n].pivot(index="pop_size", columns="max_iter",
                                                   values="mean_fitness") for n in ("SSA", "HHO")}
    zs = {n: np.log10(np.maximum(pv.values, fl)) for n, pv in piv.items()}
    vmin, vmax = min(np.nanmin(z) for z in zs.values()), max(np.nanmax(z) for z in zs.values())
    for ax, n in zip(axes, ("SSA", "HHO")):
        pv, z = piv[n], zs[n]
        im = ax.imshow(z, cmap="viridis", aspect="auto", origin="lower", vmin=vmin, vmax=vmax)
        for (i, j), v in np.ndenumerate(z):
            ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=7,
                    color="white" if v < (vmin + vmax) / 2 else "#0f172a")
        ax.set_xticks(range(len(pv.columns)), pv.columns); ax.set_yticks(range(len(pv.index)), pv.index)
        ax.set_xlabel(t("pdf.fig.iterations")); ax.set_ylabel(t("pdf.fig.population"))
        ax.set_title(t("pdf.fig.sensTitle", {"algo": n}))
    fig.tight_layout()
    fig.colorbar(im, ax=list(axes), shrink=0.85)
    return fig


def _png_b64(fig):
    """fig is a Matplotlib figure, or cached PNG bytes (see _figcache).
    Opaque white at FIG_DPI, matching the English path."""
    png = fig if isinstance(fig, (bytes, bytearray)) else fig_png_bytes(fig)
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _eq_b64(tex, size=13):
    # Shared process-wide cache with the English path: first language to
    # build pays the mathtext render, the others reuse it.
    return "data:image/png;base64," + base64.b64encode(equation_png(tex, size)).decode()


# ---------------------------------------------------------------- HTML builder
_CSS = """
@page { size: A4; margin: 2.3cm 2.1cm 2.0cm 2.1cm;
  @top-left { content: element(running-header); font-size: 7.5pt; color: #475569;
              border-bottom: 0.5pt solid #cbd5e1; padding-bottom: 4pt; vertical-align: bottom; }
  @bottom-left { content: element(running-footer); font-size: 7.5pt; color: #475569;
                 border-top: 0.5pt solid #cbd5e1; padding-top: 4pt; vertical-align: top; }
  @bottom-right { content: counter(page); font-size: 7.5pt; color: #475569;
                  border-top: 0.5pt solid #cbd5e1; padding-top: 4pt; vertical-align: top; } }
@page cover { margin: 0; @top-left { content: none; border: none; }
  @bottom-left { content: none; border: none; } @bottom-right { content: none; border: none; } }
body { font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Serif", serif;
       font-size: 10pt; line-height: 1.5; color: #1e293b; margin: 0; }
.running-header { position: running(running-header); }
.running-footer { position: running(running-footer); }
.cover { page: cover; height: 29.7cm; position: relative; page-break-after: always; }
.cover-band { background: #0f172a; color: white; height: 58%; position: relative; overflow: hidden; }
.cover-band img.art { position: absolute; top: 0; left: 0; width: 100%; height: 100%; opacity: 0.45; }
.cover-inner { position: relative; padding: 2.6cm 2.1cm 0 2.1cm; }
.eyebrow { font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif;
           font-weight: bold; font-size: 9pt; color: #94a3b8; letter-spacing: 0.04em; }
.cover h1 { font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif;
            font-size: 27pt; line-height: 1.22; margin: 2.4cm 0 0.6cm 0; }
.cover .subtitle { font-style: italic; font-size: 13pt; color: #cbd5e1; }
.chips { margin-top: 0.9cm; }
.chip { display: inline-block; color: white; font-weight: bold; font-size: 9.5pt;
        padding: 4pt 11pt; border-radius: 10pt; margin-right: 8pt;
        font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif; }
.chip.ssa { background: #0891b2; } .chip.hho { background: #ea580c; }
.art-caption { position: absolute; right: 2.1cm; bottom: 0.4cm; font-size: 6.5pt;
               font-style: italic; color: #94a3b8; }
.cover-strip { height: 6pt; } .cover-strip .l { float: left; width: 50%; height: 6pt; background: #0891b2; }
.cover-strip .r { float: right; width: 50%; height: 6pt; background: #ea580c; }
.cover-lower { padding: 1.6cm 2.1cm 0 2.1cm; }
.author { font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif;
          font-weight: bold; font-size: 15pt; color: #0f172a; }
.institution, .cover-date { color: #475569; font-size: 11pt; margin-top: 4pt; }
.facts { width: 100%; border-collapse: separate; border-spacing: 0.4cm 0; margin: 1.2cm -0.4cm 0 -0.4cm; }
.facts td { background: #f1f5f9; border-radius: 6pt; text-align: center; padding: 14pt 4pt; width: 25%; }
.facts .big { display: block; font-weight: bold; font-size: 17pt; color: #0f172a;
              font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif; }
.facts .small { display: block; font-size: 7.5pt; color: #475569; margin-top: 3pt; }
.measured { position: absolute; left: 2.1cm; bottom: 1.5cm; font-size: 7.5pt; color: #475569; }
h1.sec { font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif;
         font-size: 17pt; color: #0f172a; border-bottom: 1.4pt solid #0f172a;
         padding-bottom: 6pt; margin: 18pt 0 10pt 0; page-break-after: avoid; }
h2 { font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif;
     font-size: 12pt; color: #0f172a; margin: 14pt 0 5pt 0; page-break-after: avoid; }
p { text-align: justify; margin: 0 0 7pt 0; }
ul { margin: 0 0 7pt 0; padding-left: 16pt; } li { text-align: justify; margin-bottom: 3pt; }
table.data { width: 100%; border-collapse: collapse; margin: 6pt 0 3pt 0;
             font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif;
             font-size: 8pt; line-height: 1.3; }
table.data th { background: #0f172a; color: white; font-weight: bold; text-align: left;
                padding: 4pt 5pt; font-size: 7.5pt; }
table.data td { padding: 4pt 5pt; border-bottom: 0.4pt solid #cbd5e1; vertical-align: middle; }
table.data tr:nth-child(even) td { background: #f8fafc; }
.caption { font-size: 8pt; font-style: italic; color: #475569; text-align: center; margin: 3pt 0 12pt 0; }
.box { background: #f1f5f9; border-left: 3pt solid #0f172a; padding: 8pt 12pt; margin: 6pt 0 8pt 0;
       font-size: 9.5pt; page-break-inside: avoid; }
.box .box-title { font-weight: bold; margin-bottom: 4pt;
                  font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif; }
.box p { margin: 0; }
pre.code { background: #f8fafc; border: 0.5pt solid #cbd5e1; border-left: 3pt solid #0891b2;
           padding: 7pt 12pt; font-family: "DejaVu Sans Mono", monospace; font-size: 7.8pt;
           line-height: 1.35; white-space: pre-wrap; page-break-inside: avoid; }
.eq { text-align: center; margin: 6pt 0; position: relative; }
.eq img { vertical-align: middle; max-width: 82%; }
.eq .eq-num { position: absolute; right: 0; top: 30%; font-size: 9.5pt; }
figure { margin: 6pt 0; text-align: center; page-break-inside: avoid; }
figure img { max-width: 100%; }
.toc { list-style: none; padding: 0; font-size: 10.5pt; line-height: 1.9; color: #0f172a;
       font-family: "Noto Sans Devanagari", "Noto Sans Kannada", "DejaVu Sans", sans-serif; }
.toc a { color: #0f172a; text-decoration: none; }
.toc a::after { content: leader('.') " " target-counter(attr(href), page); }
.ref { font-size: 9pt; margin: 0 0 5pt 18pt; text-indent: -18pt; text-align: left; }
.page-break { page-break-after: always; }
.verdict { font-weight: bold; }
"""


class _Builder:
    def __init__(self, t, lang):
        self.t, self.lang = t, lang
        self.parts, self.sec, self.fig, self.tab, self.eqn = [], 0, 0, 0, 0
        self.toc = []

    def add(self, html):
        self.parts.append(html)

    def p(self, text):
        self.add(f"<p>{_rich(text)}</p>")

    def h1(self, text, numbered=True):
        if numbered:
            self.sec += 1
            label = f"{self.sec}&nbsp;&nbsp;{_rich(text)}"
        else:
            label = _rich(text)
        anchor = f"sec-{len(self.toc)}"
        self.toc.append((anchor, label))
        self.add(f'<h1 class="sec" id="{anchor}">{label}</h1>')

    def h2(self, text):
        self.add(f"<h2>{_rich(text)}</h2>")

    def bullets(self, items):
        self.add("<ul>" + "".join(f"<li>{_rich(i)}</li>" for i in items) + "</ul>")

    def box(self, text, title=None, accent=NAVY, bg=LIGHT):
        head = (f'<div class="box-title" style="color:{accent}">{_rich(title)}</div>'
                if title else "")
        self.add(f'<div class="box" style="border-left-color:{accent};background:{bg}">'
                 f"{head}<p>{_rich(text)}</p></div>")

    def code(self, text):
        self.add(f'<pre class="code">{_esc(text.strip())}</pre>')

    def equation(self, tex, label=None):
        if label is None:
            self.eqn += 1
            label = f"({self.eqn})"
        elif label.strip("()").rstrip("ab").isdigit():
            self.eqn = int(label.strip("()").rstrip("ab"))
        num = f'<span class="eq-num">{_esc(label)}</span>' if label.strip() else ""
        self.add(f'<div class="eq"><img src="{_eq_b64(tex)}"/>{num}</div>')

    def table(self, rows, caption=None, cell_bg=None):
        out = ['<table class="data">']
        for r, row in enumerate(rows):
            tag = "th" if r == 0 else "td"
            cells = []
            for c, cell in enumerate(row):
                bg = (cell_bg or {}).get((r, c))
                style = f' style="background:{bg}"' if bg else ""
                cells.append(f"<{tag}{style}>{cell}</{tag}>")
            out.append("<tr>" + "".join(cells) + "</tr>")
        out.append("</table>")
        if caption:
            self.tab += 1
            out.append(f'<div class="caption"><b>{_rich(self.t("pdf.common.table", {"n": self.tab}))}</b> '
                       f"{_rich(caption)}</div>")
        self.add("".join(out))

    def figure(self, fig, caption):
        self.fig += 1
        self.add(f'<figure><img src="{_png_b64(fig)}"/>'
                 f'<div class="caption"><b>{_rich(self.t("pdf.common.figure", {"n": self.fig}))}</b> '
                 f"{_rich(caption)}</div></figure>")


def _bench_text(t, key, field, fallback):
    """Reuse frontend bench.* pack entries when present, else English source."""
    out = t(f"bench.{key}.{field}")
    return fallback if out == f"bench.{key}.{field}" else out


def _verdict_label(t, value):
    """Display-map verdict strings; keys/values from core.stats never renamed."""
    return {"Tie": t("pdf.verdict.tie"),
            "No significant difference": t("pdf.verdict.noSignificant"),
            "Not determined": t("pdf.verdict.notDetermined")}.get(value, value)


def _chip(t, winner):
    key = winner if winner in ("SSA", "HHO") else None
    bg, fg = TINT[key]
    return f'<span class="verdict" style="color:{fg}">{_esc(_verdict_label(t, winner))}</span>', bg


def _interpretation(t, text):
    """Map core.stats interpretation sentences onto catalogue templates.

    The significant/not-significant sentences already render via
    pdf.stats.sigYes/sigNo; only the two no-test branches reach here.
    """
    m = re.match(r"Only (\d+) paired runs:", text or "")
    if m:
        return t("stats.interpretationTooFew", {"n": m.group(1)})
    if (text or "").startswith("Both algorithms produced identical"):
        return t("stats.interpretationIdentical")
    return text


def _narrative(t, bench, s, w, tol):
    a, b = s.loc["SSA"], s.loc["HHO"]
    lead = "HHO" if a["Mean"] > b["Mean"] else "SSA"
    other = "SSA" if lead == "HHO" else "HHO"
    L, O = s.loc[lead], s.loc[other]
    if np.isnan(w["p_value"]):
        sig = t("pdf.narrative.sigNotRun", {"interpretation": _interpretation(t, w["interpretation"])})
    elif w["significant"]:
        sig = t("pdf.narrative.sigYes", {"p": fmt(w["p_value"])})
    else:
        sig = t("pdf.narrative.sigNo", {"p": fmt(w["p_value"])})
    fast = "SSA" if a["Median FEs to 99% of improvement"] < b["Median FEs to 99% of improvement"] else "HHO"
    cpu = "SSA" if a["Mean time (s)"] < b["Mean time (s)"] else "HHO"
    slow = "SSA" if fast == "HHO" else "HHO"
    cpu_other = "SSA" if cpu == "HHO" else "HHO"
    return t("pdf.narrative.body", {
        "name": bench.name, "lead": lead, "other": other,
        "leadMean": fmt(L["Mean"]), "leadMedian": fmt(L["Median"]),
        "otherMean": fmt(O["Mean"]), "otherMedian": fmt(O["Median"]), "sig": sig,
        "fast": fast, "fastFes": fmt(s.loc[fast, "Median FEs to 99% of improvement"]),
        "slowFes": fmt(s.loc[slow, "Median FEs to 99% of improvement"]),
        "tol": fmt(tol), "ssaSuccess": fmt(a["Success rate (%)"]),
        "hhoSuccess": fmt(b["Success rate (%)"]), "cpu": cpu,
        "cpuTime": fmt(s.loc[cpu, "Mean time (s)"]),
        "otherTime": fmt(s.loc[cpu_other, "Mean time (s)"])})


def build_report_html(cfg, results, author="", institution="", lang="hi", t=None,
                      scal_df=None, sens_df=None):
    """Hindi/Kannada report via WeasyPrint. Same inputs as build_report().

    results: {func_key: (df, curves)}. t: optional catalogue lookup
    t(key, params) with pdf.* keys; missing keys fall back to English stub.
    Returns PDF bytes. WeasyPrint imported lazily here.
    """
    from weasyprint import HTML  # lazy: app import must not need system libs

    t = _T(t)
    rc = {"font.family": _register_mpl_fonts(lang), "font.size": 8.5, "axes.titlesize": 9.5,
          "axes.titleweight": "bold", "axes.spines.top": False, "axes.spines.right": False,
          "axes.edgecolor": "#94a3b8", "axes.labelcolor": "#334155", "xtick.color": "#475569",
          "ytick.color": "#475569", "grid.color": "#e2e8f0", "legend.frameon": False,
          "mathtext.fontset": "cm"}
    with tempfile.TemporaryDirectory() as tmp, plt.rc_context(rc):
        body = _build_html(tmp, cfg, results, author, institution, lang, t, scal_df, sens_df)
    return HTML(string=body).write_pdf()


def _build_html(tmp, cfg, results, author, institution, lang, t, scal_df, sens_df):
    B = _Builder(t, lang)
    summaries = {k: summary_table(df) for k, (df, _) in results.items()}
    verdicts = {k: determine_winners(df) for k, (df, _) in results.items()}
    names = [BENCHMARKS[k].name for k in results]
    budget_txt = t("pdf.abstract.budgetFe" if cfg.budget_mode == "fe" else "pdf.abstract.budgetIter",
                   {"budget": f"{cfg.fe_budget:,}" if cfg.budget_mode == "fe" else cfg.max_iter})
    budget_note = t("pdf.abstract.budgetNoteFe" if cfg.budget_mode == "fe"
                    else "pdf.abstract.budgetNoteIter")
    overall = {k: v[0]["Overall (weighted: fitness ×2)"] for k, v in verdicts.items()}

    def overall_txt(v):
        return f"<b>{_verdict_label(t, v)}</b>" if v in ("SSA", "HHO", "Tie") else t("pdf.abstract.noWinner")

    def overall_short(v):
        return _verdict_label(t, v) if v in ("SSA", "HHO", "Tie") else t("pdf.conclusion.noWinner")

    # ---- cover (built first, TOC inserted after body so page numbers resolve)
    facts = [(str(len(results)), t("pdf.cover.factBenchmarks")),
             (str(cfg.runs), t("pdf.cover.factRuns")),
             (f"d = {cfg.dim}", t("pdf.cover.factDimensions")),
             (f"{cfg.fe_budget:,}" if cfg.budget_mode == "fe" else str(cfg.max_iter),
              t("pdf.cover.factFeBudget" if cfg.budget_mode == "fe" else "pdf.cover.factIterations"))]
    try:
        with open(cover_art(tmp, cfg), "rb") as f:
            art = "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()
        art_html = f'<img class="art" src="{art}"/>'
        art_cap = f'<div class="art-caption">{_rich(t("pdf.cover.artCaption"))}</div>'
    except Exception:
        art_html = art_cap = ""
    today = date.today()
    date_txt = t("pdf.common.date", {"day": today.day,
                                     "month": t(f"pdf.common.month{today.month}"),
                                     "year": today.year})
    facts_html = "".join(
        f'<td><span class="big">{_esc(big)}</span><span class="small">{_rich(small)}</span></td>'
        for big, small in facts)
    cover = f"""
<div class="cover">
  <div class="cover-band">{art_html}
    <div class="cover-inner">
      <div class="eyebrow">{_rich(t("pdf.cover.eyebrow"))}</div>
      <h1>{_rich(t("pdf.cover.title"))}</h1>
      <div class="subtitle">{_rich(t("pdf.cover.subtitle"))}</div>
      <div class="chips"><span class="chip ssa">Salp Swarm Algorithm</span><span class="chip hho">Harris Hawks Optimization</span></div>
    </div>{art_cap}
  </div>
  <div class="cover-strip"><div class="l"></div><div class="r"></div></div>
  <div class="cover-lower">
    <div class="author">{_esc(author or "")}</div>
    {f'<div class="institution">{_esc(institution)}</div>' if institution else ""}
    <div class="cover-date">{_esc(date_txt)}</div>
    <table class="facts"><tr>{facts_html}</tr></table>
  </div>
  <div class="measured">{_rich(t("pdf.cover.measured"))}</div>
</div>"""

    # ---- abstract + at a glance
    B.h1(t("pdf.abstract.title"), numbered=False)
    win_txt = "; ".join(t("pdf.abstract.winner",
                          {"name": BENCHMARKS[k].name, "winner": overall_txt(v)})
                        for k, v in overall.items())
    B.box(t("pdf.abstract.body", {
        "count": len(results), "plural": "s" if len(results) > 1 else "",
        "names": ", ".join(names), "dim": cfg.dim, "pop": cfg.pop_size,
        "budget": budget_txt, "budgetNote": budget_note, "runs": cfg.runs,
        "winners": win_txt}))
    B.h2(t("pdf.abstract.atGlance"))
    rows = [[_rich(t(k)) for k in ("pdf.table.benchmark", "pdf.table.meanSsa", "pdf.table.meanHho",
                                   "pdf.table.wilcoxonP", "pdf.table.fitness", "pdf.table.speed",
                                   "pdf.table.std", "pdf.table.time", "pdf.table.overall")]]
    cell_bg = {}
    for r, (k, (v, _, w)) in enumerate(verdicts.items(), 1):
        s = summaries[k]
        row = [_esc(BENCHMARKS[k].name), fmt(s.loc["SSA", "Mean"]),
               fmt(s.loc["HHO", "Mean"]), fmt(w["p_value"])]
        for c_i, crit in enumerate(["Better fitness", "Fewer FEs to 99% of improvement",
                                    "More consistent (lower std)", "Less execution time",
                                    "Overall (weighted: fitness ×2)"]):
            txt = v[crit] if v[crit] != "No significant difference" else t("pdf.common.ns")
            para, bg = _chip(t, txt)
            row.append(para)
            cell_bg[(r, 4 + c_i)] = bg
        rows.append(row)
    B.table(rows, t("pdf.table.atGlanceCaption"), cell_bg)

    # ---- 1-4
    B.h1(t("pdf.intro.title")); B.p(t("pdf.intro.p1")); B.p(t("pdf.intro.p2"))
    B.h1(t("pdf.problem.title")); B.p(t("pdf.problem.p1"))
    B.equation(r"\mathbf{x}^{*} = \arg\min_{\mathbf{x}\in\Omega} f(\mathbf{x}),\qquad "
               r"\Omega = \{\mathbf{x}\in\mathbb{R}^{d} : lb \leq x_j \leq ub\}", " ")
    B.p(t("pdf.problem.p2"))
    B.h1(t("pdf.objectives.title"))
    B.bullets([t(f"pdf.objectives.b{i}") for i in range(1, 6)])
    B.h1(t("pdf.background.title")); B.p(t("pdf.background.p1")); B.p(t("pdf.background.p2"))

    # ---- 5 SSA
    B.h1(t("pdf.ssa.title"))
    B.h2(t("pdf.ssa.bioTitle")); B.p(t("pdf.ssa.bio"))
    B.h2(t("pdf.ssa.updateTitle")); B.p(t("pdf.ssa.update1"))
    B.equation(r"c_1 = 2\,\exp\!\left[-\left(\frac{4\,l}{L}\right)^{2}\right]")
    B.equation(r"x^{1}_{j} = F_j + c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 < 0.5", "(2a)")
    B.equation(r"x^{1}_{j} = F_j - c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 \geq 0.5", "(2b)")
    B.p(t("pdf.ssa.update2"))
    B.equation(r"x^{i}_{j} = \frac{1}{2}\left(x^{i}_{j} + x^{i-1}_{j}\right),\qquad i \geq 2")
    B.h2(t("pdf.ssa.algoTitle")); B.code(_SSA_CODE)
    B.box(t("pdf.ssa.note"), t("pdf.ssa.noteTitle"), accent="#0891b2", bg="#ecfeff")

    # ---- 6 HHO
    B.h1(t("pdf.hho.title"))
    B.h2(t("pdf.hho.bioTitle")); B.p(t("pdf.hho.bio"))
    B.h2(t("pdf.hho.energyTitle")); B.p(t("pdf.hho.energy"))
    B.equation(r"E = 2E_0\left(1 - \frac{t}{T}\right)")
    B.equation(r"\mathbf{X}(t+1) = \mathbf{X}_{rand} - r_1\left|\mathbf{X}_{rand} - 2r_2\mathbf{X}\right|,"
               r"\qquad q \geq 0.5", "(5a)")
    B.equation(r"\mathbf{X}(t+1) = (\mathbf{X}_{rabbit} - \mathbf{X}_m) - r_3\left(lb + r_4(ub - lb)\right),"
               r"\qquad q < 0.5", "(5b)")
    B.h2(t("pdf.hho.strategiesTitle")); B.p(t("pdf.hho.strategies1"))
    B.equation(r"\mathrm{Soft\ besiege}:\quad \mathbf{X}(t+1) = \Delta\mathbf{X} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}\right|")
    B.equation(r"\mathrm{Hard\ besiege}:\quad \mathbf{X}(t+1) = \mathbf{X}_{rabbit} - E\left|\Delta\mathbf{X}\right|")
    B.equation(r"\mathrm{Soft\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}\right|", "(8a)")
    B.equation(r"\mathrm{Hard\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}_m\right|", "(8b)")
    B.equation(r"\mathbf{Z} = \mathbf{Y} + \mathbf{S}\times LF(d)")
    B.table([[_rich(t(k)) for k in ("pdf.table.condition", "pdf.table.strategy",
                                    "pdf.table.update", "pdf.table.idea")],
             ["r ≥ 0.5, |E| ≥ 0.5", _rich(t("pdf.hho.softBesiege")), "Eq. (6)", _rich(t("pdf.hho.row1"))],
             ["r ≥ 0.5, |E| &lt; 0.5", _rich(t("pdf.hho.hardBesiege")), "Eq. (7)", _rich(t("pdf.hho.row2"))],
             ["r &lt; 0.5, |E| ≥ 0.5", _rich(t("pdf.hho.softDives")), "Eqs. (8)–(9)", _rich(t("pdf.hho.row3"))],
             ["r &lt; 0.5, |E| &lt; 0.5", _rich(t("pdf.hho.hardDives")), "Eqs. (8)–(9)", _rich(t("pdf.hho.row4"))]],
            t("pdf.hho.strategiesCaption"))
    B.p(t("pdf.hho.strategies2"))

    # ---- 7 maths
    B.h1(t("pdf.math.title")); B.p(t("pdf.math.p1"))
    B.equation(r"LF(x) = 0.01\,\frac{u\,\sigma}{|v|^{1/\beta}},\qquad \sigma = \left(\frac{\Gamma(1+\beta)\,"
               r"\sin(\pi\beta/2)}{\Gamma\left(\frac{1+\beta}{2}\right)\beta\,2^{(\beta-1)/2}}\right)^{1/\beta}")
    B.p(t("pdf.math.p2"))
    B.equation(r"\frac{l}{L},\ \frac{t}{T}\ \longrightarrow\ \frac{\mathrm{FEs\ used}}{\mathrm{FE\ budget}}", " ")
    B.p(t("pdf.math.p3"))

    # ---- 8 methodology
    B.h1(t("pdf.method.title"))
    B.bullets([t("pdf.method.b1", {"seed": cfg.seed}), t("pdf.method.b2"),
               t("pdf.method.b3fe" if cfg.budget_mode == "fe" else "pdf.method.b3iter"),
               t("pdf.method.b4"), t("pdf.method.b5"), t("pdf.method.b6"), t("pdf.method.b7")])

    # ---- 9-10 setup & params
    B.h1(t("pdf.setup.title"))
    lb, ub = cfg.bounds
    B.table([[_rich(t("pdf.table.setting")), _rich(t("pdf.table.valueIdentical"))],
             [_rich(t("pdf.setup.benchmarks")), _esc(", ".join(names))],
             [_rich(t("pdf.setup.dimensions")), str(cfg.dim)],
             [_rich(t("pdf.setup.population")), str(cfg.pop_size)],
             [_rich(t("pdf.setup.budget")),
              _rich(t("pdf.setup.budgetFe" if cfg.budget_mode == "fe" else "pdf.setup.budgetIter",
                      {"budget": budget_txt}))],
             [_rich(t("pdf.setup.runs")), str(cfg.runs)],
             [_rich(t("pdf.setup.seed")), str(cfg.seed)],
             [_rich(t("pdf.setup.bounds")),
              _rich(t("pdf.setup.boundsStandard")) if cfg.lb is None else f"[{lb}, {ub}]"],
             [_rich(t("pdf.setup.success")),
              _rich(t("pdf.setup.successValue", {"tol": fmt(cfg.success_tol)}))],
             [_rich(t("pdf.setup.software")),
              "Python, NumPy, SciPy, Pandas, Matplotlib, FastAPI, HTML/CSS/JavaScript"]],
            t("pdf.setup.caption"))
    B.h1(t("pdf.params.title"))
    sp, hp = cfg.ssa_params, cfg.hho_params
    alg = {"SSA": '<span style="color:#0e7490"><b>SSA</b></span>',
           "HHO": '<span style="color:#c2410c"><b>HHO</b></span>'}

    def orig(ok):
        return _rich(t("pdf.params.original")) if ok else \
            f'<span style="color:#c2410c"><b>{_rich(t("pdf.params.modified"))}</b></span>'

    leaders_status = (orig(sp["n_leaders"] is None) + " " + _rich(t("pdf.params.authorsCode"))
                      if sp["n_leaders"] is None
                      else orig(True) + " " + _rich(t("pdf.params.paperText")))
    B.table([[_rich(t(k)) for k in ("pdf.table.algorithm", "pdf.table.parameter",
                                    "pdf.table.value", "pdf.table.status")],
             [alg["SSA"], _rich(t("pdf.params.leaders")),
              "N/2" if sp["n_leaders"] is None else str(sp["n_leaders"]), leaders_status],
             [alg["SSA"], _rich(t("pdf.params.c1")), f"({sp['c1_a']}, {sp['c1_b']})",
              orig((sp["c1_a"], sp["c1_b"]) == (2.0, 4.0))],
             [alg["SSA"], _rich(t("pdf.params.foodInit")), _esc(sp["food_init"]),
              orig(sp["food_init"] == "best")],
             [alg["HHO"], _rich(t("pdf.params.escape")), str(hp["e1_max"]), orig(hp["e1_max"] == 2.0)],
             [alg["HHO"], _rich(t("pdf.params.decay")), _esc(hp["decay"]), orig(hp["decay"] == "linear")],
             [alg["HHO"], _rich(t("pdf.params.levy")), str(hp["levy_beta"]), orig(hp["levy_beta"] == 1.5)],
             [alg["HHO"], _rich(t("pdf.params.strategies")),
              _rich(t("pdf.params.allFour" if hp["rapid_dives"] else "pdf.params.besiegesOnly")),
              orig(hp["rapid_dives"])]],
            t("pdf.params.caption"))

    # ---- 11 benchmarks
    B.h1(t("pdf.bench.title")); B.p(t("pdf.bench.intro"))
    tex = {"sphere": r"\sum_{i=1}^{d} x_i^2",
           "rastrigin": r"10d + \sum_{i=1}^{d}\left[x_i^2 - 10\cos(2\pi x_i)\right]",
           "rosenbrock": r"\sum_{i=1}^{d-1}\left[100(x_{i+1}-x_i^2)^2 + (x_i-1)^2\right]",
           "ackley": r"-20e^{-0.2\sqrt{\frac{1}{d}\sum x_i^2}} - e^{\frac{1}{d}\sum\cos 2\pi x_i} + 20 + e"}
    rows = [[_rich(t(k)) for k in ("pdf.table.function", "pdf.table.definition",
                                   "pdf.table.bounds", "pdf.table.character")]]
    rows[0].insert(3, "x*")
    for k, b in BENCHMARKS.items():
        rows.append([f"<b>{_esc(b.name)}</b>",
                     f'<img src="{_eq_b64(tex[k], size=10)}" style="max-width:6cm"/>',
                     f"[{b.lb:g}, {b.ub:g}]", f"({b.optimum_value:g}, …)",
                     _rich(_bench_text(t, k, "modality", b.modality))])
    B.table(rows, t("pdf.bench.caption"))
    for k, b in BENCHMARKS.items():
        desc = _bench_text(t, k, "description", b.description)
        B.p(f"<b>{_esc(b.name)}.</b> {desc}")

    # ---- 12 results
    B.h1(t("pdf.results.title")); B.p(t("pdf.results.intro"))
    lower = ["Best", "Mean", "Worst", "Median", "Std", "Mean time (s)",
             "Median FEs to 99% of improvement"]
    metric_keys = {"Best": "pdf.metric.best", "Mean": "pdf.metric.mean", "Worst": "pdf.metric.worst",
                   "Median": "pdf.metric.median", "Std": "pdf.metric.std",
                   "Mean time (s)": "pdf.metric.meanTime",
                   "Median FEs to 99% of improvement": "pdf.metric.medianFes99",
                   "Success rate (%)": "pdf.metric.success", "Mean FEs": "pdf.metric.meanFes",
                   "Mean iterations": "pdf.metric.meanIterations"}
    for k, (df, curves) in results.items():
        s, (v, _, w) = summaries[k], verdicts[k]
        b = BENCHMARKS[k]
        B.h2(b.name)
        rows, cell_bg = [[_rich(t("pdf.table.metric")), "SSA", "HHO"]], {}
        for r, col in enumerate(lower + ["Success rate (%)", "Mean FEs", "Mean iterations"], 1):
            a_, h_ = s.loc["SSA", col], s.loc["HHO", col]
            row = [_rich(t(metric_keys[col])), fmt(a_), fmt(h_)]
            if col in lower and a_ != h_:
                c_ = 1 if a_ < h_ else 2
            elif col == "Success rate (%)" and a_ != h_:
                c_ = 1 if a_ > h_ else 2
            else:
                rows.append(row)
                continue
            bg, _fg = TINT["SSA" if c_ == 1 else "HHO"]
            cell_bg[(r, c_)] = bg
            row[c_] = f"<b>{row[c_]}</b>"
            rows.append(row)
        B.table(rows, t("pdf.results.caption", {"name": b.name, "runs": len(df) // 2}), cell_bg)
        B.p(_narrative(t, b, s, w, cfg.success_tol))

    # ---- 13 graphs
    B.h1(t("pdf.graphs.title")); B.p(t("pdf.graphs.intro"))
    fp = _figcache.fingerprint(cfg, results)
    for k, (df, curves) in results.items():
        B.figure(_figcache.cached_png(
                     (fp, lang, f"conv-{k}"),
                     lambda df=df, curves=curves: fig_png_bytes(
                         _fig_convergence_box(df, curves, len(df) // 2, t))),
                 t("pdf.graphs.caption", {"name": BENCHMARKS[k].name, "dim": cfg.dim}))
    if len(results) > 1:
        B.figure(_figcache.cached_png((fp, lang, "cross"),
                                       lambda: fig_png_bytes(_fig_cross(summaries, t))),
                 t("pdf.graphs.crossCaption"))
    if scal_df is not None and len(scal_df):
        B.figure(_figcache.cached_png(
                     (_figcache.frame_fingerprint(scal_df), lang, "scal"),
                     lambda: fig_png_bytes(_fig_scal(scal_df, t))),
                 t("pdf.graphs.scalCaption"))
    if sens_df is not None and len(sens_df):
        B.figure(_figcache.cached_png(
                     (_figcache.frame_fingerprint(sens_df), lang, "sens"),
                     lambda: fig_png_bytes(_fig_sens(sens_df, t))),
                 t("pdf.graphs.sensCaption"))

    # ---- 14 statistics
    B.h1(t("pdf.stats.title")); B.p(t("pdf.stats.intro"))
    rows = [[_rich(t(k)) for k in ("pdf.table.benchmark", "pdf.table.pairs", "pdf.table.pValue",
                                   "pdf.table.medianDiff", "pdf.table.significant", "pdf.table.better")]]
    rows[0].insert(2, "W")
    cell_bg = {}
    for r, k in enumerate(results, 1):
        w = verdicts[k][2]
        para, bg = _chip(t, w.get("better") or "–")
        rows.append([_esc(BENCHMARKS[k].name), str(w["n_pairs"]), fmt(w["statistic"]),
                     fmt(w["p_value"]), fmt(w["median_diff (SSA-HHO)"]),
                     _rich(t("pdf.common.yes" if w["significant"] else "pdf.common.no")), para])
        cell_bg[(r, 6)] = bg
    B.table(rows, t("pdf.stats.caption"), cell_bg)
    for k in results:
        w = verdicts[k][2]
        if np.isnan(w["p_value"]) or w["p_value"] == 1.0 and np.isnan(w["statistic"]):
            txt = _interpretation(t, w["interpretation"])
        elif w["significant"]:
            txt = t("pdf.stats.sigYes", {"p": fmt(w["p_value"]), "alpha": w["alpha"],
                                         "better": w["better"]})
        else:
            txt = t("pdf.stats.sigNo", {"p": fmt(w["p_value"]), "alpha": w["alpha"]})
        B.p(f"<b>{_esc(BENCHMARKS[k].name)}.</b> {txt}")
    n = cfg.runs
    B.p(t("pdf.stats.pFloor", {"n": n, "sup": str(n).translate(SUP), "floor": fmt(2 / 2 ** n)}))

    # ---- 15 discussion
    B.h1(t("pdf.discussion.title"))
    for k in results:
        b = BENCHMARKS[k]
        fit = verdicts[k][0]["Better fitness"]
        fit_txt = _verdict_label(t, fit)
        fit_txt = fit_txt.lower() if fit.startswith("No") else fit_txt
        ov = (t("pdf.discussion.overallWas", {"overall": overall[k]})
              if overall[k] in ("SSA", "HHO", "Tie") else t("pdf.discussion.noOverall"))
        B.p(t("pdf.discussion.sentence", {"name": b.name, "note": t(f"pdf.landscape.{k}"),
                                          "overall": ov, "fitness": fit_txt}))
    B.h2(t("pdf.discussion.whyTitle"))
    B.p(t("pdf.discussion.why1")); B.p(t("pdf.discussion.why2"))

    # ---- 16 advantages
    B.h1(t("pdf.adv.title"))
    B.table([["", '<span style="color:#0e7490">SSA</span>', '<span style="color:#c2410c">HHO</span>'],
             [f"<b>{_rich(t('pdf.adv.advantages'))}</b>", _rich(t("pdf.adv.ssaAdv")),
              _rich(t("pdf.adv.hhoAdv"))],
             [f"<b>{_rich(t('pdf.adv.limitations'))}</b>", _rich(t("pdf.adv.ssaLim")),
              _rich(t("pdf.adv.hhoLim"))]],
            t("pdf.adv.caption"))

    # ---- 17 conclusion + references
    B.h1(t("pdf.conclusion.title"))
    nb = len(results)
    B.p(t("pdf.conclusion.p1Four" if nb == 4 else "pdf.conclusion.p1Some",
          {"count": nb, "runs": cfg.runs}))
    outcome = "<br/>".join(
        t("pdf.conclusion.outcomeLine", {
            "name": BENCHMARKS[k].name, "overall": overall_short(overall[k]),
            "fitness": _verdict_label(t, verdicts[k][0]["Better fitness"]),
            "speed": _verdict_label(t, verdicts[k][0]["Fewer FEs to 99% of improvement"]),
            "std": _verdict_label(t, verdicts[k][0]["More consistent (lower std)"]),
            "time": _verdict_label(t, verdicts[k][0]["Less execution time"])})
        for k in results)
    B.box(outcome, t("pdf.conclusion.outcomeTitle"))
    B.p(t("pdf.conclusion.p2"))
    B.h1(t("pdf.refs.title"), numbered=False)
    for i, r in enumerate(_REFS, 1):
        B.add(f'<p class="ref">[{i}]&nbsp;&nbsp;{_rich(r)}</p>')

    toc_items = "".join(f'<li><a href="#{anchor}">{label}</a></li>' for anchor, label in B.toc)
    toc = (f'<h1 class="sec">{_rich(t("pdf.toc.title"))}</h1>'
           f'<ul class="toc">{toc_items}</ul><div class="page-break"></div>')
    header = _esc(t("pdf.header"))
    footer = _esc(author or t("pdf.footer"))
    return (f'<!DOCTYPE html><html lang="{_esc(lang)}"><head><meta charset="utf-8"/>'
            f"<title>SSA vs HHO – NIC AAT Report</title><style>{_CSS}</style></head><body>"
            f'<div class="running-header">{header}</div>'
            f'<div class="running-footer">{footer}</div>'
            f"{cover}{toc}{''.join(B.parts)}</body></html>")
