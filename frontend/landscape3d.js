/* Landscape3D — 3D benchmark landscape surface (3D Phase 1a).
 *
 * Renders z = f(x1, x2) as a shaded + wireframe Three.js surface on a
 * container element. B2 wires the call sites (hero, benchmark cards,
 * feature panel); this module only builds, updates, and disposes surfaces.
 * It never touches the 2D drawLandscape() code, the simulation canvas,
 * or the PDF code.
 *
 * Self-contained by design:
 *  - Three.js r128 is vendored at /vendor/three.min.js (+ OrbitControls);
 *    there is no CDN script tag anywhere, so the app works offline.
 *  - The four benchmark formulas below are an identical copy of
 *    objective() in app.js. That function lives inside app.js's IIFE and
 *    is not reachable from here, so this module carries its own copy
 *    (create() also accepts an `objective` override).
 *  - Vertex colours use the same lime -> purple -> navy LUT as the 2D
 *    heatmap (terrainBackground in app.js), and heights use the same
 *    log1p(f) transform, each normalised by that surface's own maximum —
 *    so a 3D surface shows the same slice as its 2D heatmap.
 *
 * Rendering is on demand, not a permanent rAF loop: one render on
 * create/update/resize and one on every OrbitControls change, so a static
 * surface costs no battery — and repeats with no state change are
 * skipped by signature (Fix P1-D). If WebGL is unavailable (or Three.js failed
 * to load), create() returns null and the caller must fall back to the
 * existing 2D heatmap. If the WebGL context is lost later (Fix D2), the
 * view shows a "3D view lost — restoring…" note, recovers on
 * webglcontextrestored, and otherwise rebuilds the renderer on a fresh
 * canvas after a short wait.
 *
 * API (global `Landscape3D`):
 *   Landscape3D.isSupported() -> boolean
 *   Landscape3D.create(container, options) -> handle | null
 *     options: { key, low, high, grid=100, objective?, points?, pointColor?,
 *                best?, wireframe=true, autoRotate=false }
 *     handle:  { container, update(newOptions), resize(), dispose(), key }
 *   Landscape3D.objective(key, x, y) -> number (the benchmark formulas)
 */
