// Sargam in the browser: the real Python package on Pyodide (CPython compiled to WebAssembly).
//
// The playground and the judges' walkthrough both use this module. It loads Python once per page,
// only when first needed, and exposes sargam/web.py's functions; it also draws the visual explainer
// (a card per phrase, and the run replayed step by step) and wires up the walkthrough's runners.
// Everything Sargam-specific happens in Python: this file only moves text, audio and data around.

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js";

// A thin Python layer that turns web.Result objects into plain JavaScript objects.
const SHIM = `
import sys
sys.path.insert(0, "/home/pyodide/bundle")
import numpy as np
from pyodide.ffi import to_js
import js
from sargam import web

def _out(result, **extra):
    data = {"ok": result.ok, "output": result.output, "messages": result.messages, **extra}
    return to_js(data, dict_converter=js.Object.fromEntries)

def js_check(text, name): return _out(web.check(text, name))
def js_run(text, given, name): return _out(web.run(text, given, name))
def js_explain_data(text, given, name): return _out(web.explain_data(text, given, name))
def js_convert(text, raga, name): return _out(web.convert(text, raga, name))
def js_play(text, meend, seed):
    result, wav = web.play(text, meend, None if seed < 0 else seed)
    return _out(result, wav=wav)
def js_listen(wav): return _out(web.listen(bytes(wav.to_py())))
def js_listen_samples(samples, rate):
    return _out(web.listen_samples(np.asarray(samples.to_py(), dtype=float), rate))
def js_score(text, wav): return _out(web.score(text, None if wav is None else bytes(wav.to_py())))
def js_files(pattern):
    from pathlib import Path
    folder = Path("/home/pyodide/bundle/examples")
    return to_js({p.name: p.read_text() for p in sorted(folder.glob(pattern))},
                 dict_converter=js.Object.fromEntries)
`;

const NAME = "playground.sargam";
let loading = null;

function addScript(src) {
  return new Promise((resolve, reject) => {
    const tag = document.createElement("script");
    tag.src = src;
    tag.onload = resolve;
    tag.onerror = () => reject(new Error("could not load " + src));
    document.head.append(tag);
  });
}

/** Load Python, numpy and the Sargam bundle (once per page). `zipUrl` is the bundle's address. */
export function loadSargam(zipUrl) {
  loading ??= (async () => {
    if (!window.loadPyodide) await addScript(PYODIDE);
    const py = await loadPyodide();
    await py.loadPackage("numpy");
    const zip = await (await fetch(zipUrl)).arrayBuffer();
    py.unpackArchive(zip, "zip", { extractDir: "/home/pyodide/bundle" });
    py.runPython(SHIM);
    const call = (name, ...args) => py.globals.get(name)(...args);
    return {
      version: py.runPython("import sys; sys.version.split()[0]"),
      // `name` is the file name error messages point at.
      check: (text, name = NAME) => call("js_check", text, name),
      run: (text, input = "", name = NAME) => call("js_run", text, input, name),
      explain: (text, input = "", name = NAME) => {
        const result = call("js_explain_data", text, input, name);
        return result.ok ? { ...result, data: JSON.parse(result.output) } : result;
      },
      convert: (text, raga, name = NAME) => call("js_convert", text, raga, name),
      play: (text, meend = false, seed = -1) => call("js_play", text, meend, seed),
      listen: (wav) => call("js_listen", wav),
      listenSamples: (samples, rate) => call("js_listen_samples", samples, rate),
      score: (text, wav = null) => call("js_score", text, wav),
      files: (pattern) => call("js_files", pattern),
    };
  })();
  loading.catch(() => { loading = null; });  // a failed load (offline?) can be retried
  return loading;
}

/** Give the browser a moment to paint a status line before Python blocks the page. */
export const paintFirst = () => new Promise((resolve) => setTimeout(resolve, 30));

// ------------------------------------------------------------------------- the visual explainer

const KIND_CLASS = {
  "stack": "k-stack", "arithmetic": "k-arith", "control": "k-control",
  "memory": "k-memory", "input/output": "k-io", "rest (nop)": "k-rest",
};
const SPEEDS = { slow: 700, steady: 300, fast: 60 };

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function move(step) {
  if (step === 0) return "0";
  return (step > 0 ? "+" : "−") + Math.abs(step);
}

