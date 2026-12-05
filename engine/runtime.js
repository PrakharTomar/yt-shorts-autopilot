/*
 * ByteShift animation runtime.
 *
 * Every Short is an HTML page that Claude writes on top of this runtime.
 * The renderer (autopilot/renderer.py) calls window.__seek(t) for every
 * frame and screenshots the page, so everything here must be a pure
 * function of time: no requestAnimationFrame, no setTimeout, no
 * Math.random(), no CSS @keyframes.
 *
 * Globals available to scene code:
 *   W, H, DURATION              canvas size (1080x1920) and video length (s)
 *   WORDS                       [{text, start, end, i}] voiceover word timings
 *   SENTENCES                   [{text, start, end, first, last}]
 *   PALETTE                     {bg, bg2, primary, accent, text, muted}
 *   tl                          master GSAP timeline, positions are seconds
 *   at(i)                       start time of word i
 *   atWord("phrase", n=1)       start time of the nth occurrence of phrase
 *   endWord("phrase", n=1)      end time of that phrase
 *   onFrame(fn)                 fn(t) runs every frame (canvas, procedural)
 *   rand(seed)                  deterministic RNG -> function returning [0,1)
 *   sfx(type, t, gain=1)        schedule a sound effect
 *   kit.*                       helpers (see bottom of this file)
 *   CAPTIONS                    {y, accent, size, hidden: [[t0,t1],...], maxWords}
 *   FX                          {grain, vignette}
 */
