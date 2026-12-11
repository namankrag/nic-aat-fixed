/* Sim3D — 3D Live Simulation view (3D Phase 2b).
 *
 * Renders the live population in 3D with Three.js, following the same
 * patterns as Landscape3D (vendored Three.js r128, on-demand rendering,
 * ResizeObserver, full dispose()). It never touches the 2D drawLandscape()
 * code, the Benchmarks 3D code, or the PDF code.
 *
 * Two modes, both honest about what they show:
 *  - d=2: agents sit ON the benchmark surface at height = log-scaled
 *    fitness, using the same log1p heights, lime -> purple -> navy LUT
 *    and world mapping as Landscape3D — the surface is the true
 *    landscape, and the marker heights are the measured per-agent
 *    fitness the API sends (snapshot.fitness), so a marker never floats
 *    off the surface it stands on.
 *  - d=3: agents at (x1, x2, x3) in a bounds cube over a faint grid,
 *    coloured by log-scaled fitness through the same LUT (frame-max
 *    normalised; the colour is per-frame relative, not absolute).
 * At d>3 there is no 3D view at all (the caller disables the toggle) —
 * any 3D plot there would still be a projection.
 *
 * Rendering is on demand, not a permanent rAF loop: one render per
 * setFrame() and one on every OrbitControls change — minus repeats
 * with no state change, which render() now skips by signature
 * (Fix P1-D). The simulation's own
 * rAF loop already calls drawSimulation() per frame while playing, so
 * setFrame() is where the render happens.
 *
 * 3D auto-zoom mirrors the 2D auto-zoom (Wave 3): the camera target
 * eases toward the population bounding-box centre and the distance eases
 * toward the box span, and both ease back to the full-bounds view when
 * the population spreads out again. A user grab (rotate/zoom) pauses
 * the auto-zoom for 2.5 s so it never fights the user's hands.
 *
 * If WebGL is unavailable (or Three.js failed to load), create()
 * returns null and the caller must fall back to the existing 2D canvas.
 * If the WebGL context is lost later (Fix D2), the view shows a
 * "3D view lost — restoring…" note, recovers on webglcontextrestored,
 * and otherwise rebuilds the renderer on a fresh canvas after a short
 * wait.
 *
 * API (global `Sim3D`):
 *   Sim3D.isSupported() -> boolean
 *   Sim3D.create(container, options) -> handle | null
 *     options: { key, low, high, dim (2|3), algorithm ("SSA"|"HHO") }
 *     handle:  { setFrame(frame, trails), resize(), dispose(), resetView(),
 *                dim, key }
 *       resetView() restores the default camera orientation (Fix D) and
 *       settles it with damping disabled (Fix D2) so leftover damping
 *       momentum cannot drag the camera back to a grazing angle — the
 *       polar angle is also clamped to 80 deg so the camera can never go
 *       fully edge-on, where the surface would occlude every marker.
 *       frame: { positions, positions3d, fitness, best_pos, best_pos3d,
 *                algorithm }
 *       trails: array of older position arrays (oldest first), each
 *         2-coord (d=2) or 3-coord (d=3); drawn faintly behind.
 *   Sim3D.objective(key, x, y) -> number (the benchmark formulas)
 */
