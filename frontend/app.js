(function () {
  "use strict";
  var state = { meta: null, config: null, jobId: null, activeJobId: null, jobEpoch: 0, jobRequestBusy: false, jobRestoreBusy: false, result: null, simulationId: null, snapshot: null, playTimer: null, simulationBusy: false, playing: false, pendingFrames: [], batchesInFlight: 0, batchPromises: [], batchToken: 0, batchRttMs: null, pausing: false, simulationEpoch: 0, transition: null, simTrails: [], clockIter: 0, clockTime: 0, clockDur: 36, playPos: 0, lastDrawnPos: null, sim3dInteractUntil: 0, lang: "en", pack: null, studyStatusKey: null, studyStatusParams: null };
  var PENDING_SUBMISSION_STORAGE_KEY = "nic-lab-pending-submit";
  /* 3D Phase 1b: 2D/3D toggle for the benchmark landscapes (2D default).
     The choice is persisted under its own localStorage key — never inside
     the study config, so it can never leak into an API payload. */
  var LANDSCAPE_MODE_KEY = "nic-lab-landscape-mode";
  var landscape3dHandles = new Map(); /* id -> {handle, key, low, high, grid} */
  var landscape3dFailed = false; /* a create() returning null disables 3D for the session */
  /* 3D Phase 2b: 2D/3D toggle for the Live Simulation (2D default).
     Same pattern as the benchmark landscapes: own localStorage key,
     never inside the study config. 3D is only offered at d=2 (agents on
     the surface) and d=3 (agents at x1,x2,x3, colour = fitness); d>3
     stays 2D, because any 3D plot there would still be a projection. */
  var SIM3D_MODE_KEY = "nic-lab-sim-mode";
  var sim3dHandle = null; /* {handle, key, low, high, dim, algorithm} | null */
  var sim3dFailed = false; /* a create() returning null disables 3D for the session */
  /* Fix P2-LAZY: the Three.js stack (three.min.js + OrbitControls +
     landscape3d/sim3d, ~173 KB wire = 80% of first load) is no longer
     in index.html. It is injected dynamically, in dependency order,
     the first time 3D is actually wanted: a 3D toggle click, or
     entering Benchmarks/Simulation with a persisted 3D preference.
     The ?v= URLs are unchanged, so the immutable 1-year cache from
     P1-B still applies and repeat toggles are instant. A failed load
     (offline) falls back to 2D with a note; the cached promise is
     dropped so the next explicit 3D toggle click retries. */
  var threeStackPromises = { base: null, landscape: null, sim: null };
  var landscape3dLoading = false, sim3dLoading = false;
  var landscape3dLoadFailed = false, sim3dLoadFailed = false;
  var webglProbe = null; /* null = not probed yet */
  function webglAvailable() {
    if (webglProbe !== null) return webglProbe;
    try {
      var c = document.createElement("canvas");
      var ctx = c.getContext("webgl") || c.getContext("experimental-webgl");
      webglProbe = Boolean(ctx);
      /* Free the probe context immediately — browsers cap live WebGL
         contexts and the real surfaces will need theirs. */
      if (ctx) {
        var lose = ctx.getExtension("WEBGL_lose_context");
        if (lose) lose.loseContext();
      }
    } catch (err) { webglProbe = false; }
    return webglProbe;
  }
  function loadScriptOnce(src) {
    return new Promise(function (resolve, reject) {
      var script = document.createElement("script");
      script.src = src;
      script.onload = function () { resolve(); };
      script.onerror = function () {
        script.remove();
        reject(new Error("Could not load " + src));
      };
      document.head.appendChild(script);
    });
  }
  function ensureThreeBase() {
    if (window.THREE && window.THREE.OrbitControls) return Promise.resolve();
    if (!threeStackPromises.base) {
      threeStackPromises.base = loadScriptOnce("/vendor/three.min.js?v=r128")
        .then(function () { return loadScriptOnce("/vendor/OrbitControls.js?v=r128"); })
        .catch(function (err) { threeStackPromises.base = null; throw err; });
    }
    return threeStackPromises.base;
  }
  function ensure3DModule(kind) {
    var globalName = kind === "landscape" ? "Landscape3D" : "Sim3D";
    if (window[globalName]) return Promise.resolve();
    if (!threeStackPromises[kind]) {
      var src = kind === "landscape" ? "/landscape3d.js?v=3.5" : "/sim3d.js?v=3.5";
      threeStackPromises[kind] = ensureThreeBase()
        .then(function () { return loadScriptOnce(src); })
        .then(function () {
          if (!window[globalName]) throw new Error(globalName + " did not initialise");
        })
        .catch(function (err) { threeStackPromises[kind] = null; throw err; });
    }
    return threeStackPromises[kind];
  }
  /* Kick off (or join) the landscape 3D load. `explicit` is true for a
     toggle click, which always retries after a failure; automatic
     triggers (persisted preference, re-render) do not retry a failed
     load on their own. Resolves true when the module is ready. */
  function ensureLandscape3D(explicit) {
    if (window.Landscape3D) return Promise.resolve(true);
    if (landscape3dLoadFailed && !explicit) return Promise.resolve(false);
    if (explicit) landscape3dLoadFailed = false;
    if (!landscape3dLoading) {
      landscape3dLoading = true;
      applyLandscapeModeUI();
    }
    return ensure3DModule("landscape").then(function () {
      landscape3dLoading = false;
      landscape3dLoadFailed = false;
      applyLandscapeModeUI();
      if (getLandscapeMode() === "3d"
          && $("#view-benchmarks").classList.contains("is-visible")) {
        renderBenchmarkFeature(currentBenchmark());
      }
      return true;
    }).catch(function () {
      landscape3dLoading = false;
      landscape3dLoadFailed = true;
      applyLandscapeModeUI();
      notify(t("common.load3dFailedRetry"), true);
      return false;
    });
  }
  function ensureSim3D(explicit) {
    if (window.Sim3D) return Promise.resolve(true);
    if (sim3dLoadFailed && !explicit) return Promise.resolve(false);
    if (explicit) sim3dLoadFailed = false;
    if (!sim3dLoading) {
      sim3dLoading = true;
      applySimModeUI();
    }
    return ensure3DModule("sim").then(function () {
      sim3dLoading = false;
      sim3dLoadFailed = false;
      applySimModeUI();
      if (state.snapshot
          && $("#view-simulation").classList.contains("is-visible")) {
        drawSimulation();
      }
      return true;
    }).catch(function () {
      sim3dLoading = false;
      sim3dLoadFailed = true;
      applySimModeUI();
      notify(t("common.load3dFailedRetry"), true);
      return false;
    });
  }
  var jobStorageSyncTimer = null;
  var $ = function (selector, root) { return (root || document).querySelector(selector); };
  var $$ = function (selector, root) { return Array.from((root || document).querySelectorAll(selector)); };
  var ROUTES = { overview: "/overview", workbench: "/experiment", simulation: "/simulation", benchmarks: "/benchmarks", insights: "/results", methods: "/methods", reports: "/reports" };
  var VIEW_BY_ROUTE = Object.keys(ROUTES).reduce(function (map, view) { map[ROUTES[view]] = view; return map; }, {});
  var numberLocale = "en-US";
  var number = new Intl.NumberFormat(numberLocale);
  var fmt = function (value, digits) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
    var n = Number(value);
    if (n !== 0 && Math.abs(n) < 0.001) return n.toExponential(digits || 3);
    return new Intl.NumberFormat(numberLocale, { maximumSignificantDigits: digits || 4 }).format(n);
  };
  var escapeHtml = function (value) {
    return String(value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  };
  var notify = function (message, isError) {
    var node = $("#toast");
    if (!node) {
      node = document.createElement("div");
      node.id = "toast";
      node.className = "toast";
      document.body.appendChild(node);
    }
    node.textContent = message;
    node.classList.toggle("toast-error", Boolean(isError));
    node.classList.add("is-open");
    clearTimeout(node._timer);
    node._timer = setTimeout(function () { node.classList.remove("is-open"); }, 3600);
    announce(message);
  };
  // W3-5: the toast is visual-only (its old role="status" would double-
  // announce once #sr-status exists). announce() is the single live
  // channel: clear then set on a tick so a repeated message is re-read.
  var announce = function (message) {
    var node = $("#sr-status");
    if (!node || !message) return;
    node.textContent = "";
    window.setTimeout(function () { node.textContent = message; }, 30);
  };
  /* I18N I1: static language packs (English default, Hindi, Kannada).
     English strings for JS-rendered text are embedded below (I18N_EN,
     generated from frontend/i18n/en.json) so English needs no fetch and
     is byte-for-byte the previous UI. A non-English pack is lazy-fetched
     from /i18n/<code>.json?v=I18N_VERSION only when chosen; if it cannot
     load (pack not shipped yet, offline) the UI stays in English and the
     switcher reverts. The choice persists under its own localStorage
     key, never inside the study config. Static HTML carries data-i18n
     attributes with English in the markup as first-paint fallback;
     applyStaticLanguage swaps text/attributes and restores the stored
     English originals for keys a pack does not cover. */
  var LANG_KEY = "nic-lab-lang";
  var I18N_VERSION = "4";
  /* Packs shipped so far: English (inline catalogue), Hindi and Kannada
     (frontend/i18n/hi.json, kn.json, translated via Sarvam). Bump
     I18N_VERSION whenever a pack changes so immutable cache serves fresh. */
  var I18N_PACKS_AVAILABLE = { en: true, hi: true, kn: true };
  var I18N_LOCALES = { en: "en-US", hi: "hi-IN", kn: "kn-IN" };
  var I18N_EN = {"bench.ackley.description": "An almost flat outer region covered in small ripples, with a deep funnel in the centre. It tests whether an algorithm can escape the flat, noisy plateau and then exploit the narrow central funnel.", "bench.ackley.modality": "Multimodal, non-separable", "bench.ackley.modalityShort": "Multimodal", "bench.rastrigin.description": "A sphere with a cosine 'egg-box' added on top, creating a regular grid of roughly 10ᵈ local minima. It tests exploration: an algorithm that contracts too early gets stuck in a local pit.", "bench.rastrigin.modality": "Highly multimodal, separable", "bench.rastrigin.modalityShort": "Highly multimodal", "bench.rosenbrock.description": "The 'banana valley'. Finding the long curved valley is easy, but following it to the minimum at (1, …, 1) is hard because the valley floor is almost flat and the variables are strongly coupled (non-separable).", "bench.rosenbrock.modality": "Unimodal (d ≤ 3), non-separable, narrow curved valley", "bench.rosenbrock.modalityShort": "Unimodal (d ≤ 3)", "bench.sphere.description": "A smooth, convex, bowl-shaped function with a single minimum. It tests pure exploitation / convergence speed: there are no traps, so the faster an algorithm contracts around the best solution the better.", "bench.sphere.modality": "Unimodal, separable, convex", "bench.sphere.modalityShort": "Unimodal", "benchmarks.announce2dOn": "2D landscape view on.", "benchmarks.announce3dOn": "3D landscape view on.", "benchmarks.loadFailedNote": "3D could not be loaded — check your connection and tap 3D to retry. Landscapes stay in 2D.", "benchmarks.needWebglNote": "3D surfaces need WebGL — this browser can’t provide it, so landscapes stay in 2D.", "benchmarks.needWebglTitle": "3D needs WebGL, which this browser can't provide", "benchmarks.notifyNeedWebgl": "3D surfaces need WebGL — this browser can't provide them.", "benchmarks.sectionNote2d": "Illustrative 2D slices · measured runs use all dimensions", "benchmarks.sectionNote3d": "Interactive 3D surfaces · drag the large landscape to rotate · measured runs use all dimensions", "benchmarks.selectToInspect": "Select to inspect →", "benchmarks.viewLostLeave": "3D view lost — leave this page and come back to restore it.", "chrome.language": "Language", "chrome.languageUnavailable": "{language} is not available yet.", "chrome.studyReady": "Ready to run", "chrome.studyReadyRail": "Ready", "common.fatalStart": "Start the local server with", "common.fatalTitle": "NIC Lab could not connect.", "common.load3dFailedRetry": "3D could not be loaded — check your connection and tap 3D to retry.", "common.pairedRuns": "{runs} paired runs", "common.viewLostRestoring": "3D view lost — restoring…", "err.boundsFinite": "Search boundaries must be finite numbers.", "err.boundsInvalid": "The resolved search boundaries are invalid for this benchmark.", "err.boundsTooLarge": "Search bounds are too large for stable benchmark calculations.", "err.budgetMode": "Budget mode must be 'fe' or 'iter'.", "err.chooseAlgorithm": "Choose SSA or HHO for the live simulation.", "err.chooseBenchmark": "Choose one of the four supported benchmark functions.", "err.configObject": "Experiment config must be an object.", "err.dimensionsRange": "Dimensions must be between 2 and 100.", "err.experimentNotFound": "Experiment not found.", "err.hhoBetaRange": "HHO levy_beta must be at least 0.1 and less than two.", "err.hhoDecayInvalid": "Invalid HHO energy decay.", "err.hhoDivesBool": "HHO rapid_dives must be true or false.", "err.hhoEnergyPositive": "HHO e1_max must be greater than zero.", "err.historyFull": "The local experiment history is full. Try again later.", "err.idempotencyLength": "Idempotency-Key must contain 1 to 128 characters.", "err.idempotencyReused": "This Idempotency-Key was already used for a different experiment.", "err.iterationsRange": "Iterations must be between 5 and 2,000.", "err.labelDimensions": "Dimensions", "err.labelFinite": "{label} must be a finite number.", "err.labelHhoE1Max": "HHO e1_max", "err.labelHhoLevyBeta": "HHO levy_beta", "err.labelIterations": "Iterations", "err.labelLowerBound": "Lower bound", "err.labelNotBoolean": "{label} must be a number, not a boolean.", "err.labelPopulationSize": "Population size", "err.labelRuns": "Runs", "err.labelSeed": "Seed", "err.labelSimRunIndex": "Simulation run index", "err.labelSsaC1a": "SSA c1_a", "err.labelSsaC1b": "SSA c1_b", "err.labelSuccessTolerance": "Success tolerance", "err.labelUpperBound": "Upper bound", "err.labelWhole": "{label} must be a whole number.", "err.lowerSmaller": "The lower bound must be smaller than the upper bound.", "err.notFound": "Not Found", "err.optimizerSettingsObjects": "Optimizer settings must be objects.", "err.populationRange": "Population size must be between 4 and 300.", "err.reportBuildFailed": "The report could not be built. Please try again.", "err.requestFailed": "Request failed.", "err.requestFailedStatus": "Request failed ({status}).", "err.resultsNotReady": "Results are not ready yet.", "err.runBeforeReport": "Run the experiment before generating a report.", "err.runsRange": "Runs must be between 1 and 100.", "err.seedRange": "Seed must be between 0 and 4,294,967,295.", "err.simConfigObject": "Simulation config must be an object.", "err.simRunIndex": "Simulation run index must select a configured run and fit the seed range.", "err.simSlotsBusy": "All local simulation slots are busy. Try again shortly.", "err.simulationNotFound": "Simulation not found.", "err.ssaC1Negative": "SSA c1_a and c1_b cannot be negative.", "err.ssaFoodInvalid": "Invalid SSA food initialization.", "err.ssaLeaders": "SSA leaders must use the default half-population or one leader.", "err.successTolNegative": "Success tolerance cannot be negative.", "err.twoRunning": "Two experiments are already running. Try again when one finishes.", "err.webInterfaceMissing": "The web interface is missing.", "err.workerUnavailable": "The experiment worker is temporarily unavailable. Please retry.", "experiment.alreadyRunning": "An experiment is already running. Wait for it to finish before starting another.", "experiment.announceStarted": "Paired study started: {benchmark}, {runs} paired runs.", "experiment.anotherTab": "Another browser tab is already submitting or running an experiment.", "experiment.benchmarkHint": "{modality} · search bounds [{lb}, {ub}]", "experiment.budgetEvaluations": "{pop} × ({iter} + 1) = {count} evaluations", "experiment.budgetExplainerFe": "FE budget = population × (iterations + 1), including the initial population — both algorithms use exactly this many evaluations per run; actual counts are in the run table.", "experiment.budgetExplainerIter": "Equal iterations is not equal work: HHO spends extra evaluations on rapid dives, so this mode favours HHO. Prefer equal function evaluations for a fair comparison; actual counts are in the run table.", "experiment.budgetIterations": "{count} iterations", "experiment.budgetSummary": "Budget: {budget} per optimizer per run", "experiment.customBoundariesActive": "Custom boundaries active", "experiment.earlierRecovered": "The earlier experiment was recovered. Click Run paired study again to start your edited settings.", "experiment.estimatedWork": " Estimated work (nominal): {total} candidate evaluations.", "experiment.experimentFailed": "Experiment failed.", "experiment.fieldEmpty": "{label} is empty — enter a number before running the study.", "experiment.fieldEmptyDefault": "{label} is empty — enter a number or restore the default {default} before running the study.", "experiment.inProgress": "Experiment in progress", "experiment.labelDimensions": "Dimensions", "experiment.labelHhoBeta": "HHO Lévy flight β", "experiment.labelHhoEnergy": "HHO escape energy amplitude", "experiment.labelIterations": "Iterations", "experiment.labelPopulationSize": "Population size", "experiment.labelRuns": "Runs", "experiment.labelSeed": "Random seed", "experiment.labelSsaC1Amplitude": "SSA c₁ amplitude", "experiment.labelSsaC1Decay": "SSA c₁ decay", "experiment.lowerBoundaryEmpty": "Lower boundary is empty — enter a number before running the study.", "experiment.lowerBoundaryError": "Lower boundary must be smaller than upper boundary.", "experiment.reconnecting": "Reconnecting to local experiment", "experiment.reconnectingSaved": "Reconnecting to saved experiment", "experiment.recoveringEarlier": "Recovering an earlier submission before running the edited settings.", "experiment.runPairedStudy": "Run paired study", "experiment.runningPairedStudy": "Running paired study", "experiment.runningState": "Running · {state}", "experiment.savedCompleteNotify": "The saved experiment is complete. Headline verdict: {overall}.", "experiment.savedNotComplete": "The saved experiment did not complete.", "experiment.studyComplete": "Study complete", "experiment.studyCompleteNotify": "Paired study complete. Headline verdict: {overall}. Your measured results are ready.", "experiment.studyPercent": "Study {percent}% complete.", "experiment.upperBoundaryEmpty": "Upper boundary is empty — enter a number before running the study.", "experiment.usingBenchmarkDefaults": "Using benchmark defaults", "job.complete": "Paired study complete", "job.preparing": "Preparing paired populations", "job.queued": "Queued", "job.runProgress": "{benchmark}: {algo} run {run}/{runs}", "job.stateComplete": "complete", "job.stateError": "error", "job.stateQueued": "queued", "job.stateRunning": "running", "job.working": "Working", "nav.closeNavigation": "Close navigation", "nav.collapseNavigation": "Collapse navigation", "nav.expandNavigation": "Expand navigation", "nav.openNavigation": "Open navigation", "overview.benchmarkLabel": "Benchmark", "overview.latestStudyComplete": "Latest study complete", "overview.noRunsYet": "No runs yet", "overview.overallOutcome": "Headline verdict", "overview.pairedRunsLabel": "Paired runs", "overview.studyCompleteBenchmark": "Study complete · {benchmark}", "reports.buildingReport": "Building the report from measured results.", "reports.helpCurrent": "Current report includes {benchmark} results.", "reports.helpDefault": "Complete at least one study to enable the report.", "reports.runBeforeCsv": "Run an experiment before exporting run data.", "reports.runBeforeReport": "Run an experiment before building a report.", "results.allRunsIdentical": "0 (all runs identical)", "results.chartAria": "Median best-so-far fitness across function evaluations", "results.chartAxis": "FUNCTION EVALUATIONS", "results.chartBudgetFe": "{budget} FE budget", "results.chartEmpty": "Run a study to see convergence.", "results.contextCopyFe": "{runs} paired runs · {pop} agents · seed {seed} · FE budget {budget} (equal for both algorithms; actual counts in the table)", "results.contextCopyIter": "{runs} paired runs · {pop} agents · seed {seed} · equal iterations", "results.contextTitle": "{benchmark} · {dim} dimensions", "results.equalIterations": "Equal iterations", "results.errorTol": "Error ≤ {tol}", "results.hasLowerMean": "{winner} has lower mean final fitness", "results.hasLowerMeanNotSig": "{winner} has lower mean final fitness — not statistically significant", "results.kpiBestSuccessRate": "BEST SUCCESS RATE", "results.kpiLowerMeanFitness": "LOWER MEAN FITNESS", "results.kpiOverallScore": "HEADLINE VERDICT", "results.kpiPairedRuns": "PAIRED RUNS", "results.overallNoteNoWinner": "No overall winner — fitness difference not significant", "results.overallNoteTooFew": "Too few runs for a verdict", "results.overallScoreNote": "Criterion score SSA {ssa} : {hho} HHO — fitness ×2, speed / consistency / time ×1 (secondary criteria are not significance-tested; the headline follows paired fitness)", "results.overallVerdict": "HEADLINE VERDICT", "results.previewDepth": "Preview depth — use 30 for a stable comparison", "results.recommendedDepth": "Recommended statistical depth", "results.similarMeans": "Similar measured means", "results.statusAwaiting": "AWAITING RESULTS", "results.statusReady": "RESULTS READY", "results.tooFewWilcoxon": "Too few runs for a Wilcoxon test", "results.verdictFaster99": "Faster to 99% of own improvement (median FEs — SSA {ssa}, HHO {hho})", "results.verdictLessTime": "Less execution time", "results.verdictMoreConsistent": "More consistent", "results.verdictPairedFitness": "Paired final fitness", "results.weightedOutcome": "HEADLINE VERDICT · WILCOXON-GATED", "results.wilcoxonNote": "{interpretation} (α = {alpha}, {pairs} pairs, zero differences dropped). If you compare across several benchmarks, each test is at α = 0.05 with no multiple-comparison correction, so some “significant” results are expected by chance.", "simulation.announce2dOn": "2D simulation view on.", "simulation.announce3dOn": "3D simulation view on.", "simulation.announceComplete": "Simulation complete: {algorithm} reached the search budget at iteration {iteration}, best fitness {fitness}.", "simulation.announcePaused": "Simulation paused at iteration {iteration}.", "simulation.announcePlaying": "Simulation playing: {algorithm}.", "simulation.announceReset": "Simulation reset.", "simulation.announceResetView": "3D view reset to the default angle.", "simulation.availableDimNote": "3D is available for 2- and 3-dimensional searches — this one runs in {dim} dimensions, so it stays in 2D.", "simulation.availableMoreNote": "3D is available for 2- and 3-dimensional searches — this one runs in more than 3 dimensions, so it stays in 2D.", "simulation.availableTitle": "3D is available for 2- and 3-dimensional searches", "simulation.awaitingPopulation": "Awaiting a population", "simulation.axisColour": "x₁ → · x₂ · x₃ · colour = fitness", "simulation.axisHeight": "x₁ → · x₂ · height = fitness", "simulation.explainDefault": "For dimensions above two, the canvas shows the first two coordinates. Fitness is still evaluated in the full configured dimension.", "simulation.explainDim2": "Agents sit on the landscape surface — height is log-scaled fitness, so you can watch the population climb and descend.", "simulation.explainDim3": "Agents are plotted at (x₁, x₂, x₃); colour encodes fitness (lime = low, navy = high). No surface is drawn — at three dimensions the landscape underneath would still be a 2D slice.", "simulation.initializePopulation": "Initialize population", "simulation.loadFailedNote": "3D could not be loaded — check your connection and tap 3D to retry. The simulation stays in 2D.", "simulation.needWebglNote": "3D needs WebGL — this browser can't provide it, so the simulation stays in 2D.", "simulation.needWebglTitle": "3D needs WebGL, which this browser can't provide", "simulation.note3dDim2": "3D · agents sit on the landscape surface (height = fitness) · drag to rotate · scroll to zoom", "simulation.note3dDim3": "3D · agents at (x₁, x₂, x₃), colour = fitness · drag to rotate · scroll to zoom", "simulation.notifyAvailable": "3D is available for 2- and 3-dimensional searches.", "simulation.notifyNeedWebgl": "3D needs WebGL — this browser can't provide it.", "simulation.overlapping": "{count} AGENTS OVERLAPPING", "simulation.pause": "Pause simulation", "simulation.play": "Play simulation", "simulation.progressPercent": "{percent}% of search budget", "simulation.progressReached": "Search budget reached", "simulation.readyToInitialize": "Ready to initialize", "simulation.restartPopulation": "Restart population", "simulation.studyStatusLive": "Live simulation · {algorithm}", "simulation.titlePattern": "{algorithm} · {benchmark}", "simulation.viewLostSwitch": "3D view lost — switch to 2D and back to restore it.", "simulation.zoom": "ZOOM ×{zoom}", "stats.interpretationIdentical": "Both algorithms produced identical final values in every run, so there is no difference to test.", "stats.interpretationNotSignificant": "p = {p} ≥ α = {alpha}: no statistically significant difference was detected at this run count; this does not prove the algorithms are equal.", "stats.interpretationSignificant": "p = {p} < α = {alpha}: the difference is statistically significant. {winner} reached lower (better) final fitness overall across the paired runs.", "stats.interpretationTooFew": "{n} paired run(s): too few for a meaningful Wilcoxon test (use ≥ 6, ideally 30).", "stats.noSignificantDifference": "No significant difference", "stats.notDetermined": "Not determined", "stats.notDeterminedLower": "not determined", "stats.tie": "Tie", "experiment.originalPaperDefaultsAreActive": "Paper parameters active — SSA leaders N/2 (authors' code; paper text: 1); schedules follow the shared evaluation budget", "overview.sharedSeedsStartingPoints": "Shared initial populations (paired by seed)", "experiment.wilcoxonSignedRankTestsUsePaired": "Final fitness is paired by run (same initial population) and typically skewed, so differences are tested with the two-sided Wilcoxon signed-rank test (non-parametric, no normality assumption) at α = 0.05, fixed in advance. Significance is not effect size — read it with the win count and median gap.", "results.medianFesTo99": "Median FEs to 99% of own improvement", "experiment.resultsRemainInMemoryForThis": "Results are kept in server memory for this session only and are lost on restart — export CSV/PDF to keep them.", "reports.theReportIsBuiltLocallyFrom": "The report is built on the server from this session’s measured data.", "reports.localExports": "EXPORTS", "overview.findingTitle": "EXAMPLE FINDING · DEMO CONFIGURATION", "overview.findingBody": "Rosenbrock, d=5, population 15, 30 iterations, 30 paired runs, seed 42, bounds [−30, 30], equal budget of 465 function evaluations each: HHO mean final fitness 2.6447 vs SSA 5398.8566; HHO lower in 30/30 paired runs; Wilcoxon p = 1.86×10⁻⁹. Why: SSA’s leader step c₁ collapses to ≈0.037 by half the budget and followers only average toward the salp ahead — no directed move along the valley — while HHO keeps directed besiege moves toward the rabbit and accepts Lévy dives only when they improve. Configuration-specific: at d=2 (population 30, 300 iterations, seed 42) SSA wins 4–1 on the same function.", "methods.limitsTitle": "SCOPE & LIMITATIONS", "methods.limitsBody": "Results apply to the tested configuration only: four deterministic, unconstrained, box-bounded benchmarks with known optimum f(x*) = 0. By the No-Free-Lunch theorem (Wolpert & Macready, 1997) no optimizer is best on all problems, so a winner here is not a universal ranking. Three of the four optima lie at the origin, which can flatter algorithms with a centre bias; Rosenbrock (optimum at (1, …, 1)) is the control for that. Not tested: noisy, constrained, discrete, shifted/rotated or real-world objectives. No parameter tuning was performed, and execution time depends on the host machine.", "results.effectSize": "Effect size: rank-biserial r = {r} · SSA lower in {ssaWins}/{pairs} runs, HHO lower in {hhoWins}/{pairs} · median paired difference (SSA − HHO) = {diff}.", "common.requestTimedOut": "The request timed out — the server may still be waking up. Please try again."};
  var SERVER_KEYS = {"Search boundaries must be finite numbers.": "err.boundsFinite", "The resolved search boundaries are invalid for this benchmark.": "err.boundsInvalid", "Search bounds are too large for stable benchmark calculations.": "err.boundsTooLarge", "Budget mode must be 'fe' or 'iter'.": "err.budgetMode", "Choose SSA or HHO for the live simulation.": "err.chooseAlgorithm", "Choose one of the four supported benchmark functions.": "err.chooseBenchmark", "Experiment config must be an object.": "err.configObject", "Dimensions must be between 2 and 100.": "err.dimensionsRange", "Experiment not found.": "err.experimentNotFound", "HHO levy_beta must be at least 0.1 and less than two.": "err.hhoBetaRange", "Invalid HHO energy decay.": "err.hhoDecayInvalid", "HHO rapid_dives must be true or false.": "err.hhoDivesBool", "HHO e1_max must be greater than zero.": "err.hhoEnergyPositive", "The local experiment history is full. Try again later.": "err.historyFull", "Idempotency-Key must contain 1 to 128 characters.": "err.idempotencyLength", "This Idempotency-Key was already used for a different experiment.": "err.idempotencyReused", "Iterations must be between 5 and 2,000.": "err.iterationsRange", "The lower bound must be smaller than the upper bound.": "err.lowerSmaller", "Not Found": "err.notFound", "Optimizer settings must be objects.": "err.optimizerSettingsObjects", "Population size must be between 4 and 300.": "err.populationRange", "The report could not be built. Please try again.": "err.reportBuildFailed", "Request failed.": "err.requestFailed", "Results are not ready yet.": "err.resultsNotReady", "Run the experiment before generating a report.": "err.runBeforeReport", "Runs must be between 1 and 100.": "err.runsRange", "Seed must be between 0 and 4,294,967,295.": "err.seedRange", "Simulation config must be an object.": "err.simConfigObject", "Simulation run index must select a configured run and fit the seed range.": "err.simRunIndex", "All local simulation slots are busy. Try again shortly.": "err.simSlotsBusy", "Simulation not found.": "err.simulationNotFound", "SSA c1_a and c1_b cannot be negative.": "err.ssaC1Negative", "Invalid SSA food initialization.": "err.ssaFoodInvalid", "SSA leaders must use the default half-population or one leader.": "err.ssaLeaders", "Success tolerance cannot be negative.": "err.successTolNegative", "Two experiments are already running. Try again when one finishes.": "err.twoRunning", "The web interface is missing.": "err.webInterfaceMissing", "The experiment worker is temporarily unavailable. Please retry.": "err.workerUnavailable", "Queued": "job.queued", "Preparing paired populations": "job.preparing", "Paired study complete": "job.complete", "Both algorithms produced identical final values in every run, so there is no difference to test.": "stats.interpretationIdentical"};
  var SERVER_LABEL_KEYS = {
    "Dimensions": "err.labelDimensions", "Population size": "err.labelPopulationSize",
    "Iterations": "err.labelIterations", "Runs": "err.labelRuns", "Seed": "err.labelSeed",
    "Lower bound": "err.labelLowerBound", "Upper bound": "err.labelUpperBound",
    "Success tolerance": "err.labelSuccessTolerance", "SSA c1_a": "err.labelSsaC1a",
    "SSA c1_b": "err.labelSsaC1b", "HHO e1_max": "err.labelHhoE1Max",
    "HHO levy_beta": "err.labelHhoLevyBeta", "Simulation run index": "err.labelSimRunIndex"
  };
  var languageEpoch = 0;
  function t(key, params) {
    var text = (state.pack && state.pack[key]) || I18N_EN[key] || key;
    if (params) {
      text = text.replace(/\{(\w+)\}/g, function (match, name) {
        return params[name] === undefined ? match : String(params[name]);
      });
    }
    return text;
  }
  function displayValue(value) {
    if (value === "Tie") return t("stats.tie");
    if (value === "Not determined") return t("stats.notDetermined");
    if (value === "No significant difference") return t("stats.noSignificantDifference");
    return value;
  }
  function benchText(bench, field) {
    var key = "bench." + bench.key + "." + field;
    if ((state.pack && state.pack[key]) || I18N_EN[key]) return t(key);
    if (field === "modalityShort") return bench.modality.split(",")[0];
    return bench[field];
  }
  /* Server strings arrive in English (job messages, validation details,
     Wilcoxon interpretation). Map the known ones client-side by exact
     match / pattern with English fallback; unknown text passes through. */
  function serverText(text) {
    if (!text || typeof text !== "string") return text;
    if (SERVER_KEYS[text]) return t(SERVER_KEYS[text]);
    var m;
    if ((m = text.match(/^(.+): (SSA|HHO) run (\d+)\/(\d+)$/)))
      return t("job.runProgress", { benchmark: m[1], algo: m[2], run: m[3], runs: m[4] });
    if ((m = text.match(/^Only (\d+) paired runs: too few for a meaningful Wilcoxon test \(use ≥ 6, ideally 30\)\.$/)))
      return t("stats.interpretationTooFew", { n: m[1] });
    if ((m = text.match(/^p = (\S+) < α = (\S+): the difference is statistically significant\. (SSA|HHO) reached lower \(better\) final fitness in paired runs\.$/)))
      return t("stats.interpretationSignificant", { p: m[1], alpha: m[2], winner: m[3] });
    if ((m = text.match(/^p = (\S+) ≥ α = (\S+): no statistically significant difference was detected; any gap in the means may be due to chance\.$/)))
      return t("stats.interpretationNotSignificant", { p: m[1], alpha: m[2] });
    if ((m = text.match(/^(.+) must be a number, not a boolean\.$/)))
      return t("err.labelNotBoolean", { label: SERVER_LABEL_KEYS[m[1]] ? t(SERVER_LABEL_KEYS[m[1]]) : m[1] });
    if ((m = text.match(/^(.+) must be a finite number\.$/)))
      return t("err.labelFinite", { label: SERVER_LABEL_KEYS[m[1]] ? t(SERVER_LABEL_KEYS[m[1]]) : m[1] });
    if ((m = text.match(/^(.+) must be a whole number\.$/)))
      return t("err.labelWhole", { label: SERVER_LABEL_KEYS[m[1]] ? t(SERVER_LABEL_KEYS[m[1]]) : m[1] });
    return text;
  }
  var i18nOriginals = new WeakMap();
  function i18nOriginal(el, kind, current) {
    var rec = i18nOriginals.get(el);
    if (!rec) { rec = {}; i18nOriginals.set(el, rec); }
    if (!(kind in rec)) rec[kind] = current;
    return rec[kind];
  }
  function applyStaticLanguage() {
    $$("[data-i18n]").forEach(function (el) {
      var original = i18nOriginal(el, "text", el.textContent);
      var translated = state.pack && state.pack[el.dataset.i18n];
      el.textContent = translated || I18N_EN[el.dataset.i18n] || original;
    });
    [["data-i18n-aria", "aria-label"], ["data-i18n-title", "title"],
     ["data-i18n-placeholder", "placeholder"], ["data-i18n-content", "content"]
    ].forEach(function (pair) {
      $$("[" + pair[0] + "]").forEach(function (el) {
        var original = i18nOriginal(el, pair[1], el.getAttribute(pair[1]) || "");
        var translated = state.pack && state.pack[el.getAttribute(pair[0])];
        el.setAttribute(pair[1], translated || original);
      });
    });
  }
  /* Re-render every JS-owned string in the new language using the
     existing renderers, so live state (result, snapshot, job) is kept. */
  /* DEMO F3: headline finding (Overview) + scope/limitations (Methods),
     injected from JS so the packs own the wording in all 3 languages. */
  function injectFindingAndLimits() {
    [["#view-overview", "demo-finding", "overview.findingTitle", "overview.findingBody"],
     ["#view-methods", "demo-limits", "methods.limitsTitle", "methods.limitsBody"]
    ].forEach(function (spec) {
      var view = $(spec[0]);
      if (!view) return;
      var node = document.getElementById(spec[1]);
      if (!node) {
        node = document.createElement("section");
        node.id = spec[1];
        node.className = "surface-card";
        node.style.cssText = "margin-top:18px;padding:20px 22px";
        var footer = view.querySelector(".page-footer");
        if (footer) view.insertBefore(node, footer); else view.appendChild(node);
      }
      node.innerHTML = '<span class="eyebrow">' + escapeHtml(t(spec[2])) + '</span>' +
        '<p style="margin:10px 0 0;line-height:1.65">' + escapeHtml(t(spec[3])) + '</p>';
    });
  }
  function refreshDynamicStrings() {
    injectFindingAndLimits();
    updateDocumentTitle();
    var activeNav = $(".nav-link.is-active span:not(.nav-icon)");
    if (activeNav) $("#current-section").textContent = activeNav.textContent;
    var menu = $("#menu-button");
    if (menu) menu.setAttribute("aria-label",
      t(document.body.classList.contains("drawer-open") ? "nav.closeNavigation" : "nav.openNavigation"));
    var rail = $("#rail-toggle");
    if (rail) {
      var expanded = document.body.classList.contains("rail-expanded");
      rail.setAttribute("aria-label", t(expanded ? "nav.collapseNavigation" : "nav.expandNavigation"));
      rail.setAttribute("title", t(expanded ? "nav.collapseNavigation" : "nav.expandNavigation"));
    }
    if (state.studyStatusKey) setStudyStatus(state.studyStatusKey, state.studyStatusParams);
    else {
      $("#sidebar-study-status").textContent = t("chrome.studyReady");
      var railStatus = $("#rail-study-status");
      if (railStatus) railStatus.textContent = t("chrome.studyReadyRail");
    }
    var boundsNote = $("#bounds-default-note");
    if (boundsNote) boundsNote.textContent =
      t($("#custom-bounds").checked ? "experiment.customBoundariesActive" : "experiment.usingBenchmarkDefaults");
    if (state.meta) {
      var benchValue = $("#benchmark-select").value;
      var simValue = $("#sim-benchmark").value;
      disposeLandscape3D();
      renderBenchmarks();
      $("#benchmark-select").value = benchValue;
      $("#sim-benchmark").value = simValue;
      var bench = currentBenchmark();
      if (bench) {
        $("#benchmark-hint").textContent = t("experiment.benchmarkHint",
          { modality: benchText(bench, "modality"), lb: bench.lb, ub: bench.ub });
        renderBenchmarkFeature(bench);
      }
      updateBudget();
    }
    applyLandscapeModeUI();
    applySimModeUI();
    if (state.result) renderResult(state.result);
    else {
      $("#insights-status").textContent = t("results.statusAwaiting");
      var overviewStatus = $("#overview-run-status");
      if (overviewStatus) overviewStatus.innerHTML = "<i></i> " + escapeHtml(t("overview.noRunsYet"));
      $("#report-help").textContent = t("reports.helpDefault");
    }
    if (!state.activeJobId && !state.jobRequestBusy) {
      $("#run-stage").textContent = t("job.preparing");
      $("#run-button").innerHTML = escapeHtml(t("experiment.runPairedStudy")) + " <span>→</span>";
    }
    if (state.snapshot) updateSimulation(state.snapshot, false, true);
    else {
      $("#simulation-title").textContent = t("simulation.readyToInitialize");
      $("#sim-progress-label").textContent = t("simulation.awaitingPopulation");
      $("#sim-start").textContent = t("simulation.initializePopulation");
    }
    syncSimulationControls();
  }
  function applyLanguage(code, pack) {
    state.lang = code;
    state.pack = pack || null;
    document.documentElement.lang = code;
    numberLocale = I18N_LOCALES[code] || "en-US";
    number = new Intl.NumberFormat(numberLocale);
    var select = $("#language-select");
    if (select) select.value = code;
    applyStaticLanguage();
    refreshDynamicStrings();
    /* PDF SPEED B: switching language on Reports warms that language's
       PDF too, so the download after a switch is not a cold build. */
    if (state.view === "reports") warmReportPdf();
  }
  function setLanguage(code, options) {
    var epoch = ++languageEpoch;
    if (code === "en") {
      try { localStorage.setItem(LANG_KEY, "en"); } catch (err) { /* private mode */ }
      applyLanguage("en", null);
      return Promise.resolve(true);
    }
    if (!I18N_PACKS_AVAILABLE[code]) {
      var unavailableSelect = $("#language-select");
      if (unavailableSelect) unavailableSelect.value = state.lang;
      if (!options || !options.initial) {
        var unavailableNames = { hi: "हिन्दी", kn: "ಕನ್ನಡ" };
        notify(t("chrome.languageUnavailable",
          { language: unavailableNames[code] || code }), true);
      }
      return Promise.resolve(false);
    }
    return fetch("/i18n/" + code + ".json?v=" + I18N_VERSION)
      .then(function (response) {
        if (!response.ok) throw new Error("pack unavailable");
        return response.json();
      })
      .then(function (pack) {
        if (epoch !== languageEpoch) return false;
        if (!pack || typeof pack !== "object") throw new Error("pack invalid");
        /* Packs ship flat ("nav.overview": ...); flatten defensively so a
           section-nested pack still applies instead of silently falling
           back to English. */
        var flatPack = {};
        (function flatten(node, prefix) {
          Object.keys(node).forEach(function (k) {
            var key = prefix ? prefix + "." + k : k;
            if (node[k] && typeof node[k] === "object") flatten(node[k], key);
            else flatPack[key] = node[k];
          });
        })(pack, "");
        try { localStorage.setItem(LANG_KEY, code); } catch (err) { /* private mode */ }
        applyLanguage(code, flatPack);
        return true;
      })
      .catch(function () {
        if (epoch !== languageEpoch) return false;
        /* Graceful fallback: English stays, switcher reverts. */
        var select = $("#language-select");
        if (select) select.value = state.lang;
        if (!options || !options.initial) {
          var names = { hi: "हिन्दी", kn: "ಕನ್ನಡ" };
          notify(t("chrome.languageUnavailable", { language: names[code] || code }), true);
        }
        return false;
      });
  }
  function wireLanguageSwitcher() {
    var select = $("#language-select");
    if (!select) return;
    select.addEventListener("change", function () { setLanguage(select.value); });
  }
  function initLanguage() {
    var saved = null;
    try { saved = localStorage.getItem(LANG_KEY); } catch (err) { saved = null; }
    if (saved === "hi" || saved === "kn") {
      var select = $("#language-select");
      if (select) select.value = saved;
      setLanguage(saved, { initial: true });
    }
  }
  window.NicI18n = { t: t };
  var overallOutcomeText = function () {
    if (!state.result || !state.result.verdict) return t("stats.tie");
    var overall = state.result.verdict["Overall (weighted: fitness ×2)"] || "Tie";
    return overall === "Not determined" ? t("stats.notDeterminedLower") : displayValue(overall);
  };
  var request = async function (url, options) {
    options = Object.assign({}, options || {});
    var timeoutMs = options.timeoutMs || 120000;
    delete options.timeoutMs;
    var controller = window.AbortController ? new AbortController() : null;
    var timer = null;
    if (controller && !options.signal) {
      options.signal = controller.signal;
      timer = setTimeout(function () { controller.abort(); }, timeoutMs);
    }
    var response;
    try {
      response = await fetch(url, options);
    } catch (err) {
      if (timer) clearTimeout(timer);
      if (err && err.name === "AbortError") {
        var timeoutError = new Error(t("common.requestTimedOut"));
        timeoutError.timeout = true;
        throw timeoutError;
      }
      throw err;
    }
    if (timer) clearTimeout(timer);
    var type = response.headers.get("content-type") || "";
    if (!response.ok) {
      var detail = type.indexOf("application/json") >= 0 ? await response.json() : { error: t("err.requestFailedStatus", { status: response.status }) };
      var message = detail.error || detail.detail || t("err.requestFailed");
      if (Array.isArray(message)) message = message.map(function (item) { return item && (item.msg || item.message) || String(item); }).join(" ");
      if (message && typeof message === "object") message = JSON.stringify(message);
      message = serverText(message);
      var error = new Error(message);
      error.status = response.status;
      throw error;
    }
    if (type.indexOf("application/json") >= 0) return response.json();
    return response;
  };

  function readConfig() {
    return {
      func_key: $("#benchmark-select").value,
      dim: Number($("#dimension-input").value),
      pop_size: Number($("#population-input").value),
      max_iter: Number($("#iterations-input").value),
      runs: Number($("#runs-input").value),
      seed: Number($("#seed-input").value),
      budget_mode: $("#budget-select").value,
      lb: $("#custom-bounds").checked ? Number($("#lower-bound").value) : null,
      ub: $("#custom-bounds").checked ? Number($("#upper-bound").value) : null,
      ssa_params: {
        n_leaders: $("#ssa-leaders").value === "one" ? 1 : null,
        c1_a: Number($("#ssa-c1a").value),
        c1_b: Number($("#ssa-c1b").value),
        food_init: $("#ssa-food").value
      },
      hho_params: {
        e1_max: Number($("#hho-energy").value),
        decay: $("#hho-decay").value,
        levy_beta: Number($("#hho-beta").value),
        rapid_dives: $("#hho-dives").value === "true"
      }
    };
  }
  // P1-3: never silently turn an empty numeric field into 0 (Number("") === 0).
  // Returns a persistent error message naming the first empty / non-numeric
  // field, or null when every numeric field holds a number. A type=number
  // input sanitises non-numeric text (e.g. "abc") to "", so an empty raw
  // value covers both the empty and the non-numeric case.
  function validateNumericInputs() {
    var fields = [
      ["dimension-input", "experiment.labelDimensions", null],
      ["population-input", "experiment.labelPopulationSize", null],
      ["iterations-input", "experiment.labelIterations", null],
      ["runs-input", "experiment.labelRuns", null],
      ["seed-input", "experiment.labelSeed", "42"],
      ["ssa-c1a", "experiment.labelSsaC1Amplitude", "2"],
      ["ssa-c1b", "experiment.labelSsaC1Decay", "4"],
      ["hho-energy", "experiment.labelHhoEnergy", "2"],
      ["hho-beta", "experiment.labelHhoBeta", "1.5"]
    ];
    for (var i = 0; i < fields.length; i++) {
      var el = $("#" + fields[i][0]);
      if (!el) continue;
      var raw = el.value;
      if (raw === "" || raw === null || Number.isNaN(Number(raw))) {
        return t(fields[i][2] ? "experiment.fieldEmptyDefault" : "experiment.fieldEmpty",
          { label: t(fields[i][1]), default: fields[i][2] });
      }
    }
    if ($("#custom-bounds").checked) {
      var lb = $("#lower-bound").value;
      var ub = $("#upper-bound").value;
      if (lb === "" || lb === null || Number.isNaN(Number(lb))) return t("experiment.lowerBoundaryEmpty");
      if (ub === "" || ub === null || Number.isNaN(Number(ub))) return t("experiment.upperBoundaryEmpty");
    }
    return null;
  }
  function persistConfig() {
    state.config = readConfig();
    localStorage.setItem("nic-lab-config", JSON.stringify(state.config));
    updateBudget();
  }
  function setConfig(config) {
    if (!config) return;
    $("#benchmark-select").value = config.func_key || "sphere";
    $("#dimension-input").value = config.dim || 10;
    $("#population-input").value = config.pop_size || 30;
    $("#iterations-input").value = config.max_iter || 200;
    $("#runs-input").value = config.runs || 30;
    $("#seed-input").value = config.seed === undefined ? 42 : config.seed;
    $("#budget-select").value = config.budget_mode || "fe";
    $("#custom-bounds").checked = config.custom_bounds === undefined
      ? config.lb !== null && config.lb !== undefined
      : Boolean(config.custom_bounds);
    $("#ssa-leaders").value = config.ssa_params && config.ssa_params.n_leaders === 1 ? "one" : "half";
    $("#ssa-c1a").value = config.ssa_params ? config.ssa_params.c1_a : 2;
    $("#ssa-c1b").value = config.ssa_params ? config.ssa_params.c1_b : 4;
    $("#ssa-food").value = config.ssa_params ? config.ssa_params.food_init : "best";
    $("#hho-energy").value = config.hho_params ? config.hho_params.e1_max : 2;
    $("#hho-decay").value = config.hho_params ? config.hho_params.decay : "linear";
    $("#hho-beta").value = config.hho_params ? config.hho_params.levy_beta : 1.5;
    $("#hho-dives").value = config.hho_params && !config.hho_params.rapid_dives ? "false" : "true";
    setBoundsForBenchmark(false);
    if ($("#custom-bounds").checked) {
      $("#lower-bound").value = config.lb;
      $("#upper-bound").value = config.ub;
    }
    $("#bounds-grid").hidden = !$("#custom-bounds").checked;
    $("#bounds-default-note").textContent = $("#custom-bounds").checked ? t("experiment.customBoundariesActive") : t("experiment.usingBenchmarkDefaults");
    $("#sim-benchmark").value = config.func_key || "sphere";
    persistConfig();
  }
  function currentBenchmark() {
    if (!state.meta) return null;
    return state.meta.benchmarks.find(function (b) { return b.key === $("#benchmark-select").value; }) || state.meta.benchmarks[0];
  }
  function setBoundsForBenchmark(force) {
    var bench = currentBenchmark();
    if (force || !$("#custom-bounds").checked) {
      $("#lower-bound").value = bench.lb;
      $("#upper-bound").value = bench.ub;
    }
    $("#benchmark-hint").textContent = t("experiment.benchmarkHint",
      { modality: benchText(bench, "modality"), lb: bench.lb, ub: bench.ub });
    renderBenchmarkFeature(bench);
  }
  function updateBudget() {
    var n = Number($("#population-input").value) || 30;
    var it = Number($("#iterations-input").value) || 200;
    var runs = Number($("#runs-input").value) || 30;
    var mode = $("#budget-select").value;
    var budget = mode === "fe" ? t("experiment.budgetEvaluations", { pop: number.format(n), iter: number.format(it), count: number.format(n * (it + 1)) })
      : t("experiment.budgetIterations", { count: number.format(it) });
    $("#budget-summary").textContent = t("experiment.budgetSummary", { budget: budget });
    $("#budget-explainer").textContent = t(mode === "fe" ? "experiment.budgetExplainerFe" : "experiment.budgetExplainerIter");
    var total = n * (it + 1) * runs * 2;
    // The tag sits above the run-level table, so once a study is displayed it
    // must read that study's run count — never the form's current value.
    if (!state.result) $("#run-count-tag").textContent = t("common.pairedRuns", { runs: runs });
    if (runs > 10) $("#budget-explainer").textContent += t("experiment.estimatedWork", { total: number.format(total) });
  }

  // P2-7: one place that updates the study status everywhere it is shown,
  // including the compact status caption in the ≤880px icon rail.
  function setStudyStatus(key, params) {
    state.studyStatusKey = key;
    state.studyStatusParams = params || null;
    var text = t(key, params);
    $("#sidebar-study-status").textContent = text;
    var rail = $("#rail-study-status");
    if (rail) rail.textContent = text;
  }
  function setRailExpanded(open) {
    var expanded = Boolean(open);
    document.body.classList.toggle("rail-expanded", expanded);
    var toggle = $("#rail-toggle");
    if (toggle) {
      toggle.setAttribute("aria-expanded", expanded ? "true" : "false");
      toggle.setAttribute("aria-label", t(expanded ? "nav.collapseNavigation" : "nav.expandNavigation"));
      toggle.setAttribute("title", t(expanded ? "nav.collapseNavigation" : "nav.expandNavigation"));
    }
  }
  var TITLE_KEYS = { overview: "nav.overview", workbench: "nav.experimentLab",
    simulation: "nav.liveSimulation", benchmarks: "nav.benchmarks",
    insights: "nav.resultsInsights", methods: "nav.methods", reports: "nav.reports" };
  function updateDocumentTitle() {
    var view = state.view || "overview";
    var navLabel = $('.nav-link[data-view="' + view + '"] span:not(.nav-icon)');
    var label = navLabel ? navLabel.textContent.trim() : "";
    if (!label && TITLE_KEYS[view] && state.pack) label = t(TITLE_KEYS[view]);
    document.title = (label ? label + " · " : "") + "NIC Lab · SSA vs HHO";
  }
  function setView(name, options) {
    state.view = name;
    updateDocumentTitle();
    var view = $("#view-" + name);
    if (!view) return;
    var previousView = $(".view.is-visible");
    var drawerWasOpen = document.body.classList.contains("drawer-open");
    var targetPath = ROUTES[name] || ROUTES.overview;
    var currentPath = window.location.pathname.replace(/\/+$/, "") || "/";
    if ((!options || options.push !== false) && previousView !== view && currentPath !== targetPath) history.pushState({ view: name }, "", targetPath);
    $$(".view").forEach(function (item) {
      var active = item === view;
      item.classList.toggle("is-visible", active);
      item.hidden = !active;
    });
    $$(".nav-link").forEach(function (item) {
      var active = item.dataset.view === name;
      item.classList.toggle("is-active", active);
      if (active) item.setAttribute("aria-current", "page"); else item.removeAttribute("aria-current");
    });
    var activeNav = $('.nav-link[data-view="' + name + '"]');
    $("#current-section").textContent = activeNav ? activeNav.querySelector("span:not(.nav-icon)").textContent : name;
    setDrawerOpen(false);
    setRailExpanded(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (previousView && previousView.id === "view-benchmarks" && name !== "benchmarks") disposeLandscape3D();
    if (previousView && previousView.id === "view-simulation" && name !== "simulation") disposeSim3D();
    if (name === "benchmarks") {
      /* P2-LAZY: persisted 3D preference loads the stack on entry. */
      if (getLandscapeMode() === "3d" && landscapeSupported()) ensureLandscape3D(false);
      renderBenchmarkFeature(currentBenchmark());
    }
    if (name === "simulation" && getSimMode() === "3d" && sim3dSupported()) {
      /* P2-LAZY: persisted 3D preference loads the stack on entry,
         even before the first snapshot arrives. */
      ensureSim3D(false);
    }
    if (name === "insights" && state.result) renderChart(state.result.curves);
    /* PDF SPEED B: opening Reports silently warms the server PDF cache
       for the current lang/author/institution, so Download hits cache. */
    if (name === "reports") warmReportPdf();
    if ((!options || options.focus !== false) && previousView !== view) $("#main").focus({ preventScroll: true });
    if (name === "simulation" && state.snapshot) {
      if (state.snapshot.benchmark !== $("#sim-benchmark").value) startSimulation();
      else drawSimulation();
    }
  }
  function syncRoute(initial) {
    var path = window.location.pathname.replace(/\/+$/, "") || "/overview";
    if (initial && path === "/") {
      history.replaceState({ view: "overview" }, "", ROUTES.overview);
      path = ROUTES.overview;
    }
    setView(VIEW_BY_ROUTE[path] || "overview", { push: false, focus: !initial });
  }
  function setDrawerOpen(open) {
    var isOpen = Boolean(open);
    var isMobile = window.matchMedia("(max-width: 680px)").matches;
    document.body.classList.toggle("drawer-open", isOpen);
    $("#sidebar").inert = isMobile && !isOpen;
    $("#menu-button").setAttribute("aria-expanded", isOpen ? "true" : "false");
    $("#menu-button").setAttribute("aria-label", t(isOpen ? "nav.closeNavigation" : "nav.openNavigation"));
  }
  function wireNavigation() {
    $$(".nav-link").forEach(function (button) { button.addEventListener("click", function () { setView(button.dataset.view); }); });
    $$("[data-go]").forEach(function (button) { button.addEventListener("click", function () { setView(button.dataset.go); }); });
    $$("[data-view].brand").forEach(function (button) { button.addEventListener("click", function (event) { event.preventDefault(); setView(button.dataset.view); }); });
    $("#menu-button").addEventListener("click", function () {
      var open = !document.body.classList.contains("drawer-open");
      setDrawerOpen(open);
      if (open) $(".nav-link.is-active").focus();
    });
    $("#rail-toggle").addEventListener("click", function () {
      setRailExpanded(!document.body.classList.contains("rail-expanded"));
    });
    $("#mobile-scrim").addEventListener("click", function () { setDrawerOpen(false); setRailExpanded(false); $("#menu-button").focus(); });
    document.addEventListener("keydown", function (event) {
      var drawerOpen = document.body.classList.contains("drawer-open");
      var railOpen = document.body.classList.contains("rail-expanded");
      if (!drawerOpen && !railOpen) return;
      if (event.key === "Escape") {
        event.preventDefault();
        setDrawerOpen(false);
        setRailExpanded(false);
        $("#menu-button").focus();
        return;
      }
      if (!drawerOpen) return;
      if (event.key === "Tab") {
        var sidebar = $("#sidebar");
        var focusable = $$("a[href], button:not([disabled]), [tabindex]:not([tabindex='-1'])", sidebar).filter(function (item) { return !item.hidden; });
        if (!focusable.length) { event.preventDefault(); return; }
        var first = focusable[0];
        var last = focusable[focusable.length - 1];
        if (event.shiftKey && (document.activeElement === first || !sidebar.contains(document.activeElement))) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && (document.activeElement === last || !sidebar.contains(document.activeElement))) {
          event.preventDefault();
          first.focus();
        }
      }
    });
    window.addEventListener("resize", function () {
      if (!window.matchMedia("(max-width: 680px)").matches) setDrawerOpen(false);
      else setDrawerOpen(document.body.classList.contains("drawer-open"));
      if (!window.matchMedia("(max-width: 880px)").matches) setRailExpanded(false);
    });
    $("#top-run-button").addEventListener("click", function () { setView("workbench"); });
    $("#experiment-form").addEventListener("input", persistConfig);
    $("#experiment-form").addEventListener("change", function (event) {
      if (event.target.id === "benchmark-select") {
        // P1-3a: never discard custom bounds on a benchmark change. Only
        // refresh the bounds display from the new benchmark's defaults when
        // custom bounds are OFF; when ON, the user's bounds stay as typed.
        if (!$("#custom-bounds").checked) setBoundsForBenchmark(true);
        $("#sim-benchmark").value = event.target.value;
      }
      if (event.target.id === "custom-bounds") {
        $("#bounds-grid").hidden = !event.target.checked;
        $("#bounds-default-note").textContent = event.target.checked ? t("experiment.customBoundariesActive") : t("experiment.usingBenchmarkDefaults");
      }
      persistConfig();
    });
    $("#experiment-form").addEventListener("submit", onRun);
    $("#sim-start").addEventListener("click", startSimulation);
    $("#sim-step").addEventListener("click", stepSimulation);
    $("#sim-play").addEventListener("click", toggleSimulation);
    $("#sim-reset").addEventListener("click", resetSimulation);
    $("#sim-benchmark").addEventListener("change", function () {
      $("#benchmark-select").value = $("#sim-benchmark").value;
      // P1-3a: same guard as the workbench benchmark select — keep the
      // user's custom bounds when the toggle is ON.
      if (!$("#custom-bounds").checked) setBoundsForBenchmark(true);
      persistConfig();
      if (state.snapshot) startSimulation();
    });
    $("#sim-algorithm").addEventListener("change", function () { if (state.snapshot) startSimulation(); });
    $("#report-download").addEventListener("click", downloadReport);
    /* PDF SPEED B: author/institution edits change the cache key; warm
       the new variant on blur/change so Download stays a cache hit. */
    ["#report-author", "#report-institution"].forEach(function (selector) {
      var field = $(selector);
      if (!field) return;
      field.addEventListener("blur", warmReportPdf);
      field.addEventListener("change", warmReportPdf);
    });
    $("#report-csv").addEventListener("click", downloadCsv);
    $("#insight-csv").addEventListener("click", downloadCsv);
    window.addEventListener("popstate", function () { syncRoute(false); });
    window.addEventListener("storage", function (event) {
      if (event.key !== "nic-lab-job" && event.key !== "nic-lab-active-job") return;
      if (jobStorageSyncTimer !== null) clearTimeout(jobStorageSyncTimer);
      jobStorageSyncTimer = setTimeout(function () {
        jobStorageSyncTimer = null;
        var sharedActive = localStorage.getItem("nic-lab-active-job");
        var sharedCompleted = localStorage.getItem("nic-lab-job");
        if (sharedActive === state.activeJobId && sharedCompleted === state.jobId) return;
        state.jobEpoch++;
        state.activeJobId = null;
        state.jobRestoreBusy = false;
        restoreLastJob();
      }, 60);
    });
  }

  function renderBenchmarks() {
    var select = $("#benchmark-select");
    var simSelect = $("#sim-benchmark");
    select.innerHTML = "";
    simSelect.innerHTML = "";
    state.meta.benchmarks.forEach(function (bench) {
      var a = document.createElement("option");
      a.value = bench.key; a.textContent = bench.name;
      select.appendChild(a);
      var b = document.createElement("option");
      b.value = bench.key; b.textContent = bench.name;
      simSelect.appendChild(b);
    });
    var grid = $("#benchmark-grid");
    grid.innerHTML = "";
    state.meta.benchmarks.forEach(function (bench) {
      var card = document.createElement("button");
      card.type = "button";
      card.className = "benchmark-card";
      card.dataset.benchmark = bench.key;
      card.innerHTML = '<div class="landscape3d-host" hidden></div><canvas aria-hidden="true"></canvas><div class="benchmark-card-copy"><span>' + escapeHtml(benchText(bench, "modalityShort")) + '</span><h3>' + escapeHtml(bench.name) + '</h3><p>' + escapeHtml(benchText(bench, "description")) + '</p><code class="benchmark-formula">' + escapeHtml(bench.formula) + '</code><span class="benchmark-hint">' + escapeHtml(t("benchmarks.selectToInspect")) + '</span></div>';
      card.addEventListener("click", function () {
        var restartSimulation = Boolean(state.snapshot && state.snapshot.benchmark !== bench.key);
        $("#benchmark-select").value = bench.key;
        $("#sim-benchmark").value = bench.key;
        setBoundsForBenchmark(true);
        persistConfig();
        if (restartSimulation) startSimulation();
      });
      grid.appendChild(card);
    });
    renderBenchmarkCanvases();
  }
  function renderBenchmarkFeature(bench) {
    if (!bench) return;
    $("#benchmark-feature-title").textContent = bench.name;
    $("#benchmark-feature-description").textContent = benchText(bench, "description");
    $("#benchmark-feature-formula").textContent = bench.formula;
    $("#benchmark-feature-bounds").textContent = "[" + bench.lb + ", " + bench.ub + "]";
    $("#benchmark-feature-modality").textContent = benchText(bench, "modalityShort");
    $("#benchmark-feature-optimum").textContent = "(" + bench.optimum + ", …, " + bench.optimum + ")";
    renderLandscapeSurface("feature", $("#benchmark-feature-3d"), $("#benchmark-feature-canvas"), bench.key, bench.lb, bench.ub, 100);
    renderBenchmarkCanvases();
  }
  function objective(key, x, y) {
    if (key === "rastrigin") return 20 + x*x - 10*Math.cos(2*Math.PI*x) + y*y - 10*Math.cos(2*Math.PI*y);
    if (key === "rosenbrock") return 100*Math.pow(y-x*x,2) + Math.pow(1-x,2);
    if (key === "ackley") return -20*Math.exp(-.2*Math.sqrt((x*x+y*y)/2)) - Math.exp((Math.cos(2*Math.PI*x)+Math.cos(2*Math.PI*y))/2) + 20 + Math.E;
    return x*x + y*y;
  }
  var terrainCache = new Map();
  var surfaceLut = (function () {
    var colors = new Uint8Array(256 * 3), lime = [201,244,90], purple = [182,122,232], navy = [25,29,53];
    for (var i = 0; i < 256; i++) {
      var t = i / 255, left = t < .52 ? lime : purple, right = t < .52 ? purple : navy;
      var part = t < .52 ? t / .52 : (t - .52) / .48;
      for (var channel = 0; channel < 3; channel++) colors[i * 3 + channel] = Math.round(left[channel] + (right[channel] - left[channel]) * part);
    }
    return colors;
  })();
  function terrainBackground(key, low, high, width, height) {
    var cacheKey = [key, low, high, width, height].join(":");
    if (terrainCache.has(cacheKey)) return terrainCache.get(cacheKey);
    var scale = .78, layer = document.createElement("canvas");
    layer.width = Math.max(120, Math.round(width * scale));
    layer.height = Math.max(90, Math.round(height * scale));
    var layerWidth = layer.width, layerHeight = layer.height, context = layer.getContext("2d");
    var image = context.createImageData(layerWidth, layerHeight), values = new Float32Array(layerWidth * layerHeight), max = 0;
    for (var py = 0; py < layerHeight; py++) for (var px = 0; px < layerWidth; px++) {
      var x = low + (px / Math.max(1, layerWidth - 1)) * (high - low);
      var y = high - (py / Math.max(1, layerHeight - 1)) * (high - low);
      var value = Math.log1p(Math.max(0, objective(key, x, y))), index = py * layerWidth + px;
      values[index] = value;
      if (value > max) max = value;
    }
    for (var p = 0; p < values.length; p++) {
      var colorIndex = Math.min(255, Math.round(values[p] / (max || 1) * 255)), rgb = colorIndex * 3, pixel = p * 4;
      image.data[pixel] = surfaceLut[rgb]; image.data[pixel + 1] = surfaceLut[rgb + 1];
      image.data[pixel + 2] = surfaceLut[rgb + 2]; image.data[pixel + 3] = 255;
    }
    context.putImageData(image, 0, 0);
    context.strokeStyle = "rgba(255,255,255,.09)"; context.lineWidth = 1;
    for (var g = 1; g < 5; g++) {
      context.beginPath(); context.moveTo(layerWidth * g / 5, 0); context.lineTo(layerWidth * g / 5, layerHeight); context.stroke();
      context.beginPath(); context.moveTo(0, layerHeight * g / 5); context.lineTo(layerWidth, layerHeight * g / 5); context.stroke();
    }
    terrainCache.set(cacheKey, layer);
    if (terrainCache.size > 18) terrainCache.delete(terrainCache.keys().next().value);
    return layer;
  }
  // P2-1: `trails` is an array of older position arrays (oldest first); each
  // is drawn faintly behind the current markers so movement stays visible
  // even once the population has converged into a tight cluster.
  function drawLandscape(canvas, key, low, high, points, best, trails) {
    if (!canvas || !canvas.getBoundingClientRect().width) return;
    var rect = canvas.getBoundingClientRect();
    var ratio = Math.min(window.devicePixelRatio || 1, 1.5);
    var width = Math.max(150, Math.floor(rect.width * ratio));
    var height = Math.max(110, Math.floor(rect.height * ratio));
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    var ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, width, height);
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(terrainBackground(key, low, high, width, height), 0, 0, width, height);
    (trails||[]).forEach(function(trail, ti){
      var alpha = 0.05 + 0.20 * (ti + 1) / Math.max(1, trails.length);
      trail.forEach(function(point){
        var xx=(point[0]-low)/(high-low)*width, yy=(high-point[1])/(high-low)*height;
        if(xx<0||xx>width||yy<0||yy>height)return;
        ctx.beginPath();ctx.arc(xx,yy,Math.max(2,2.5*ratio),0,Math.PI*2);ctx.fillStyle="rgba(255,254,250,"+alpha.toFixed(2)+")";ctx.fill();
      });
    });
    (points||[]).forEach(function(point){
      var xx=(point[0]-low)/(high-low)*width, yy=(high-point[1])/(high-low)*height;
      if(xx<0||xx>width||yy<0||yy>height)return;
      ctx.beginPath();ctx.arc(xx,yy,Math.max(3,4*ratio),0,Math.PI*2);ctx.fillStyle=state.snapshot&&state.snapshot.algorithm==="HHO"?"#f2a16e":"#70c6c6";ctx.fill();ctx.strokeStyle="rgba(13,16,36,.8)";ctx.lineWidth=1.2*ratio;ctx.stroke();
    });
    if(best&&best.length>1){
      var bx=(best[0]-low)/(high-low)*width, by=(high-best[1])/(high-low)*height;
      ctx.beginPath();ctx.arc(bx,by,Math.max(5,7*ratio),0,Math.PI*2);ctx.fillStyle="#fffefa";ctx.fill();ctx.lineWidth=2*ratio;ctx.strokeStyle="#6d3b9c";ctx.stroke();
      ctx.beginPath();ctx.arc(bx,by,Math.max(9,11*ratio),0,Math.PI*2);ctx.strokeStyle="rgba(255,254,250,.65)";ctx.lineWidth=1*ratio;ctx.stroke();
    }
  }
  function renderBenchmarkCanvases() {
    if (!state.meta) return;
    $$(".benchmark-card").forEach(function(card){
      var bench=state.meta.benchmarks.find(function(b){return b.key===card.dataset.benchmark;});
      if(!bench)return;
      card.classList.toggle("is-selected",bench.key===$("#benchmark-select").value);
      renderLandscapeSurface(bench.key, $(".landscape3d-host",card), $("canvas",card), bench.key, bench.lb, bench.ub, 60);
    });
  }
  function drawHero() {
    var bench = state.meta.benchmarks.find(function(b){return b.key==="rastrigin";});
    drawLandscape($("#hero-landscape"),"rastrigin",-5.12,5.12,[[-2.2,1.5],[-1.3,-1],[-.1,2.2],[1.4,-.6],[2.7,1]], [0,0]);
  }
  /* 3D Phase 1b: the hero canvas stays 2D on purpose — it is a decorative
     illustration, not a benchmark landscape, and the task scope is the
     Benchmarks page only. */
  function landscapeSupported() {
    if (landscape3dFailed) return false;
    /* P2-LAZY: before the stack loads, "supported" means WebGL exists
       (cheap probe) so the 3D button stays enabled; once loaded, the
       module's own check is authoritative. */
    if (window.Landscape3D && window.Landscape3D.isSupported) {
      return Boolean(window.Landscape3D.isSupported());
    }
    return webglAvailable();
  }
  function getLandscapeMode() {
    var saved = null;
    try { saved = localStorage.getItem(LANDSCAPE_MODE_KEY); } catch (err) { saved = null; }
    return saved === "3d" ? "3d" : "2d";
  }
  function applyLandscapeModeUI() {
    var mode = getLandscapeMode();
    var supported = landscapeSupported();
    var btn2d = $("#landscape-2d-btn"), btn3d = $("#landscape-3d-btn");
    if (btn2d) btn2d.setAttribute("aria-pressed", mode === "2d" ? "true" : "false");
    if (btn3d) {
      btn3d.setAttribute("aria-pressed", mode === "3d" ? "true" : "false");
      btn3d.disabled = !supported || landscape3dLoading;
      btn3d.textContent = landscape3dLoading ? "3D…" : "3D";
      btn3d.setAttribute("aria-busy", landscape3dLoading ? "true" : "false");
      btn3d.title = supported ? "" : t("benchmarks.needWebglTitle");
    }
    var note = $("#benchmark-section-note");
    if (note) note.textContent = mode === "3d" && supported && window.Landscape3D
      ? t("benchmarks.sectionNote3d")
      : t("benchmarks.sectionNote2d");
    var webglNote = $("#landscape-webgl-note");
    if (webglNote) {
      if (landscape3dLoadFailed) {
        webglNote.hidden = false;
        webglNote.textContent = t("benchmarks.loadFailedNote");
      } else {
        webglNote.hidden = supported;
        webglNote.textContent = t("benchmarks.needWebglNote");
      }
    }
    var show3d = mode === "3d" && supported && Boolean(window.Landscape3D);
    var axisX = $("#feature-axis-x"), axisY = $("#feature-axis-y"), hint3d = $("#feature-3d-hint");
    if (axisX) axisX.hidden = show3d;
    if (axisY) axisY.hidden = show3d;
    if (hint3d) hint3d.hidden = !show3d;
  }
  function setLandscapeMode(mode) {
    if (mode !== "2d" && mode !== "3d") return;
    if (mode === "3d" && !landscapeSupported()) { notify(t("benchmarks.notifyNeedWebgl"), true); return; }
    try { localStorage.setItem(LANDSCAPE_MODE_KEY, mode); } catch (err) { /* private mode: keep the session-only choice */ }
    if (mode === "2d") disposeLandscape3D();
    applyLandscapeModeUI();
    announce(t(mode === "3d" ? "benchmarks.announce3dOn" : "benchmarks.announce2dOn"));
    /* P2-LAZY: first 3D toggle fetches the stack (explicit click, so
       it also retries after an earlier load failure); the success
       handler re-renders. Until then the 2D surfaces stay up. */
    if (mode === "3d" && !window.Landscape3D) ensureLandscape3D(true);
    if ($("#view-benchmarks").classList.contains("is-visible")) renderBenchmarkFeature(currentBenchmark());
  }
  function wireLandscapeToggle() {
    var btn2d = $("#landscape-2d-btn"), btn3d = $("#landscape-3d-btn");
    if (btn2d) btn2d.addEventListener("click", function () { setLandscapeMode("2d"); });
    if (btn3d) btn3d.addEventListener("click", function () { setLandscapeMode("3d"); });
  }
  /* Render one landscape surface, 2D or 3D. `id` is the handle key
     ("feature" or a benchmark key); `grid` is the surface resolution
     (100 feature, 60 cards). In 3D mode an existing handle for the same
     benchmark/bounds is resized (cheap — the module's ResizeObserver
     already watches the host); otherwise it is updated or created. A
     null create() falls back to 2D for the rest of the session. */
  function renderLandscapeSurface(id, host, canvas, key, low, high, grid) {
    var record = landscape3dHandles.get(id);
    var want3d = getLandscapeMode() === "3d" && landscapeSupported()
      && Boolean(window.Landscape3D)
      && $("#view-benchmarks").classList.contains("is-visible");
    /* P2-LAZY: persisted 3D preference but stack not fetched yet —
       start the load and paint 2D meanwhile; the load handler
       re-renders in 3D. A failed load is not auto-retried here. */
    if (!want3d && getLandscapeMode() === "3d" && landscapeSupported()
        && !window.Landscape3D
        && $("#view-benchmarks").classList.contains("is-visible")) {
      ensureLandscape3D(false);
    }
    if (!want3d) {
      if (record) { record.handle.dispose(); landscape3dHandles.delete(id); }
      if (host) host.hidden = true;
      if (canvas) { canvas.hidden = false; drawLandscape(canvas, key, low, high); }
      return;
    }
    if (record && record.key === key && record.low === low && record.high === high && record.grid === grid) {
      record.handle.resize();
    } else if (record) {
      record.handle.update({ key: key, low: low, high: high, grid: grid });
      record.key = key; record.low = low; record.high = high; record.grid = grid;
    } else {
      var handle = window.Landscape3D.create(host, { key: key, low: low, high: high, grid: grid });
      if (!handle) {
        landscape3dFailed = true;
        applyLandscapeModeUI();
        if (host) host.hidden = true;
        if (canvas) { canvas.hidden = false; drawLandscape(canvas, key, low, high); }
        return;
      }
      landscape3dHandles.set(id, { handle: handle, key: key, low: low, high: high, grid: grid });
    }
    if (host) host.hidden = false;
    if (canvas) canvas.hidden = true;
  }
  function disposeLandscape3D() {
    landscape3dHandles.forEach(function (record) { try { record.handle.dispose(); } catch (err) { /* already gone */ } });
    landscape3dHandles.clear();
  }
  /* 3D Phase 2b: simulation view mode. The dimension is read from the
     frame payload itself (Phase 2a): positions3d present -> d=3,
     fitness present without positions3d -> d=2, neither -> d>3 (no 3D).
     Reading it from the payload — not from the form config — keeps a
     restored simulation honest even if the form has since changed. */
  function simDim(snapshot) {
    if (!snapshot) return 0;
    if (snapshot.positions3d && snapshot.positions3d.length) return 3;
    if (snapshot.fitness && snapshot.fitness.length) return 2;
    return 0;
  }
  function sim3dSupported() {
    if (sim3dFailed) return false;
    /* P2-LAZY: see landscapeSupported — probe WebGL before load. */
    if (window.Sim3D && window.Sim3D.isSupported) {
      return Boolean(window.Sim3D.isSupported());
    }
    return webglAvailable();
  }
  function getSimMode() {
    var saved = null;
    try { saved = localStorage.getItem(SIM3D_MODE_KEY); } catch (err) { saved = null; }
    return saved === "3d" ? "3d" : "2d";
  }
  function sim3dAvailable() {
    var dim = simDim(state.snapshot);
    return sim3dSupported() && (dim === 2 || dim === 3);
  }
  function wantSim3d() {
    /* Never build a WebGL renderer for a hidden view: restoreLastSimulation
       runs on every page load (even /overview), and a 3D render into the
       hidden simulation stage would leave a live canvas behind. This
       mirrors renderLandscapeSurface's is-visible guard. */
    return getSimMode() === "3d" && sim3dAvailable() && Boolean(window.Sim3D)
      && $("#view-simulation").classList.contains("is-visible");
  }
  function applySimModeUI() {
    var mode = getSimMode();
    var supported = sim3dSupported();
    var dim = simDim(state.snapshot);
    var btn2d = $("#sim-2d-btn"), btn3d = $("#sim-3d-btn");
    if (btn2d) btn2d.setAttribute("aria-pressed", mode === "2d" ? "true" : "false");
    if (btn3d) {
      btn3d.setAttribute("aria-pressed", mode === "3d" ? "true" : "false");
      /* No snapshot yet: allow choosing 3D — the first 3D-capable frame
         enables it, and a d>3 frame falls back to 2D with a note. */
      btn3d.disabled = !supported || sim3dLoading || (state.snapshot && dim !== 2 && dim !== 3);
      btn3d.textContent = sim3dLoading ? "3D…" : "3D";
      btn3d.setAttribute("aria-busy", sim3dLoading ? "true" : "false");
      btn3d.title = !supported ? t("simulation.needWebglTitle")
        : (state.snapshot && dim !== 2 && dim !== 3) ? t("simulation.availableTitle")
        : "";
    }
    var note = $("#sim-view-note");
    if (note) {
      if (!supported) {
        note.hidden = false;
        note.textContent = t("simulation.needWebglNote");
      } else if (sim3dLoadFailed) {
        note.hidden = false;
        note.textContent = t("simulation.loadFailedNote");
      } else if (state.snapshot && dim !== 2 && dim !== 3) {
        var cfgDim = state.config && Number.isFinite(Number(state.config.dim)) ? Number(state.config.dim) : null;
        note.hidden = false;
        note.textContent = cfgDim ? t("simulation.availableDimNote", { dim: cfgDim })
          : t("simulation.availableMoreNote");
      } else if (mode === "3d" && window.Sim3D) {
        note.hidden = false;
        note.textContent = t(dim === 3 ? "simulation.note3dDim3" : "simulation.note3dDim2");
      } else {
        note.hidden = true;
        note.textContent = "";
      }
    }
    var explain = $("#sim-explain p");
    if (explain) {
      if (mode === "3d" && dim === 3) explain.textContent = t("simulation.explainDim3");
      else if (mode === "3d" && dim === 2) explain.textContent = t("simulation.explainDim2");
      else explain.textContent = t("simulation.explainDefault");
    }
    syncResetViewButton();
  }
  function setSimMode(mode) {
    if (mode !== "2d" && mode !== "3d") return;
    if (mode === "3d" && !sim3dSupported()) { notify(t("simulation.notifyNeedWebgl"), true); return; }
    if (mode === "3d" && state.snapshot && simDim(state.snapshot) !== 2 && simDim(state.snapshot) !== 3) {
      notify(t("simulation.notifyAvailable"), true); return;
    }
    try { localStorage.setItem(SIM3D_MODE_KEY, mode); } catch (err) { /* private mode: keep the session-only choice */ }
    if (mode === "2d") disposeSim3D();
    applySimModeUI();
    announce(t(mode === "3d" ? "simulation.announce3dOn" : "simulation.announce2dOn"));
    /* P2-LAZY: first 3D toggle fetches the stack (explicit click, so
       it also retries after an earlier load failure); the success
       handler redraws. Until then the 2D canvas stays up. */
    if (mode === "3d" && !window.Sim3D) ensureSim3D(true);
    if (state.snapshot) drawSimulation();
  }
  function wireSimToggle() {
    var btn2d = $("#sim-2d-btn"), btn3d = $("#sim-3d-btn");
    if (btn2d) btn2d.addEventListener("click", function () { setSimMode("2d"); });
    if (btn3d) btn3d.addEventListener("click", function () { setSimMode("3d"); });
    /* Fix D: Reset view restores the default camera orientation. */
    var resetViewBtn = $("#sim-reset-view-btn");
    if (resetViewBtn) resetViewBtn.addEventListener("click", function () {
      resetSim3DView();
      announce(t("simulation.announceResetView"));
    });
    /* Fix P1-A: the draw loop now skips redraws when nothing changed,
       but OrbitControls damping only advances on controls.update()
       (inside setFrame). While the user orbits — plus a short damping
       tail after release — keep the frame loop drawing so the camera
       stays smooth even when playback is paused or starved. */
    var host3d = $("#simulation-3d");
    if (host3d) {
      var markInteract = function (tailMs) {
        state.sim3dInteractUntil = performance.now() + tailMs;
        if (state.snapshot) scheduleSimulationFrame();
      };
      host3d.addEventListener("pointerdown", function () { markInteract(1200); });
      host3d.addEventListener("pointermove", function (e) { if (e.buttons) markInteract(1200); });
      host3d.addEventListener("pointerup", function () { markInteract(900); });
      host3d.addEventListener("wheel", function () { markInteract(900); }, { passive: true });
      host3d.addEventListener("touchstart", function () { markInteract(1200); }, { passive: true });
      host3d.addEventListener("touchend", function () { markInteract(900); }, { passive: true });
    }
  }
  /* Fix D: restore the default 3D camera orientation. No-op without a
     live 3D handle (2D mode, or no simulation yet). */
  function resetSim3DView() {
    if (sim3dHandle && sim3dHandle.handle && sim3dHandle.handle.resetView) {
      try { sim3dHandle.handle.resetView(); } catch (err) { /* keep the current frame */ }
    }
  }
  /* Fix D: the Reset view button is only meaningful in 3D mode, and only
     clickable once a 3D view exists. Called from applySimModeUI and
     whenever the 3D handle is created or disposed. */
  function syncResetViewButton() {
    var btn = $("#sim-reset-view-btn");
    if (!btn) return;
    var dim = simDim(state.snapshot);
    var show = getSimMode() === "3d" && sim3dSupported()
      && (!state.snapshot || dim === 2 || dim === 3);
    btn.hidden = !show;
    btn.disabled = !sim3dHandle;
  }
  /* Render one simulation frame in 3D. The handle is recreated when the
     benchmark, bounds or dimension changes; otherwise the module updates
     its points in place. Returns false when no 3D view could be created
     — the caller then falls back to the 2D canvas. */
  function renderSim3D(snapshot, points) {
    var host = $("#simulation-3d"), canvas = $("#simulation-canvas");
    var dim = simDim(snapshot);
    var key = snapshot.benchmark, low = snapshot.bounds[0], high = snapshot.bounds[1];
    var rec = sim3dHandle;
    if (rec && (rec.key !== key || rec.low !== low || rec.high !== high || rec.dim !== dim)) {
      rec.handle.dispose(); sim3dHandle = null; rec = null;
    }
    if (!rec) {
      if (!host) return false;
      var handle = window.Sim3D.create(host, { key: key, low: low, high: high, dim: dim, algorithm: snapshot.algorithm });
      if (!handle) {
        sim3dFailed = true;
        applySimModeUI();
        return false;
      }
      sim3dHandle = { handle: handle, key: key, low: low, high: high, dim: dim, algorithm: snapshot.algorithm };
      rec = sim3dHandle;
    } else if (rec.algorithm !== snapshot.algorithm) {
      /* Fix D: an algorithm change keeps the same 3D handle, so a camera
         orbited to a grazing angle under the old algorithm would stay
         edge-on for the new run — restore the default orientation. */
      resetSim3DView();
      rec.algorithm = snapshot.algorithm;
    }
    syncResetViewButton();
    rec.handle.setFrame({
      positions: points,
      positions3d: dim === 3 ? points : null,
      fitness: snapshot.fitness || null,
      best_pos: snapshot.best_pos,
      best_pos3d: snapshot.best_pos3d || null,
      best_fit: snapshot.best_fit,
      algorithm: snapshot.algorithm
    }, state.simTrails);
    if (host) host.hidden = false;
    if (canvas) canvas.hidden = true;
    return true;
  }
  function disposeSim3D() {
    if (sim3dHandle) {
      try { sim3dHandle.handle.dispose(); } catch (err) { /* already gone */ }
      sim3dHandle = null;
    }
    syncResetViewButton();
    var host = $("#simulation-3d"), canvas = $("#simulation-canvas");
    if (host) host.hidden = true;
    if (canvas) canvas.hidden = false;
  }
  function renderChart(series) {
    var container=$("#convergence-chart");
    if(!series||!series.SSA||!series.HHO){container.innerHTML='<div class="chart-empty">'+escapeHtml(t("results.chartEmpty"))+'</div>';return;}
    // P2-19: render at the container's actual width instead of a fixed 720px
    // viewBox — at 390px the old fixed viewBox scaled 9px tick labels down
    // to ~4px. Font sizes below are true rendered pixels at any width.
    var width=Math.max(320,Math.round(container.clientWidth||720)),height=235,left=48,right=14,top=12,bottom=30,innerW=width-left-right,innerH=height-top-bottom;
    var all=series.SSA.median.concat(series.HHO.median).filter(function(v){return v!==null&&Number.isFinite(v);}).map(function(v){return Math.log10(Math.max(Math.abs(v),1e-16));});
    var lo=Math.min.apply(null,all),hi=Math.max.apply(null,all);if(!Number.isFinite(lo)||!Number.isFinite(hi)){lo=-16;hi=0;}if(hi-lo<.3){hi=lo+.3;}
    function X(i,n){return left+(i/(n-1))*innerW;}
    function Y(v){var y=Math.log10(Math.max(Math.abs(v||0),1e-16));return top+(hi-y)/(hi-lo)*innerH;}
    var grid="";
    for(var i=0;i<4;i++){var y=top+i*innerH/3;var exp=hi-i*(hi-lo)/3;grid+='<line x1="'+left+'" y1="'+y+'" x2="'+(width-right)+'" y2="'+y+'" stroke="#e9e6e0"/><text x="'+(left-8)+'" y="'+(y+4)+'" text-anchor="end" fill="#77736c" font-size="11">10^'+exp.toFixed(1)+'</text>';}
    var paths="";
    ["SSA","HHO"].forEach(function(name){
      var item=series[name], n=item.median.length;
      var upper=item.high.map(function(v,i){return X(i,n)+","+Y(v);}).join(" ");
      var lower=item.low.map(function(v,i){return X(n-1-i,n)+","+Y(item.low[n-1-i]);}).join(" ");
      var color=name==="SSA"?"#298a97":"#db7841";
      paths+='<polygon points="'+upper+" "+lower+'" fill="'+color+'" opacity=".12"/>';
      // P2-40: the median line is split at exact-zero stretches. A median of
      // exactly 0.0 is drawn at the 1e-16 floor, so it is rendered dashed
      // (and annotated "0") instead of looking identical to a 1e-16 / 1e-59
      // line. Medians are best-so-far, hence non-increasing: once 0, always 0.
      var segments=[], cur=null, prevPt=null, firstZeroIdx=-1;
      item.median.forEach(function(v,i){
        var pt=X(i,n)+","+Y(v), isZero=(v===0);
        if(isZero&&firstZeroIdx<0)firstZeroIdx=i;
        if(!cur||cur.zero!==isZero){cur={zero:isZero,pts:prevPt!==null?[prevPt]:[]};segments.push(cur);}
        cur.pts.push(pt);prevPt=pt;
      });
      segments.forEach(function(seg){
        if(seg.pts.length<2)return;
        paths+='<polyline points="'+seg.pts.join(" ")+'" fill="none" stroke="'+color+'" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"'+(seg.zero?' stroke-dasharray="6 3"':'')+'/>';
      });
      if(firstZeroIdx>=0){
        paths+='<text x="'+(X(firstZeroIdx,n)+4)+'" y="'+(Y(0)-6)+'" fill="'+color+'" font-size="9" font-weight="700">0</text>';
      }
      paths+='<circle cx="'+X(n-1,n)+'" cy="'+Y(item.median[n-1])+'" r="3.5" fill="'+color+'"/>';
    });
    var xlabels='<text x="'+left+'" y="'+(height-7)+'" fill="#77736c" font-size="10">0</text><text x="'+(left+innerW/2)+'" y="'+(height-7)+'" text-anchor="middle" fill="#77736c" font-size="10">' + escapeHtml(t("results.chartAxis")) + '</text><text x="'+(width-right)+'" y="'+(height-7)+'" text-anchor="end" fill="#77736c" font-size="10">'+escapeHtml(number.format(series.SSA.x[series.SSA.x.length-1]||0))+'</text>';
    container.innerHTML='<svg viewBox="0 0 '+width+' '+height+'" role="img" aria-label="'+escapeHtml(t("results.chartAria"))+'">'+grid+paths+xlabels+'</svg>';
  }
  // P2-42/43: FE counts are whole numbers — show them as integers, "—" when not finite.
  var fesFmt = function(v){var n=Number(v);return Number.isFinite(n)?number.format(Math.round(n)):"—";};
  function renderSummaryRows(rows) {
    var body=$("#summary-table");
    body.innerHTML="";
    rows.forEach(function(row){
      var tr=document.createElement("tr");
      // P2-46: an exact-zero Std is float saturation (all runs identical at
      // machine precision), not measured consistency — say so in the cell.
      var stdCell=Number(row.Std)===0?escapeHtml(t("results.allRunsIdentical")):fmt(row.Std);
      tr.innerHTML='<td><span class="table-algo '+(row.algorithm==="HHO"?"hho":"")+'"><i></i>'+escapeHtml(row.algorithm)+'</span></td>'+
        '<td>'+fmt(row.Best)+'</td><td>'+fmt(row.Median)+'</td><td>'+fmt(row.Mean)+'</td><td>'+fmt(row.Worst)+'</td><td>'+stdCell+'</td>'+
        '<td>'+fesFmt(row["Mean FEs"])+'</td><td>'+fmt(row["Mean iterations"],4)+'</td><td>'+fesFmt(row["Median FEs to 99% of improvement"])+'</td>'+
        '<td>'+fmt(row["Mean time (s)"],3)+' s</td><td>'+fmt(row["Success rate (%)"],3)+'%</td>';
      body.appendChild(tr);
    });
  }
  function renderRunRows(rows) {
    var body=$("#run-table");body.innerHTML="";
    rows.forEach(function(row){
      var tr=document.createElement("tr");
      tr.innerHTML='<td>'+escapeHtml(row.run)+'</td><td>'+escapeHtml(row.seed)+'</td><td><span class="table-algo '+(row.algorithm==="HHO"?"hho":"")+'"><i></i>'+escapeHtml(row.algorithm)+'</span></td><td>'+fmt(row.initial_best)+'</td><td>'+fmt(row.final_best)+'</td><td>'+number.format(row.fes)+'</td><td>'+fmt(row.time_s,3)+' s</td>';
      body.appendChild(tr);
    });
  }
  function renderResult(result) {
    state.result=result;
    var cfg=result.config;
    var overall=result.verdict["Overall (weighted: fitness ×2)"]||"Tie";
    $("#insights-empty").hidden=true;
    $("#insights-results").hidden=false;
    $("#insights-status").textContent=t("results.statusReady");
    $("#result-context-title").textContent=t("results.contextTitle",{benchmark:cfg.benchmark,dim:cfg.dim});
    $("#result-context-copy").textContent=cfg.budget_mode==="fe"
      ?t("results.contextCopyFe",{runs:cfg.runs,pop:cfg.pop_size,seed:cfg.seed,budget:number.format(cfg.fe_budget)})
      :t("results.contextCopyIter",{runs:cfg.runs,pop:cfg.pop_size,seed:cfg.seed});
    var meanWinner="Tie", ssaMean, hhoMean;
    result.summary.forEach(function(row){if(row.algorithm==="SSA")ssaMean=row.Mean;if(row.algorithm==="HHO")hhoMean=row.Mean;});
    if(ssaMean<hhoMean)meanWinner="SSA";else if(hhoMean<ssaMean)meanWinner="HHO";
    var success=Math.max.apply(null,result.summary.map(function(row){return Number(row["Success rate (%)"]||0);}));
    var fitnessSig=result.verdict["Better fitness"]==="SSA"||result.verdict["Better fitness"]==="HHO";
    var overallUndetermined=overall==="Not determined";
    var overallNote=overallUndetermined?t(result.wilcoxon.n_pairs<6?"results.overallNoteTooFew":"results.overallNoteNoWinner")
      :t("results.overallScoreNote",{ssa:result.score.SSA,hho:result.score.HHO});
    var kpis=[
      [t("results.kpiOverallScore"),displayValue(overall),overallNote,"kpi-dark"],
      [t("results.kpiLowerMeanFitness"),displayValue(meanWinner),meanWinner==="Tie"?t("results.similarMeans"):t(fitnessSig?"results.hasLowerMean":"results.hasLowerMeanNotSig",{winner:meanWinner}),""],
      [t("results.kpiPairedRuns"),number.format(cfg.runs),t(cfg.runs<6?"results.tooFewWilcoxon":cfg.runs<30?"results.previewDepth":"results.recommendedDepth"),""],
      [t("results.kpiBestSuccessRate"),fmt(success,3)+"%",t("results.errorTol",{tol:fmt(cfg.success_tol,2)}),""]];
    $("#results-kpis").innerHTML=kpis.map(function(item){return '<div class="kpi-card '+item[3]+'"><span>'+escapeHtml(item[0])+'</span><strong>'+escapeHtml(item[1])+'</strong><small>'+escapeHtml(item[2])+'</small></div>';}).join("");
    renderChart(result.curves);
    $("#chart-budget-caption").textContent=cfg.budget_mode==="fe"?t("results.chartBudgetFe",{budget:number.format(cfg.fe_budget)}):t("results.equalIterations");
    var win=overall==="SSA"||overall==="HHO"?overall:displayValue("Not determined");
    $("#verdict-lead").innerHTML='<span>'+escapeHtml(t(overallUndetermined?"results.overallVerdict":"results.weightedOutcome"))+'</span><strong>'+escapeHtml(win)+'</strong>';
    var v=result.verdict;
    // P2-42: show the median FEs-to-99% numbers the verdict is decided on,
    // so the reader can check why the row was awarded.
    var fes99={};
    result.summary.forEach(function(row){fes99[row.algorithm]=row["Median FEs to 99% of improvement"];});
    var entries=[
      [t("results.verdictPairedFitness"),displayValue(v["Better fitness"])],
      [t("results.verdictFaster99",{ssa:fesFmt(fes99.SSA),hho:fesFmt(fes99.HHO)}),displayValue(v["Fewer FEs to 99% of improvement"])],
      [t("results.verdictMoreConsistent"),displayValue(v["More consistent (lower std)"])],
      [t("results.verdictLessTime"),displayValue(v["Less execution time"])]
    ];
    $("#verdict-list").innerHTML=entries.map(function(entry){return '<div class="verdict-row"><span>'+escapeHtml(entry[0])+'</span><strong>'+escapeHtml(entry[1])+'</strong></div>';}).join("");
    var wx=result.wilcoxon;
    var wxNote=t("results.wilcoxonNote",{interpretation:serverText(wx.interpretation),alpha:wx.alpha,pairs:wx.n_pairs});
    // DEMO F3: effect size next to the p-value (rank-biserial from the
    // Wilcoxon statistic W: r = 1 - 4W/(n(n+1)), n = effective pairs).
    var wxN=Number(wx.n_effective), wxW=Number(wx.statistic);
    if(Number.isFinite(wxW)&&wxN>=2){
      var byRun={};
      result.rows.forEach(function(row){(byRun[row.run]=byRun[row.run]||{})[row.algorithm]=row.final_best;});
      var ssaWins=0,hhoWins=0,pairCount=0;
      Object.keys(byRun).forEach(function(run){
        var pair=byRun[run];
        if(pair.SSA===undefined||pair.HHO===undefined)return;
        pairCount++;
        if(pair.SSA<pair.HHO)ssaWins++;else if(pair.HHO<pair.SSA)hhoWins++;
      });
      var rankBiserial=Math.max(0,Math.min(1,1-(4*wxW)/(wxN*(wxN+1))));
      wxNote+=" "+t("results.effectSize",{r:rankBiserial.toFixed(2),ssaWins:ssaWins,hhoWins:hhoWins,
        pairs:pairCount,diff:fmt(wx["median_diff (SSA-HHO)"])});
    }
    $("#wilcoxon-note").textContent=wxNote;
    renderSummaryRows(result.summary);
    renderRunRows(result.rows);
    $("#run-count-tag").textContent = t("common.pairedRuns", { runs: cfg.runs });
    $("#overview-result-empty").hidden=true;
    $("#overview-result").hidden=false;
    $("#overview-run-status").classList.add("has-run");
    $("#overview-run-status").innerHTML="<i></i> "+escapeHtml(t("overview.latestStudyComplete"));
    $("#overview-result").innerHTML='<div class="overview-result-row"><div class="overview-mini"><span>'+escapeHtml(t("overview.overallOutcome"))+'</span><strong>'+escapeHtml(displayValue(overall))+'</strong></div><div class="overview-mini"><span>'+escapeHtml(t("overview.benchmarkLabel"))+'</span><strong>'+escapeHtml(cfg.benchmark)+'</strong></div><div class="overview-mini"><span>'+escapeHtml(t("overview.pairedRunsLabel"))+'</span><strong>'+number.format(cfg.runs)+'</strong></div></div>';
    setStudyStatus("overview.studyCompleteBenchmark", { benchmark: cfg.benchmark });
    $("#sidebar-study-count").textContent=number.format(cfg.runs);
    $("#report-download").disabled=false;
    $("#report-csv").disabled=false;
    $("#insight-csv").disabled=false;
    $("#report-help").textContent=t("reports.helpCurrent",{benchmark:cfg.benchmark});
    localStorage.setItem("nic-lab-job",state.jobId||"");
    if(localStorage.getItem("nic-lab-active-job")===state.jobId)localStorage.removeItem("nic-lab-active-job");
  }

  async function onRun(event) {
    event.preventDefault();
    var sharedActiveJob=localStorage.getItem("nic-lab-active-job");
    if(state.jobRequestBusy||state.jobRestoreBusy||state.activeJobId||sharedActiveJob){
      if(sharedActiveJob&&sharedActiveJob!==state.activeJobId)restoreLastJob();
      notify(t("experiment.alreadyRunning"),true);return;
    }
    var error=$("#form-error");error.hidden=true;
    var config=readConfig();
    var pendingSubmission=readPendingSubmission();
    var pendingConfigChanged=!!(pendingSubmission&&JSON.stringify(pendingSubmission.config)!==JSON.stringify(config));
    if(!$("#experiment-form").reportValidity())return;
    // P1-3b/c: reject empty / non-numeric numeric fields in the UI before
    // any request is sent — never let Number("") -> 0 reach the server.
    var inputError=validateNumericInputs();
    if(inputError){error.textContent=inputError;error.hidden=false;announce(inputError);return;}
    if(config.lb!==null&&config.ub!==null&&config.lb>=config.ub){error.textContent=t("experiment.lowerBoundaryError");error.hidden=false;announce(t("experiment.lowerBoundaryError"));return;}
    var runEpoch=++state.jobEpoch;
    state.jobRequestBusy=true;
    state.activeJobId=null;
    persistConfig();
    if(pendingConfigChanged)notify(t("experiment.recoveringEarlier"));
    $("#run-button").disabled=true;
    $("#run-button").innerHTML=escapeHtml(t("experiment.runningPairedStudy"))+" <span>…</span>";
    $("#run-progress").hidden=false;
    $("#run-progress-bar").style.width="2%";
    try {
      var started=await withJobSubmissionLock(async function(idempotencyKey,requestConfig){
        if(localStorage.getItem("nic-lab-active-job"))return null;
        var created=await request("/api/v1/jobs",{method:"POST",headers:{"Content-Type":"application/json","Idempotency-Key":idempotencyKey},body:JSON.stringify(requestConfig)});
        if(runEpoch!==state.jobEpoch)return null;
        state.activeJobId=created.id;
        localStorage.setItem("nic-lab-active-job",created.id);
        clearPendingSubmission(idempotencyKey);
        return created;
      },config);
      if(!started){if(localStorage.getItem("nic-lab-active-job"))restoreLastJob();notify(t("experiment.anotherTab"),true);return;}
      if(runEpoch!==state.jobEpoch)return;
      var benchName=(state.meta.benchmarks.find(function(b){return b.key===config.func_key;})||{}).name||config.func_key;
      announce(t("experiment.announceStarted",{benchmark:benchName,runs:config.runs}));
      var completed=await pollJob(started.id,runEpoch);
      if(!completed){if(runEpoch===state.jobEpoch){state.activeJobId=null;state.jobEpoch++;restoreLastJob();}return;}
      if(runEpoch!==state.jobEpoch)return;
      if(pendingConfigChanged){setView("workbench");notify(t("experiment.earlierRecovered"));return;}
      setView("insights");
      notify(t("experiment.studyCompleteNotify",{overall:overallOutcomeText()}));
    } catch(err) {
      if(runEpoch!==state.jobEpoch)return;
      if(err.status&&err.status<500)clearPendingSubmission();
      if(runEpoch===state.jobEpoch&&state.activeJobId){
        var failedJobId=state.activeJobId;
        state.activeJobId=null;
        if(localStorage.getItem("nic-lab-active-job")===failedJobId)localStorage.removeItem("nic-lab-active-job");
      }
      error.textContent=err.message;error.hidden=false;notify(err.message,true);
    } finally {
      if(runEpoch===state.jobEpoch)clearJobProgress();
      $("#run-button").disabled=false;
      $("#run-button").innerHTML=escapeHtml(t("experiment.runPairedStudy"))+" <span>→</span>";
      state.jobRequestBusy=false;
    }
  }
  function newSubmissionKey() {
    return Date.now().toString(36)+"-"+Math.random().toString(36).slice(2);
  }
  function readPendingSubmission() {
    try {
      var pending=JSON.parse(localStorage.getItem(PENDING_SUBMISSION_STORAGE_KEY)||"null");
      if(pending&&typeof pending.key==="string"&&pending.key&&pending.config&&typeof pending.config==="object")return pending;
    } catch(_err) {}
    return null;
  }
  function clearPendingSubmission(key) {
    var pending=readPendingSubmission();
    if(pending&&(!key||pending.key===key))localStorage.removeItem(PENDING_SUBMISSION_STORAGE_KEY);
  }
  function submitWithLock(callback,key,config) {
    if(localStorage.getItem("nic-lab-active-job"))return null;
    var pending=readPendingSubmission();
    if(!pending){
      pending={key:key||newSubmissionKey(),config:config};
      localStorage.setItem(PENDING_SUBMISSION_STORAGE_KEY,JSON.stringify(pending));
    }
    return callback(pending.key,pending.config);
  }
  async function withJobSubmissionLock(callback, config) {
    var lockName="nic-aat-experiment-submit";
    if(navigator.locks&&navigator.locks.request){
      return navigator.locks.request(lockName,{ifAvailable:true},function(lock){
        if(!lock)return null;
        return submitWithLock(callback,newSubmissionKey(),config);
      });
    }
    var key="nic-lab-submit-lock";
    var now=Date.now();
    var existing=localStorage.getItem(key);
    var pending=readPendingSubmission();
    var submissionKey=pending&&pending.key;
    if(existing){
      var parts=existing.split("|");
      if(Number(parts[1])>now)return null;
    }
    var token=newSubmissionKey();
    if(!submissionKey)submissionKey=token;
    var leaseMs=45000;
    var reservation=token+"|"+(now+leaseMs)+"|"+submissionKey;
    localStorage.setItem(key,reservation);
    await new Promise(function(resolve){setTimeout(resolve,30);});
    if(localStorage.getItem(key)!==reservation)return null;
    if(localStorage.getItem("nic-lab-active-job")){localStorage.removeItem(key);return null;}
    var refreshTimer=window.setInterval(function(){
      if(localStorage.getItem(key)!==reservation)return;
      reservation=token+"|"+(Date.now()+leaseMs)+"|"+submissionKey;
      localStorage.setItem(key,reservation);
    },10000);
    try{return await submitWithLock(callback,submissionKey,config);}
    finally{
      window.clearInterval(refreshTimer);
      if(localStorage.getItem(key)===reservation)localStorage.removeItem(key);
    }
  }
  async function pollJob(jobId, epoch) {
    var settled=false;
    var announcedMilestones={};
    var pollFailures=0;
    while(!settled){
      var job;
      try{job=await request("/api/v1/jobs/"+jobId,{timeoutMs:30000});pollFailures=0;}
      catch(err){
        if((epoch!=null&&epoch!==state.jobEpoch)||state.activeJobId!==jobId||localStorage.getItem("nic-lab-active-job")!==jobId)return false;
        if(err.status===404)throw err;
        $("#run-stage").textContent=t("experiment.reconnecting");
        pollFailures++;
        await new Promise(function(resolve){setTimeout(resolve,Math.min(700*Math.pow(2,pollFailures-1),5000));});
        continue;
      }
      if((epoch!=null&&epoch!==state.jobEpoch)||state.activeJobId!==jobId||localStorage.getItem("nic-lab-active-job")!==jobId)return false;
      var percent=Math.round((job.progress||0)*100);
      $("#run-progress-bar").style.width=Math.max(2,percent)+"%";
      $("#run-percent").textContent=percent+"%";
      $("#run-stage").textContent=serverText(job.message)||t("job.working");
      // W3-5: announce progress milestones only (the per-poll stage text
      // is not live — announcing every poll would spam a screen reader).
      [25,50,75].forEach(function(m){if(percent>=m&&!announcedMilestones[m]){announcedMilestones[m]=true;announce(t("experiment.studyPercent",{percent:m}));}});
      setStudyStatus(job.state==="complete"?"experiment.studyComplete":"experiment.runningState",
        { state: t("job.state" + job.state.charAt(0).toUpperCase() + job.state.slice(1)) });
      if(job.state==="complete"){state.jobId=jobId;state.activeJobId=null;renderResult(job.result);settled=true;
        /* PDF SPEED B: warm the exact current lang/author/institution PDF
           now, while the user reads Results — Download becomes a cache hit.
           Server de-dupes; its English pre-build yields to this build. */
        warmReportPdf();}
      else if(job.state==="error"){var failure=new Error(serverText(job.message)||t("experiment.experimentFailed"));failure.jobTerminal=true;throw failure;}
      else await new Promise(function(resolve){setTimeout(resolve,450);});
    }
    $("#run-progress").hidden=true;
    return true;
  }

  function simulationPayload() {
    var config=readConfig();
    config.func_key=$("#sim-benchmark").value||config.func_key;
    // DEMO F3: a fresh visitor gets a 2-D simulation so the 3D toggle
    // works on arrival; the experiment form default (d=10) is untouched,
    // and once the user edits Dimensions (or a saved config exists) the
    // simulation follows the configured dimension exactly.
    if(!state.simDimTouched)config.dim=2;
    return {algorithm:$("#sim-algorithm").value,config:config,run:0};
  }
  function syncSimulationControls() {
    var ready=Boolean(state.simulationId&&state.snapshot);
    $("#sim-start").disabled=state.simulationBusy;
    $("#sim-algorithm").disabled=state.simulationBusy;
    $("#sim-benchmark").disabled=state.simulationBusy;
    $("#benchmark-select").disabled=state.simulationBusy;
    $$(".benchmark-card").forEach(function(card){card.disabled=state.simulationBusy;});
    /* Fix P1-A: Step stays enabled while frames are buffered or a batch
       is in flight — stepSimulation consumes the next buffered frame
       (exactly +1) or waits for the batch, so there is no need to lock
       it out. It is only unavailable while playing/pausing, during a
       Step transition, or once the final frame is displayed. */
    $("#sim-step").disabled=!ready||(Boolean(state.snapshot.done)&&!state.pendingFrames.length)||Boolean(state.transition)||state.simulationBusy||state.playing||state.pausing;
    $("#sim-play").disabled=!ready||state.simulationBusy||state.pausing||(Boolean(state.snapshot.done)&&!state.pendingFrames.length);
    $("#sim-play").textContent=state.playing?"Ⅱ":"▶";
    $("#sim-play").setAttribute("aria-label",t(state.playing?"simulation.pause":"simulation.play"));
    $("#sim-reset").disabled=!ready||state.simulationBusy;
  }
  function updateSimulation(snapshot, animate, skipDraw) {
    var previous=state.snapshot;
    state.simulationId=snapshot.id||state.simulationId;
    snapshot.id=state.simulationId;
    if(animate&&previous&&previous.positions&&snapshot.positions){
      // 3D Phase 2b: interpolate the full coordinates (positions3d at
      // d=3, plain positions otherwise). The 2D renderer only reads
      // [0] and [1], so a 3-coord array is safe there too.
      state.transition={from:previous.positions3d||previous.positions,to:snapshot.positions3d||snapshot.positions,start:performance.now(),duration:Math.max(16,Number($("#sim-speed").value)||36)};
    }else state.transition=null;
    state.snapshot=snapshot;
    $("#sim-algorithm").value=snapshot.algorithm;
    $("#sim-benchmark").value=snapshot.benchmark;
    $("#simulation-title").textContent=t("simulation.titlePattern",{algorithm:snapshot.algorithm,
      benchmark:(state.meta.benchmarks.find(function(b){return b.key===snapshot.benchmark;})||{}).name});
    $("#sim-iteration").textContent=number.format(snapshot.iteration);
    $("#sim-fitness").textContent=fmt(snapshot.best_fit,4);
    $("#sim-fes").textContent=number.format(snapshot.fes);
    // P2-1: live population-spread readout, and keep fading trails of the
    // last few snapshots so converged movement stays visible.
    if(snapshot.positions&&snapshot.positions.length){
      var sMinX=Infinity,sMaxX=-Infinity,sMinY=Infinity,sMaxY=-Infinity;
      snapshot.positions.forEach(function(p){if(p[0]<sMinX)sMinX=p[0];if(p[0]>sMaxX)sMaxX=p[0];if(p[1]<sMinY)sMinY=p[1];if(p[1]>sMaxY)sMaxY=p[1];});
      $("#sim-spread").textContent=fmt(Math.max(sMaxX-sMinX,sMaxY-sMinY),3);
      // 3D Phase 2b: keep the full coordinates in the trail history
      // (positions3d at d=3); the 2D renderer only reads [0] and [1].
      state.simTrails.push(snapshot.positions3d||snapshot.positions);
      if(state.simTrails.length>8)state.simTrails.shift();
    } else {
      $("#sim-spread").textContent="—";
    }
    $("#sim-progress-bar").style.width=Math.round(snapshot.progress*100)+"%";
    $("#sim-progress-label").textContent=snapshot.done?t("simulation.progressReached")
      :t("simulation.progressPercent",{percent:Math.round(snapshot.progress*100)});
    $("#sim-overlay").hidden=true;
    $("#sim-start").textContent=t("simulation.restartPopulation");
    syncSimulationControls();
    setStudyStatus("simulation.studyStatusLive", { algorithm: snapshot.algorithm });
    if(state.simulationId)localStorage.setItem("nic-lab-simulation",state.simulationId);
    // W3-5: announce completion once, on the not-done -> done transition
    // (the per-frame iteration counter is deliberately not live).
    if(snapshot.done&&(!previous||!previous.done))announce(t("simulation.announceComplete",{algorithm:snapshot.algorithm,
        iteration:number.format(snapshot.iteration),fitness:fmt(snapshot.best_fit,4)}));
    // 3D Phase 2b: the frame may change what the 3D toggle can offer
    // (a new sim at another dimension), so refresh it before drawing.
    applySimModeUI();
    /* Fix P1-A: the playback tick advances the displayed frame and then
       draws once itself; drawing here too was a second full render of
       the same frame (two WebGL renders per iteration boundary in 3D). */
    if(!skipDraw)drawSimulation();
    if(state.transition||state.playing)scheduleSimulationFrame();
  }
  function restoreSimulationSelection(snapshot) {
    if(!snapshot)return;
    $("#sim-algorithm").value=snapshot.algorithm;
    $("#sim-benchmark").value=snapshot.benchmark;
    $("#benchmark-select").value=snapshot.benchmark;
    setBoundsForBenchmark(false);
    persistConfig();
  }
  async function startSimulation() {
    if(state.simulationBusy)return;
    stopSimulation(true);
    var epoch=++state.simulationEpoch;
    state.simulationBusy=true;
    syncSimulationControls();
    try {
      var snapshot=await request("/api/v1/simulations",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(simulationPayload())});
      if(epoch===state.simulationEpoch){
        updateSimulation(snapshot,false);
        /* Fix D3: a fresh start is a new run even when the algorithm is
           unchanged — renderSim3D only resets the camera on algorithm
           change, so a camera orbited to a grazing angle would otherwise
           stay edge-on for the restarted run (Wave C 2b / Wave D2 1b).
           resetSim3DView() is a no-op in 2D mode or without a live 3D
           handle, and it runs after updateSimulation so the handle and
           its first frame already exist. */
        resetSim3DView();
      }
    } catch(err){if(epoch===state.simulationEpoch){restoreSimulationSelection(state.snapshot);notify(err.message,true);}}
    finally{if(epoch===state.simulationEpoch){state.simulationBusy=false;syncSimulationControls();maybePrefetchSimulation();}}
  }
  async function stepSimulation() {
    if(!state.simulationId||state.simulationBusy||state.playing||state.pausing)return;
    var epoch=state.simulationEpoch,simId=state.simulationId;
    state.simulationBusy=true;syncSimulationControls();
    try {
      /* Fix P1-A: with the deep buffer the next iteration is usually
         already fetched — consume it (exactly +1, no server round
         trip). If a batch is still in flight and nothing is buffered,
         wait for it first so the server never gets ahead of what Step
         displays. Only when nothing is buffered or in flight does Step
         ask the server for one more iteration. */
      if(!state.pendingFrames.length&&state.batchesInFlight>0){
        var results=await Promise.all(state.batchPromises.slice());
        if(epoch!==state.simulationEpoch||simId!==state.simulationId)return;
        if(results.indexOf(false)>=0&&!state.pendingFrames.length){
          /* A batch response was lost after the server advanced:
             re-sync to the server's frame before stepping from it. */
          var synced=await request("/api/v1/simulations/"+simId);
          if(epoch!==state.simulationEpoch||simId!==state.simulationId)return;
          state.pendingFrames=[];
          updateSimulation(synced,false);
        }
      }
      if(state.pendingFrames.length){
        updateSimulation(state.pendingFrames.shift(),true);
      }else if(!state.snapshot.done){
        var snapshot=await request("/api/v1/simulations/"+simId+"/step",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
        if(epoch===state.simulationEpoch&&simId===state.simulationId)updateSimulation(snapshot,true);
      }
    } catch(err){if(epoch===state.simulationEpoch&&simId===state.simulationId)showSimulationRequestError(err);}
    finally{if(epoch===state.simulationEpoch&&simId===state.simulationId){state.simulationBusy=false;syncSimulationControls();maybePrefetchSimulation();}}
  }
  function stopSimulation(clearPending) {
    state.playing=false;
    state.lastDrawnPos=null;
    if(state.playTimer!==null){cancelAnimationFrame(state.playTimer);state.playTimer=null;}
    if(clearPending){state.pendingFrames=[];state.transition=null;state.batchToken++;state.batchesInFlight=0;state.batchPromises=[];state.simTrails=[];}
    $("#sim-play").textContent="▶";
    $("#sim-play").setAttribute("aria-label",t("simulation.play"));
    syncSimulationControls();
    if(state.snapshot)drawSimulation();
  }
  function clearSimulationState() {
    var oldId=state.simulationId;
    stopSimulation(true);
    state.simulationEpoch++;
    state.simulationId=null;
    state.snapshot=null;
    state.simulationBusy=false;
    if(!oldId||localStorage.getItem("nic-lab-simulation")===oldId)localStorage.removeItem("nic-lab-simulation");
    $("#simulation-title").textContent=t("simulation.readyToInitialize");
    $("#sim-iteration").textContent="—";
    $("#sim-fitness").textContent="—";
    $("#sim-fes").textContent="—";
    $("#sim-spread").textContent="—";
    disposeSim3D();
    var zoomBadge=$("#canvas-zoom");
    if(zoomBadge){zoomBadge.hidden=true;zoomBadge.textContent="";}
    $("#sim-progress-bar").style.width="0%";
    $("#sim-progress-label").textContent=t("simulation.awaitingPopulation");
    $("#sim-overlay").hidden=false;
    $("#sim-start").textContent=t("simulation.initializePopulation");
    syncSimulationControls();
    setStudyStatus("simulation.readyToInitialize");
  }
  function showSimulationRequestError(err) {
    if(err.status===404)clearSimulationState();
    notify(err.message,true);
  }
  /* Fix P1-A: playback pipeline. The old client buffered 8 frames and
     prefetched the next batch only when <=2 remained (~96 ms of runway
     at Fast), so on live RTT (0.39-0.78 s measured) the agents froze
     every batch cycle. Now batches are 32 iterations, the buffer is
     topped up as soon as it drops to an adaptive threshold (runway
     >= 1.5x the measured batch RTT, at least 16 frames), a second
     batch may fly in parallel when one batch per RTT cannot sustain
     the selected rate (Turbo on a slow link), and the first batch is
     prefetched right after Initialize/Reset so Play moves instantly.
     Consumption runs on a time-based clock: the continuous position
     pos advances at exactly the selected rate (Fast 36 ms/iter =
     27.8 it/s, not the rAF-quantized ~20.9), agents interpolate
     linearly between the bracketing frames, and the counter shows the
     iteration of the frame being interpolated FROM (floor(pos)). If
     the buffer ever starves, the clock holds at the last buffered
     frame and shifts forward, so playback resumes without a jump. */
  var SIM_BATCH_SIZE = 32;
  function simSpeedMs() {
    return Math.max(16, Number($("#sim-speed").value) || 36);
  }
  function simBatchThreshold() {
    var rtt = state.batchRttMs === null ? 400 : state.batchRttMs;
    return Math.max(16, Math.min(48, Math.ceil(1.5 * rtt / simSpeedMs())));
  }
  function simLastFrameDone() {
    var last = state.pendingFrames.length ? state.pendingFrames[state.pendingFrames.length - 1] : state.snapshot;
    return Boolean(last && last.done);
  }
  function maybePrefetchSimulation() {
    if (!state.simulationId || !state.snapshot || state.pausing || state.simulationBusy) return;
    if (simLastFrameDone()) return;
    if (!state.playing) {
      /* Idle prefetch: keep one batch buffered so Play (or the next
         Step) never waits on the network — including after a Pause
         that left only a few frames in hand. */
      if (state.pendingFrames.length <= simBatchThreshold() && state.batchesInFlight === 0) fetchSimulationBatch();
      return;
    }
    var rtt = state.batchRttMs === null ? 400 : state.batchRttMs;
    var maxInFlight = rtt > SIM_BATCH_SIZE * simSpeedMs() ? 2 : 1;
    while (state.batchesInFlight < maxInFlight
        && state.pendingFrames.length <= simBatchThreshold()) {
      fetchSimulationBatch();
    }
  }
  function scheduleSimulationFrame() {
    if(state.playTimer===null)state.playTimer=requestAnimationFrame(simulationFrame);
  }
  function simulationFrame(now) {
    state.playTimer=null;
    if(state.transition&&now-state.transition.start>=state.transition.duration){state.transition=null;syncSimulationControls();}
    var interacting=now<state.sim3dInteractUntil;
    var needDraw=Boolean(state.transition)||interacting;
    if(state.playing&&state.snapshot){
      var dur=simSpeedMs();
      var pos=state.clockIter+(now-state.clockTime)/state.clockDur;
      if(dur!==state.clockDur){
        /* Speed changed mid-play: rebase so the position does not jump. */
        state.clockIter=pos;state.clockTime=now;state.clockDur=dur;
      }
      var maxPos=state.pendingFrames.length?state.pendingFrames[state.pendingFrames.length-1].iteration:state.snapshot.iteration;
      if(pos>maxPos){
        /* Starved: hold at the last buffered frame and shift the clock
           so playback resumes from here when the batch lands. */
        state.clockTime+=(pos-maxPos)*state.clockDur;
        pos=maxPos;
      }
      var targetIter=Math.floor(pos);
      var advanced=false;
      while(state.pendingFrames.length&&state.pendingFrames[0].iteration<=targetIter){
        updateSimulation(state.pendingFrames.shift(),false,true);
        advanced=true;
      }
      state.playPos=pos;
      maybePrefetchSimulation();
      if(state.snapshot.done&&!state.pendingFrames.length&&pos>=state.snapshot.iteration){
        stopSimulation(false); /* draws the final frame itself */
      }else if(advanced||pos!==state.lastDrawnPos){
        needDraw=true;
      }
      /* One draw per tick, and none at all while starved/paused with
         nothing changed (the old loop redrew the identical scene at
         60 fps through every network stall). */
      if(needDraw&&state.snapshot){drawSimulation(now);state.lastDrawnPos=pos;}
    }else if(needDraw&&state.snapshot){
      drawSimulation(now);
    }
    if(state.playing||state.transition||performance.now()<state.sim3dInteractUntil)scheduleSimulationFrame();
  }
  function mergeSimulationFrames(snapshots) {
    if (!snapshots || !snapshots.length) return;
    var seen = {};
    state.pendingFrames.forEach(function (f) { seen[f.iteration] = true; });
    var floor = state.snapshot ? state.snapshot.iteration : -1;
    snapshots.forEach(function (f) {
      if (f.iteration > floor && !seen[f.iteration]) {
        seen[f.iteration] = true;
        state.pendingFrames.push(f);
      }
    });
    /* Parallel batches can land out of order; keep the buffer sorted. */
    state.pendingFrames.sort(function (a, b) { return a.iteration - b.iteration; });
  }
  /* Resolves true when the batch landed (or was superseded), false when
     it failed — Pause/Step use that to decide on a GET re-sync. */
  function fetchSimulationBatch() {
    if(!state.simulationId)return Promise.resolve(true);
    var token=state.batchToken,epoch=state.simulationEpoch,simId=state.simulationId;
    state.batchesInFlight++;
    var started=performance.now();
    var promise=(async function(){
      var ok=true;
      try{
        var batch=await request("/api/v1/simulations/"+simId+"/steps?count="+SIM_BATCH_SIZE,{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
        var sample=performance.now()-started;
        state.batchRttMs=state.batchRttMs===null?sample:state.batchRttMs*0.7+sample*0.3;
        if(token===state.batchToken&&epoch===state.simulationEpoch&&simId===state.simulationId){mergeSimulationFrames(batch.snapshots);syncSimulationControls();}
      }catch(err){
        ok=false;
        if(token===state.batchToken&&epoch===state.simulationEpoch&&simId===state.simulationId){if(err.status===404)clearSimulationState();else stopSimulation(true);notify(err.message,true);}
      }finally{
        if(token===state.batchToken){
          state.batchesInFlight=Math.max(0,state.batchesInFlight-1);
          var idx=state.batchPromises.indexOf(promise);
          if(idx>=0)state.batchPromises.splice(idx,1);
          syncSimulationControls();
          if(state.playing){maybePrefetchSimulation();scheduleSimulationFrame();}
        }
      }
      return ok;
    })();
    state.batchPromises.push(promise);
    return promise;
  }
  /* Fix E + P1-A: Pause drains ALL in-flight /steps batches instead of
     discarding them. Play prefetches 32 iterations per batch and the
     server advances as soon as a batch POST is processed, so discarding
     a late batch left the server ahead of the displayed snapshot and
     the first Step after Pause jumped. Draining keeps server and
     client in sync: the drained frames stay buffered, Pause freezes on
     the frame being displayed (it does not jump ahead to the batch
     boundary), and the next Step consumes the next buffered frame —
     exactly +1. If a batch never lands (rejects or times out), fall
     back to re-syncing from the server's current snapshot (GET the sim
     state) before pausing. The drain only touches the shared pause
     path, so 2D and 3D behave the same. */
  var PAUSE_DRAIN_TIMEOUT_MS = 5000;
  async function pauseSimulation() {
    var epoch = state.simulationEpoch, simId = state.simulationId;
    state.playing = false;
    state.pausing = true;
    state.lastDrawnPos = null;
    if (state.playTimer !== null) { cancelAnimationFrame(state.playTimer); state.playTimer = null; }
    syncSimulationControls();
    var drains = state.batchPromises.slice();
    var drainFailed = false;
    if (drains.length) {
      var drainTimer = null;
      var timeoutPromise = new Promise(function (_, reject) { drainTimer = setTimeout(function () { reject(new Error("pause drain timeout")); }, PAUSE_DRAIN_TIMEOUT_MS); });
      /* The race may settle first; never leave the timeout rejection unhandled. */
      timeoutPromise.catch(function () {});
      try {
        var results = await Promise.race([Promise.all(drains), timeoutPromise]);
        if (results.indexOf(false) >= 0) drainFailed = true;
      } catch (err) { drainFailed = true; }
      finally { if (drainTimer !== null) clearTimeout(drainTimer); }
      /* A Restart/Reset during the drain owns the state now; the epoch
         or sim id changed, so touch nothing. */
      if (epoch !== state.simulationEpoch || simId !== state.simulationId) { state.pausing = false; syncSimulationControls(); return; }
    }
    if (drainFailed && state.simulationId === simId) {
      /* A batch never landed: the buffered frames may not reach the
         server's current iteration, so drop them and re-sync from the
         server's snapshot — the next Step is exactly +1 from what is
         displayed. */
      try {
        var snapshot = await request("/api/v1/simulations/" + simId);
        if (epoch === state.simulationEpoch && simId === state.simulationId) {
          state.pendingFrames = [];
          state.batchToken++;
          state.batchesInFlight = 0;
          state.batchPromises = [];
          updateSimulation(snapshot, false);
        }
      } catch (err) {
        if (epoch === state.simulationEpoch && simId === state.simulationId) showSimulationRequestError(err);
      }
    }
    /* Success path: freeze on the displayed frame; drained frames stay
       buffered for Step/Play. One static redraw drops the fractional
       interpolation offset. */
    if (state.snapshot) drawSimulation();
    state.pausing = false;
    syncSimulationControls();
    if (state.snapshot) announce(t("simulation.announcePaused", { iteration: number.format(state.snapshot.iteration) }));
  }
  function toggleSimulation() {
    if (state.simulationBusy || state.pausing) return;
    if (state.playing) {
      pauseSimulation();
      return;
    }
    if(!state.snapshot||(state.snapshot.done&&!state.pendingFrames.length))return;
    state.playing=true;
    state.transition=null;
    /* Fix P1-A: start the playback clock at the displayed frame; the
       buffer was prefetched after Initialize/Reset/Step, so motion
       starts on the next tick instead of after a batch RTT. */
    state.clockIter=state.snapshot.iteration;
    state.clockTime=performance.now();
    state.clockDur=simSpeedMs();
    state.playPos=state.snapshot.iteration;
    state.lastDrawnPos=null;
    $("#sim-play").textContent="Ⅱ";
    $("#sim-play").setAttribute("aria-label",t("simulation.pause"));
    syncSimulationControls();
    maybePrefetchSimulation();
    scheduleSimulationFrame();
    announce(t("simulation.announcePlaying",{algorithm:state.snapshot.algorithm}));
  }
  async function resetSimulation() {
    if(state.simulationBusy)return;
    stopSimulation(true);
    if(!state.simulationId){$("#sim-overlay").hidden=false;return;}
    var epoch=++state.simulationEpoch;
    var simId=state.simulationId;
    state.simulationBusy=true;
    syncSimulationControls();
    try{
      var snapshot=await request("/api/v1/simulations/"+simId+"/reset",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
      if(epoch===state.simulationEpoch&&simId===state.simulationId){updateSimulation(snapshot,true);resetSim3DView();announce(t("simulation.announceReset"));}
    }catch(err){if(epoch===state.simulationEpoch&&simId===state.simulationId)showSimulationRequestError(err);}
    finally{if(epoch===state.simulationEpoch&&simId===state.simulationId){state.simulationBusy=false;syncSimulationControls();maybePrefetchSimulation();}}
  }
  function drawSimulation(now) {
    if(!state.snapshot)return;
    var snapshot=state.snapshot,points=snapshot.positions;
    if(state.transition){
      var progress=Math.max(0,Math.min(1,((now||performance.now())-state.transition.start)/state.transition.duration));
      var eased=progress*progress*(3-2*progress);
      // 3D Phase 2b: blend every coordinate, not just the first two —
      // at d=3 the third coordinate interpolates too. Identical result
      // for 2-coord frames.
      points=state.transition.from.map(function(point,index){
        var target=state.transition.to[index]||point;
        return point.map(function(v,i){
          var tv=target[i]===undefined?v:target[i];
          return v+(tv-v)*eased;
        });
      });
    }else if(state.playing&&state.pendingFrames.length&&state.pendingFrames[0].iteration===snapshot.iteration+1){
      /* Fix P1-A: playback clock interpolation between the displayed
         frame and the next buffered frame. Linear (not eased) so the
         cadence is even at the true selected rate; the counter shows
         the from-frame's iteration. Full coordinates blend, so d=3
         interpolates x3 too, exactly like the Step transition. */
      var frac=Math.max(0,Math.min(1,state.playPos-snapshot.iteration));
      var fromPts=snapshot.positions3d||snapshot.positions;
      var toPts=state.pendingFrames[0].positions3d||state.pendingFrames[0].positions;
      if(fromPts&&toPts){
        points=fromPts.map(function(point,index){
          var target=toPts[index]||point;
          return point.map(function(v,i){
            var tv=target[i]===undefined?v:target[i];
            return v+(tv-v)*frac;
          });
        });
      }
    }
    /* P2-LAZY: persisted 3D preference, 3D-capable frame, stack not
       fetched yet — start the load and paint 2D meanwhile; the load
       handler redraws in 3D. A failed load is not auto-retried here
       (ensureSim3D(false) no-ops after a failure). */
    if(!window.Sim3D&&getSimMode()==="3d"&&sim3dAvailable()
        &&$("#view-simulation").classList.contains("is-visible")){
      ensureSim3D(false);
    }
    // 3D Phase 2b: when 3D is wanted and the frame can offer it, render
    // in 3D and skip the 2D path entirely. A failed create() falls
    // through to 2D (sim3dFailed is set, so it won't retry each frame).
    if(wantSim3d()){
      var hint3d=$("#sim-3d-hint");
      if(hint3d)hint3d.hidden=false;
      var xl=$("#canvas-xlabel");
      if(xl)xl.textContent=t(simDim(snapshot)===3?"simulation.axisColour":"simulation.axisHeight");
      var yl=$("#canvas-ylabel");
      if(yl)yl.hidden=true;
      var zoomBadge3d=$("#canvas-zoom");
      if(zoomBadge3d){zoomBadge3d.hidden=true;zoomBadge3d.textContent="";}
      if(renderSim3D(snapshot,points))return;
      if(hint3d)hint3d.hidden=true;
      if(yl)yl.hidden=false;
    }
    // A 3D handle from an earlier frame (e.g. the sim changed to d>3)
    // must not linger over the 2D canvas.
    if(sim3dHandle)disposeSim3D();
    var bench=state.meta.benchmarks.find(function(b){return b.key===snapshot.benchmark;});
    // P2-1: auto-zoom to the population bounding box once the spread drops,
    // so a converged population stays visible instead of collapsing into one
    // ~10px blob. The view never zooms out past the full search bounds.
    var lo=snapshot.bounds[0], hi=snapshot.bounds[1], zoom=1;
    if(points&&points.length){
      var minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
      points.forEach(function(p){if(p[0]<minX)minX=p[0];if(p[0]>maxX)maxX=p[0];if(p[1]<minY)minY=p[1];if(p[1]>maxY)maxY=p[1];});
      if(snapshot.best_pos&&snapshot.best_pos.length>1){
        if(snapshot.best_pos[0]<minX)minX=snapshot.best_pos[0];if(snapshot.best_pos[0]>maxX)maxX=snapshot.best_pos[0];
        if(snapshot.best_pos[1]<minY)minY=snapshot.best_pos[1];if(snapshot.best_pos[1]>maxY)maxY=snapshot.best_pos[1];
      }
      var span=Math.max(maxX-minX,maxY-minY), boundsSpan=hi-lo;
      var viewSpan=Math.max(span*1.8, boundsSpan*0.06);
      if(viewSpan<boundsSpan*0.9){
        var cx=(minX+maxX)/2, cy=(minY+maxY)/2;
        lo=Math.max(snapshot.bounds[0],Math.min(cx-viewSpan/2,snapshot.bounds[1]-viewSpan));
        hi=lo+viewSpan;
        // Quantize the view so the terrain cache (keyed by bounds) keeps
        // hitting while the population drifts; without this every frame
        // would recompute the whole terrain layer.
        var q=boundsSpan*0.02;
        lo=Math.round(lo/q)*q; hi=Math.round(hi/q)*q;
        if(hi-lo<q){hi=lo+q;}
        zoom=boundsSpan/(hi-lo);
      }
    }
    var zoomBadge=$("#canvas-zoom");
    if(zoomBadge){
      // Minimum acceptable per the spec: when every marker lands on the same
      // pixel, say so instead of showing a single dot. The zoom floor (6% of
      // the bounds) cannot separate a fully converged population, so the
      // badge — not more zoom — is the honest rendering.
      var canvasEl=$("#simulation-canvas");
      var cw=canvasEl?canvasEl.getBoundingClientRect().width:0;
      var screenSpan=cw?(span/(hi-lo))*cw:0;
      var overlapping=points.length>1&&screenSpan<24;
      if(overlapping){zoomBadge.hidden=false;zoomBadge.textContent=t("simulation.overlapping",{count:points.length});}
      else if(zoom>1.2){zoomBadge.hidden=false;zoomBadge.textContent=t("simulation.zoom",{zoom:zoom.toFixed(1)});}
      else{zoomBadge.hidden=true;zoomBadge.textContent="";}
    }
    drawLandscape($("#simulation-canvas"),snapshot.benchmark,lo,hi,points,snapshot.best_pos,state.simTrails);
    if(bench){$("#canvas-xlabel").textContent="x₁ · "+bench.name;$("#canvas-ylabel").textContent="x₂ ↑";}
  }

  // DEMO F3: fetch+blob downloads. A 404/409/503 used to navigate the
  // whole page to raw JSON (author/institution lost); now the error is
  // an in-app toast and the form state survives. Timeouts are generous
  // because the first PDF build on the free tier takes ~45 s live.
  var downloadBusy=false;
  async function downloadFile(url,fallbackName,timeoutMs,button) {
    if(downloadBusy)return;
    downloadBusy=true;
    if(button)button.disabled=true;
    try{
      var response=await request(url,{timeoutMs:timeoutMs});
      var blob=await response.blob();
      var disposition=response.headers.get("content-disposition")||"";
      var match=disposition.match(/filename="?([^";]+)"?/);
      var name=match?match[1]:fallbackName;
      var objectUrl=URL.createObjectURL(blob);
      var link=document.createElement("a");
      link.href=objectUrl;
      link.download=name;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(function(){URL.revokeObjectURL(objectUrl);},4000);
    }catch(err){
      notify(err.message||t("err.requestFailed"),true);
    }finally{
      downloadBusy=false;
      if(button)button.disabled=false;
    }
  }
  function downloadCsv() {
    if(!state.jobId){notify(t("reports.runBeforeCsv"),true);return;}
    downloadFile("/api/v1/jobs/"+state.jobId+"/results.csv","ssa_vs_hho_results.csv",60000,$("#report-csv"));
  }
  /* PDF SPEED B: silent cache warm. Fires the same report.pdf GET the
     Download button uses (server builds + caches, or de-dupes onto the
     in-flight build), discards the bytes, and never toasts. Keys already
     warmed/in-flight this session are skipped; a failed warm clears its
     key so a later Reports visit can retry. */
  var reportWarmKeys = {};
  function warmReportPdf() {
    if (!state.jobId || !state.result || typeof request !== "function") return;
    var authorField = $("#report-author");
    var institutionField = $("#report-institution");
    var params = new URLSearchParams({
      author: authorField ? authorField.value : "",
      institution: institutionField ? institutionField.value : "",
      lang: state.lang
    });
    var url = "/api/v1/jobs/" + state.jobId + "/report.pdf?" + params.toString();
    if (reportWarmKeys[url]) return;
    reportWarmKeys[url] = true;
    request(url, { timeoutMs: 180000 })
      .then(function (response) { return response.blob(); })
      .catch(function () { delete reportWarmKeys[url]; });
  }
  function downloadReport() {
    if(!state.jobId){notify(t("reports.runBeforeReport"),true);return;}
    var params=new URLSearchParams({author:$("#report-author").value,institution:$("#report-institution").value,lang:state.lang});
    notify(t("reports.buildingReport"));
    var fallback=state.lang==="en"?"SSA_vs_HHO_report.pdf":"SSA_vs_HHO_report_"+state.lang+".pdf";
    downloadFile("/api/v1/jobs/"+state.jobId+"/report.pdf?"+params.toString(),fallback,180000,$("#report-download"));
  }
  function restoreLastJob() {
    clearJobProgress();
    var activeStoredId=localStorage.getItem("nic-lab-active-job");
    var completedStoredId=localStorage.getItem("nic-lab-job");
    var epoch=state.jobEpoch;
    if(activeStoredId&&completedStoredId&&activeStoredId!==completedStoredId){
      state.activeJobId=activeStoredId;
      restoreCompletedJob(completedStoredId,epoch,0);
      restoreStoredJob(activeStoredId,epoch);
      return;
    }
    var jobId=activeStoredId||completedStoredId;
    if(!jobId)return;
    restoreStoredJob(jobId,epoch);
  }
  function clearJobProgress() {
    $("#run-progress").hidden=true;
    $("#run-progress-bar").style.width="0%";
    $("#run-percent").textContent="0%";
    $("#run-stage").textContent=t("job.preparing");
  }
  function restoreCompletedJob(jobId,epoch,attempt) {
    request("/api/v1/jobs/"+jobId).then(function(job){
      if(epoch!==state.jobEpoch||localStorage.getItem("nic-lab-job")!==jobId)return;
      if(job.state==="complete"){state.jobId=jobId;renderResult(job.result);warmReportPdf();}
      else if(job.state==="error"){localStorage.removeItem("nic-lab-job");notify(serverText(job.message)||t("experiment.savedNotComplete"),true);}
    }).catch(function(err){
      if(epoch!==state.jobEpoch||localStorage.getItem("nic-lab-job")!==jobId)return;
      if(err.status===404){localStorage.removeItem("nic-lab-job");return;}
      if(attempt<3)window.setTimeout(function(){if(epoch===state.jobEpoch&&localStorage.getItem("nic-lab-job")===jobId)restoreCompletedJob(jobId,epoch,attempt+1);},800);
    });
  }
  function restoreStoredJob(jobId,epoch) {
    if(epoch!==state.jobEpoch)return;
    state.activeJobId=jobId;
    state.jobRestoreBusy=true;
    request("/api/v1/jobs/"+jobId).then(function(job){
      state.jobRestoreBusy=false;
      if(epoch!==state.jobEpoch)return;
      if(localStorage.getItem("nic-lab-active-job")!==jobId&&localStorage.getItem("nic-lab-job")!==jobId){
        if(state.activeJobId===jobId)state.activeJobId=null;
        restoreLastJob();
        return;
      }
      if(job.state==="complete"){state.jobId=jobId;state.activeJobId=null;renderResult(job.result);warmReportPdf();}
      else if(job.state==="running"||job.state==="queued"){
        if(localStorage.getItem("nic-lab-active-job")!==jobId){localStorage.removeItem("nic-lab-job");localStorage.setItem("nic-lab-active-job",jobId);}
        state.activeJobId=jobId;setStudyStatus("experiment.inProgress");$("#run-progress").hidden=false;
        pollJob(jobId,epoch).then(function(completed){
          if(completed&&epoch===state.jobEpoch&&state.jobId===jobId)notify(t("experiment.savedCompleteNotify",{overall:overallOutcomeText()}));
          else if(!completed&&epoch===state.jobEpoch){if(state.activeJobId===jobId)state.activeJobId=null;restoreLastJob();}
        }).catch(function(err){
          if(epoch===state.jobEpoch&&state.activeJobId===jobId){
            if(err.jobTerminal||err.status===404){state.activeJobId=null;if(localStorage.getItem("nic-lab-active-job")===jobId)localStorage.removeItem("nic-lab-active-job");restoreLastJob();}
            else{$("#run-stage").textContent=t("experiment.reconnecting");window.setTimeout(function(){if(epoch===state.jobEpoch&&state.activeJobId===jobId)restoreStoredJob(jobId,epoch);},800);}
            notify(err.message,true);
          }
        });
      } else {
        if(state.activeJobId===jobId)state.activeJobId=null;
        if(localStorage.getItem("nic-lab-active-job")===jobId)localStorage.removeItem("nic-lab-active-job");
        if(localStorage.getItem("nic-lab-job")===jobId)localStorage.removeItem("nic-lab-job");
        restoreLastJob();
        notify(serverText(job.message)||t("experiment.savedNotComplete"),true);
      }
    }).catch(function(err){
      state.jobRestoreBusy=false;
      if(epoch===state.jobEpoch&&state.activeJobId===jobId){
        if(err.status===404){
          state.activeJobId=null;
          if(localStorage.getItem("nic-lab-active-job")===jobId)localStorage.removeItem("nic-lab-active-job");
          if(localStorage.getItem("nic-lab-job")===jobId)localStorage.removeItem("nic-lab-job");
          restoreLastJob();
        }else{
          setStudyStatus("experiment.reconnectingSaved");
          window.setTimeout(function(){if(epoch===state.jobEpoch&&state.activeJobId===jobId)restoreStoredJob(jobId,epoch);},800);
        }
      }
    });
  }
  function restoreLastSimulation() {
    var simId=localStorage.getItem("nic-lab-simulation");
    if(!simId)return;
    var epoch=state.simulationEpoch;
    request("/api/v1/simulations/"+simId).then(function(snapshot){
      if(epoch===state.simulationEpoch&&!state.simulationId)updateSimulation(snapshot,false);
    }).catch(function(){
      if(epoch===state.simulationEpoch&&localStorage.getItem("nic-lab-simulation")===simId)localStorage.removeItem("nic-lab-simulation");
    });
  }
  function resizeCanvases() {
    drawHero();
    renderBenchmarkCanvases();
    if (sim3dHandle) sim3dHandle.handle.resize();
    if(state.snapshot)drawSimulation();
    if(state.result && $("#view-insights").classList.contains("is-visible")) renderChart(state.result.curves);
  }
  async function initialize() {
    try {
      wireNavigation();
      wireLanguageSwitcher();
      initLanguage();
      wireLandscapeToggle();
      applyLandscapeModeUI();
      wireSimToggle();
      applySimModeUI();
      state.meta=await request("/api/v1/meta");
      renderBenchmarks();
      var saved=null;
      try{saved=JSON.parse(localStorage.getItem("nic-lab-config")||"null");}catch(_err){saved=null;}
      state.simDimTouched=Boolean(saved);
      setConfig(saved||state.meta.defaults);
      $("#dimension-input").addEventListener("input",function(){state.simDimTouched=true;});
      injectFindingAndLimits();
      $("#sim-benchmark").value=state.config.func_key;
      syncRoute(true);
      drawHero();
      restoreLastJob();
      restoreLastSimulation();
      window.addEventListener("resize",function(){clearTimeout(state.resizeTimer);state.resizeTimer=setTimeout(resizeCanvases,120);});
    } catch(err) {
      document.body.innerHTML='<main class="fatal"><h1>'+escapeHtml(t("common.fatalTitle"))+'</h1><p>'+escapeHtml(err.message)+'</p><p>'+escapeHtml(t("common.fatalStart"))+' <code>python app.py</code>.</p></main>';
    }
  }
  initialize();
}());
