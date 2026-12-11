(function () {
  "use strict";
  var state = { meta: null, config: null, jobId: null, activeJobId: null, jobEpoch: 0, jobRequestBusy: false, jobRestoreBusy: false, result: null, simulationId: null, snapshot: null, playTimer: null, simulationBusy: false, playing: false, pendingFrames: [], batchesInFlight: 0, batchPromises: [], batchToken: 0, batchRttMs: null, pausing: false, simulationEpoch: 0, transition: null, simTrails: [], clockIter: 0, clockTime: 0, clockDur: 36, playPos: 0, lastDrawnPos: null, sim3dInteractUntil: 0 };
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
      var src = kind === "landscape" ? "/landscape3d.js?v=3.3" : "/sim3d.js?v=3.3";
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
      notify("3D could not be loaded — check your connection and tap 3D to retry.", true);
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
      notify("3D could not be loaded — check your connection and tap 3D to retry.", true);
      return false;
    });
  }
  var jobStorageSyncTimer = null;
  var $ = function (selector, root) { return (root || document).querySelector(selector); };
  var $$ = function (selector, root) { return Array.from((root || document).querySelectorAll(selector)); };
  var ROUTES = { overview: "/overview", workbench: "/experiment", simulation: "/simulation", benchmarks: "/benchmarks", insights: "/results", methods: "/methods", reports: "/reports" };
  var VIEW_BY_ROUTE = Object.keys(ROUTES).reduce(function (map, view) { map[ROUTES[view]] = view; return map; }, {});
  var number = new Intl.NumberFormat("en-US");
  var fmt = function (value, digits) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
    var n = Number(value);
    if (n !== 0 && Math.abs(n) < 0.001) return n.toExponential(digits || 3);
    return new Intl.NumberFormat("en-US", { maximumSignificantDigits: digits || 4 }).format(n);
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
  var overallOutcomeText = function () {
    if (!state.result || !state.result.verdict) return "Tie";
    var overall = state.result.verdict["Overall (weighted: fitness ×2)"] || "Tie";
    return overall === "Not determined" ? "not determined" : overall;
  };
  var request = async function (url, options) {
    var response = await fetch(url, options || {});
    var type = response.headers.get("content-type") || "";
    if (!response.ok) {
      var detail = type.indexOf("application/json") >= 0 ? await response.json() : { error: "Request failed (" + response.status + ")." };
      var message = detail.error || detail.detail || "Request failed.";
      if (Array.isArray(message)) message = message.map(function (item) { return item && (item.msg || item.message) || String(item); }).join(" ");
      if (message && typeof message === "object") message = JSON.stringify(message);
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
      ["dimension-input", "Dimensions", null],
      ["population-input", "Population size", null],
      ["iterations-input", "Maximum iterations", null],
      ["runs-input", "Independent paired runs", null],
      ["seed-input", "Random seed", "42"],
      ["ssa-c1a", "SSA c\u2081 amplitude", "2"],
      ["ssa-c1b", "SSA c\u2081 decay", "4"],
      ["hho-energy", "HHO escape energy amplitude", "2"],
      ["hho-beta", "HHO L\u00e9vy flight \u03b2", "1.5"]
    ];
    for (var i = 0; i < fields.length; i++) {
      var el = $("#" + fields[i][0]);
      if (!el) continue;
      var raw = el.value;
      if (raw === "" || raw === null || Number.isNaN(Number(raw))) {
        return fields[i][1] + " is empty — enter a number" + (fields[i][2] ? " or restore the default " + fields[i][2] : "") + " before running the study.";
      }
    }
    if ($("#custom-bounds").checked) {
      var lb = $("#lower-bound").value;
      var ub = $("#upper-bound").value;
      if (lb === "" || lb === null || Number.isNaN(Number(lb))) return "Lower boundary is empty — enter a number before running the study.";
      if (ub === "" || ub === null || Number.isNaN(Number(ub))) return "Upper boundary is empty — enter a number before running the study.";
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
    $("#bounds-default-note").textContent = $("#custom-bounds").checked ? "Custom boundaries active" : "Using benchmark defaults";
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
    $("#benchmark-hint").textContent = bench.modality + " · search bounds [" + bench.lb + ", " + bench.ub + "]";
    renderBenchmarkFeature(bench);
  }
  function updateBudget() {
    var n = Number($("#population-input").value) || 30;
    var it = Number($("#iterations-input").value) || 200;
    var runs = Number($("#runs-input").value) || 30;
    var mode = $("#budget-select").value;
    var budget = mode === "fe" ? number.format(n * (it + 1)) + " evaluations" : number.format(it) + " iterations";
    $("#budget-summary").textContent = "Budget: " + budget + " per optimizer per run";
    $("#budget-explainer").textContent = (mode === "fe" ? "Both algorithms use exactly this many evaluations per run; actual counts are in the run table." : "The algorithms may use different evaluation counts; actual counts are in the run table.");
    var total = n * (it + 1) * runs * 2;
    // The tag sits above the run-level table, so once a study is displayed it
    // must read that study's run count — never the form's current value.
    if (!state.result) $("#run-count-tag").textContent = runs + " paired runs";
    if (runs > 10) $("#budget-explainer").textContent += " Estimated work (nominal): " + number.format(total) + " candidate evaluations.";
  }

  // P2-7: one place that updates the study status everywhere it is shown,
  // including the compact status caption in the ≤880px icon rail.
  function setStudyStatus(text) {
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
      toggle.setAttribute("aria-label", expanded ? "Collapse navigation" : "Expand navigation");
      toggle.setAttribute("title", expanded ? "Collapse navigation" : "Expand navigation");
    }
  }
  function setView(name, options) {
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
    $("#menu-button").setAttribute("aria-label", isOpen ? "Close navigation" : "Open navigation");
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
        $("#bounds-default-note").textContent = event.target.checked ? "Custom boundaries active" : "Using benchmark defaults";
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
      card.innerHTML = '<div class="landscape3d-host" hidden></div><canvas aria-hidden="true"></canvas><div class="benchmark-card-copy"><span>' + escapeHtml(bench.modality.split(",")[0]) + '</span><h3>' + escapeHtml(bench.name) + '</h3><p>' + escapeHtml(bench.description) + '</p><code class="benchmark-formula">' + escapeHtml(bench.formula) + '</code><span class="benchmark-hint">Select to inspect →</span></div>';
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
    $("#benchmark-feature-description").textContent = bench.description;
    $("#benchmark-feature-formula").textContent = bench.formula;
    $("#benchmark-feature-bounds").textContent = "[" + bench.lb + ", " + bench.ub + "]";
    $("#benchmark-feature-modality").textContent = bench.modality.split(",")[0];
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
      btn3d.title = supported ? "" : "3D needs WebGL, which this browser can't provide";
    }
    var note = $("#benchmark-section-note");
    if (note) note.textContent = mode === "3d" && supported && window.Landscape3D
      ? "Interactive 3D surfaces · drag the large landscape to rotate · measured runs use all dimensions"
      : "Illustrative 2D slices · measured runs use all dimensions";
    var webglNote = $("#landscape-webgl-note");
    if (webglNote) {
      if (landscape3dLoadFailed) {
        webglNote.hidden = false;
        webglNote.textContent = "3D could not be loaded — check your connection and tap 3D to retry. Landscapes stay in 2D.";
      } else {
        webglNote.hidden = supported;
        webglNote.textContent = "3D surfaces need WebGL — this browser can’t provide it, so landscapes stay in 2D.";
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
    if (mode === "3d" && !landscapeSupported()) { notify("3D surfaces need WebGL — this browser can't provide them.", true); return; }
    try { localStorage.setItem(LANDSCAPE_MODE_KEY, mode); } catch (err) { /* private mode: keep the session-only choice */ }
    if (mode === "2d") disposeLandscape3D();
    applyLandscapeModeUI();
    announce(mode === "3d" ? "3D landscape view on." : "2D landscape view on.");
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
      btn3d.title = !supported ? "3D needs WebGL, which this browser can't provide"
        : (state.snapshot && dim !== 2 && dim !== 3) ? "3D is available for 2- and 3-dimensional searches"
        : "";
    }
    var note = $("#sim-view-note");
    if (note) {
      if (!supported) {
        note.hidden = false;
        note.textContent = "3D needs WebGL — this browser can't provide it, so the simulation stays in 2D.";
      } else if (sim3dLoadFailed) {
        note.hidden = false;
        note.textContent = "3D could not be loaded — check your connection and tap 3D to retry. The simulation stays in 2D.";
      } else if (state.snapshot && dim !== 2 && dim !== 3) {
        var cfgDim = state.config && Number.isFinite(Number(state.config.dim)) ? Number(state.config.dim) : null;
        note.hidden = false;
        note.textContent = "3D is available for 2- and 3-dimensional searches — this one runs in "
          + (cfgDim ? cfgDim + " dimensions" : "more than 3 dimensions") + ", so it stays in 2D.";
      } else if (mode === "3d" && window.Sim3D) {
        note.hidden = false;
        note.textContent = dim === 3
          ? "3D · agents at (x₁, x₂, x₃), colour = fitness · drag to rotate · scroll to zoom"
          : "3D · agents sit on the landscape surface (height = fitness) · drag to rotate · scroll to zoom";
      } else {
        note.hidden = true;
        note.textContent = "";
      }
    }
    var explain = $("#sim-explain p");
    if (explain) {
      if (mode === "3d" && dim === 3) explain.textContent = "Agents are plotted at (x₁, x₂, x₃); colour encodes fitness (lime = low, navy = high). No surface is drawn — at three dimensions the landscape underneath would still be a 2D slice.";
      else if (mode === "3d" && dim === 2) explain.textContent = "Agents sit on the landscape surface — height is log-scaled fitness, so you can watch the population climb and descend.";
      else explain.textContent = "For dimensions above two, the canvas shows the first two coordinates. Fitness is still evaluated in the full configured dimension.";
    }
    syncResetViewButton();
  }
  function setSimMode(mode) {
    if (mode !== "2d" && mode !== "3d") return;
    if (mode === "3d" && !sim3dSupported()) { notify("3D needs WebGL — this browser can't provide it.", true); return; }
    if (mode === "3d" && state.snapshot && simDim(state.snapshot) !== 2 && simDim(state.snapshot) !== 3) {
      notify("3D is available for 2- and 3-dimensional searches.", true); return;
    }
    try { localStorage.setItem(SIM3D_MODE_KEY, mode); } catch (err) { /* private mode: keep the session-only choice */ }
    if (mode === "2d") disposeSim3D();
    applySimModeUI();
    announce(mode === "3d" ? "3D simulation view on." : "2D simulation view on.");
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
      announce("3D view reset to the default angle.");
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
    if(!series||!series.SSA||!series.HHO){container.innerHTML='<div class="chart-empty">Run a study to see convergence.</div>';return;}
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
    var xlabels='<text x="'+left+'" y="'+(height-7)+'" fill="#77736c" font-size="10">0</text><text x="'+(left+innerW/2)+'" y="'+(height-7)+'" text-anchor="middle" fill="#77736c" font-size="10">FUNCTION EVALUATIONS</text><text x="'+(width-right)+'" y="'+(height-7)+'" text-anchor="end" fill="#77736c" font-size="10">'+escapeHtml(number.format(series.SSA.x[series.SSA.x.length-1]||0))+'</text>';
    container.innerHTML='<svg viewBox="0 0 '+width+' '+height+'" role="img" aria-label="Median best-so-far fitness across function evaluations">'+grid+paths+xlabels+'</svg>';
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
      var stdCell=Number(row.Std)===0?"0 (all runs identical)":fmt(row.Std);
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
    $("#insights-status").textContent="RESULTS READY";
    $("#result-context-title").textContent=cfg.benchmark+" · "+cfg.dim+" dimensions";
    $("#result-context-copy").textContent=cfg.runs+" paired runs · "+cfg.pop_size+" agents · seed "+cfg.seed+" · "+(cfg.budget_mode==="fe"?"FE budget "+number.format(cfg.fe_budget)+" (equal for both algorithms; actual counts in the table)":"equal iterations");
    var meanWinner="Tie", ssaMean, hhoMean;
    result.summary.forEach(function(row){if(row.algorithm==="SSA")ssaMean=row.Mean;if(row.algorithm==="HHO")hhoMean=row.Mean;});
    if(ssaMean<hhoMean)meanWinner="SSA";else if(hhoMean<ssaMean)meanWinner="HHO";
    var success=Math.max.apply(null,result.summary.map(function(row){return Number(row["Success rate (%)"]||0);}));
    var fitnessSig=result.verdict["Better fitness"]==="SSA"||result.verdict["Better fitness"]==="HHO";
    var overallUndetermined=overall==="Not determined";
    var overallNote=overallUndetermined?(result.wilcoxon.n_pairs<6?"Too few runs for a verdict":"No overall winner — fitness difference not significant"):"Score "+result.score.SSA+" : "+result.score.HHO+" — fitness ×2, speed / consistency / time ×1";
    var kpis=[
      ["OVERALL SCORE",overall,overallNote,"kpi-dark"],
      ["LOWER MEAN FITNESS",meanWinner,meanWinner==="Tie"?"Similar measured means":meanWinner+" has lower mean final fitness"+(fitnessSig?"":" — not statistically significant"),""],
      ["PAIRED RUNS",number.format(cfg.runs),cfg.runs<6?"Too few runs for a Wilcoxon test":cfg.runs<30?"Preview depth — use 30 for a stable comparison":"Recommended statistical depth",""],
      ["BEST SUCCESS RATE",fmt(success,3)+"%","Error ≤ "+fmt(cfg.success_tol,2),""]];
    $("#results-kpis").innerHTML=kpis.map(function(item){return '<div class="kpi-card '+item[3]+'"><span>'+item[0]+'</span><strong>'+escapeHtml(item[1])+'</strong><small>'+escapeHtml(item[2])+'</small></div>';}).join("");
    renderChart(result.curves);
    $("#chart-budget-caption").textContent=cfg.budget_mode==="fe"?number.format(cfg.fe_budget)+" FE budget":"Equal iterations";
    var win=overall==="SSA"||overall==="HHO"?overall:"Not determined";
    $("#verdict-lead").innerHTML='<span>'+(overallUndetermined?"OVERALL VERDICT":"WEIGHTED OUTCOME")+'</span><strong>'+escapeHtml(win)+'</strong>';
    var v=result.verdict;
    // P2-42: show the median FEs-to-99% numbers the verdict is decided on,
    // so the reader can check why the row was awarded.
    var fes99={};
    result.summary.forEach(function(row){fes99[row.algorithm]=row["Median FEs to 99% of improvement"];});
    var entries=[
      ["Paired final fitness",v["Better fitness"]],
      ["Faster to 99% improvement (median FEs — SSA "+fesFmt(fes99.SSA)+", HHO "+fesFmt(fes99.HHO)+")",v["Fewer FEs to 99% of improvement"]],
      ["More consistent",v["More consistent (lower std)"]],
      ["Less execution time",v["Less execution time"]]
    ];
    $("#verdict-list").innerHTML=entries.map(function(entry){return '<div class="verdict-row"><span>'+escapeHtml(entry[0])+'</span><strong>'+escapeHtml(entry[1])+'</strong></div>';}).join("");
    var wx=result.wilcoxon;
    $("#wilcoxon-note").textContent=wx.interpretation+" (α = "+wx.alpha+", "+wx.n_pairs+" pairs). Each benchmark is tested separately at α = 0.05 with no multiple-comparison correction.";
    renderSummaryRows(result.summary);
    renderRunRows(result.rows);
    $("#run-count-tag").textContent = cfg.runs + " paired runs";
    $("#overview-result-empty").hidden=true;
    $("#overview-result").hidden=false;
    $("#overview-run-status").classList.add("has-run");
    $("#overview-run-status").innerHTML="<i></i> Latest study complete";
    $("#overview-result").innerHTML='<div class="overview-result-row"><div class="overview-mini"><span>Overall outcome</span><strong>'+escapeHtml(overall)+'</strong></div><div class="overview-mini"><span>Benchmark</span><strong>'+escapeHtml(cfg.benchmark)+'</strong></div><div class="overview-mini"><span>Paired runs</span><strong>'+number.format(cfg.runs)+'</strong></div></div>';
    setStudyStatus("Study complete · "+cfg.benchmark);
    $("#sidebar-study-count").textContent=number.format(cfg.runs);
    $("#report-download").disabled=false;
    $("#report-csv").disabled=false;
    $("#insight-csv").disabled=false;
    $("#report-help").textContent="Current report includes "+cfg.benchmark+" results.";
    localStorage.setItem("nic-lab-job",state.jobId||"");
    if(localStorage.getItem("nic-lab-active-job")===state.jobId)localStorage.removeItem("nic-lab-active-job");
  }

  async function onRun(event) {
    event.preventDefault();
    var sharedActiveJob=localStorage.getItem("nic-lab-active-job");
    if(state.jobRequestBusy||state.jobRestoreBusy||state.activeJobId||sharedActiveJob){
      if(sharedActiveJob&&sharedActiveJob!==state.activeJobId)restoreLastJob();
      notify("An experiment is already running. Wait for it to finish before starting another.",true);return;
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
    if(config.lb!==null&&config.ub!==null&&config.lb>=config.ub){error.textContent="Lower boundary must be smaller than upper boundary.";error.hidden=false;announce("Lower boundary must be smaller than upper boundary.");return;}
    var runEpoch=++state.jobEpoch;
    state.jobRequestBusy=true;
    state.activeJobId=null;
    persistConfig();
    if(pendingConfigChanged)notify("Recovering an earlier submission before running the edited settings.");
    $("#run-button").disabled=true;
    $("#run-button").innerHTML="Running paired study <span>…</span>";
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
      if(!started){if(localStorage.getItem("nic-lab-active-job"))restoreLastJob();notify("Another browser tab is already submitting or running an experiment.",true);return;}
      if(runEpoch!==state.jobEpoch)return;
      var benchName=(state.meta.benchmarks.find(function(b){return b.key===config.func_key;})||{}).name||config.func_key;
      announce("Paired study started: "+benchName+", "+config.runs+" paired runs.");
      var completed=await pollJob(started.id,runEpoch);
      if(!completed){if(runEpoch===state.jobEpoch){state.activeJobId=null;state.jobEpoch++;restoreLastJob();}return;}
      if(runEpoch!==state.jobEpoch)return;
      if(pendingConfigChanged){setView("workbench");notify("The earlier experiment was recovered. Click Run paired study again to start your edited settings.");return;}
      setView("insights");
      notify("Paired study complete. Overall outcome: "+overallOutcomeText()+". Your measured results are ready.");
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
      $("#run-button").innerHTML="Run paired study <span>→</span>";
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
    while(!settled){
      var job;
      try{job=await request("/api/v1/jobs/"+jobId);}
      catch(err){
        if((epoch!=null&&epoch!==state.jobEpoch)||state.activeJobId!==jobId||localStorage.getItem("nic-lab-active-job")!==jobId)return false;
        if(err.status===404)throw err;
        $("#run-stage").textContent="Reconnecting to local experiment";
        await new Promise(function(resolve){setTimeout(resolve,700);});
        continue;
      }
      if((epoch!=null&&epoch!==state.jobEpoch)||state.activeJobId!==jobId||localStorage.getItem("nic-lab-active-job")!==jobId)return false;
      var percent=Math.round((job.progress||0)*100);
      $("#run-progress-bar").style.width=Math.max(2,percent)+"%";
      $("#run-percent").textContent=percent+"%";
      $("#run-stage").textContent=job.message||"Working";
      // W3-5: announce progress milestones only (the per-poll stage text
      // is not live — announcing every poll would spam a screen reader).
      [25,50,75].forEach(function(m){if(percent>=m&&!announcedMilestones[m]){announcedMilestones[m]=true;announce("Study "+m+"% complete.");}});
      setStudyStatus(job.state==="complete"?"Study complete":"Running · "+job.state);
      if(job.state==="complete"){state.jobId=jobId;state.activeJobId=null;renderResult(job.result);settled=true;}
      else if(job.state==="error"){var failure=new Error(job.message||"Experiment failed.");failure.jobTerminal=true;throw failure;}
      else await new Promise(function(resolve){setTimeout(resolve,450);});
    }
    $("#run-progress").hidden=true;
    return true;
  }

  function simulationPayload() {
    var config=readConfig();
    config.func_key=$("#sim-benchmark").value||config.func_key;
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
    $("#sim-play").setAttribute("aria-label",state.playing?"Pause simulation":"Play simulation");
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
    $("#simulation-title").textContent=snapshot.algorithm+" · "+(state.meta.benchmarks.find(function(b){return b.key===snapshot.benchmark;})||{}).name;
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
    $("#sim-progress-label").textContent=snapshot.done?"Search budget reached":Math.round(snapshot.progress*100)+"% of search budget";
    $("#sim-overlay").hidden=true;
    $("#sim-start").textContent="Restart population";
    syncSimulationControls();
    setStudyStatus("Live simulation · "+snapshot.algorithm);
    if(state.simulationId)localStorage.setItem("nic-lab-simulation",state.simulationId);
    // W3-5: announce completion once, on the not-done -> done transition
    // (the per-frame iteration counter is deliberately not live).
    if(snapshot.done&&(!previous||!previous.done))announce("Simulation complete: "+snapshot.algorithm+" reached the search budget at iteration "+number.format(snapshot.iteration)+", best fitness "+fmt(snapshot.best_fit,4)+".");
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
    $("#sim-play").setAttribute("aria-label","Play simulation");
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
    $("#simulation-title").textContent="Ready to initialize";
    $("#sim-iteration").textContent="—";
    $("#sim-fitness").textContent="—";
    $("#sim-fes").textContent="—";
    $("#sim-spread").textContent="—";
    disposeSim3D();
    var zoomBadge=$("#canvas-zoom");
    if(zoomBadge){zoomBadge.hidden=true;zoomBadge.textContent="";}
    $("#sim-progress-bar").style.width="0%";
    $("#sim-progress-label").textContent="Awaiting a population";
    $("#sim-overlay").hidden=false;
    $("#sim-start").textContent="Initialize population";
    syncSimulationControls();
    setStudyStatus("Ready to initialize");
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
    if (state.snapshot) announce("Simulation paused at iteration " + number.format(state.snapshot.iteration) + ".");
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
    $("#sim-play").setAttribute("aria-label","Pause simulation");
    syncSimulationControls();
    maybePrefetchSimulation();
    scheduleSimulationFrame();
    announce("Simulation playing: "+state.snapshot.algorithm+".");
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
      if(epoch===state.simulationEpoch&&simId===state.simulationId){updateSimulation(snapshot,true);resetSim3DView();announce("Simulation reset.");}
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
      if(xl)xl.textContent=simDim(snapshot)===3?"x₁ → · x₂ · x₃ · colour = fitness":"x₁ → · x₂ · height = fitness";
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
      if(overlapping){zoomBadge.hidden=false;zoomBadge.textContent=points.length+" AGENTS OVERLAPPING";}
      else if(zoom>1.2){zoomBadge.hidden=false;zoomBadge.textContent="ZOOM ×"+zoom.toFixed(1);}
      else{zoomBadge.hidden=true;zoomBadge.textContent="";}
    }
    drawLandscape($("#simulation-canvas"),snapshot.benchmark,lo,hi,points,snapshot.best_pos,state.simTrails);
    if(bench){$("#canvas-xlabel").textContent="x₁ · "+bench.name;$("#canvas-ylabel").textContent="x₂ ↑";}
  }

  function downloadCsv() {
    if(!state.jobId){notify("Run an experiment before exporting run data.",true);return;}
    window.location.href="/api/v1/jobs/"+state.jobId+"/results.csv";
  }
  function downloadReport() {
    if(!state.jobId){notify("Run an experiment before building a report.",true);return;}
    var params=new URLSearchParams({author:$("#report-author").value,institution:$("#report-institution").value});
    notify("Building the report from measured results.");
    window.location.href="/api/v1/jobs/"+state.jobId+"/report.pdf?"+params.toString();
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
    $("#run-stage").textContent="Preparing paired populations";
  }
  function restoreCompletedJob(jobId,epoch,attempt) {
    request("/api/v1/jobs/"+jobId).then(function(job){
      if(epoch!==state.jobEpoch||localStorage.getItem("nic-lab-job")!==jobId)return;
      if(job.state==="complete"){state.jobId=jobId;renderResult(job.result);}
      else if(job.state==="error"){localStorage.removeItem("nic-lab-job");notify(job.message||"The saved experiment did not complete.",true);}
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
      if(job.state==="complete"){state.jobId=jobId;state.activeJobId=null;renderResult(job.result);}
      else if(job.state==="running"||job.state==="queued"){
        if(localStorage.getItem("nic-lab-active-job")!==jobId){localStorage.removeItem("nic-lab-job");localStorage.setItem("nic-lab-active-job",jobId);}
        state.activeJobId=jobId;setStudyStatus("Experiment in progress");$("#run-progress").hidden=false;
        pollJob(jobId,epoch).then(function(completed){
          if(completed&&epoch===state.jobEpoch&&state.jobId===jobId)notify("The saved local experiment is complete. Overall outcome: "+overallOutcomeText()+".");
          else if(!completed&&epoch===state.jobEpoch){if(state.activeJobId===jobId)state.activeJobId=null;restoreLastJob();}
        }).catch(function(err){
          if(epoch===state.jobEpoch&&state.activeJobId===jobId){
            if(err.jobTerminal||err.status===404){state.activeJobId=null;if(localStorage.getItem("nic-lab-active-job")===jobId)localStorage.removeItem("nic-lab-active-job");restoreLastJob();}
            else{$("#run-stage").textContent="Reconnecting to local experiment";window.setTimeout(function(){if(epoch===state.jobEpoch&&state.activeJobId===jobId)restoreStoredJob(jobId,epoch);},800);}
            notify(err.message,true);
          }
        });
      } else {
        if(state.activeJobId===jobId)state.activeJobId=null;
        if(localStorage.getItem("nic-lab-active-job")===jobId)localStorage.removeItem("nic-lab-active-job");
        if(localStorage.getItem("nic-lab-job")===jobId)localStorage.removeItem("nic-lab-job");
        restoreLastJob();
        notify(job.message||"The saved experiment did not complete.",true);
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
          setStudyStatus("Reconnecting to saved experiment");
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
      wireLandscapeToggle();
      applyLandscapeModeUI();
      wireSimToggle();
      applySimModeUI();
      state.meta=await request("/api/v1/meta");
      renderBenchmarks();
      var saved=null;
      try{saved=JSON.parse(localStorage.getItem("nic-lab-config")||"null");}catch(_err){saved=null;}
      setConfig(saved||state.meta.defaults);
      $("#sim-benchmark").value=state.config.func_key;
      syncRoute(true);
      drawHero();
      restoreLastJob();
      restoreLastSimulation();
      window.addEventListener("resize",function(){clearTimeout(state.resizeTimer);state.resizeTimer=setTimeout(resizeCanvases,120);});
    } catch(err) {
      document.body.innerHTML='<main class="fatal"><h1>NIC Lab could not connect.</h1><p>'+escapeHtml(err.message)+'</p><p>Start the local server with <code>python app.py</code>.</p></main>';
    }
  }
  initialize();
}());