(function () {
  "use strict";
  const D = window.__DATA || {};
  window.W = 1080;
  window.H = 1920;
  window.DURATION = D.duration || 30;
  window.WORDS = (D.words || []).map((w, i) => ({ ...w, i }));
  window.SENTENCES = D.sentences || [];
  window.PALETTE = Object.assign(
    { bg: "#0b0f1a", bg2: "#141b2e", primary: "#4f8cff", accent: "#ffd23f", text: "#ffffff", muted: "#8a94ad" },
    D.palette || {}
  );
  window.__ERRORS = window.__ERRORS || [];
  window.__SFX = [];
  window.__READY = false;

  window.addEventListener("error", (e) => {
    window.__ERRORS.push(String(e.message || e) + (e.lineno ? " @line " + e.lineno : ""));
  });

  // GSAP is driven by us, never by the clock.
  gsap.ticker.remove(gsap.updateRoot);
  gsap.ticker.lagSmoothing(0);
  gsap.defaults({ ease: "power3.out", duration: 0.5 });
  window.tl = gsap.timeline({ paused: true });

  // ---------- time helpers ----------
  const norm = (s) => String(s).toLowerCase().replace(/[^a-z0-9$%]+/g, "");
  window.at = function (i) {
    if (!WORDS.length) return 0;
    i = Math.max(0, Math.min(WORDS.length - 1, Math.round(i)));
    return WORDS[i].start;
  };
  function findPhrase(phrase, n) {
    const target = String(phrase).split(/\s+/).map(norm).filter(Boolean);
    if (!target.length) return null;
    let seen = 0;
    for (let i = 0; i + target.length <= WORDS.length; i++) {
      let ok = true;
      for (let k = 0; k < target.length; k++) {
        const w = norm(WORDS[i + k].text);
        if (!(w === target[k] || (target[k].length > 3 && w.startsWith(target[k])))) { ok = false; break; }
      }
      if (ok && ++seen === n) return [i, i + target.length - 1];
    }
    return null;
  }
  // Visuals read as "in sync" when they land slightly BEFORE the spoken word, never after it.
  window.LEAD = 0.08;
  window.atWord = function (phrase, n = 1) {
    const r = findPhrase(phrase, n);
    if (!r) { window.__ERRORS.push("atWord: phrase not found: " + phrase); return 0; }
    return Math.max(0, WORDS[r[0]].start - window.LEAD);
  };
  window.endWord = function (phrase, n = 1) {
    const r = findPhrase(phrase, n);
    if (!r) { window.__ERRORS.push("endWord: phrase not found: " + phrase); return 0; }
    return WORDS[r[1]].end;
  };

  const frameFns = [];
  window.onFrame = (fn) => frameFns.push(fn);

  window.rand = function (seed = 1) {
    let a = (seed * 2654435761) >>> 0;
    return function () {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  };
  Math.random = window.rand(1234567); // makes accidental Math.random() deterministic

  const SFX_TYPES = ["whoosh", "pop", "click", "ding", "boom", "riser", "swipe", "tick", "glitch", "cash"];
  window.sfx = function (type, t, gain = 1) {
    if (!SFX_TYPES.includes(type)) { window.__ERRORS.push("sfx: unknown type " + type); return; }
    if (typeof t !== "number" || !isFinite(t)) return;
    window.__SFX.push({ type, t: Math.max(0, t), gain });
  };

  window.CAPTIONS = { y: 1230, accent: null, size: 86, hidden: [], maxWords: 3, maxChars: 16 };
  window.FX = { grain: 0.045, vignette: 0.45 };

  // ---------- captions ----------
  let chunks = [];
  function buildChunks() {
    chunks = [];
    let cur = [];
    const flush = () => { if (cur.length) chunks.push(cur); cur = []; };
    WORDS.forEach((w) => {
      const len = cur.map((x) => x.text).join(" ").length + w.text.length;
      if (cur.length >= CAPTIONS.maxWords || (cur.length && len > CAPTIONS.maxChars)) flush();
      cur.push(w);
      if (/[.!?,;:—]$/.test(w.text)) flush();
    });
    flush();
  }
  let capEl;
  function renderCaptions(t) {
    if (!capEl) return;
    const hidden = CAPTIONS.hidden.some(([a, b]) => t >= a && t < b);
    let idx = -1;
    for (let i = 0; i < chunks.length; i++) {
      const start = chunks[i][0].start;
      const next = i + 1 < chunks.length ? chunks[i + 1][0].start : chunks[i][chunks[i].length - 1].end + 0.4;
      if (t >= start && t < next) { idx = i; break; }
    }
    if (hidden || idx < 0) { capEl.style.opacity = 0; return; }
    const ch = chunks[idx];
    const accent = CAPTIONS.accent || PALETTE.accent;
    const since = t - ch[0].start;
    const pop = since < 0.14 ? 0.86 + 0.14 * (since / 0.14) * (2 - since / 0.14) : 1;
    capEl.style.opacity = 1;
    capEl.style.top = CAPTIONS.y + "px";
    capEl.style.fontSize = CAPTIONS.size + "px";
    capEl.style.transform = `translateX(-50%) scale(${pop.toFixed(3)})`;
    let html = "";
    ch.forEach((w) => {
      const active = t >= w.start && t < (w.end + 0.05);
      const txt = w.text.toUpperCase().replace(/[&<>]/g, "");
      html += `<span class="cw${active ? " on" : ""}" style="${active ? `color:${accent};` : ""}">${txt}</span> `;
    });
    if (capEl.__last !== html) { capEl.innerHTML = html; capEl.__last = html; }
  }

  // ---------- film grain + vignette ----------
  let grainCtx, grainCanvas, vignetteEl;
  function setupFx() {
    const fx = document.getElementById("fx");
    grainCanvas = document.createElement("canvas");
    grainCanvas.width = 270; grainCanvas.height = 480;
    grainCanvas.className = "grain";
    fx.appendChild(grainCanvas);
    grainCtx = grainCanvas.getContext("2d");
    vignetteEl = document.createElement("div");
    vignetteEl.className = "vignette";
    fx.appendChild(vignetteEl);
  }
  function renderFx(t) {
    vignetteEl.style.opacity = FX.vignette;
    grainCanvas.style.opacity = FX.grain;
    if (FX.grain <= 0) return;
    const r = window.rand(Math.floor(t * 30) + 7);
    const img = grainCtx.createImageData(270, 480);
    for (let i = 0; i < img.data.length; i += 4) {
      const v = (r() * 255) | 0;
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
      img.data[i + 3] = 255;
    }
    grainCtx.putImageData(img, 0, 0);
  }

  // ---------- seek ----------
  window.__seek = function (t) {
    try {
      tl.seek(t, false);
      gsap.updateRoot(t); // catches stray gsap.to() calls made outside tl
      for (const fn of frameFns) fn(t);
    } catch (e) {
      window.__ERRORS.push("frame " + t.toFixed(2) + ": " + (e && e.message));
    }
    renderCaptions(t);
    renderFx(t);
  };

  window.__fits = [];
  window.__finalize = async function () {
    try {
      await Promise.all(["Anton", "Archivo Black", "DM Sans", "Montserrat"].map((f) => document.fonts.load("400 40px '" + f + "'")));
      await document.fonts.load("900 40px 'Montserrat'");
      await document.fonts.ready;
    } catch (e) {}
    // text fitting needs the real fonts, so it runs here and not while the scene script executes
    for (const f of window.__fits) f();
    capEl = document.getElementById("captions");
    buildChunks();
    setupFx();
    window.__seek(0);
    window.__READY = true;
  };

  // ---------- kit: small helpers so scene code stays short ----------
  const kit = {};
  kit.el = function (tag, opts = {}) {
    const e = document.createElement(tag);
    if (opts.cls) e.className = opts.cls;
    if (opts.id) e.id = opts.id;
    if (opts.html != null) e.innerHTML = opts.html;
    if (opts.text != null) e.textContent = opts.text;
    if (opts.style) Object.assign(e.style, opts.style);
    (typeof opts.parent === "string" ? document.querySelector(opts.parent) : opts.parent || document.getElementById("scene")).appendChild(e);
    return e;
  };
  // Split an element's text into spans (chars or words) for staggered animation.
  kit.split = function (el, by = "chars") {
    el = typeof el === "string" ? document.querySelector(el) : el;
    const text = el.textContent;
    el.textContent = "";
    const parts = by === "words" ? text.split(/(\s+)/) : Array.from(text);
    const spans = [];
    parts.forEach((p) => {
      if (/^\s+$/.test(p)) { el.appendChild(document.createTextNode(p)); return; }
      const s = document.createElement("span");
      s.textContent = p;
      s.style.display = "inline-block";
      el.appendChild(s);
      spans.push(s);
    });
    return spans;
  };
  // Animated number: kit.counter(el, 0, 200, t, 1.2, {prefix:"$"})
  kit.counter = function (el, from, to, t0, dur, o = {}) {
    el = typeof el === "string" ? document.querySelector(el) : el;
    const ease = gsap.parseEase(o.ease || "power2.out");
    const fmt = (v) => (o.prefix || "") + v.toFixed(o.decimals || 0).replace(/\B(?=(\d{3})+(?!\d))/g, o.sep === false ? "" : ",") + (o.suffix || "");
    onFrame((t) => {
      const p = Math.max(0, Math.min(1, (t - t0) / dur));
      el.textContent = fmt(from + (to - from) * ease(p));
    });
  };
  // Typewriter reveal of text starting at t0, chars per second cps.
  kit.typewriter = function (el, text, t0, cps = 28) {
    el = typeof el === "string" ? document.querySelector(el) : el;
    onFrame((t) => {
      const n = Math.max(0, Math.min(text.length, Math.floor((t - t0) * cps)));
      el.textContent = text.slice(0, n);
    });
  };
  // Deterministic camera shake on a target between t0 and t0+dur.
  kit.shake = function (target, t0, dur = 0.35, strength = 18) {
    const r = window.rand(Math.floor(t0 * 1000) + 3);
    const steps = 8;
    for (let i = 0; i < steps; i++) {
      const k = 1 - i / steps;
      tl.to(target, { x: (r() - 0.5) * 2 * strength * k, y: (r() - 0.5) * 2 * strength * k, duration: dur / steps, ease: "none" }, t0 + (i * dur) / steps);
    }
    tl.to(target, { x: 0, y: 0, duration: 0.05, ease: "none" }, t0 + dur);
  };
  // Elastic pop-in.
  kit.pop = function (target, t, o = {}) {
    tl.fromTo(target, { scale: 0, opacity: 0, rotation: o.rotate || 0 }, { scale: 1, opacity: 1, rotation: 0, duration: o.duration || 0.55, ease: "back.out(2.2)" }, t);
  };
  // Fade/slide a whole group out.
  kit.out = function (target, t, o = {}) {
    tl.to(target, { opacity: 0, y: o.y || -40, scale: o.scale || 1, duration: o.duration || 0.35, ease: "power2.in" }, t);
  };
  // Shrink an element's font until its text fits maxW x maxH (px). Use it on EVERY piece of text that sits
  // inside a card/box/badge: kit.fit(el, 640, 120) or kit.fit(el, 640, 120, {min: 36, nowrap: true}).
  kit.fit = function (el, maxW, maxH, o = {}) {
    el = typeof el === "string" ? document.querySelector(el) : el;
    window.__fits.push(() => {
      if (o.nowrap) el.style.whiteSpace = "nowrap";
      if (maxW && getComputedStyle(el).display === "inline") el.style.display = "inline-block";
      if (maxW) el.style.maxWidth = maxW + "px";
      let size = parseFloat(getComputedStyle(el).fontSize);
      const min = o.min || 24;
      const tooBig = () => el.scrollWidth > (maxW || 1e9) + 1 || el.scrollHeight > (maxH || 1e9) + 1 ||
        (o.nowrap && el.getBoundingClientRect().width > (maxW || 1e9) + 1);
      while (tooBig() && size > min) { size -= 2; el.style.fontSize = size + "px"; }
    });
  };
  window.kit = kit;

  // ---------- automatic layout checks (used by the self-review, not by the render) ----------
  window.__layoutIssues = function () {
    const out = [];
    const scene = document.getElementById("scene");
    const capEl2 = document.getElementById("captions");
    const capRect = capEl2 && parseFloat(capEl2.style.opacity || 0) > 0.5 ? capEl2.getBoundingClientRect() : null;
    const visible = (el) => {
      for (let n = el; n && n !== document.body; n = n.parentElement) {
        const cs = getComputedStyle(n);
        if (cs.display === "none" || cs.visibility === "hidden" || parseFloat(cs.opacity) < 0.25) return false;
      }
      return true;
    };
    const alpha = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return 0; const p = m[1].split(","); return p.length > 3 ? parseFloat(p[3]) : 1; };
    const isBox = (el) => {
      const cs = getComputedStyle(el);
      return alpha(cs.backgroundColor) > 0.15 || parseFloat(cs.borderTopWidth) > 0 || cs.backgroundImage !== "none" || cs.boxShadow !== "none";
    };
    const label = (el) => (el.id ? "#" + el.id : el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/)[0] : el.tagName.toLowerCase());
    const ownTextRect = (el) => {
      let rect = null;
      for (const n of el.childNodes) {
        if (n.nodeType !== 3 || !n.textContent.trim()) continue;
        const r = document.createRange(); r.selectNodeContents(n);
        const b = r.getBoundingClientRect();
        if (!b.width || !b.height) continue;
        rect = rect ? { left: Math.min(rect.left, b.left), top: Math.min(rect.top, b.top), right: Math.max(rect.right, b.right), bottom: Math.max(rect.bottom, b.bottom) }
                    : { left: b.left, top: b.top, right: b.right, bottom: b.bottom };
      }
      return rect;
    };
    scene.querySelectorAll("*").forEach((el) => {
      if (["SCRIPT", "STYLE", "CANVAS"].includes(el.tagName)) return;
      let tr, text;
      if (el instanceof SVGTextElement) {
        const b = el.getBoundingClientRect(); tr = { left: b.left, top: b.top, right: b.right, bottom: b.bottom }; text = el.textContent;
      } else {
        tr = ownTextRect(el); text = el.textContent;
      }
      if (!tr || !text.trim() || !visible(el)) return;
      text = text.trim().slice(0, 28);
      const w = tr.right - tr.left;
      // 1. cut off by the screen edge
      if ((tr.left < -4 || tr.right > 1084) && tr.right > 0 && tr.left < 1080) {
        out.push({ key: "edge:" + label(el) + text, msg: `text "${text}" (${label(el)}) is cut off by the screen edge (x ${Math.round(tr.left)}..${Math.round(tr.right)} of 1080)` });
      }
      // 2. sticks out of the card/box it sits in
      if (!(el instanceof SVGTextElement)) {
        for (let p = el; p && p !== scene; p = p.parentElement) {
          if (p === el && !isBox(el)) continue;
          const pr = p.getBoundingClientRect();
          if (pr.width > 1000 && pr.height > 1700) break;
          if (isBox(p) && pr.width > 0) {
            const over = { left: pr.left - tr.left, right: tr.right - pr.right, top: pr.top - tr.top, bottom: tr.bottom - pr.bottom };
            const worst = Object.entries(over).sort((a, b) => b[1] - a[1])[0];
            if (worst[1] > 6) out.push({ key: "box:" + label(el) + text, msg: `text "${text}" (${label(el)}) sticks out of its box ${label(p)} by ${Math.round(worst[1])}px on the ${worst[0]}` });
            break;
          }
        }
      }
      // 2b. something semi-transparent / gradient is painted ON TOP of this text (a "dimming band")
      if (!(el instanceof SVGTextElement) && w > 20) {
        const cx = (tr.left + tr.right) / 2, cy = (tr.top + tr.bottom) / 2;
        if (cx >= 0 && cx <= 1080 && cy >= 0 && cy <= 1920) {
          const stack = document.elementsFromPoint(cx, cy);
          const mine = stack.indexOf(el);
          for (let i = 0; i < mine; i++) {
            const o = stack[i];
            if (o === el || el.contains(o) || o.contains(el) || !scene.contains(o)) continue;
            const cs = getComputedStyle(o);
            const paints = alpha(cs.backgroundColor) > 0.04 || cs.backgroundImage !== "none";
            const ob = o.getBoundingClientRect();
            if (paints && !o.textContent.trim() && ob.width * ob.height > 150000 && visible(o)) {
              out.push({ key: "cover:" + label(el) + text, msg: `text "${text}" (${label(el)}) is covered/dimmed by ${label(o)} painted on top of it (fix z-index: backgrounds and ground layers must sit BEHIND content)` });
              break;
            }
          }
        }
      }
      // 3. collides with the captions
      if (capRect && w > 20) {
        const ix = Math.min(tr.right, capRect.right) - Math.max(tr.left, capRect.left);
        const iy = Math.min(tr.bottom, capRect.bottom) - Math.max(tr.top, capRect.top);
        if (ix > 0 && iy > 12) out.push({ key: "cap:" + label(el) + text, msg: `text "${text}" (${label(el)}) overlaps the caption band (y ${Math.round(capRect.top)}..${Math.round(capRect.bottom)})` });
      }
    });
    return out;
  };
})();