function cardFor(card, index) {
  const li = el("li", "card " + KIND_CLASS[card.kind]);
  li.style.setProperty("--depth", card.depth);
  li.dataset.index = index;
  li.append(el("div", "where", `phrase ${index + 1} · line ${card.line}`));
  const notes = el("div", "notes");
  card.notes.forEach((note, i) => {
    if (i > 0) notes.append(el("span", "move", move(card.moves[i - 1])));
    notes.append(el("span", "swara", note));
  });
  li.append(notes);
  const what = el("div", "what");
  what.append(el("span", "pill", card.instruction), el("span", "meaning", card.meaning));
  li.append(what);
  li.append(el("div", "after"));
  return li;
}

function legend() {
  const box = el("div", "legend");
  for (const [kind, css] of Object.entries(KIND_CLASS)) {
    const item = el("span", css);
    item.append(el("i"), document.createTextNode(kind));
    box.append(item);
  }
  return box;
}

/**
 * Draw `data` (from web.explain_data) into `root`: the cards on the left, the machine on the
 * right, with controls to step through the run. Clicking a card jumps to its next execution.
 */
export function renderExplainer(root, data) {
  root.replaceChildren();
  root.classList.add("explainer");
  const head = el("div", "x-head");
  head.append(el("p", "x-title", data.title), legend());
  const cards = el("ol", "cards");
  const items = data.cards.map((card, i) => cardFor(card, i));
  cards.append(...items);

  const machine = el("div", "machine");
  const controls = el("div", "controls");
  const back = el("button", "btn small quiet", "◀ Step");
  const next = el("button", "btn small quiet", "Step ▶");
  const play = el("button", "btn small", "▶ Play");
  const reset = el("button", "btn small quiet", "Reset");
  const speed = el("select");
  speed.setAttribute("aria-label", "speed");
  for (const name of Object.keys(SPEEDS)) speed.add(new Option(name, name));
  speed.value = "steady";
  controls.append(back, next, play, reset, speed);
  const counter = el("p", "counter");
  const stackBox = el("div", "stack");
  const printed = el("pre", "printed-out");
  const note = el("p", "x-note small muted");
  machine.append(controls, counter, el("h4", "", "Stack"), stackBox,
    el("h4", "", "Printed so far"), printed, note);

  const body = el("div", "x-body");
  body.append(cards, machine);
  root.append(head, body);

  const moments = data.moments;
  let at = -1, timer = null;

  function stack(values, height) {
    stackBox.replaceChildren();
    if (height > values.length) stackBox.append(el("span", "more", `${height - values.length} more…`));
    for (const value of values) {
      const chip = el("span", "chip", String(value));
      if (value >= 32 && value < 127) chip.title = `'${String.fromCharCode(value)}'`;
      stackBox.append(chip);
    }
    if (height === 0) stackBox.append(el("span", "empty", "empty"));
  }

  function show(index) {
    at = Math.max(-1, Math.min(index, moments.length - 1));
    for (const item of cards.querySelectorAll(".card.now")) item.classList.remove("now");
    if (at < 0) {
      counter.textContent = `${moments.length.toLocaleString()} steps to run. Press Step or Play.`;
      stack([], 0);
      printed.textContent = "";
    } else {
      const moment = moments[at];
      const card = items[moment.card];
      card.classList.add("now");
      card.querySelector(".after").textContent = "stack after: " +
        (moment.height ? (moment.height > moment.stack.length ? "… " : "") + moment.stack.join(" ") : "empty");
      // Scroll the list, not the page, so the controls stay under the reader's pointer.
      const top = card.offsetTop - cards.offsetTop;
      if (top < cards.scrollTop || top + card.offsetHeight > cards.scrollTop + cards.clientHeight) {
        cards.scrollTop = top - cards.clientHeight / 3;
      }
      counter.textContent = `Step ${(at + 1).toLocaleString()} of ${moments.length.toLocaleString()}` +
        ` · phrase ${moment.card + 1}, ${data.cards[moment.card].instruction}`;
      stack(moment.stack, moment.height);
      printed.textContent = moments.slice(0, at + 1).map((m) => m.printed).join("");
    }
    const finished = at === moments.length - 1;
    note.textContent = finished ? (data.stopped || "The program has finished.") : "";
    back.disabled = at < 0;
    next.disabled = finished;
  }

  function pause() {
    clearInterval(timer);
    timer = null;
    play.textContent = "▶ Play";
  }

  function start() {
    if (at === moments.length - 1) show(-1);
    play.textContent = "❚❚ Pause";
    timer = setInterval(() => {
      if (at >= moments.length - 1) { pause(); return; }
      show(at + 1);
    }, SPEEDS[speed.value]);
  }

  back.onclick = () => { pause(); show(at - 1); };
  next.onclick = () => { pause(); show(at + 1); };
  reset.onclick = () => { pause(); show(-1); };
  play.onclick = () => (timer ? pause() : start());
  speed.onchange = () => { if (timer) { pause(); start(); } };
  cards.onclick = (event) => {
    const card = event.target.closest(".card");
    if (!card) return;
    const wanted = Number(card.dataset.index);
    let found = moments.findIndex((m, i) => i > at && m.card === wanted);
    if (found < 0) found = moments.findIndex((m) => m.card === wanted);
    pause();
    if (found >= 0) show(found);
  };
  show(-1);
}

