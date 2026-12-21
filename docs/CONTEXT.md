# Context — why Sargam, and the rules we are playing by

> **Kept for the record.** Written at the start of the build to plan it; it is not kept up to date.
> The current state of the project is in the [README](../README.md) and [SPEC.md](SPEC.md).

## The event

**Code Olympics Winter Championship 2026 (Edition 03)**, run by Hackathon Raptors (UK community interest company).
Online, 72-hour build, free entry, teams of 1–4 (Sargam is a solo entry). Event page: https://codeolympics.com/winter-2026/ ·
Brief: https://codeolympics.com/winter-2026/brief/

| Milestone | UTC | IST |
| --- | --- | --- |
| Kickoff (code may be written from here) | Fri 18 Dec 2026, 18:00 | Fri 18 Dec, 23:30 |
| Submissions close (no late entries) | Mon 21 Dec 2026, 18:00 | Mon 21 Dec, 23:30 |
| Judging | 22 Dec – 6 Jan | |
| Results on Discord, with score breakdowns | 8 Jan 2027 | |

Our internal feature freeze: **Mon 21 Dec, 18:00 IST**. Submit by **22:30 IST** at the latest.

## Lanes and prizes

Four lanes; each team enters **one lane with one project** (lane can be changed until the deadline).

- **Sprint** — ≤300 counted lines, standard library only.
- **Precision** — own test suite; judges attack with hostile input.
- **Endurance** — biggest complete system.
- **Freestyle** — open topic: *"Bring an idea nobody asked for and make it real. Any domain and any form, as long as
  it runs."* Judged on **originality and how far you took the idea**. README must **say why it exists**.
  Libraries allowed.

Prizes: lane gold $300 + medal; silver/bronze medal + certificate. **Overall champion** (highest single score across all
lanes) gets an extra $800. Every submitting team gets a participation certificate.

**We are entering Freestyle with Sargam**, aiming for overall champion, with the Freestyle gold as the floor.

## Scoring rubric (same weights in every lane; weighted average across judges)

| Criterion | Weight | What it means for Sargam |
| --- | --- | --- |
| Functionality | 30% | Works as described, handles bad input without crashing, runs from the README. → Every CLI path tested; friendly errors; fresh-clone check. |
| Discipline Mastery (Freestyle) | 30% | Originality of the idea and how far it was taken. → Real language + raga grammar + audio round trip + Turing-completeness proof + multiple ragas. |
| Code Quality | 20% | Readable structure, sensible names, comments that explain why. → Small modules, type hints, dataclasses, no cleverness. |
| Innovation | 20% | An approach judges did not expect, or a familiar problem solved better. → "Grammar = raga rules", "wrong note = syntax error", program ↔ audio round trip. |

Judges are production engineers (Cisco, Oracle, Amazon, Microsoft, Apple, etc.). Each scores a batch of ~10–12
projects. They clone, run from the README, read code. Past Raptors winners were things that **work, prove themselves,
and are honest about limits**. Judges reward round-trip proofs and honest "known limitations" sections.

Reference point for Freestyle: **Gambit** (Code Olympics Summer 2026, 2nd overall, Best Innovation) — stored files as
legal, playable chess games and decoded them byte-for-byte. Surprising concept + verifiable round trip + taken far.
Sargam follows the same pattern.

## Rules from the brief (must follow)

1. Every team member registers on the Tally form (joining Discord is not registration).
2. Write all project code during the build window. Planning, sketching and stack choice before kickoff are allowed.
3. Pre-existing projects are not allowed. Framework starter files are fine if generated after kickoff.
4. Commit history should show the build — commit often.
5. One person submits for the whole team, once.
6. Pre-submission checklist: all members registered; repo public and visible in a private window; README names the
   discipline and run commands; fresh clone works; no secrets in the repo.
7. Judges score the code as it was at the deadline; later commits don't count.
8. AI tools are allowed; the README must say how they were used, and someone on the team must be able to explain
   all the code.

## Why Sargam (the decision trail)

- For the $1,100 overall prize, lane crowding doesn't matter — only how high our own score can go.
- Freestyle's Discipline Mastery *is* originality + depth, so originality counts in ~50% of the score.
- We checked ~20 Freestyle ideas against the web and discarded the ones that already exist.
- Sargam was chosen because: nothing executes ragas as programs with raga grammar as syntax and an audio round trip;
  it has real technical depth (language design, VM, DSP); it has a verifiable round trip like Gambit; and it is
  culturally specific and memorable.
- Closest prior art (acknowledge in README): Swarupa (a notation for Indian classical music), SoundCheck (a scripting
  language to explore raag syntax), music-based esoteric languages (e.g. Velato), Prāsa (an esolang built on Telugu
  poetic metre). None of them runs ragas as programs or round-trips through audio.

## Known risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Pitch detection on real singing is unreliable | Guarantee the round trip on our own synthesised audio; live singing is a stretch goal, stated honestly. |
| Judges don't know ragas | README glossary, a 20-second audio demo, `sargam explain` output. |
| Scope creep | Tiered plan (PLAN.md); freeze at Mon 18:00 IST. |
| Fresh-clone failure | numpy-only dependency; `make install && make test` checked from a clean clone Sunday night and Monday. |
| "Is it just a gimmick?" | Depth: real grammar errors, Turing-completeness proof, assembler, multiple ragas, robustness tests. |
