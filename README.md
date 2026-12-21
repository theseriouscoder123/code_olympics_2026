# Sargam

> **A programming language where every program is a raga — and a wrong note is a bug.**

**Code Olympics Winter Championship 2026 · Freestyle lane**

**[Website](https://theseriouscoder123.github.io/code_olympics_2026/)** · **[Judges' walkthrough](https://theseriouscoder123.github.io/code_olympics_2026/judges.html)** · **[The music, for programmers](https://theseriouscoder123.github.io/code_olympics_2026/music.html)** · **[Try it in your browser](https://theseriouscoder123.github.io/code_olympics_2026/playground/)** (no install)

```console
$ sargam play examples/hello_yaman.sargam -o hello.wav     # the program, performed
wrote hello.wav: 30.8 s, Raag Yaman, Sa = C#4

$ sargam listen hello.wav --run                             # the recording, executed
heard Raag Yaman, Sa = C#4, tempo 0.2 s, 28 phrases
Hello, World!
```

That WAV file *is* the program. Sargam renders source code as Indian classical music (a melody over a
tanpura drone), and can listen to that recording, rebuild the **exact** source byte for byte, and run it.

---

## Why it exists

Programming languages borrow their grammar from mathematics and English. Indian classical music has had a
grammar of its own for centuries: a **raga** says which notes may be sung and how a melody may move, and a
note outside the raga is *besur*, wrong. That is exactly what a syntax error is.

Sargam takes that seriously:

- **The raga is the grammar.** Every program declares a raga. A note outside it is a compile error with a
  line, a column and a suggested fix, just like a typo in any other language.
- **Meaning lives in movement, not in pitch.** Instructions come from the *steps* a melody takes along the
  raga's own scale. So a program means the same thing in any key, as a song does.
- **A program can be performed and heard back.** The audio is not a gimmick bolted on: the recording is
  designed so a computer can transcribe it perfectly, which makes the round trip a proof, not a demo.
- **It is a real language.** A stack machine with loops, memory and I/O, an assembler that composes melodies,
  and a Brainfuck translator that shows any computation can be written as a raga.

It exists because nobody asked for it, and because "a wrong note is a bug" turned out to be literally true.

### In 30 seconds, for a judge

New to Indian classical music? Read **[The music behind Sargam](https://theseriouscoder123.github.io/code_olympics_2026/music.html)** first: ten minutes,
for programmers, with buttons that play each idea (what a raga is, the notes, besur), and after each
one what Sargam does with it.

1. `make install && make test` (or `pip install -e ".[dev]"` and `python -m pytest -q`).
2. `sargam verify examples/hello_bhupali.sargam`: plays a program, listens to the audio, rebuilds the
   source byte for byte and runs both.
3. `sargam check examples/errors/typo.sargam`: a wrong note in a raga is a compile error, with a caret and
   a suggested note.
4. `sargam run examples/hanoi_bhupali.sargam`: real programs, written in Bandish and compiled to ragas.
5. Open the [browser playground](https://theseriouscoder123.github.io/code_olympics_2026/playground/): no install at all.

Or follow the **[judges' walkthrough](https://theseriouscoder123.github.io/code_olympics_2026/judges.html)** on the website: twelve steps that run in the page
itself (no install), each with the same step as a terminal command and the part of the rubric it shows.

### Contents

| Section | What it shows |
| --- | --- |
| [The music primer](https://theseriouscoder123.github.io/code_olympics_2026/music.html) (website) | ragas, notes, besur, taal, for programmers, with sound |
| [Quick start](#quick-start) | install, test, first commands; the browser playground |
| [Sargam in two minutes](#sargam-in-two-minutes) | notes, ragas as grammar, besur errors, how movement becomes instructions |
| [Bandish](#bandish-a-real-language-that-compiles-into-ragas) | a high-level language (functions, arrays, recursion) that compiles into ragas |
| [Under Bandish](#under-bandish-the-assembler-and-composer) | the assembler and the composer that turns instructions into melody |
| [Turing completeness](#turing-completeness-brainfuck-in-a-raga) | Brainfuck in a raga; a raga that sings itself (a quine) |
| [The audio round trip](#the-audio-round-trip) | play, listen, rooms, meend, a human singer, taal and tabla, scores, MIDI, a debugger, a checksum, any file as a raga |
| [Commands](#commands) · [Design decisions](#design-decisions) | every command; why it is built this way |
| [Testing](#testing) · [Known limitations](#known-limitations) | what is tested, what is measured, what does not work |
| [AI usage](#ai-usage) · [Project layout](#project-layout) | how it was built; where the code lives |

---

## Quick start

Needs Python 3.11+ (the only runtime dependency is numpy).

```bash
git clone https://github.com/theseriouscoder123/code_olympics_2026.git && cd code_olympics_2026
make install          # pip install -e ".[dev]"
make test             # about 1,800 tests, ~1 minute
make roundtrip        # every example: play -> listen -> byte-identical source -> same output
```

No `make` (e.g. plain Windows)? Use `pip install -e ".[dev]"` and `python -m pytest -q`.

Then try:

```bash
sargam ragas                                         # the six ragas and their notes
sargam run examples/fizzbuzz_yaman.sargam            # FizzBuzz, written as Raag Yaman
sargam explain examples/countdown_malkauns.sargam    # how each phrase becomes an instruction
sargam play examples/hello_bhupali.sargam -o hello.wav && sargam listen hello.wav --run
sargam verify examples/hello_bhupali.sargam          # the whole round trip, checked, in one command
sargam run examples/hanoi_bhupali.sargam             # Towers of Hanoi, written in Bandish
echo "any text" | sargam run examples/cat_bhupali.sargam
sargam bf examples/bf_hello.bf --raag yaman -o bf.sargam && sargam run bf.sargam
```

### Or in your browser

`docs/playground/` runs the whole package in the browser with [Pyodide](https://pyodide.org)
(CPython compiled to WebAssembly): write a program, check, run and explain it, play it, listen to the
audio back into source, draw its score, or record it through the microphone from another device.
Nothing is reimplemented in JavaScript; the page calls `sargam/web.py`.

```bash
make playground                       # rebuild the bundle the page loads
python -m http.server -d docs 8000    # then open http://localhost:8000/playground/
```

It needs an internet connection the first time, to fetch Pyodide and numpy (about 10 MB) from a
CDN. It is published with GitHub Pages from `docs/`: **https://theseriouscoder123.github.io/code_olympics_2026/playground/**

The playground is part of the [project website](https://theseriouscoder123.github.io/code_olympics_2026/): a home page whose demo lights up each note as
the recording plays, the judges' walkthrough (every step runs in the page), a primer on the music
for programmers (ragas, notes and rhythm, with buttons that play each idea), a tutorial, the language reference, how the audio works
(with the measured robustness report), the ragas, and every example. `make site` rebuilds it from
`site/` with `tools/build_site.py`, which takes every table, raga card and terminal session from the
package itself, so the website cannot drift from the code.

## Sargam in two minutes

### Notes (*swaras*)

| Token | `S` | `r` | `R` | `g` | `G` | `m` | `M` | `P` | `d` | `D` | `n` | `N` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Name | Sa | komal Re | Re | komal Ga | Ga | Ma | tivra Ma | Pa | komal Dha | Dha | komal Ni | Ni |
| Semitones above Sa | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 |

Sa is the tonic (think "do"). Lowercase means *komal* (flat), `M` is *tivra* (sharp) Ma. A prefix `.` is the
lower octave, a suffix `'` the upper one: `.N S R G S'`.

### Ragas

A raga is, roughly, **a scale with rules**. If you play only the black keys of a piano you are close to Raag
Bhupali. (For more than this, with sound, see [the music primer](https://theseriouscoder123.github.io/code_olympics_2026/music.html).) Sargam ships six:

| Raga | Notes | Character |
| --- | --- | --- |
| `bhupali` | S R G P D | pentatonic, bright and serene; evening |
| `malkauns` | S g m d n | pentatonic, deep and meditative; late night |
| `yaman` | S R G M P D N | all seven notes with tivra Ma; romantic, evening |
| `bhairav` | S r G m P d N | komal Re and komal Dha; solemn, dawn |
| `khamaj` | up: S G m P D N S' · down: S' n D P m G R S | **asymmetric**; playful, night |
| `gaud-sarang` | up: S R G m M P D S' · down: S' N D P M m G R S | **vakra (zig-zag)**; afternoon |

Khamaj skips Re going up and uses komal Ni coming down, so in Khamaj **whether a note is legal depends on which
direction you reach it from**. Gaud Sarang goes further: it is *vakra*, so some direct moves are forbidden
(G may not climb straight to Ma, nor Pa to Dha) and the melody has to zig-zag (`S G R m G P M D P S'`). The
grammar enforces both:

```console
$ sargam check examples/errors/gaud.sargam
besur: Raag Gaud Sarang does not move up from 'G' straight to 'm'
  --> examples/errors/gaud.sargam:4:7
   |
 4 | S R G m ,
   |       ^
  = hint: it is a vakra (zig-zag) raga: turn back through another note first, as its opening phrase does (S G R m G P M D P S')

1 problem found
```

**Ragas are data, not code.** They live in [`sargam/ragas.toml`](sargam/ragas.toml); add your own in a file of
your own and load it with `--ragas`:

```toml
# durga.toml
[durga]
aaroh = "S R m P D"
mood = "pentatonic, joyful"
```

```bash
sargam --ragas durga.toml compose examples/hello.sasm --raag durga -o hello_durga.sargam
sargam --ragas durga.toml play hello_durga.sargam -o durga.wav
```

The loader checks every rule the language relies on (at least 5 notes, a unique opening phrase so recordings
can be recognised, a `chalan` that obeys its own raga) and names the file and raga when something is wrong.

### A program

```text
raag bhupali          # the raga is the grammar
sa C#4                # tonic used when the program is played (any key works)
tempo 0.2             # seconds per note when played
---
S R G D G ,           # each phrase, ended by ',', is one instruction
R R D ,
```

### Besur: the raga's syntax errors

```console
$ sargam check examples/errors/besur.sargam
besur: 'M' (tivra Ma) is not in Raag Bhupali
  --> examples/errors/besur.sargam:5:5
   |
 5 | G G M ,
   |     ^
  = hint: nearest allowed: 'G' or 'P'. Raag Bhupali uses S R G P D

1 problem found
```

`check` reports every problem in the file at once, in order, like a compiler:

```console
$ sargam check examples/errors/typo.sargam
besur: 'M' (tivra Ma) is not in Raag Bhupali
  --> examples/errors/typo.sargam:4:17
   |
 4 | S R G D G , G G M , S D S S' ,
   |                 ^
  = hint: nearest allowed: 'G' or 'P'. Raag Bhupali uses S R G P D

besur: leap of 5 degrees from 'S' to 'S''
  --> examples/errors/typo.sargam:4:27
   |
 4 | S R G D G , G G M , S D S S' ,
   |                           ^^
  = hint: Sargam allows at most 4 within a phrase; move the note an octave or split the phrase

decode error: 'outc' takes no operand
  --> examples/errors/typo.sargam:5:7
   |
 5 | S S P S ,
   |       ^
  = hint: remove 'S' or end the phrase with ',' before it

3 problems found
```

Once the notes are right, `check` also analyses the program's stack **without running it**, following
every path through loops and function calls:

```console
$ sargam check examples/errors/leaky.sargam
warning: each pass through this loop leaves the stack 1 deeper
  --> examples/errors/leaky.sargam:7:1
   |
 7 | S D ,
   | ^^^
  = hint: usually a missing 'pop' (or an extra one); a loop body should be stack-neutral

warning: 'outn' needs 1 value(s) but the stack holds nothing on some paths here
  --> examples/errors/leaky.sargam:13:1
    |
 13 | P P S ,
    | ^^^^^
  = hint: on at least one path through the program the stack is too shallow here

ok: 9 phrases in Raag Bhupali, no besur notes, 2 warnings
```

A phrase that will run out of stack values every time it is reached is a *stack error*; one that might on some
path is a warning. Programs are music, so finding a bug before a minute of listening matters.

Misspellings get suggestions too: `raag bhupaali` → *did you mean 'bhupali'?*, `Sa Re` → *'Sa' is 'S'*,
`pusj 1` in assembly → *did you mean 'push'?*

Three rules make a note besur:

1. it is not in the raga (*varjit swar*);
2. it leaps more than 4 scale degrees from the previous note in the phrase (a singer would need a breath, so
   start a new phrase);
3. in an asymmetric raga, it is reached from the wrong direction:

```console
$ sargam check examples/errors/khamaj.sargam
besur: 'R' (shuddha Re) is not used ascending in Raag Khamaj
  --> examples/errors/khamaj.sargam:4:3
   |
 4 | S R ,
   |   ^
  = hint: reach it from above, or start a new phrase on it. Raag Khamaj: S G m P D N S' / S' n D P m G R S

1 problem found
```

The raga even shapes the compiled code. Re can only be reached from above, so in Khamaj a number whose base-5
digits contain "0 then 1" (Sa then Re) cannot be sung. The composer works around it like a compiler choosing
other instructions: `hello_khamaj.sargam` prints 'e' (101) as `push 100, push 1, add` (see `sargam disasm`).

### Instructions come from movement

Positions are counted **along the raga's own scale**, not in semitones: in Bhupali, `S R G P D` are degrees
0–4 and `S'` is 5. The *step* between two notes is the difference in degrees. The first step of a phrase
picks the instruction:

| First step | +1 | −1 | +2 | −2 | +3 | −3 | +4 | −4 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Instruction | `push n` | `pop` | `add` | `sub` | `mul` | `div` | `loop` | `end` |

If the first two notes are the same, the *second* step picks:

| Second step | +1 | −1 | +2 | −2 | +3 | −3 | +4 | −4 | 0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Instruction | `dup` | `swap` | `over` | `mod` | `outc` | `outn` | `store` | `load` | `read` |

If the first *three* notes are the same (a sustained note), the third step picks a function instruction:
+1 `call n`, −1 `ret`, +2 `fn n`. A function is `fn n` … `ret`; arguments and results travel on the stack,
and recursion works (`examples/factorial.sasm` computes 1! to 15! recursively, in Raag Khamaj).

A one-note phrase is `nop`. `push` reads the notes after its first two as **base-5 digits** (a note's digit
is its scale degree, so every raga can spell 0–4): `S R G D G` = push, digits G D G = 2 4 2 = 72 = `'H'`.
`loop` … `end` repeat while the top of the stack is non-zero.

Because steps are measured in the raga's own degrees, `S S P` in Bhupali and `S S d` in Malkauns are the
same instruction (`outc`): up three degrees after a repeat, and the same program can be written in any raga, in any key.

`sargam explain` shows the mapping for any file, and `--trace` runs it showing the stack:

```console
$ sargam explain examples/countdown_malkauns.sargam
Raag Malkauns (S g m d n), 29 phrases

where  notes        steps        instruction
-----  -----------  -----------  -----------  ---------------------------------------
5:1    S g m S      +1 +1 -2     push 10      # base-5 digits 2 0
6:1    S n          +4           loop         # while top != 0
7:1    d d n        0 +1           dup
8:1    n n g        0 -3           outn
```

---

## Bandish: a real language that compiles into ragas

A *bandish* is the fixed composition a singer performs within a raga. In Sargam it is a small
high-level language (variables, functions, recursion, `if`/`elif`/`else`, `while`, arrays) that
compiles to the stack assembly below, and from there into any raga:

```text
# examples/hanoi.bandish
fn hanoi(discs, from, to, spare) {
    if discs == 0 { return }
    hanoi(discs - 1, from, spare, to)
    print("disc ", discs, ": ")
    putc('A' + from)
    print(" -> ")
    putc('A' + to)
    println()
    hanoi(discs - 1, spare, to, from)
}

hanoi(4, 0, 2, 1)
```

```bash
sargam compose examples/hanoi.bandish --raag bhupali -o hanoi.sargam   # 205 phrases of Raag Bhupali
sargam run hanoi.sargam                                                 # the 15 moves
sargam compose examples/hanoi.bandish --raag bhupali --sasm             # see the compiled assembly
```

The machine has only a stack, a memory and the `fn`/`call`/`ret` phrases, so the compiler builds the rest:
each call gets a frame of memory cells (so recursion and private locals work), `return` can appear anywhere
(a flag skips the rest of the function), and `<` is computed from the identity `x // (x*x + 1) = -1 if x < 0
else 0`, since the machine has no comparison. Details: [docs/SPEC.md §8b](docs/SPEC.md).

Programs written in Bandish (all in `examples/`, each checked against an independent Python implementation):

| Program | What it shows | Raga |
| --- | --- | --- |
| `primes.bandish` | sieve of Eratosthenes with an array | Malkauns |
| `hanoi.bandish` | recursion with four parameters | Bhupali |
| `sort.bandish` | insertion sort, nested loops, a function | Bhairav |
| `guess.bandish` | an interactive game (finds your number by binary search) | Yaman |
| `rot13.bandish` | a text filter over standard input | Khamaj |
| `collatz.bandish` | functions with loops and `if`/`else` | Bhupali |

## Under Bandish: the assembler and composer

Writing notes by hand is fun once. For real programs, write readable stack assembly (`.sasm`) and let
`sargam compose` turn it into a melody in any raga:

```text
# fizzbuzz.sasm (excerpt)
push 1 set n
push 30
loop
  get n push 15 mod not
  if print "FizzBuzz" else ... endif
  ...
end
```

```bash
sargam compose examples/fizzbuzz.sasm --raag malkauns -o fizzbuzz_malkauns.sargam
```

Macros: `print "text"`, `push -7`, `push 'A'`, `neg`, `not`, `eq`, named variables `set x` / `get x`,
`if … else … endif`, and named functions `fn name … ret` / `call name`. They all expand to plain instructions (see [docs/SPEC.md §8](docs/SPEC.md)).

An instruction only fixes the *shape* of a phrase (its steps), so the composer chooses where each phrase
starts. It picks the start closest to where the previous phrase ended and prefers the middle octave, so the
result moves like a melody instead of jumping around, and it is grammatical by construction. Every melody
ends with a single Sa, a one-note phrase that does nothing, because a raga resolves to its tonic.

It also works in reverse. Because a program's meaning is its movement, not its notes, any program can be
read back as code and performed in a different raga:

```bash
sargam disasm examples/countdown_malkauns.sargam                    # back to readable assembly
sargam convert examples/fizzbuzz_yaman.sargam --raag bhairav -o fb.sargam   # FizzBuzz in Raag Bhairav
```

Converting `hello_yaman.sargam` into Malkauns gives exactly the checked-in `hello_malkauns.sargam`.

## Turing completeness: Brainfuck in a raga

`sargam bf` translates any Brainfuck program into Sargam (via the assembler), so any computation can be
performed as a raga. The data pointer stays on the stack, tape cells live in memory, cells wrap at 8 bits.

```bash
sargam bf examples/bf_hello.bf --raag bhairav -o bf_hello.sargam
sargam run bf_hello.sargam          # Hello, World!
```

Beyond the fixed examples, the tests run **80 random Brainfuck programs** through Sargam in random ragas and
check that the output matches an independent reference interpreter.

It also works from the inside: `examples/bf_interpreter.bandish` is a Brainfuck interpreter *written in
Bandish*, composed into Raag Malkauns (1,200 phrases, about 20 minutes of music). Give it a Brainfuck program,
`!`, then that program's input:

```bash
printf ',[.,]!any text' | sargam run examples/bf_interpreter_malkauns.sargam      # echoes "any text"
sargam run examples/bf_interpreter_malkauns.sargam --input examples/bf_interpreter.in   # Hello, World!
```

25 more random Brainfuck programs are run through this melody and compared with the reference interpreter.

### A raga that sings itself

`sargam quine --raag yaman` writes a program whose output is **its own source code**, byte for byte. Its first
section is data (one `push` phrase per character of the second section, in a fixed spelling); the second
section moves the data into memory, prints the header, re-spells every data phrase from its number, then
prints the characters, which are itself. Played and transcribed, it still prints itself:

```console
$ sargam quine --raag yaman -o quine.sargam
$ sargam run quine.sargam | cmp - quine.sargam && echo "prints itself"
prints itself
$ sargam verify quine.sargam
played quine.sargam: 2167.6 s of audio, 1887 phrases
PASS  listen recovered the source byte for byte
PASS  both run to the same output (21691 characters)
```

---

## The audio round trip

```mermaid
flowchart LR
    A[".sargam source"] -->|sargam play| B["stereo WAV<br/>melody + tanpura"]
    B -->|sargam listen| C["recovered source<br/>(byte-identical)"]
    C -->|sargam run| D["same output"]
```

The recording is designed to be read back exactly:

- **Stereo split.** The melody is on the left channel and the tanpura drone on the right. You hear both; the
  transcriber reads only the left, so the drone can never be mistaken for a note.
- **The performer announces the raga.** Every recording opens with the raga's ascending scale (*aaroh*) from Sa
  to upper Sa. From it, `listen` learns the tonic, which raga it is and the tempo, so it needs no options.
- **Articulation.** Every note ends in 25 ms of silence (so `S S P` stays three notes) and every phrase in
  200 ms (so phrases can't be confused with notes).
- **Transcription.** Loudness finds the notes; the [YIN](http://audition.ens.fr/adc/pdf/2002_JASA_YIN.pdf)
  pitch detector (implemented in numpy) measures each one; every pitch is read relative to the announced Sa.
  The output is the one canonical spelling of the program, so the comparison is byte for byte.

Anyone can check this claim on any program with one command:

```console
$ sargam verify examples/hello_bhupali.sargam
played examples/hello_bhupali.sargam: 30.8 s of audio, 29 phrases
PASS  listen recovered the source byte for byte
PASS  both run to the same output (14 characters)
```

Tested: every example; tonics from C3 to B4; tempos 0.1–0.4 s per note; 16, 22.05, 44.1 and 48 kHz; 8/24/32-bit
files; and (slow tests, `make test-all`) 30 dB white noise, quiet recordings and mono exports.

### Through the air

A recording does not have to stay a file. Melody and drone mixed into one channel transcribe too: the
transcriber learns the drone's spectrum from the pauses between phrases, subtracts it from every note, and
finds the fundamental from the harmonics that remain, the way an ear picks a voice out of a tanpura. That
makes a microphone in a room possible. `sargam air` simulates one (both speakers into one microphone, a small
speaker's missing bass, reverberation, background noise, two clocks that disagree), and `verify --air`
proves the round trip through it:

```console
$ sargam verify examples/hello_bhupali.sargam --air
played examples/hello_bhupali.sargam through a simulated room: 30.9 s of audio, 29 phrases
PASS  listen recovered the source byte for byte
PASS  both run to the same output (14 characters)
```

Reverberation fills the short gaps between notes, so the transcriber also splits notes at their attacks: the
direct sound reaches the microphone before the echoes. To try a real room, play a WAV aloud and record it with
any recorder (see [`recordings/HOW_TO_RECORD.md`](recordings/HOW_TO_RECORD.md)).

### Meend: gliding between notes

A singer does not jump from note to note: close notes are joined by a *meend*, a glide through the pitches
between them. `sargam play --meend` performs a program that way. Within a phrase, notes up to four
semitones apart are sung in one breath, each reached by a smooth glide; a repeated note or a wider leap is
articulated as before. The program, its timing and its rests are unchanged.

That takes away the transcriber's easiest clue: there is no gap and no attack between joined notes, only
a continuous slide. `listen` needs no flag for it. The prelude, which is always played plainly, tells it
how long a beat is and how much of a beat sounds in this recording. A stretch that sounds for *n* beats is
cut into *n* pieces; each piece's pitch is measured after its glide, and neighbouring pieces with the same
pitch are joined again. So the round trip stays byte-exact, in stereo, in mono and through a room:

```console
$ sargam verify examples/hello_malkauns.sargam --meend --air
played examples/hello_malkauns.sargam, legato with meend, through a simulated room: 30.9 s of audio, 29 phrases
PASS  listen recovered the source byte for byte
PASS  both run to the same output (14 characters)
```

### A human singer

`play` is a machine: every note exactly in tune and on the beat. A person is neither, and `listen`
should not depend on it. `sargam play --human SEED` sings the melody as a careful amateur would, with
random but repeatable imperfections:

- every note starts a little early or late, and the tempo slowly speeds up and relaxes;
- every note is a little sharp or flat, and the whole performance slowly drifts by up to a third of
  a semitone away from the tonic and back;
- longer notes get vibrato, and loudness and attacks vary.

Four things in `listen` make that work. It names notes against a tuning that follows the singer (Sa
plus the median error of the last few seconds of notes), so a slow drift is followed while one wayward
note is not. It hears in the raga's context: a pitch that falls between a note of the raga and a note
outside it is heard as the raga's note, as a listener would hear it. It takes the beat as the median
gap between the prelude's onsets, so one slip cannot skew it. And it splits any stretch that lasts
several beats, in the prelude as in the body, so two notes run together are still two notes.

```console
$ sargam verify examples/hello_khamaj.sargam --human 7 --air
played examples/hello_khamaj.sargam, sung by a simulated person (seed 7), through a simulated room: 32.5 s of audio, 31 phrases
PASS  listen recovered the source byte for byte
PASS  both run to the same output (14 characters)
```

Real voices are next: [recordings/HOW_TO_RECORD.md](recordings/HOW_TO_RECORD.md) explains how to
record a performance for `listen`.

### Taal: rhythm, and a tabla that `listen` can hear

A raga is half the story; the other half is *taal*, the rhythmic cycle. A program may name one in its header
(`taal teentaal`, `jhaptaal`, `rupak`, `keherwa`, `dadra`). Its meaning does not change, but its performance
does: every note and rest falls on a matra (beat), the body starts on *sam* (beat 1) after the
unaccompanied prelude, and a synthesised tabla plays the taal's theka beside the drone. Its dayan is tuned
to Sa, as a real tabla's is.

`listen` recovers the taal too, so the round trip stays byte-exact. It fits the matra grid to the note
onsets, measures at every matra how sharply the bass band jumps (the bayan's boom), and correlates that
with each taal's pattern of bayan strokes, which is unique to each taal. It works in stereo, in mono, and
through the simulated room, and it never claims a taal that is not there.

```console
$ sargam taals
teentaal  16 matras  X dha dhin dhin dha | 2 dha dhin dhin dha | 0 na tin tin na | 3 ta dhin dhin dha
rupak      7 matras  0 tin tin na | 2 dhi na | 3 dhi na
...
$ sargam compose examples/hello.sasm --raag yaman --taal teentaal -o hello_teentaal.sargam
$ sargam play hello_teentaal.sargam -o hello_teentaal.wav
$ sargam listen hello_teentaal.wav | head -4
heard Raag Yaman, Sa = C#4, tempo 0.2 s, 31 phrases
raag yaman
sa C#4
tempo 0.2
taal teentaal
```

A performance resolves on sam, so `check` warns when a program in a taal ends anywhere else, and
`compose --taal` pads the program with no-op phrases so that its final Sa lands there.

### Seeing it: scores, MIDI and a debugger

`sargam score` draws a program as an HTML page: every note where it sounds, on staff lines for the
raga's own notes, the instruction under each phrase, coloured by kind, and with a taal the matras
marked with sam (X), claps and khali (0). Give it a recording and it draws the spectrogram behind the
notes on the same pitch axis, with the notes `listen` heard outlined on top. It is the quickest way to
see why a damaged recording failed.

```console
$ sargam play examples/hello_bhupali.sargam -o hello.wav
$ sargam air hello.wav -o room.wav --reverb 0.5
$ sargam score examples/hello_bhupali.sargam --listen room.wav -o hello.html
```

`sargam midi` writes the same performance as a Standard MIDI File (melody, tanpura, and tabla on the
percussion channel when there is a taal; `--meend` turns glides into pitch bends), so the raga opens
in MuseScore, GarageBand or any DAW as editable notes. Like the WAV writer, it is written by hand to
keep numpy the only dependency.

`sargam debug` steps through a program phrase by phrase. Each stop shows the phrase about to be sung,
what it means and the stack; breakpoints are source lines, `next` steps over a whole function call,
and `list` puts a caret under the phrase in the source:

```console
$ sargam debug examples/hello_bhupali.sargam
29 phrases; type 'h' for help
-> 5:1     S R G D G            push 72      stack []
(sargam) b 12
breakpoint at line 12
(sargam) c
  printed 'H'
  printed 'e'
  printed 'l'
breakpoint, line 12
-> 12:1    R R D                outc         stack [108]
```

### The tihai: a checksum you can hear

A Hindustani performance often closes with a *tihai*, a phrase played three times. `sargam seal` closes a
program with one: a phrase carrying a CRC-16 of every note before it, played three times. As code it is three
harmless `push`es after the last instruction. `listen` and `check` read it back by majority vote (one copy can
be damaged), and if the notes no longer match their seal, the program is reported and **not run**, because a
damaged recording could be a different, valid program:

```console
$ sargam listen damaged.wav --run
heard Raag Yaman, Sa = C#4, tempo 0.2 s, 29 phrases
tihai: the seal says c424, the notes give 59e0: the program was changed or damaged after it was sealed
```

### Any file as a raga

`sargam encode` turns any file into a sealed program that prints its bytes. The bytes are packed into large
numbers, so each note carries a base-5 digit (2.3 bits), and one function unpacks them. Play it, record it in
a room, and `decode` gives the file back, checked by its tihai:

```console
$ sargam encode note.txt --raag yaman -o note.sargam
encoded 25 bytes as 29 phrases in Raag Yaman (about 0.8 minutes of music)
$ sargam play note.sargam -o note.wav
$ sargam air note.wav -o heard.wav                 # or play it aloud and record it
$ sargam decode heard.wav -o back.txt
decoded 25 bytes into back.txt; the tihai matches
```

It is slower than a 1960s modem: one to two seconds of melody per byte.

---

## Commands

| Command | What it does |
| --- | --- |
| `sargam run FILE [--input F] [--max-steps N]` | run a program (stdin is read only if the program reads input) |
| `sargam check FILE` | report every notation, grammar, structure and stack problem (without running) |
| `sargam explain FILE [--trace]` | phrase → steps → instruction listing, or a step-by-step stack trace |
| `sargam debug FILE [--input F]` | step through a program with breakpoints, watching the stack |
| `sargam score FILE [-o F.html] [--listen F.wav]` | draw the program as a score (with a recording's spectrogram) |
| `sargam midi FILE [-o F.mid] [--meend]` | the performance as a MIDI file |
| `sargam play FILE [-o F.wav] [--sa NOTE] [--tempo S] [--meend \| --human SEED]` | render as music (`--meend`: legato with glides; `--human`: a simulated imperfect singer) |
| `sargam listen F.wav [-o F] [--run]` | transcribe a recording back into source (and run it) |
| `sargam verify FILE [--input F] [--keep F.wav] [--air] [--meend \| --human SEED]` | play → listen → byte comparison → run both, in one step (`--air`: through a simulated room) |
| `sargam air F.wav -o G.wav [--noise DB] [--reverb SEC]` | what a microphone in a room would record from F.wav |
| `sargam seal FILE [-w] [-o F]` | append a tihai: a checksum played three times, checked by `listen` and `check` |
| `sargam encode FILE --raag R [-o F]` | any file as a sealed raga that prints its bytes |
| `sargam decode F.wav\|F.sargam -o FILE` | the file back, only if the tihai matches |
| `sargam compose FILE --raag R [--taal T] [-o F] [--sasm]` | compile `.bandish` / assemble `.sasm` and compose it into a raga |
| `sargam convert FILE --raag R [-o F]` | the same program, re-composed in another raga |
| `sargam bf FILE.bf --raag R [-o F] [--sasm]` | translate Brainfuck |
| `sargam disasm FILE` | read a program back as assembly |
| `sargam quine --raag R [-o F]` | write a raga that prints its own source |
| `sargam fmt FILE [-w]` | rewrite in canonical form |
| `sargam ragas` | list the ragas |
| `sargam taals` | list the taals and their thekas |

Exit codes: 0 ok, 1 Sargam error (always a message with a location, never a traceback), 2 bad usage.

---

## Design decisions

- **Grammar from music, semantics from movement.** Using pitch directly would tie a program to a key. Using
  steps along the raga's scale makes programs transposable and lets one program exist in every raga.
- **Base-5 numbers.** Every raga has at least five notes, so five digits keeps numbers spellable everywhere.
- **Leaps of at most 4 degrees.** It is a real melodic constraint, and also exactly the largest step the
  instruction set uses, so every instruction is singable in every raga.
- **One canonical text per program.** It is what makes "byte for byte" a meaningful claim, and `sargam fmt`
  gives humans the same normal form.
- **The drone on its own channel, and a calibration prelude.** The two decisions that make transcription
  exact instead of approximate.
- **Errors teach.** Every error says what is wrong, where (with a caret), and what would fix it.
- **numpy only.** Pitch detection, synthesis and WAV handling are written from scratch on numpy and the
  standard library, so a fresh clone installs in seconds.

Full details: [docs/SPEC.md](docs/SPEC.md), including a log of every decision made during the build.

## Testing

`make test` runs about 1,800 tests in about a minute: every token, grammar rule and instruction in every
raga; every assembler macro; golden output for every example; disassemble → re-compose in all six ragas for
every example; the audio round trip for every example; Brainfuck differential tests; seeded fuzzing of every
stage; and hostile input (bad notes, broken files, silent/corrupt/truncated/noise-only audio,
huge numbers, infinite loops). `make test-all` adds the slower audio robustness tests.

How far the audio holds is measured, not claimed: `make robustness` damages recordings one way at a time
(mono mixes, low sample rates, low tonics, fast tempos, noise, reverberation, distance, small speakers,
clock drift, legato, taal) and writes the results to [docs/ROBUSTNESS.md](docs/ROBUSTNESS.md).

## Known limitations

- **Ragas are simplified.** Real ragas also have characteristic phrases (*pakad*), emphasised notes and
  ornaments (*meend*, *gamak*). Sargam models the note set, direction rules, forbidden moves and leap
  limits only. Meend (gliding) is performed and understood; gamak (oscillation) is not.
- **Human performances are simulated, not yet recorded.** `play --human` models timing jitter, tempo
  wander, tuning drift and vibrato, and `listen` handles them; a real voice adds breathiness, sliding
  into notes and larger timing changes, which are untested until real recordings are in.
- **Rooms have limits** (measured in [docs/ROBUSTNESS.md](docs/ROBUSTNESS.md)). Every program survives
  noise down to 15 dB SNR, RT60 up to 0.5 s, speakers with no bass below 800 Hz and 2% clock drift;
  beyond that (10 dB SNR, RT60 1.2 s, a microphone far from the speaker, 5% drift) some or all fail.
  A failure is always visible: an error, or a source that differs.
- **Programs are long as music.** Each instruction is a phrase, so Hello World is about 30 seconds.

## Prior art

Music has met programming before: [Velato](https://esolangs.org/wiki/Velato) uses MIDI files as source, and
Swarupa and SoundCheck are notations and tools for exploring raga structure. Prāsa is an esolang built on Telugu
poetic metre. As far as we found, none uses a raga's rules as a language's grammar, or round-trips programs
through audio.

## AI usage

This project was built with **Claude Code** (Anthropic's AI coding assistant) as the main implementer, during
the hackathon window. The human team member chose the idea, set the scope and priorities, reviewed and
validated the plan and decisions, and is able to explain every part of the code. Claude wrote the
implementation, the tests and the documentation, and made detailed design decisions, all of which are recorded
in [docs/SPEC.md §13](docs/SPEC.md). The commit history shows the build step by step.

## Project layout

```text
sargam/        lexer, grammar, decoder, vm, assembler, disasm, bf, bandish_syntax + bandish (parser,
               compiler), analysis, quine, tihai,
               encode, taal, explain, debug, score, midi, performance (timeline), formatter, suggest,
               web (the playground's API), cli; ragas.py + ragas.toml (the ragas, as data)
sargam/audio/  synth (play), human (a simulated singer), transcribe (listen), spectral (pitch under a
               drone), channel (the room),
               tabla, rhythm (hearing the taal), roundtrip (verify), wavfile
tools/         robustness.py (writes docs/ROBUSTNESS.md), build_playground.py (the page's bundle),
               build_site.py (the website, from site/)
site/          the website's templates, stylesheet and script
examples/      .sasm / .bandish / .bf sources, generated .sargam files, expected .out (regenerate:
               make examples); errors/ holds deliberately broken programs; README.md lists them all
tests/         pytest suite
docs/          the website (generated), SPEC.md (language reference), ROBUSTNESS.md (measured
               limits), playground/ (the browser version), PLAN.md, CONTEXT.md; README.md says which
```

## License

MIT. See [LICENSE](LICENSE).
