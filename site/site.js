// Small behaviours shared by every page: copy buttons on terminal sessions, and the home page's
// demo, where the notes light up as the recording plays and the program's output appears as the
// phrase that prints each character is sung.

for (const pre of document.querySelectorAll("pre.console")) {
  const commands = [...pre.querySelectorAll(".cmd")].map((c) => c.textContent);
  if (!commands.length || !navigator.clipboard) continue;
  const button = document.createElement("button");
  button.className = "copy";
  button.type = "button";
  button.textContent = "copy";
  button.onclick = async () => {
    await navigator.clipboard.writeText(commands.join("\n"));
    button.textContent = "copied";
    setTimeout(() => { button.textContent = "copy"; }, 1400);
  };
  pre.append(button);
}

const demo = document.querySelector("[data-demo]");
if (demo) {
  const audio = demo.querySelector("audio");
  const notes = [...demo.querySelectorAll(".swara[data-t]")].map((el) => ({
    el, start: Number(el.dataset.t), end: Number(el.dataset.e),
  }));
  const phrases = [...demo.querySelectorAll(".phrase[data-done]")].map((el) => ({
    done: Number(el.dataset.done), out: el.dataset.out,
  }));
  const printed = demo.querySelector(".printed");

  const paint = () => {
    const now = audio.currentTime;
    for (const n of notes) {
      n.el.classList.toggle("on", now >= n.start && now < n.end);
      n.el.classList.toggle("past", now >= n.end);
    }
    let text = "";
    for (const p of phrases) if (now >= p.done) text = p.out;
    printed.textContent = text;
    if (!audio.paused) requestAnimationFrame(paint);
  };
  // Animation frames give smooth highlighting while the page is visible; browsers pause them in
  // background tabs, so the audio's own events keep the notes and output in step regardless.
  audio.addEventListener("play", () => requestAnimationFrame(paint));
  for (const event of ["timeupdate", "seeked", "pause", "ended"]) audio.addEventListener(event, paint);
}

// "Hear it" buttons on the music primer: play a few notes over a Sa drone, lighting each bead as it
// sounds. A harmonium-like tone (a few harmonics) in equal temperament, Sa = C#4, as `play` uses.
const SA_HZ = 277.18;
let ears = null;  // one AudioContext for the page, made on the first press (browsers require it)

function harmonium(context) {
  const real = new Float32Array([0, 1, 0.5, 0.33, 0.25, 0.12, 0.08]);
  return context.createPeriodicWave(real, new Float32Array(real.length));
}

function tone(context, wave, hz, start, length, level, glideTo) {
  const osc = context.createOscillator();
  const gain = context.createGain();
  osc.setPeriodicWave(wave);
  osc.frequency.setValueAtTime(hz, start);
  if (glideTo) osc.frequency.exponentialRampToValueAtTime(glideTo, start + length * 0.8);
  gain.gain.setValueAtTime(0, start);
  gain.gain.linearRampToValueAtTime(level, start + 0.03);
  gain.gain.setValueAtTime(level, start + length - 0.06);
  gain.gain.linearRampToValueAtTime(0, start + length);
  osc.connect(gain).connect(context.destination);
  osc.start(start);
  osc.stop(start + length + 0.02);
}

for (const button of document.querySelectorAll("button.hear")) {
  const beads = [...button.parentElement.querySelectorAll(".swara")];
  const steps = button.dataset.semitones.split(" ").map(Number);
  const glide = button.dataset.glide === "yes";
  button.onclick = () => {
    ears ??= new AudioContext();
    const wave = harmonium(ears);
    const beat = 0.42;
    const start = ears.currentTime + 0.05;
    const total = steps.length * beat;
    tone(ears, wave, SA_HZ / 2, start, total + 0.3, 0.05);  // the drone: Sa below
    tone(ears, wave, SA_HZ * 0.75, start, total + 0.3, 0.035);  // and Pa below it
    steps.forEach((step, i) => {
      const hz = SA_HZ * 2 ** (step / 12);
      const next = glide && i + 1 < steps.length ? SA_HZ * 2 ** (steps[i + 1] / 12) : null;
      tone(ears, wave, hz, start + i * beat, beat * (glide ? 1.0 : 0.9), 0.16, next);
      setTimeout(() => {
        beads.forEach((bead, j) => bead.classList.toggle("on", j === i));
      }, (start - ears.currentTime + i * beat) * 1000);
    });
    setTimeout(() => beads.forEach((bead) => bead.classList.remove("on")),
      (start - ears.currentTime + total) * 1000 + 100);
  };
}
