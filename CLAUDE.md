# CLAUDE.md — Sargam

Read this first. It is the single source of truth for working in this repo.
Deeper detail lives in `docs/` — read the relevant file before touching that area:

| File | Read it when |
| --- | --- |
| `docs/CONTEXT.md` | You need the hackathon rules, deadline, rubric, or why we chose this project |
| `docs/SPEC.md` | You touch the language: notation, ragas, grammar, opcodes, VM, audio format |
| `docs/PLAN.md` | You need to know what to build next or what is in/out of scope |

---

## What we are building

**Sargam** is a programming language in which every program is a raga.

- Source code is written in sargam notation (`S R G M P D N`, with komal/tivra variants and octave marks).
- Every program declares a raga. The raga's rules are the language's grammar: a note outside the raga,
  or a move that breaks its ascending/descending rule, is a **syntax error** ("besur") with line, column and a suggested note.
- Instructions come from the **movement between notes** (steps along the raga's own scale), so a program means
  the same thing in any key.
- `sargam play` renders a program as music (melody + tanpura drone). `sargam listen` takes that recording,
  detects pitch, rebuilds the exact source, and runs it. **Program → audio → program must match byte-for-byte.**
- A Brainfuck → Sargam translator proves Turing completeness.

One-line pitch for the README: *"A programming language where every program is a raga — and a wrong note is a bug."*

## Hackathon context (short version — full in docs/CONTEXT.md)

- Event: **Code Olympics Winter Championship 2026** (Hackathon Raptors), online, 72 hours.
- Lane: **Freestyle** — judged on originality and *how far the idea was taken*. README must say why it exists.
- Solo build: Claude owns every module and every design decision. Build window: **Fri 18 Dec 23:30 IST → Mon 21 Dec 23:30 IST** (18:00 UTC). Feature freeze **Mon 18:00 IST**.
- Rubric: Functionality 30% · Discipline Mastery (originality + depth) 30% · Code Quality 20% · Innovation 20%.
- Judges clone the repo and run it from the README. **A fresh clone must work with the documented commands.**

### Hard rules (breaking these can disqualify us)

1. All project code is written inside the build window. No copied pre-existing project code.
2. **Commit early and often** with meaningful messages — the history must show the build.
3. Repo must be public; no secrets committed.
4. README must name the discipline (Freestyle), explain how to run it, explain design decisions, and **disclose AI usage**.
5. The owner must be able to explain every part of the code. Keep code readable, not clever.

## Priorities when making trade-offs

In this order:

1. **It runs from a fresh clone.** Never leave `main` broken. Run `make test` before every commit.
2. **The round trip works** on every example (`play` → `listen` → identical source → same output).
3. **Bad input never crashes** — every error is a clear message with location, never a Python traceback.
4. **Depth over breadth** — finish and polish core features before stretch goals (see PLAN.md tiers).
5. **Readable code** — judges score Code Quality at 20%. Comments explain *why*, not *what*.

## Tech stack and conventions

- **Python 3.11+**. Runtime dependency: **numpy only**. Dev dependency: **pytest**. Do not add other dependencies
  without a strong reason recorded in a commit message.
- Audio I/O uses the stdlib `wave` module (16-bit PCM). No librosa, no scipy unless we explicitly decide otherwise.
- Package layout (see SPEC §10):
  ```
  sargam/            # the package
    cli.py ragas.py lexer.py grammar.py decoder.py vm.py
    assembler.py bf.py explain.py errors.py
    audio/synth.py audio/transcribe.py
  examples/          # .sargam and .sasm programs + expected outputs
  tests/             # pytest
  docs/
  ```
- Type hints on all public functions. Dataclasses for tokens/instructions. No global mutable state.
- Errors: raise subclasses of `SargamError` (in `errors.py`) carrying `line`, `col`, `message`, optional `hint`.
  The CLI catches `SargamError`, prints a friendly message with a caret under the offending note, exits with code 1.
  Unexpected exceptions are bugs.
- Formatting: black-compatible style, 100-char lines. Keep functions short.
- Determinism: synthesis must be deterministic (fixed seeds if any randomness), so round-trip tests are stable.

## Commands (keep these working — the README documents them)

```bash
make install        # pip install -e ".[dev]"
make test           # pytest -q  (must pass before every commit)
make roundtrip      # render every example to WAV, transcribe it, assert identical source

sargam run    examples/hello_bhupali.sargam
sargam check  examples/hello_bhupali.sargam          # grammar only
sargam explain examples/hello_bhupali.sargam         # annotated listing: phrase -> instruction
sargam play   examples/hello_bhupali.sargam -o hello.wav
sargam listen hello.wav                               # prints recovered source
sargam listen hello.wav --run                         # recovers and runs
sargam compose examples/hello.sasm --raag yaman -o hello_yaman.sargam
sargam bf     examples/bf_hello.bf --raag bhairav -o hello_bf.sargam
```

## Definition of done for any feature

- [ ] Implemented with type hints and a docstring explaining why it exists
- [ ] Unit tests, including at least one bad-input test that asserts a clean `SargamError`
- [ ] Round trip still passes (`make roundtrip`) if the change touches notation, decoder, or audio
- [ ] README / SPEC updated if behaviour or syntax changed
- [ ] Committed with a clear message

## Things to avoid

- Changing the opcode table or notation without updating `docs/SPEC.md` and all examples (examples are generated
  by the assembler — regenerate, don't hand-edit).
- Silent failures: never return partial results without an error or warning.
- Long-running tests: keep `make test` under ~60 s; put slow audio robustness tests behind a `slow` marker.
- Committing generated WAV files larger than ~1 MB (keep one short demo clip in `docs/` at most).

## Ownership

There is no team split. Claude builds everything (language core, audio, tests, README, examples, QA) and makes
all design decisions, including resolving gaps in SPEC.md — record each decision in SPEC.md when it is made.
