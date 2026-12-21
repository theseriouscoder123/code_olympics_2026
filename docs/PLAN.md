# Build Plan — Sargam (72 hours, solo build by Claude)

> **Kept for the record.** Written at the start of the build to plan it; it is not kept up to date.
> The current state of the project is in the [README](../README.md) and [SPEC.md](SPEC.md).

Window: **Fri 18 Dec 23:30 IST → Mon 21 Dec 23:30 IST**. Feature freeze **Mon 18:00 IST**. Submit by **22:30 IST**.

## Scope tiers

Finish a tier completely (tests + docs) before starting the next. If behind schedule, cut from the bottom.

### Tier 1 — must ship (the entry is incomplete without these)
- [x] Lexer, 4 symmetric ragas (bhupali, malkauns, yaman, bhairav), grammar (besur errors with hints)
- [x] Decoder + VM with every instruction in SPEC §6.2 (17 ops + NOP), balanced-loop check, runtime errors with source position
- [x] Assembler with `print` and `if` macros; `sargam compose`
- [x] Examples: hello (all 4 ragas), countdown, fizzbuzz, cat/echo — with golden `.out` files
- [x] `sargam play` (stereo: melody + drone, calibration prelude, articulation gaps)
- [x] `sargam listen` with raga + tonic identification; **round trip byte-for-byte on every example**
- [x] `sargam explain`, `sargam check`, `sargam ragas`
- [x] CLI never shows a traceback for bad input
- [x] README v1 (pitch, why it exists, glossary, quick start, language reference, limitations, AI usage)

### Tier 2 — depth (this is what wins Discipline Mastery)
- [x] Brainfuck translator + BF hello world / echo tests (Turing-completeness proof)
- [x] Robustness tests: noise 30 dB SNR, tempo range, 22.05/48 kHz, mono
- [x] `sargam fmt` (canonical formatter)
- [x] Composer polish: smoother melodies (fewer leaps, stays near madhya saptak)
- [x] 20–30 s demo audio clip (on the website's home page; the demo video was dropped)

### Tier 3 — stretch (only if Tier 2 is green by Sunday evening)
- [x] Asymmetric raga Khamaj with direction-dependent grammar (SPEC §13 decision 18)
- [ ] Live input: transcribe a human singing / harmonium recording (a simulated singer and microphone input are built; a real voice is untested)
- [x] Taal: five taals, a tabla `listen` can hear, and a warning when a program misses sam
- [ ] Just-intonation rendering option
- [x] Web page: grew into the website and a browser playground running the whole package

## Ownership

Solo build: Claude owns every module and every decision. The schedule below keeps its two tracks (language,
audio) as an order of work, not as two people. The interface contract still holds because it keeps the audio code
independent of the language core:
- `lexer.parse(text) -> Program(header: Header, phrases: list[Phrase])`; `Note(pc, octave, line, col)`.
- `formatter.canonical(program) -> str`.
- `synth.render(program) -> (samples: np.ndarray[int16, (n, 2)], sample_rate)`.
- `transcribe.transcribe(path) -> Program` (raises `AudioError`).

## Schedule (IST)

| Block | Language track | Audio track | Checkpoint |
| --- | --- | --- | --- |
| **Fri 23:30 – Sat 03:00** | Repo scaffold (pyproject, Makefile, CI-free pytest), errors, ragas, lexer + tests | Synth: render a hand-built note list to stereo WAV with drone, gaps, rests | First commit by 23:45. `make test` green. A WAV you can listen to. |
| **Sat 09:00 – 14:00** | Grammar + decoder + VM; hello example runs from hand-written notes | YIN pitch tracker on clean synth audio; note segmentation | `sargam run hello` prints Hello |
| **Sat 15:00 – 21:00** | Assembler + `print` macro + compose; all Tier 1 examples generated | Calibration prelude: tonic + raga identification; canonical output | **First full round trip** on hello |
| **Sat 22:00 – Sun 02:00** | `if` macro, fizzbuzz, explain, check, ragas; error-message polish | Round trip on all examples in `make roundtrip`; edge cases (silent/short/corrupt WAV) | Tier 1 complete |
| **Sun 10:00 – 16:00** | BF translator + tests; formatter | Robustness tests (noise/tempo/sample rate/mono), slow marker | Tier 2 core done |
| **Sun 17:00 – 23:00** | Composer polish; README language reference | Demo audio clip; README audio section | Fresh-clone test #1 |
| **Mon 09:00 – 18:00** | Tier 3 only if green; otherwise bug fixing + code-quality pass | Demo video (2 min); Tier 3 live-singing experiment if green | **18:00 FEATURE FREEZE** |
| **Mon 18:00 – 22:30** | Final README, AI usage section, limitations | Fresh-clone test #2 in a private window; submit | Submitted ≥ 1 h early |

Sleep is in the gaps. Don't skip it — tired code fails fresh-clone tests.

## Demo script (README + video)

1. `sargam play examples/hello_yaman.sargam -o hello.wav` → play it (judges *hear* the program).
2. `sargam listen hello.wav --run` → prints `Hello, World!` from audio alone.
3. Introduce a wrong note → `sargam check` shows the besur error with caret and hint.
4. `sargam compose fizzbuzz.sasm --raag malkauns` → same program, different raga, different mood.
5. `sargam bf hello.bf` → Turing completeness.
6. `sargam explain` → how notes become instructions.

## Pre-submission checklist

- [ ] Registered on https://tally.so/r/5Xb5RQ
- [ ] Repo public; visible in a private browser window
- [ ] Fresh clone: `make install && make test && make roundtrip` pass
- [ ] README: discipline (Freestyle), why it exists, run commands, design decisions, limitations, AI usage
- [ ] Demo audio + video links work
- [ ] No secrets, no large WAVs committed
- [ ] Commit history shows steady progress
- [ ] Submission form filled once by one person,