(function (global) {
  "use strict";

  var GRID_DEFAULT = 100;   /* grid points per axis (100x100 = 10k evals) */
  var WORLD = 2.0;          /* x/z extent of the surface in world units */
  var HEIGHT = 1.4;         /* max surface height in world units */
  var CAMERA_POS = [2.4, 2.1, 2.9];
  var TARGET_Y = 0.35;

  /* Identical to objective() in app.js (which is IIFE-private). */
  function objective(key, x, y) {
    if (key === "rastrigin") return 20 + x * x - 10 * Math.cos(2 * Math.PI * x) + y * y - 10 * Math.cos(2 * Math.PI * y);
    if (key === "rosenbrock") return 100 * Math.pow(y - x * x, 2) + Math.pow(1 - x, 2);
    if (key === "ackley") return -20 * Math.exp(-0.2 * Math.sqrt((x * x + y * y) / 2)) - Math.exp((Math.cos(2 * Math.PI * x) + Math.cos(2 * Math.PI * y)) / 2) + 20 + Math.E;
    return x * x + y * y;
  }

  /* Same lime -> purple -> navy LUT as terrainBackground() in app.js. */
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

  /* DEMO FIX F1: cache the probe and release its context. Callers ask
     isSupported() on every render; each uncached probe leaked a live
     WebGL context, and with five Benchmarks surfaces the browser
     started force-losing the card contexts ("3D view lost" pills). */
  var supportedCache = null;
  function isSupported() {
    if (supportedCache !== null) return supportedCache;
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
    var evaluate = typeof opts.objective === "function" ? opts.objective : objective;
    var grid = Math.max(8, Math.min(200, Math.round(opts.grid || GRID_DEFAULT)));
    var showWireframe = opts.wireframe !== false;
    var THREE = global.THREE;

    var handle = { container: container, key: key, update: update, resize: resize, dispose: dispose };
    var renderer = null, scene = null, camera = null, controls = null;
    var surface = null, wire = null, markers = [];
    var observer = null, disposed = false, maxV = 1;
    var width = 0, height = 0;
    /* Fix D2: WebGL context-loss recovery — same pattern as Sim3D. A lost
       context is not always restored by the browser, and with no handler
       a Benchmarks surface would stay blank until the page is reloaded.
       The host (.landscape3d-host) is not positioned, so the loss note
       sets position:relative on it to anchor the pill. */
    var contextLost = false, restoreTimer = null, lossNote = null;
    /* DEMO FIX F1: lazy init — a renderer created while the host is
       hidden may never present its canvas (drawn buffer, blank navy
       on screen; reproduced with the Benchmarks cards). The renderer
       is only created once the host has a real size. */
    var initialized = false;
    var RESTORE_WAIT_MS = 3000; /* then rebuild on a fresh canvas */
    var autoRotate = opts.autoRotate === true;

    /* Fix P1-D: skip redundant renders, same signature approach as
       Sim3D. render() no-ops when nothing that affects the picture
       changed since the last actual render: camera position + target
       (orbit/damping move them, rounded to 1e-4 so the damping tail
       stops re-rendering once motion is imperceptible), canvas size,
       a scene epoch bumped on every build() (create/update), and a
       render epoch bumped whenever the canvas itself is blanked
       (context loss / renderer rebuild). */
    var lastSig = null, renderEpoch = 0, sceneEpoch = 0;

    function round4(v) { return Math.round(v * 10000); }

    function currentSig() {
      return {
        epoch: renderEpoch, scene: sceneEpoch, w: width, h: height,
        cx: round4(camera.position.x), cy: round4(camera.position.y),
        cz: round4(camera.position.z),
        tx: round4(controls.target.x), ty: round4(controls.target.y),
        tz: round4(controls.target.z)
      };
    }

    function sigEqual(a, b) {
      return a.epoch === b.epoch && a.scene === b.scene &&
        a.w === b.w && a.h === b.h &&
        a.cx === b.cx && a.cy === b.cy && a.cz === b.cz &&
        a.tx === b.tx && a.ty === b.ty && a.tz === b.tz;
    }

    function setupRendererDom() {
      renderer.setClearColor(0x191d35, 1);
      /* Fix P1-D: cap 1.5, matching the 2D canvas (was 2) — ~44%
         fewer pixels on high-DPR phones. Grid stays as passed
         (feature panel 100, cards 60): these surfaces are static,
         so fill cost is paid once per orbit tick, not per frame. */
      renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 1.5));
      renderer.domElement.style.display = "block";
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      /* OrbitControls sets touch-action none on the canvas itself; a drag on
         the surface rotates it instead of scrolling the page. B2's call
         sites (small benchmark cards especially) should keep this in mind. */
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
      c.enablePan = false;   /* keep the surface centred; pan loses it */
      c.autoRotate = autoRotate;
      c.autoRotateSpeed = 0.8;
      c.minDistance = 1.6;
      c.maxDistance = 8;
      c.maxPolarAngle = Math.PI * 0.495;  /* stay just above the plane */
      c.addEventListener("change", render);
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

    function makeLossNote() {
      if (lossNote) return lossNote;
      if (global.getComputedStyle && global.getComputedStyle(container).position === "static") {
        container.style.position = "relative";
      }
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
         it the spec lets the browser destroy the context permanently. */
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
         graph is intact, so one render is enough. */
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
        /* No fresh context available: keep the note up, now telling the
           user the manual recovery — leaving and re-entering the page
           recreates the handles. */
        if (lossNote) lossNote.textContent = i18nText("benchmarks.viewLostLeave", "3D view lost — leave this page and come back to restore it.");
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

    function initRenderer() {
      if (initialized || disposed) return true;
      try {
        renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
      } catch (err) {
        return false;
      }
      initialized = true;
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
      build();
      resize();
      render();
      return true;
    }

    function heightAt(x, y) {
      var v = Math.log1p(Math.max(0, evaluate(key, x, y)));
      return (v / maxV) * HEIGHT;
    }

    function build() {
      sceneEpoch++; /* Fix P1-D: new geometry/markers; force render */
      var nx = grid, ny = grid, ix, iy;
      var positions = new Float32Array(nx * ny * 3);
      var colors = new Float32Array(nx * ny * 3);
      var values = new Float32Array(nx * ny);
      maxV = 0;
      for (iy = 0; iy < ny; iy++) {
        for (ix = 0; ix < nx; ix++) {
          /* iy=0 is y=high (top of the 2D heatmap) -> far side (-z). */
          var x = low + (ix / (nx - 1)) * (high - low);
          var y = high - (iy / (ny - 1)) * (high - low);
          var v = Math.log1p(Math.max(0, evaluate(key, x, y)));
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
          var ci = Math.min(255, Math.round(n * 255)) * 3;
          colors[vi] = surfaceLut[ci] / 255;
          colors[vi + 1] = surfaceLut[ci + 1] / 255;
          colors[vi + 2] = surfaceLut[ci + 2] / 255;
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
      if (showWireframe) {
        wire = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
          wireframe: true, color: 0xffffff, transparent: true, opacity: 0.16
        }));
        scene.add(wire);
      }
      /* Optional markers, mirroring drawLandscape(canvas, key, low, high,
         points, best): points sit on the surface, best is a larger white dot. */
      (opts.points || []).forEach(function (point) {
        if (!point || point.length < 2) return;
        var marker = new THREE.Mesh(
          new THREE.SphereGeometry(0.035, 12, 12),
          new THREE.MeshBasicMaterial({ color: opts.pointColor || "#70c6c6" })
        );
        marker.position.set(
          ((point[0] - low) / (high - low) - 0.5) * WORLD,
          heightAt(point[0], point[1]) + 0.04,
          (0.5 - (point[1] - low) / (high - low)) * WORLD
        );
        markers.push(marker);
        scene.add(marker);
      });
      if (opts.best && opts.best.length > 1) {
        var best = new THREE.Mesh(
          new THREE.SphereGeometry(0.055, 16, 16),
          new THREE.MeshBasicMaterial({ color: "#fffefa" })
        );
        best.position.set(
          ((opts.best[0] - low) / (high - low) - 0.5) * WORLD,
          heightAt(opts.best[0], opts.best[1]) + 0.05,
          (0.5 - (opts.best[1] - low) / (high - low)) * WORLD
        );
        markers.push(best);
        scene.add(best);
      }
    }

    function teardown() {
      if (!scene) { markers = []; wire = null; surface = null; return; }
      markers.forEach(function (m) {
        scene.remove(m);
        if (m.geometry) m.geometry.dispose();
        if (m.material) m.material.dispose();
      });
      markers = [];
      if (wire) { scene.remove(wire); wire.material.dispose(); wire = null; }
      if (surface) {
        scene.remove(surface);
        surface.geometry.dispose();
        surface.material.dispose();
        surface = null;
      }
    }

    function render() {
      if (disposed || !renderer || contextLost) return;
      /* Fix P1-D: no state change since the last actual render —
         the picture on screen is already correct, skip the GL pass. */
      var sig = currentSig();
      if (lastSig && sigEqual(sig, lastSig)) return;
      renderer.render(scene, camera);
      lastSig = sig;
    }

    function resize() {
      if (disposed) return;
      if (!initialized) {
        if (container.clientWidth && container.clientHeight) {
          /* DEMO FIX F1: init on the next frame, not inside the
             ResizeObserver callback — a renderer created + drawn in
             the RO callback may never present (blank navy cards). */
          if (typeof requestAnimationFrame !== "undefined") {
            requestAnimationFrame(function () { initRenderer(); });
          } else {
            initRenderer();
          }
        }
        return;
      }
      if (!renderer) return;
      /* DEMO FIX F1 (M2): created while the host is hidden, the old
         code locked in a 300x200 fallback and the canvas backing
         store stayed tiny, stretched blurry over the real stage.
         While hidden, size nothing — ResizeObserver (or the next
         setFrame/update) sizes to client size x pixel-ratio cap
         once the host is shown. */
      var cw = container.clientWidth, ch = container.clientHeight;
      if (!cw || !ch) return;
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

    function update(newOptions) {
      if (disposed) return;
      opts = newOptions || {};
      key = opts.key || key;
      if (Number.isFinite(Number(opts.low))) low = Number(opts.low);
      if (Number.isFinite(Number(opts.high))) high = Number(opts.high);
      if (high <= low) return;
      evaluate = typeof opts.objective === "function" ? opts.objective : objective;
      if (opts.grid) grid = Math.max(8, Math.min(200, Math.round(opts.grid)));
      showWireframe = opts.wireframe !== false;
      handle.key = key;
      if (!initialized) return; /* DEMO FIX F1: initRenderer builds with latest opts */
      teardown();
      build();
      render();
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
      teardown();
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

    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(function () { resize(); });
      observer.observe(container);
    } else if (global.addEventListener) {
      global.addEventListener("resize", resize);
    }
    /* DEMO FIX F1: visible host inits now (renderer failure -> null,
       caller falls back to 2D as before); hidden host inits on the
       first ResizeObserver callback with a real size. */
    if (container.clientWidth && container.clientHeight) {
      if (!initRenderer()) return null;
    }
    return handle;
  }

  global.Landscape3D = { create: create, isSupported: isSupported, objective: objective, GRID_DEFAULT: GRID_DEFAULT };
})(window);
