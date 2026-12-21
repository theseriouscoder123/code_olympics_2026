# docs/

This folder is two things: the project's written documentation, and the website that GitHub Pages
publishes at **https://theseriouscoder123.github.io/code_olympics_2026/**.

## Read these

| File | What it is |
| --- | --- |
| [SPEC.md](SPEC.md) | The language specification: notation, ragas, grammar, instructions, the machine, the audio format. §13 logs every design decision, in the order it was made during the build. |
| [ROBUSTNESS.md](ROBUSTNESS.md) | Where the audio round trip holds and where it breaks, measured by `make robustness`. |
| [CONTEXT.md](CONTEXT.md), [PLAN.md](PLAN.md) | The hackathon brief and the build plan, written at the start and kept for the record. |

## The website (generated: do not edit here)

`index.html`, `judges.html`, `music.html`, `learn.html`, `reference.html`, `how-it-works.html`,
`ragas.html`, `examples.html`, `playground/` and `assets/` are built from [`site/`](../site) by
`make site` (`tools/build_site.py`); the playground's `sargam.zip` is the package itself, built by
`make playground`. A slow test fails if any of them is out of date.

To preview the site locally:

```bash
python -m http.server -d docs 8000    # then open http://localhost:8000
```

Where to start on the website:

- [The judges' walkthrough](https://theseriouscoder123.github.io/code_olympics_2026/judges.html):
  twelve steps, most of them run in the page.
- [The music behind Sargam](https://theseriouscoder123.github.io/code_olympics_2026/music.html):
  ragas and notes for programmers, with sound.
- [Learn Sargam](https://theseriouscoder123.github.io/code_olympics_2026/learn.html): write a
  program by hand in ten minutes.
