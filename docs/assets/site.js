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