// ------------------------------------------------------------------- the walkthrough's runners

function output(box, text, ok) {
  const pre = el("pre", "console " + (ok ? "ok" : "error"), text);
  box.append(pre);
}

function verdict(box, same, what) {
  box.append(el("p", "verdict " + (same ? "same" : "differ"),
    same ? `Identical to ${what}, byte for byte.` : `Differs from ${what}.`));
}

function audioFor(wav) {
  const audio = el("audio");
  audio.controls = true;
  audio.src = URL.createObjectURL(new Blob([wav], { type: "audio/wav" }));
  return audio;
}

// Each runner does one of these with the program in its editor.
const ACTIONS = {
  run(sargam, text, input, box, options) {
    const ran = sargam.run(text, input, options.name);
    output(box, ran.output || ran.messages || "(printed nothing)", ran.ok);
  },
  check(sargam, text, input, box, options) {
    const checked = sargam.check(text, options.name);
    output(box, [checked.output, checked.messages].filter(Boolean).join("\n\n"), checked.ok);
  },
  explain(sargam, text, input, box, options) {
    const result = sargam.explain(text, input, options.name);
    if (!result.ok) { output(box, result.messages, false); return; }
    renderExplainer(box.appendChild(el("div")), result.data);
  },
  quine(sargam, text, input, box, options) {
    const ran = sargam.run(text, input, options.name);
    output(box, ran.output || ran.messages, ran.ok);
    if (ran.ok) verdict(box, ran.output === text, "the program's own source");
  },
  convert(sargam, text, input, box, options) {
    const converted = sargam.convert(text, options.raag, options.name);
    if (!converted.ok) { output(box, converted.messages, false); return; }
    const raga = options.raag[0].toUpperCase() + options.raag.slice(1);
    box.append(el("p", "small", `The same program, now in Raag ${raga}:`));
    output(box, converted.output, true);
    if (options.expected) verdict(box, converted.output === options.expected, options.expectedName);
    const ran = sargam.run(converted.output, input);
    box.append(el("p", "small", "It prints:"));
    output(box, ran.output || ran.messages, ran.ok);
  },
  roundtrip(sargam, text, input, box, options) {
    const seed = options.seed === undefined ? -1 : Number(options.seed);
    const played = sargam.play(text, false, seed);
    if (!played.ok) { output(box, played.messages, false); return; }
    box.append(el("p", "small", "Performed: " + played.output +
      (seed >= 0 ? `, sung by a simulated singer (seed ${seed})` : "") + ". Listen:"));
    box.append(audioFor(played.wav));
    const heard = sargam.listen(played.wav);
    if (!heard.ok) { output(box, heard.messages, false); return; }
    verdict(box, heard.output === text.replace(/\r\n/g, "\n"), "the program, heard back from the audio");
    const ran = sargam.run(heard.output, input);
    box.append(el("p", "small", "The recovered program prints:"));
    output(box, ran.output || ran.messages, ran.ok);
  },
};

/** Turn every `.try` block on the page into a working runner. */
export function mountRunners(zipUrl) {
  for (const block of document.querySelectorAll(".try")) {
    const button = block.querySelector(".try-go");
    const status = block.querySelector(".try-status");
    const box = block.querySelector(".try-out");
    const options = { ...block.dataset };
    const expected = block.querySelector("textarea.expected");
    if (expected) { options.expected = expected.value; options.expectedName = expected.dataset.name; }
    button.onclick = async () => {
      button.disabled = true;
      const fresh = !loading;
      status.textContent = fresh
        ? "Loading Python and numpy into this page (about 10 MB, once)…" : "Working…";
      try {
        const sargam = await loadSargam(zipUrl);
        status.textContent = "Working…";
        await paintFirst();
        box.replaceChildren();
        const text = block.querySelector("textarea.src").value;
        const input = block.querySelector("textarea.in")?.value || "";
        ACTIONS[block.dataset.action](sargam, text, input, box, options);
        status.textContent = fresh ? `Python ${sargam.version} is now running in this page.` : "";
      } catch (err) {
        status.textContent = "Something went wrong: " + err.message;
        console.error(err);
      } finally {
        button.disabled = false;
      }
    };
  }
}