(function (global) {
  "use strict";

  var WORLD = 2.0;          /* x/z extent of the scene in world units */
  var HEIGHT = 1.4;         /* max surface height in world units */
  var CAMERA_POS = [2.4, 2.1, 2.9];
  var TARGET_Y = 0.35;
  /* Fix D: the polar clamp was 0.495*PI (~89 deg) — nearly edge-on.
     At that angle the surface occludes every agent marker, and
     autoZoom() only eases target + distance, never the angle, so a
     grazed camera could never recover. 80 deg still allows a low
     orbit but keeps markers readable; the default view sits at ~65 deg,
     so the clamp never touches it. */
  var MAX_POLAR_ANGLE = Math.PI * 4 / 9; /* 80 deg */
  var DEFAULT_DIST = Math.sqrt(
    Math.pow(CAMERA_POS[0], 2) + Math.pow(CAMERA_POS[1] - TARGET_Y, 2) + Math.pow(CAMERA_POS[2], 2));
  var GRID_DEFAULT = 72;    /* surface grid points per axis (Fix P1-D:
                               100 -> 72 = 5,184 verts / ~10,082 tris vs
                               10,000 / 19,602, ~49% fewer surface tris;
                               the agents are the subject here, and at
                               phone canvas sizes the coarser mesh is
                               visually indistinguishable. Benchmarks
                               landscapes keep 100 — static, looks first.) */
  var MAX_TRAILS = 8;
  var AUTOZOOM_PAUSE_MS = 2500;

  /* Identical to objective() in app.js / landscape3d.js. */
  function objective(key, x, y) {
    if (key === "rastrigin") return 20 + x * x - 10 * Math.cos(2 * Math.PI * x) + y * y - 10 * Math.cos(2 * Math.PI * y);
    if (key === "rosenbrock") return 100 * Math.pow(y - x * x, 2) + Math.pow(1 - x, 2);
    if (key === "ackley") return -20 * Math.exp(-0.2 * Math.sqrt((x * x + y * y) / 2)) - Math.exp((Math.cos(2 * Math.PI * x) + Math.cos(2 * Math.PI * y)) / 2) + 20 + Math.E;
    return x * x + y * y;
  }

  /* Same lime -> purple -> navy LUT as terrainBackground() / Landscape3D. */
  /* DEMO FIX F1: i18nText MUST live at module scope. The i18n wave
     defined it inside the surfaceLut IIFE below, so makeLossNote()
     (called from create()) and the context-loss handlers threw
     ReferenceError — 3D never created live. Defensive: never throw,
     fall back to the English string if the pack lookup fails or
     returns the raw key. */
  function i18nText(key, fallback) {
    try {
      if (global.NicI18n && typeof global.NicI18n.t === "function") {
        var text = global.NicI18n.t(key);
        if (text && text !== key) return text;
      }
    } catch (err) { /* fall through to fallback */ }
    return fallback;
  }

  var surfaceLut = (function () {
    var colors = new Uint8Array(256 * 3), lime = [201, 244, 90], purple = [182, 122, 232], navy = [25, 29, 53];
    for (var i = 0; i < 256; i++) {
      var t = i / 255, left = t < 0.52 ? lime : purple, right = t < 0.52 ? purple : navy;
      var part = t < 0.52 ? t / 0.52 : (t - 0.52) / 0.48;
      for (var channel = 0; channel < 3; channel++) colors[i * 3 + channel] = Math.round(left[channel] + (right[channel] - left[channel]) * part);
    }
    return colors;
  })();

  function lutColor(n, out) {
    var ci = Math.min(255, Math.max(0, Math.round(n * 255))) * 3;
    out[0] = surfaceLut[ci] / 255;
    out[1] = surfaceLut[ci + 1] / 255;
    out[2] = surfaceLut[ci + 2] / 255;
    return out;
  }

  /* Round sprite so Points read as dots, not squares. */
  var spriteTexture = null;
  function roundSprite(THREE) {
    if (spriteTexture) return spriteTexture;
    var c = document.createElement("canvas");
    c.width = 64; c.height = 64;
    var ctx = c.getContext("2d");
    var g = ctx.createRadialGradient(32, 32, 2, 32, 32, 30);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.55, "rgba(255,255,255,1)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 64, 64);
    spriteTexture = new THREE.CanvasTexture(c);
    return spriteTexture;
  }

  /* DEMO FIX F1: cached probe, context released — see landscape3d.js. */
  var supportedCache = null;
  function isSupported() {
    if (supportedCache !== null) return supportedCache;
    if (global.Landscape3D && global.Landscape3D.isSupported) {
      try { supportedCache = !!global.Landscape3D.isSupported(); return supportedCache; }
      catch (err) { /* fall through */ }
    }
    if (!global.THREE || !global.THREE.WebGLRenderer) return false;
    try {
      var c = document.createElement("canvas");
      var gl = c.getContext("webgl") || c.getContext("experimental-webgl");
      supportedCache = !!gl;
      if (gl) {
        var ext = gl.getExtension("WEBGL_lose_context");
        if (ext) ext.loseContext();
      }
    } catch (err) {
      supportedCache = false;
    }
    return supportedCache;
  }

  function create(container, options) {
    if (!container || !isSupported()) return null;
    var opts = options || {};
    var key = opts.key || "sphere";
    var low = Number(opts.low), high = Number(opts.high);
    if (!Number.isFinite(low) || !Number.isFinite(high) || high <= low) return null;
    var dim = opts.dim === 3 ? 3 : 2;
    var algorithm = opts.algorithm === "HHO" ? "HHO" : "SSA";
    var THREE = global.THREE;

    var handle = { container: container, key: key, dim: dim, setFrame: setFrame, resize: resize, dispose: dispose, resetView: resetView };
    var renderer = null, scene = null, camera = null, controls = null;
    var surface = null, wire = null, gridHelper = null;
    var agentPoints = null, agentCapacity = 0, bestMarker = null;
    var trailClouds = []; /* [{points, capacity}] oldest first, max MAX_TRAILS */
    var observer = null, disposed = false, maxV = 1;
    var width = 0, height = 0, lastUserInteract = 0;
    var tmpColor = [0, 0, 0];

    /* Fix D2: WebGL context-loss recovery. Three r128 re-initialises
       itself on webglcontextrestored, but a lost context is not always
       restored by the browser (SwiftShader may never fire the event),
       and with no handler the view stayed blank forever — Reset view
       could not fix it, only a 2D->3D recreation (fresh context) could.
       The handlers below show a note while the view is lost, recover
       on restore, and otherwise rebuild the renderer on a fresh canvas
       after a short wait. */
    var contextLost = false, restoreTimer = null, lossNote = null;
    /* DEMO FIX F1: a renderer created while the host is hidden may
       never present its canvas (drawn buffer, blank navy on screen —
       reproduced with the Benchmarks cards). On the first visible
       resize, swap to a fresh renderer/canvas via the context-loss
       rebuild path, which presents correctly. */
    var createdHidden = !(container.clientWidth && container.clientHeight);
    var hiddenSwapDone = false;
    var RESTORE_WAIT_MS = 3000; /* then rebuild on a fresh canvas */

    /* Fix P1-D: skip redundant renders. render() is called from
       several paths that can repeat within one tick with nothing
       changed (setFrame's trailing render after a controls 'change'
       render; the app redraw loop re-sending the same snapshot during
       a network stall or while paused). Each repeat is a full
       fill-heavy WebGL pass on a phone. render() therefore compares
       a signature of everything that affects the picture — current
       frame input references, camera position + target, canvas size,
       and an epoch bumped whenever the canvas itself is blanked
       (context loss / renderer rebuild) — and no-ops when it matches
       the last actual render. Anything real still renders: a new or
       interpolated frame arrives as a new positions array, orbit /
       damping / auto-zoom move the camera (rounded to 1e-4 world
       units, far below a visible step, so the damping tail stops
       re-rendering once motion is imperceptible), resize changes the
       size, and context restore bumps the epoch. */
    var lastSig = null, renderEpoch = 0, curFrame = null;

    function round4(v) { return Math.round(v * 10000); }

    function currentSig() {
      var f = curFrame || {};
      return {
        epoch: renderEpoch, w: width, h: height,
        cx: round4(camera.position.x), cy: round4(camera.position.y),
        cz: round4(camera.position.z),
        tx: round4(controls.target.x), ty: round4(controls.target.y),
        tz: round4(controls.target.z),
        pts: f.pts || null, trails: f.trails || null,
        trailsLen: f.trailsLen || 0, lastTrail: f.lastTrail || null,
        fitness: f.fitness || null, best: f.best || null,
        bestFit: f.bestFit, algo: f.algo || null
      };
    }

    function sigEqual(a, b) {
      return a.epoch === b.epoch && a.w === b.w && a.h === b.h &&
        a.cx === b.cx && a.cy === b.cy && a.cz === b.cz &&
        a.tx === b.tx && a.ty === b.ty && a.tz === b.tz &&
        a.pts === b.pts && a.trails === b.trails &&
        a.trailsLen === b.trailsLen && a.lastTrail === b.lastTrail &&
        a.fitness === b.fitness && a.best === b.best &&
        a.bestFit === b.bestFit && a.algo === b.algo;
    }

    function setupRendererDom() {
      renderer.setClearColor(0x191d35, 1);
      /* Fix P1-D: cap 1.5, matching the 2D canvas (was 2). On a
         high-DPR phone that is ~44% fewer pixels to shade + resolve
         (1.5^2 / 2^2 = 0.5625) for a barely visible softness. */
      renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 1.5));
      renderer.domElement.style.display = "block";
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      renderer.domElement.setAttribute("aria-hidden", "true");
      container.appendChild(renderer.domElement);
      /* Keep the loss note above the canvas: a rebuild appends a new
         canvas after it in DOM order. */
      if (lossNote) container.appendChild(lossNote);
    }

    function makeControls() {
      var c = new THREE.OrbitControls(camera, renderer.domElement);
      c.target.set(0, TARGET_Y, 0);
      c.enableDamping = true;
      c.dampingFactor = 0.08;
      c.enablePan = false;   /* keep the scene centred; pan loses it */
      c.autoRotate = false;
      c.minDistance = 1.6;
      c.maxDistance = 8;
      c.maxPolarAngle = MAX_POLAR_ANGLE;  /* Fix D: never fully edge-on */
      c.addEventListener("change", render);
      c.addEventListener("start", function () { lastUserInteract = performance.now(); });
      return c;
    }

    function attachContextHandlers() {
      if (!renderer) return;
      renderer.domElement.addEventListener("webglcontextlost", onContextLost, false);
      renderer.domElement.addEventListener("webglcontextrestored", onContextRestored, false);
    }

    function detachContextHandlers() {
      if (!renderer) return;
      renderer.domElement.removeEventListener("webglcontextlost", onContextLost, false);
      renderer.domElement.removeEventListener("webglcontextrestored", onContextRestored, false);
    }

    /* The host (.sim3d-host) is absolutely positioned with overflow
       hidden, so an absolutely positioned pill stays inside the view. */
    function makeLossNote() {
      if (lossNote) return lossNote;
      var note = document.createElement("div");
      note.setAttribute("role", "status");
      note.textContent = i18nText("common.viewLostRestoring", "3D view lost — restoring…");
      note.style.cssText = "position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);padding:8px 14px;border-radius:999px;background:rgba(10,12,28,0.88);color:#f2f4ff;font:600 13px/1.4 system-ui,sans-serif;pointer-events:none;white-space:nowrap;z-index:5";
      note.hidden = true;
      container.appendChild(note);
      lossNote = note;
      return note;
    }

    function onContextLost(event) {
      if (disposed) return;
      /* preventDefault is what makes restoration possible at all: without
         it the spec lets the browser destroy the context permanently.
         (Three's own handler does this too; ours is what lets the app
         react — show the note and schedule a rebuild.) */
      if (event) event.preventDefault();
      if (contextLost) return;
      contextLost = true;
      renderEpoch++; /* Fix P1-D: canvas is blank now; force next render */
      try { makeLossNote().hidden = false; } catch (err) { /* DEMO FIX F1: loss handler must never throw */ }
      if (restoreTimer) { clearTimeout(restoreTimer); restoreTimer = null; }
      restoreTimer = setTimeout(function () {
        restoreTimer = null;
        try { if (!disposed && contextLost) rebuildRenderer(); } catch (err) { /* DEMO FIX F1: never throw */ }
      }, RESTORE_WAIT_MS);
    }

    function onContextRestored() {
      if (disposed) return;
      if (restoreTimer) { clearTimeout(restoreTimer); restoreTimer = null; }
      if (!contextLost) return;
      /* Three r128 re-initialises its own GL state on restore; the scene
         graph (meshes, geometries, materials) is intact, so one render
         is enough to bring the view back. */
      contextLost = false;
      if (lossNote) lossNote.hidden = true;
      render();
    }

    /* Fix D2 fallback: when the browser never restores the context, build
       a fresh renderer + controls on a new canvas in the same container.
       The scene graph is plain JS objects, so Three re-uploads the
       buffers/textures to the new context on the next render; the camera
       position + target are preserved so the view does not jump. */
    function rebuildRenderer() {
      if (disposed || !contextLost) return;
      var savedPos = camera ? camera.position.clone() : null;
      var savedTarget = controls ? controls.target.clone() : null;
      if (controls) {
        controls.removeEventListener("change", render);
        controls.dispose();
        controls = null;
      }
      if (renderer) {
        detachContextHandlers();
        try { renderer.dispose(); renderer.forceContextLoss(); }
        catch (err) { /* already lost */ } /* DEMO FIX F1: free the old context slot */
        if (renderer.domElement && renderer.domElement.parentNode === container) {
          container.removeChild(renderer.domElement);
        }
        renderer = null;
      }
      try {
        renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
      } catch (err) {
        /* No fresh context available (e.g. the browser is out of WebGL
           contexts): keep the note up, now telling the user the manual
           recovery — toggling 2D/3D recreates the whole handle. */
        if (lossNote) lossNote.textContent = i18nText("simulation.viewLostSwitch", "3D view lost — switch to 2D and back to restore it.");
        return;
      }
      setupRendererDom();
      attachContextHandlers();
      controls = makeControls();
      if (savedPos) camera.position.copy(savedPos);
      if (savedTarget) controls.target.copy(savedTarget);
      contextLost = false;
      renderEpoch++; /* Fix P1-D: fresh canvas is blank; force render */
      if (lossNote) { lossNote.hidden = true; lossNote.textContent = i18nText("common.viewLostRestoring", "3D view lost — restoring…"); }
      width = 0; height = 0; /* force resize() to size the new renderer */
      resize();
      render();
    }

    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    } catch (err) {
      return null;
    }
    makeLossNote();
    setupRendererDom();
    attachContextHandlers();

    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
    camera.position.set(CAMERA_POS[0], CAMERA_POS[1], CAMERA_POS[2]);
    scene.add(new THREE.AmbientLight(0xffffff, 0.75));
    var sun = new THREE.DirectionalLight(0xffffff, 0.55);
    sun.position.set(2, 4, 3);
    scene.add(sun);

    controls = makeControls();

    function heightAt(x, y) {
      var v = Math.log1p(Math.max(0, objective(key, x, y)));
      return (v / maxV) * HEIGHT;
    }

    /* Same world mapping as Landscape3D: x -> wx, y -> wz, height -> +y.
       When the measured per-agent fitness is supplied it sets the height
       directly (log1p, same maxV as the surface); otherwise the height
       is re-evaluated from the objective — identical values, since the
       server's fitness IS the objective at that position. */
    function world2(x, y, lift, fitness) {
      var h;
      if (fitness !== undefined && fitness !== null && Number.isFinite(Number(fitness))) {
        h = (Math.log1p(Math.max(0, Number(fitness))) / maxV) * HEIGHT;
      } else {
        h = heightAt(x, y);
      }
      return [
        ((x - low) / (high - low) - 0.5) * WORLD,
        h + (lift || 0),
        (0.5 - (y - low) / (high - low)) * WORLD
      ];
    }
    function world3(x, y, z) {
      return [
        ((x - low) / (high - low) - 0.5) * WORLD,
        ((z - low) / (high - low)) * HEIGHT,
        (0.5 - (y - low) / (high - low)) * WORLD
      ];
    }

    function buildSurface() {
      var grid = GRID_DEFAULT, nx = grid, ny = grid, ix, iy;
      var positions = new Float32Array(nx * ny * 3);
      var colors = new Float32Array(nx * ny * 3);
      var values = new Float32Array(nx * ny);
      maxV = 0;
      for (iy = 0; iy < ny; iy++) {
        for (ix = 0; ix < nx; ix++) {
          var x = low + (ix / (nx - 1)) * (high - low);
          var y = high - (iy / (ny - 1)) * (high - low);
          var v = Math.log1p(Math.max(0, objective(key, x, y)));
          values[iy * nx + ix] = v;
          if (v > maxV) maxV = v;
        }
      }
      if (!(maxV > 0)) maxV = 1;
      for (iy = 0; iy < ny; iy++) {
        for (ix = 0; ix < nx; ix++) {
          var x2 = low + (ix / (nx - 1)) * (high - low);
          var y2 = high - (iy / (ny - 1)) * (high - low);
          var n = values[iy * nx + ix] / maxV;
          var wx = ((x2 - low) / (high - low) - 0.5) * WORLD;
          var wz = (0.5 - (y2 - low) / (high - low)) * WORLD;
          var vi = (iy * nx + ix) * 3;
          positions[vi] = wx;
          positions[vi + 1] = n * HEIGHT;
          positions[vi + 2] = wz;
          lutColor(n, tmpColor);
          colors[vi] = tmpColor[0];
          colors[vi + 1] = tmpColor[1];
          colors[vi + 2] = tmpColor[2];
        }
      }
      var indices = [];
      for (iy = 0; iy < ny - 1; iy++) {
        for (ix = 0; ix < nx - 1; ix++) {
          var a = iy * nx + ix, b = a + 1, c = a + nx, d = c + 1;
          indices.push(a, c, b, b, c, d);
        }
      }
      var geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
      geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
      geometry.setIndex(indices);
      geometry.computeVertexNormals();
      surface = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
        vertexColors: true, side: THREE.DoubleSide, roughness: 0.85, metalness: 0.0
      }));
      scene.add(surface);
      wire = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
        wireframe: true, color: 0xffffff, transparent: true, opacity: 0.16
      }));
      scene.add(wire);
    }

    function buildGrid() {
      /* d=3: a faint reference grid on the y=0 plane; the agents float
         above it at height = x3, so the grid is the x1-x2 floor. */
      gridHelper = new THREE.GridHelper(WORLD, 10, 0x8a93b8, 0x3a4066);
      gridHelper.position.y = 0;
      gridHelper.material.transparent = true;
      gridHelper.material.opacity = 0.55;
      scene.add(gridHelper);
    }

    function makePointsCloud(capacity, size, opacity) {
      var geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array(capacity * 3), 3));
      geometry.setAttribute("color", new THREE.BufferAttribute(new Float32Array(capacity * 3), 3));
      geometry.setDrawRange(0, 0);
      var material = new THREE.PointsMaterial({
        size: size, map: roundSprite(THREE), vertexColors: true,
        transparent: true, opacity: opacity, sizeAttenuation: true,
        depthWrite: false
      });
      var points = new THREE.Points(geometry, material);
      points.frustumCulled = false; /* positions update in place; never cull */
      scene.add(points);
      return points;
    }

    function ensureAgentCapacity(n) {
      if (agentPoints && n <= agentCapacity) return;
      if (agentPoints) {
        scene.remove(agentPoints);
        agentPoints.geometry.dispose();
        agentPoints.material.dispose();
        agentPoints = null;
      }
      agentCapacity = Math.max(1, n);
      agentPoints = makePointsCloud(agentCapacity, 0.075, 0.98);
    }

    function ensureTrailCapacity(cloud, n) {
      if (cloud.capacity >= n) return cloud;
      scene.remove(cloud.points);
      cloud.points.geometry.dispose();
      cloud.points.material.dispose();
      cloud.points = makePointsCloud(Math.max(1, n), 0.05, cloud.opacity);
      cloud.capacity = Math.max(1, n);
      return cloud;
    }

    function setFrame(frame, trails) {
      if (disposed || !frame) return;
      if (!width || !height) resize(); /* DEMO FIX F1 (M2): host was hidden at create() */
      var algo = frame.algorithm === "HHO" ? "HHO" : "SSA";
      var agentColor = algo === "HHO" ? [0.949, 0.631, 0.431] : [0.439, 0.776, 0.776];
      var best = null, pts = null, fit = frame.fitness || null;

      if (dim === 3) {
        pts = frame.positions3d || null;
        best = frame.best_pos3d || null;
        if (!pts || !pts.length) return; /* stale frame: keep the last render */
      } else {
        pts = frame.positions || null;
        best = frame.best_pos || null;
        if (!pts || !pts.length) { render(); return; } /* surface only */
      }

      /* Fix P1-D: record the frame inputs for render()'s signature
         BEFORE autoZoom/controls.update() below — a controls 'change'
         render fired from that update() must already see the new
         frame, so setFrame's trailing render() can no-op. Re-sending
         the identical snapshot (same array references, e.g. redraws
         during a stall or while paused) then costs no GL pass;
         interpolated playback frames are fresh arrays and always
         render. */
      var trailArr = trails || null;
      curFrame = {
        pts: pts, trails: trailArr,
        trailsLen: trailArr ? trailArr.length : 0,
        lastTrail: trailArr && trailArr.length ? trailArr[trailArr.length - 1] : null,
        fitness: fit, best: best, bestFit: frame.best_fit, algo: algo
      };

      var n = pts.length;
      ensureAgentCapacity(n);
      var posAttr = agentPoints.geometry.getAttribute("position");
      var colAttr = agentPoints.geometry.getAttribute("color");
      var minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
      var frameMax = 0, i, w;
      if (dim === 3 && fit) {
        for (i = 0; i < n; i++) {
          var fv = Math.log1p(Math.max(0, Number(fit[i]) || 0));
          if (fv > frameMax) frameMax = fv;
        }
        if (!(frameMax > 0)) frameMax = 1;
      }
      for (i = 0; i < n; i++) {
        var p = pts[i];
        if (!p || p.length < dim) continue;
        if (dim === 3) {
          w = world3(p[0], p[1], p[2]);
          lutColor(fit ? Math.log1p(Math.max(0, Number(fit[i]) || 0)) / frameMax : 0.5, tmpColor);
        } else {
          w = world2(p[0], p[1], 0.035, fit ? fit[i] : null);
          /* Height already encodes fitness; colour stays the algorithm
             colour so SSA/HHO remain distinguishable on the surface. */
          tmpColor[0] = agentColor[0]; tmpColor[1] = agentColor[1]; tmpColor[2] = agentColor[2];
        }
        posAttr.array[i * 3] = w[0];
        posAttr.array[i * 3 + 1] = w[1];
        posAttr.array[i * 3 + 2] = w[2];
        colAttr.array[i * 3] = tmpColor[0];
        colAttr.array[i * 3 + 1] = tmpColor[1];
        colAttr.array[i * 3 + 2] = tmpColor[2];
        if (w[0] < minX) minX = w[0]; if (w[0] > maxX) maxX = w[0];
        if (w[1] < minY) minY = w[1]; if (w[1] > maxY) maxY = w[1];
        if (w[2] < minZ) minZ = w[2]; if (w[2] > maxZ) maxZ = w[2];
      }
      posAttr.needsUpdate = true;
      colAttr.needsUpdate = true;
      agentPoints.geometry.setDrawRange(0, n);

      /* Best marker: a single white sphere, hidden when unknown. */
      if (best && best.length >= dim) {
        if (!bestMarker) {
          bestMarker = new THREE.Mesh(
            new THREE.SphereGeometry(0.055, 16, 16),
            new THREE.MeshBasicMaterial({ color: 0xfffefa })
          );
          scene.add(bestMarker);
        }
        var bw = dim === 3 ? world3(best[0], best[1], best[2]) : world2(best[0], best[1], 0.05, frame.best_fit);
        bestMarker.position.set(bw[0], bw[1], bw[2]);
        bestMarker.visible = true;
      } else if (bestMarker) {
        bestMarker.visible = false;
      }

      /* Fading trails: one Points cloud per stored snapshot, oldest
         faintest — the same 8-frame window as the 2D trails. */
      var trailList = (trails || []).slice(-MAX_TRAILS);
      while (trailClouds.length > trailList.length) {
        var old = trailClouds.pop();
        scene.remove(old.points);
        old.points.geometry.dispose();
        old.points.material.dispose();
      }
      trailList.forEach(function (trail, ti) {
        var opacity = 0.05 + 0.20 * (ti + 1) / Math.max(1, trailList.length);
        var cloud = trailClouds[ti];
        if (!cloud) {
          cloud = { points: makePointsCloud(Math.max(1, trail.length), 0.05, opacity), capacity: Math.max(1, trail.length), opacity: opacity };
          trailClouds[ti] = cloud;
        } else {
          cloud = ensureTrailCapacity(cloud, Math.max(1, trail.length));
          cloud.points.material.opacity = opacity;
        }
        var tPos = cloud.points.geometry.getAttribute("position");
        var tCol = cloud.points.geometry.getAttribute("color");
        var count = 0;
        for (var j = 0; j < trail.length; j++) {
          var tp = trail[j];
          if (!tp || tp.length < dim) continue;
          var tw = dim === 3 ? world3(tp[0], tp[1], tp[2])
            : world2(tp[0], tp[1], 0.02);
          tPos.array[count * 3] = tw[0];
          tPos.array[count * 3 + 1] = tw[1];
          tPos.array[count * 3 + 2] = tw[2];
          tCol.array[count * 3] = 1; tCol.array[count * 3 + 1] = 1; tCol.array[count * 3 + 2] = 1;
          count++;
        }
        tPos.needsUpdate = true;
        tCol.needsUpdate = true;
        cloud.points.geometry.setDrawRange(0, count);
      });

      autoZoom(minX, maxX, minY, maxY, minZ, maxZ);
      controls.update();
      render();
    }

    function autoZoom(minX, maxX, minY, maxY, minZ, maxZ) {
      if (disposed) return;
      if (performance.now() - lastUserInteract < AUTOZOOM_PAUSE_MS) return;
      if (!Number.isFinite(minX) || !Number.isFinite(maxX)) return;
      var cx = (minX + maxX) / 2, cy = (minY + maxY) / 2, cz = (minZ + maxZ) / 2;
      var span = Math.max(maxX - minX, maxY - minY, maxZ - minZ);
      var wantZoom = span < WORLD * 0.9;
      var desiredTarget = wantZoom
        ? new THREE.Vector3(cx, cy, cz)
        : new THREE.Vector3(0, TARGET_Y, 0);
      var desiredDist = wantZoom
        ? Math.min(DEFAULT_DIST, Math.max(1.7, 1.1 + span * 1.7))
        : DEFAULT_DIST;
      controls.target.lerp(desiredTarget, 0.25);
      var offset = camera.position.clone().sub(controls.target);
      var currentDist = offset.length();
      if (currentDist > 0.001) {
        var nextDist = currentDist + (desiredDist - currentDist) * 0.25;
        offset.setLength(nextDist);
        camera.position.copy(controls.target).add(offset);
      }
    }

    function render() {
      if (disposed || !renderer || contextLost) return;
      /* Fix P1-D: no state change since the last actual render
         (same frame inputs, camera settled, same size/epoch) — the
         picture on screen is already correct, skip the GL pass. */
      var sig = currentSig();
      if (lastSig && sigEqual(sig, lastSig)) return;
      renderer.render(scene, camera);
      lastSig = sig;
    }

    /* Fix D2: restore the default camera orientation AND settle it.
       OrbitControls r128 keeps the leftover sphericalDelta (damping
       momentum) in closure state and re-applies a decaying share of it
       on every controls.update() while damping is on, so setting the
       camera position alone does not hold: the next setFrame() drags
       the camera back toward the grazed angle (Wave D: span 141 -> 131,
       0 agent pixels after a second orbit + restart). With damping OFF,
       one update() applies the whole residual at once and then zeroes
       it (r128 else-branch: sphericalDelta.set(0,0,0)) — so the residual
       must be consumed BEFORE repositioning, or that first damping-off
       update would throw the fresh default position off by the full
       residual. Sequence: damping off, one update to consume + zero the
       momentum, set position + target, several updates to settle
       (no-ops once the delta is zero), damping on. All synchronous, so
       only the final render is ever painted. */
    function resetView() {
      if (disposed || !camera || !controls) return;
      controls.enableDamping = false;
      controls.update(); /* consume + zero the damping momentum */
      camera.position.set(CAMERA_POS[0], CAMERA_POS[1], CAMERA_POS[2]);
      controls.target.set(0, TARGET_Y, 0);
      controls.update();
      controls.update();
      controls.update();
      controls.enableDamping = true;
      render();
    }

    function resize() {
      if (disposed || !renderer) return;
      /* DEMO FIX F1 (M2): created while the host is hidden, the old
         code locked in a 300x200 fallback and the canvas backing
         store stayed tiny, stretched blurry over the real stage.
         While hidden, size nothing — ResizeObserver (or the next
         setFrame/update) sizes to client size x pixel-ratio cap
         once the host is shown. */
      var cw = container.clientWidth, ch = container.clientHeight;
      if (!cw || !ch) return;
      if (createdHidden && !hiddenSwapDone) {
        hiddenSwapDone = true;
        contextLost = true; /* reuse rebuildRenderer's fresh-canvas swap */
        try { rebuildRenderer(); } catch (err) { contextLost = false; }
        return;
      }
      var w = Math.max(50, cw);
      var h = Math.max(50, ch);
      if (w === width && h === height) return;
      width = w; height = h;
      renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 1.5));
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      /* DEMO FIX F1: setSize clears the drawing buffer; a handle
         created while hidden rendered once at fallback size and the
         signature guard could then skip the post-unhide render,
         leaving a blank navy canvas. Force this render. */
      renderEpoch++;
      render();
      /* DEMO FIX F1: a frame rendered inside a ResizeObserver callback
         (first visible size) can be dropped by the compositor,
         leaving a blank navy canvas with a correctly drawn buffer.
         Re-render on the next animation frame so it presents. */
      if (typeof requestAnimationFrame !== "undefined") {
        requestAnimationFrame(function () {
          requestAnimationFrame(function () {
            if (disposed || !renderer || contextLost) return;
            renderEpoch++;
            render();
          });
        });
      }
    }

    function dispose() {
      if (disposed) return;
      disposed = true;
      /* Fix D2: never let a disposal fire the loss path — forceContextLoss
         below emits webglcontextlost, and a pending rebuild timer must
         not fire into a torn-down handle. */
      if (restoreTimer) { clearTimeout(restoreTimer); restoreTimer = null; }
      contextLost = false;
      if (observer) { observer.disconnect(); observer = null; }
      if (controls) { controls.removeEventListener("change", render); controls.dispose(); controls = null; }
      trailClouds.forEach(function (cloud) {
        scene.remove(cloud.points);
        cloud.points.geometry.dispose();
        cloud.points.material.dispose();
      });
      trailClouds = [];
      if (agentPoints) {
        scene.remove(agentPoints);
        agentPoints.geometry.dispose();
        agentPoints.material.dispose();
        agentPoints = null;
      }
      if (bestMarker) {
        scene.remove(bestMarker);
        bestMarker.geometry.dispose();
        bestMarker.material.dispose();
        bestMarker = null;
      }
      if (wire) { scene.remove(wire); wire.material.dispose(); wire = null; }
      if (surface) {
        scene.remove(surface);
        surface.geometry.dispose();
        surface.material.dispose();
        surface = null;
      }
      if (gridHelper) {
        scene.remove(gridHelper);
        gridHelper.material.dispose();
        gridHelper = null;
      }
      if (renderer) {
        detachContextHandlers();
        renderer.dispose();
        renderer.forceContextLoss();
        if (renderer.domElement && renderer.domElement.parentNode === container) {
          container.removeChild(renderer.domElement);
        }
        renderer = null;
      }
      if (lossNote && lossNote.parentNode === container) container.removeChild(lossNote);
      lossNote = null;
      scene = null; camera = null;
    }

    if (dim === 2) buildSurface();
    else buildGrid();
    resize();
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(function () { resize(); });
      observer.observe(container);
    } else if (global.addEventListener) {
      global.addEventListener("resize", resize);
    }
    render();
    return handle;
  }

  global.Sim3D = { create: create, isSupported: isSupported, objective: objective };
})(window);
