# Sargam Language Specification

Status: describes the language as built. It began as the design agreed before kickoff; §13 records every
decision made during the build, in order, and the sections above were updated to match. Any change to notation
or opcodes must update this file **and** regenerate all examples.

New to the music? The website's [music primer](https://theseriouscoder123.github.io/code_olympics_2026/music.html)
explains ragas, notes and rhythm for programmers, with sound; §2 below is the short version.

---

## 1. Design principles

1. **A program is a performance.** Source is sargam notation; it can be played and recorded.
2. **The raga is the grammar.** Notes outside the raga, or moves that break its rules, are syntax errors.
3. **Meaning lives in movement.** Instructions come from steps *along the raga's own scale*, so a program is
   key-independent (any tonic) — like real music.
4. **Round trip is the proof.** `play` → `listen` must reproduce the source byte-for-byte for every example.
5. **Errors teach.** Every error names the note, the position, the rule broken, and a fix.

## 2. Glossary

| Term | Meaning in music | Meaning in Sargam |
| --- | --- | --- |
| Swara | A note (Sa Re Ga Ma Pa Dha Ni) | A token |
| Sa | The tonic | Reference pitch; base of number digits |
| Raga | A melodic framework: allowed notes + movement rules | A dialect: allowed tokens + grammar |
| Aaroh / Avroh | Ascending / descending note sequence of a raga | Notes allowed when moving up / down |
| Varjit swar | A note forbidden in a raga | A token that is a syntax error in that raga |
| Besur | Off-note / out of tune | The name of our syntax error |
| Komal / Tivra | Flat / sharp variant of a note | Lowercase letter / uppercase `M` |
| Mandra / Madhya / Taar saptak | Lower / middle / upper octave | Octave marks `.` / none / `'` |
| Phrase | A breath-length musical line | One instruction |
| Tanpura | Drone instrument holding Sa and Pa | Background channel in rendered audio |
| Taal | Rhythmic cycle (e.g. teentaal, 16 beats) | Optional bar-line lint + audio timing (stretch) |

## 3. Source format

File extension: `.sargam`, UTF-8 text.

```
# Hello in Raag Bhupali
raag bhupali
sa C#4            # optional: tonic for audio rendering (default C#4 = 277.18 Hz)
tempo 0.2         # optional: seconds per note (default 0.2)
---
S R G D G , S S P , ...
```

- **Header** (before `---`): `raag <name>` (required), `sa <note-name>` (optional), `tempo <seconds>` (optional),
  `taal <name>` (optional, stretch).
- **Body** (after `---`): notes separated by whitespace; `,` ends a phrase; `|` bar lines are ignored by the decoder
  (visual only, used by the taal lint if enabled); `#` starts a comment to end of line; newlines are whitespace.
- Header keys are case-insensitive; notes are case-sensitive.

### 3.1 Note tokens (ASCII sargam)

Twelve pitch classes, semitones above Sa:

| Token | Name | Semitones |
| --- | --- | --- |
| `S` | Sa | 0 |
| `r` | komal Re | 1 |
| `R` | shuddha Re | 2 |
| `g` | komal Ga | 3 |
| `G` | shuddha Ga | 4 |
| `m` | shuddha Ma | 5 |
| `M` | tivra Ma | 6 |
| `P` | Pa | 7 |
| `d` | komal Dha | 8 |
| `D` | shuddha Dha | 9 |
| `n` | komal Ni | 10 |
| `N` | shuddha Ni | 11 |

Octave marks: prefix `.` = mandra (lower), no mark = madhya (middle), suffix `'` = taar (upper).
Examples: `.N` (lower Ni), `S` (middle Sa), `S'` (upper Sa). Only these three octaves are valid; anything else
(e.g. `..S`, `S''`) is a lexer error.

Note: `S` and `P` have no komal/tivra variants; `s`, `p` are invalid tokens (error with hint).

## 4. Ragas

Each raga defines an **aaroh** scale and an **avroh** scale (as pitch classes, ascending order within an octave),
and optionally forbidden direct moves (**vakra**) and an opening phrase (**chalan**).
Four ragas are symmetric (aaroh = avroh); Khamaj is asymmetric (see §5 rule 2 and decision 18); Gaud Sarang is
asymmetric and zig-zag (§5 rule 2b, decision 24). Positions count
degrees of the raga's *scale*, the union of aaroh and avroh, so steps and instructions are the same in all.

| Raga | Notes (pitch classes) | Size | Character (for README) |
| --- | --- | --- | --- |
| `bhupali` | S R G P D | 5 | Pentatonic, bright, evening |
| `malkauns` | S g m d n | 5 | Pentatonic, deep, late night |
| `yaman` | S R G M P D N | 7 | Full scale with tivra Ma, evening (simplified: aaroh = avroh) |
| `bhairav` | S r G m P d N | 7 | Full scale, komal Re & Dha, dawn |
| `khamaj` | aaroh S G m P D N · avroh S' n D P m G R S | 8 (union) | Asymmetric: direction-dependent grammar |
| `gaud-sarang` | aaroh S R G m M P D · avroh S' N D P M m G R S; no G→m or P→D up | 8 (union) | Vakra (zig-zag) |

Ragas are data in `sargam/ragas.toml` (fields `aaroh`, `avroh`, `vakra`, `chalan`, `title`, `mood`), loaded into
`Raga` dataclasses at import; `sargam --ragas FILE` loads more from the user's own file. Adding a raga = adding
data, not code. Loading checks everything the language relies on and reports a clean error naming the file and
raga: notes start on S and go up, ≥ 5 notes (numbers use 5 digits, §6.3), vakra moves use the raga's notes, the
chalan runs from S to upper S' and obeys the raga's own rules, and no two ragas share an opening phrase
(recordings are identified by it, §7.1).

**Honesty note for README:** real ragas have richer rules (characteristic phrases, emphasised notes, ornaments).
Sargam models the note set and direction rules only — say so.

## 5. Grammar (the "besur" rules)

Checked per phrase, left to right, in `grammar.py`. Errors are `BesurError` with line, col, hint.

1. **Varjit swar:** a note whose pitch class is not in the raga at all.
   → `besur: 'M' (tivra Ma) is not in Raag Bhupali. Nearest allowed: 'G' or 'P'.`
2. **Direction rule (only bites in asymmetric ragas):** a move *up* must land on an aaroh note, a move *down*
   on an avroh note; a repeat is always fine. The note a move leaves from is not restricted.
   → `besur: 'n' (komal Ni) is not used ascending in Raag Khamaj` (hint: reach it from above).
2b. **Vakra rule (only bites in zig-zag ragas):** a move listed in the raga's `vakra` (e.g. `G>m`: up from G
   straight to m) is an error; the melody must turn back through another note first (`G R m`).
   → `besur: Raag Gaud Sarang does not move up from 'G' straight to 'm'` (hint shows the chalan).
3. **Leap limit:** a step larger than 4 scale degrees within a phrase is an error.
   → `besur: leap of 6 degrees from 'S' to 'D''. Sargam allows at most 4 — split the phrase.`
4. **Range:** notes must lie within mandra Sa … taar Ni (three octaves). Lexer enforces marks.

Grammar does **not** apply across a `,` (a phrase boundary is a breath; the next phrase may start anywhere).

## 6. Semantics

### 6.1 Positions and steps

For a raga with scale `[p0, p1, …, pk-1]` (pitch classes ascending, `p0 = 0`), a note with pitch class `pc` and
octave `o ∈ {-1, 0, +1}` has **position** `o * k + index_of(pc)`.
The **step** between two notes = `position(b) - position(a)` (in scale degrees, not semitones).

Example (Bhupali, k = 5): `S`=0, `R`=1, `G`=2, `P`=3, `D`=4, `S'`=5, `.D`=-1.
`S → G` is step +2. `G → .D` is step -3.

### 6.2 Phrases → instructions

Each phrase is exactly one instruction. Let the phrase notes be `n0 n1 n2 …`, `s1 = step(n0, n1)`,
`s2 = step(n1, n2)`.

**Single-note phrase:** `NOP` (useful as a musical rest-like filler).

**Head with s1 ≠ 0:**

| s1 | Op | Stack effect | Notes |
| --- | --- | --- | --- |
| +1 | `PUSH n` | → n | Operand = notes `n2…` as base-5 digits (§6.3). No digits → push 0. |
| -1 | `POP` | a → | |
| +2 | `ADD` | a b → a+b | |
| -2 | `SUB` | a b → a-b | |
| +3 | `MUL` | a b → a*b | |
| -3 | `DIV` | a b → a//b | Floor division; b = 0 → runtime error |
| +4 | `LOOP` | | If top of stack is 0, jump past the matching `END` (does not pop) |
| -4 | `END` | | If top of stack is not 0, jump back to the matching `LOOP` (does not pop) |

Phrases with s1 ≠ 0 other than `PUSH` must have exactly 2 notes; extra notes are an error
(`'ADD' takes no operand — remove 'G P' or start a new phrase`).

**Head with s1 = 0 (repeated first note)** — opcode from `s2`:

| s1, s2 | Op | Stack effect | Notes |
| --- | --- | --- | --- |
| 0, +1 | `DUP` | a → a a | |
| 0, -1 | `SWAP` | a b → b a | |
| 0, +2 | `OVER` | a b → a b a | |
| 0, -2 | `MOD` | a b → a mod b | Python semantics; b = 0 → runtime error |
| 0, +3 | `OUTC` | a → | Print `chr(a)`; a outside 0..0x10FFFF → runtime error |
| 0, -3 | `OUTN` | a → | Print a as decimal (no newline) |
| 0, +4 | `STORE` | v addr → | `mem[addr] = v` (mem is a dict, default 0) |
| 0, -4 | `LOAD` | addr → v | `v = mem[addr]` |
| 0, 0 | `READ` | → c | Read one char of input, push its code point, or -1 at EOF (exactly 3 notes) |

Three-note `s1 = 0` phrases, except a **sustained note** (first three notes the same), where a fourth note's step
`s3` chooses a function instruction:

| s1, s2, s3 | Op | Notes |
| --- | --- | --- |
| 0, 0, +1 | `CALL n` | Label `n` = digits after the 4th note (§6.3). Pushes the return address and enters function `n`. |
| 0, 0, -1 | `RET` | Ends a function definition; returns to the caller. Exactly 4 notes. |
| 0, 0, +2 | `FN n` | Starts the definition of function `n` (digits as for `CALL`). Reached in normal flow, the whole body up to its `RET` is skipped. |

Linking (before execution): `FN`/`RET` pair up like brackets; functions do not nest; a loop may not cross a function's
edge; labels are unique; every `CALL` names a defined function (definitions may come after calls). Arguments and
results travel on the data stack. The return stack is separate and limited to 10,000 nested calls.

**Brackets:** `LOOP`/`END` must balance across the program → checked before execution
(`unmatched LOOP at line 3, col 7`). A loop is a `while top != 0` loop. An `if` is built in the assembler
(§8) with the standard pattern.

### 6.3 Numbers (base 5, "pentatonic digits")

Digit value of a note = its **index within the octave** in the raga scale (`index_of(pc)`), must be 0–4.
In 7-note ragas, the 6th and 7th notes (e.g. Yaman `D`, `N`) are not digits → error
(`'D' is not a digit in Raag Yaman — digits are S R G M P (0–4)`). Octave marks are ignored for digit value.
Most significant digit first. Negative numbers: push then subtract from 0 (assembler handles it).

Example (Bhupali): 72 = 2·25 + 4·5 + 2 → digits 2 4 2 → `G D G`. Full phrase: `S R G D G` (head `S→R` = +1 = PUSH).

### 6.4 Virtual machine (`vm.py`)

- Unbounded integer stack (Python ints), dict memory, instruction pointer, output buffer, input stream.
- `--max-steps N` (default 10,000,000) → `RuntimeLimitError` instead of hanging.
- Runtime errors (`StackUnderflow`, `DivisionByZero`, `InvalidChar`) carry the **source position of the phrase**
  that failed, so the CLI can underline the exact notes.
- Pure and deterministic; I/O injected (testable).

## 7. Audio format (`audio/synth.py`, `audio/transcribe.py`)

### 7.1 Rendering (`sargam play`)

- WAV, 44,100 Hz, 16-bit, **stereo**: **left = melody**, **right = tanpura drone** (Sa, Pa, upper Sa, slow pluck
  cycle). Listeners hear both; the transcriber reads only the left channel, so the drone never confuses pitch
  detection. (Document this trick in the README — it is a nice design decision.)
- Tuning: 12-tone equal temperament relative to `sa` (default C#4 = 277.18 Hz). Just intonation is a stretch.
- **Drone:** tanpura on the right channel at half the melody's peak with soft (80 ms) pluck attacks: it sits
  behind the melody, as in a concert, and never sounds like a new note (decision 25).
- **Calibration prelude:** every recording starts with the raga's aaroh (or chalan) from `S` to `S'`, then a 0.6 s rest — as a
  performer would announce the raga. The transcriber uses it to find the tonic and identify the raga, so
  `sargam listen file.wav` needs no flags.
- Each note: `tempo` seconds (default 0.20). Timbre: additive harmonics (harmonium-like) with short attack/release.
- **Articulation gap:** every note ends with a 25 ms near-silence, so repeated notes (`S S P`) stay distinguishable.
- Phrase boundary `,` = 0.20 s rest (≥ 4× articulation gap, so the two never get confused).
- Deterministic output (no randomness, or fixed seed).
- `--meend`: notes 1–4 semitones apart within a phrase are joined by glides, with no gap (decision 29).

### 7.2 Transcription (`sargam listen`)

0. (With a `taal`, see decision 27 for timing and recognition; for legato, decision 29.)
1. Read WAV: mono or stereo, 8/16/24/32-bit PCM, 8–192 kHz (tested at 16, 22.05, 44.1 and 48 kHz). All frame
   sizes are in seconds, so no resampling is needed.
2. Take the left channel (or the only channel).
3. **Segmentation:** loudness (RMS, 10 ms window — 2/3 of a period of the lowest note — 2 ms hop). A frame is
   sounding when it rises 30% of the way from the local background (minimum loudness over 2.2 s, longer than
   any note; capped at half a note's level) to a typical note's level. Sounding runs shorter than 30 ms, or
   that never reach 50% of the way (a drone pluck swelling), are ignored. Inside a sounding run, a rise of
   ≥ 4 dB within 30 ms (on a 20 ms loudness) is a new note's attack (reverberation fills articulation gaps,
   but the direct sound still arrives first); see decision 28 for when it splits. A silence of ≥ 110 ms
   separates phrases; a shorter one or an attack separates notes. Stretches longer than a beat are then
   split by the beat (decision 29: legato).
4. **Pitch**, two methods:
   - *Silent gaps* (median background ≤ 1% of a note's level: a clean stereo melody channel): YIN (threshold
     0.15, 55–2100 Hz, parabolic interpolation) on frames from the middle 60% of each note; the median.
   - *Accompanied* (a mono mix with the drone, a microphone recording, noise): spectral subtraction plus
     harmonic sum (`audio/spectral.py`). The background spectrum is measured in the 4 quiet stretches
     (≥ 60 ms) nearest the note, over the note's own length; 1.5× their maximum is subtracted from the note's
     spectrum (Hann, zero-padded to 2^16). The fundamental is the candidate (1/10-semitone grid) whose first 8
     harmonics, weighted 1/√h, hold most of the residual; then each harmonic's peak (log-parabolic
     interpolation) votes for f_h / h, weighted by strength·h². Upper harmonics pin down low notes whose
     fundamental sits beside a drone partial, and still work when a small speaker removed the fundamental.
5. **Calibration:** the first phrase must be the prelude. Sa = average of its first note and its last note
   minus an octave (fractional, so a slightly detuned recording still works; rounded only for the `sa`
   name). The prelude's semitone pattern must equal a raga's aaroh exactly.
6. **Tempo** = total onset-to-onset time inside phrases ÷ number of intervals, rounded to 0.01 s.
7. Every other note: semitones from Sa, rounded; more than 0.4 semitone off → "out of tune" error.
8. Emit canonical source (§7.3); `--run` decodes and runs it.

Errors: missing/empty/non-WAV/float WAV, silence, notes too short to measure, a missing or unknown prelude,
out-of-tune or out-of-range notes → `AudioError` with a clear message (never a traceback).

**Over the air** (`sargam air`, `sargam verify --air`, `audio/channel.py`): a deterministic room model —
both speakers into one microphone (right speaker 0.5 m further), 200 Hz–7 kHz band limit, reverberation
(early reflections + exponential diffuse tail, RT60 0.3 s, reverberant/direct energy 0.25), 0.2% clock drift,
pink noise at 30 dB SNR, recording gain. Limits are measured in docs/ROBUSTNESS.md.

### 7.3 Canonical source format

So the round trip can be byte-for-byte: header lines `raag <name>`, `sa <note>`, `tempo <s>` in that order, `---`,
then one phrase per line, notes separated by single spaces, each phrase ending with ` ,`. No comments.
`sargam fmt` rewrites any source to canonical form. Example files are canonical, so the round trip is checked
byte for byte against the checked-in file. Generated source is written with LF line endings on every OS.

## 8. Assembler (`.sasm` → `.sargam`)

Humans and examples write `.sasm`; `sargam compose` turns it into notes for any chosen raga.

```
# countdown.sasm
push 10
loop                        # while top != 0
  dup outn print "\n"
  push 1 sub
end
pop
print "Liftoff!\n"
```

- Whitespace-separated tokens, `#` comments, case-insensitive mnemonics = lowercase op names from §6.2.
- Literals: integers (`push -7`), characters (`push 'A'`), strings (`print "..."`). Escapes:
  `\n \t \0 \\ \" \'`.

**Macros** (all expand to plain instructions):

| Macro | Expansion | Effect |
| --- | --- | --- |
| `push -n` | `push 0 push n sub` | negative literal |
| `print "s"` | `push c outc` per char | print a string |
| `neg` | `push 0 swap sub` | a → -a |
| `not` | `push 1 swap loop pop pop push 0 push 0 end pop` | a → 1 if a == 0 else 0 |
| `eq` | `sub not` | a b → 1 if a == b else 0 |
| `set x` / `get x` | `push addr store` / `push addr load` | named cells; addresses 0, 1, 2… in order of first use |
| `if … endif` | `loop pop` … `push 0 end pop` | pops the condition; body runs once if it was non-zero |
| `if … else … endif` | `dup not swap loop pop` … `push 0 end pop loop pop` … `push 0 end pop` | as above, else branch runs if zero. **The first branch must leave the stack as it found it** (the negated condition sits under it). |

The `if` trick: `loop` skips to after its `end` when the top is 0; otherwise the body runs, `push 0` makes
`end` fall through, and the final `pop` removes that 0 (or the untouched 0 condition on the skip path).

Nesting of `loop/end` and `if/else/endif` is checked in the `.sasm` source, so errors point at `.sasm` lines.

**Composer (note choice).** An instruction fixes only the *step pattern* of its phrase; the composer picks
the start note. For every start position in range it scores
`|start − end of previous phrase| + 3 × (scale degrees outside the madhya octave, summed over notes)` and
takes the lowest (ties: lowest start). PUSH digits each take the octave closest to the previous note.
The melody therefore moves stepwise and stays in the middle octave, and every phrase is grammatical
(leaps ≤ 4) by construction. The first phrase is measured from Sa.

Examples are `examples/<name>.sasm`, composed by `examples/generate.py` (`make examples`) into
`examples/<name>_<raga>.sargam`; expected output is `<name>.out`, optional input `<name>.in`.

## 8b. Bandish: the high-level language (`.bandish` → `.sasm`)

`sargam compose FILE.bandish --raag R` compiles with `sargam/bandish.py`, then composes as for `.sasm`
(`--sasm` prints the compiled assembly, commented with source lines).

```text
program   := (function | 'array' NAME '[' NUMBER ']' | statement)*
function  := 'fn' NAME '(' [NAME (',' NAME)*] ')' block
block     := '{' statement* '}'
statement := 'let' NAME '=' expr | NAME ['[' expr ']'] '=' expr
           | 'if' expr block ('elif' expr block)* ['else' block]
           | 'while' expr block | 'return' [expr] | call          (';' between statements is optional)
expr      := or-chain of: and / comparisons (== != < <= > >=, 'not' prefix) / + - / * / % / unary - /
             NUMBER | 'c' | NAME | NAME '[' expr ']' | call | '(' expr ')'
builtins  := print(args...)  println(args...)  putc(code)  read()
```

- Integers only (arbitrary size, capped by the VM); `/` and `%` floor like Python. Comparisons and `and`/`or`/`not`
  give 1 or 0; both sides of `and`/`or` are always evaluated. Strings appear only as `print`/`println` arguments.
- Top-level `let` makes a global (memory address 1, 2, ... in declaration order); `array a[n]` reserves `n` cells
  after them; together they must fit below address 3125. No bounds check at run time (a constant index is
  checked at compile time).
- Calls get a **frame** in memory: address 0 holds the frame pointer, frames start at 3125 and grow upward;
  parameters, locals, the result and a "returned" flag each have a slot. So recursion works and locals are
  private to each call. Arguments are evaluated left to right and passed on the stack.
- `return` may appear anywhere: it stores the result and sets the flag; statements after a possible return,
  and loop conditions, are guarded by the flag (the VM's `ret` can only end a function at its last phrase).
  A function without `return` gives 0.
- `x < 0` uses the identity `x // (x*x + 1) = -1 if x < 0 else 0` (the VM has no comparison instruction).
- Function labels are prefixed (`f_name`) in the generated assembly, so names may match instructions.

## 9. Brainfuck translator (`sargam bf`) — Turing-completeness proof

`sargam bf prog.bf --raag <name>` translates Brainfuck to `.sasm` (`--sasm` shows it) and composes it.
Dialect: 8-bit wrapping cells, unbounded tape in both directions, `,` stores 0 at end of input, every
non-command character is a comment. Unbalanced brackets are `TranslationError`s at their `.bf` position.

The data pointer stays on the stack (its only value between commands); cells live in memory at the pointer's
address. Runs of `+ - < >` collapse into one step. Expansions:

| BF | `.sasm` |
| --- | --- |
| `>`×n / `<`×n | `push n add` / `push n sub` |
| `+`×n / `-`×n | `dup load push n add\|sub push 256 mod over store` |
| `.` | `dup load outc` |
| `,` | `read dup push -1 eq add over store` |
| `[` / `]` | `dup load loop pop` / `dup load end pop` |

Tests: fixed programs (hello, echo, nested loops, wrap, left tape) in every raga, plus 80 seeded random
programs whose output must equal a reference Brainfuck interpreter's. `examples/bf_hello.bf` is composed into
Raag Bhairav and round-trips through audio like every other example.

## 10. CLI and package layout

```
sargam run <file> [--max-steps N] [--input FILE]
sargam check <file>
sargam explain <file>                 # table: line:col | notes | steps | instruction | stack after
sargam play <file> -o out.wav [--tempo s] [--sa C#4]
sargam listen <wav> [--run] [-o out.sargam]
sargam compose <file.sasm> --raag <name> -o <file.sargam>
sargam bf <file.bf> --raag <name> -o <file.sargam>
sargam fmt <file>                     # Tier 2
sargam ragas                          # list ragas with their notes
```

Exit codes: 0 ok, 1 Sargam error (grammar/runtime/audio), 2 usage error.

```
sargam/
  __init__.py
  cli.py          # argparse; catches SargamError and prints friendly messages
  errors.py       # SargamError, LexError, BesurError, RuntimeError subclasses, AudioError
  ragas.py        # Raga dataclass + registry
  lexer.py        # text -> Header + list[Phrase(list[Note])], with positions
  grammar.py      # besur checks
  decoder.py      # Phrase -> Instruction (with source span)
  vm.py           # executes instructions
  assembler.py    # .sasm -> notes (composer)
  bf.py           # brainfuck -> .sasm
  explain.py      # annotated listing
  formatter.py    # canonical source (needed by listen + round trip)
  audio/
    synth.py      # render
    transcribe.py # pitch detection + segmentation + raga identification
examples/         # *.sasm sources, generated *.sargam per raga, expected *.out
tests/
```

## 11. Testing strategy

| Layer | Tests |
| --- | --- |
| Lexer | every token, octave marks, comments, bad tokens (`s`, `X`, `..S`, `S''`), empty file, missing header/raag |
| Grammar | varjit swar per raga, leap limit, range, hint text |
| Decoder | every opcode in every raga; operand rules; digit errors |
| VM | every op; underflow; div/mod by zero; invalid char; max-steps; loops nested |
| Assembler | every mnemonic and macro; same program → same output in all ragas |
| BF | hello world, echo, nested loops |
| Golden | every example: `run` output == `.out` file |
| Round trip | every example: play → listen → identical canonical source → identical output |
| Robustness (slow) | white noise at 30 dB SNR, tempo 0.12–0.4 s, 22.05/48 kHz, mono export |
| Fuzz-ish | random note sequences never crash: result is valid output or a `SargamError` |
| CLI | each subcommand, exit codes, bad paths |

## 12. Open design questions (decide in the first hours)

Status: 1 resolved in §8; 2 resolved in §13 (canonical form always includes `sa` and `tempo`, tempo to
0.01 s); 3 confirmed (the prelude plays the full aaroh with Sa lowest; the registry asserts aarohs are unique);
4 first cut, then built later as taal support with a warning when a program misses sam (§13, decision 27).

1. Exact `if`/`endif` macro expansion (must be stack-neutral and documented).
2. Whether `tempo`/`sa` header must survive the round trip exactly (yes if canonical format includes them —
   transcriber must estimate tempo; acceptable to round to 0.01 s).
3. Whether raga identification from the prelude is unique for the v1 set (Bhupali ⊂ Yaman as note sets — the
   prelude plays the *full aaroh*, so the count of notes disambiguates).
4. Taal lint design (Tier 3).

## 13. Decisions made during the build

Recorded here as they are made; they override anything above that disagrees.

1. **Input op is `READ`** (was `INC`, which read like "increment"). Mnemonic `read`.
2. **Lexer leniency:** a missing final `,` is accepted (the formatter adds it back). An empty phrase
   (`, ,`) is a syntax error. Header keys are `raag`, `sa`, `tempo` only; unknown or repeated keys are errors.
3. **`sa` range:** C3–B4, so mandra and taar notes stay audible and trackable. Stored in canonical sharp
   spelling (`Db4` → `C#4`). **`tempo`** range: 0.05–2.0 s.
4. **Repeated-note phrases:** exactly three notes. `S S` alone is a decode error ("incomplete"), with a hint.
5. **Besur hints** suggest the raga's notes just below and above the wrong note (wrapping at Sa).
6. **Digits** may be written in any octave (octave ignored), so the composer can keep leaps ≤ 4.
7. **Runtime:** `LOOP`/`END` on an empty stack are stack underflows. Values are capped at 14,000 bits so
   `MUL` cannot exhaust memory and `OUTN` can always print. `OUTC` rejects negatives, values above
   0x10FFFF and UTF-16 surrogates.
8. **`sargam run` input:** `--input FILE`, otherwise stdin is read only if the program contains `READ`.
   Program output is written exactly as produced (no newline added). On a runtime error, output printed
   so far is shown, then the error.
9. **Comments:** `#` starts a comment only at the start of a line or after whitespace, so `sa C#4` works.
10. **Canonical tempo** is written with at most two decimals (`0.2`, `0.25`); the transcriber can only
    measure tempo to about 10 ms.
11. **`sargam explain`** prints a static listing (notes, steps, instruction, digit values, loop indentation);
    `--trace` runs the program and shows the stack and output after each step.
12. **Minimum tempo is 0.1 s** per note (was 0.05): shorter notes are too brief for reliable pitch.
13. **`play`** refuses programs that fail grammar or decoding, and can override `--sa` / `--tempo`. It writes
    `<name>.wav` in the current folder by default. **`listen`** prints the recovered source (or writes it
    with `-o`). With `--run` it runs it, and errors then point into the recovered source.
14. **Cadence:** every composition ends with a one-note phrase on the Sa nearest the last note (a `nop`), so the
    melody resolves to the tonic. Composer weights were measured across all examples in all four ragas:
    phrases join on average < 1 scale degree apart and ~98% of notes stay in the middle octave; the
    octave weight of 3 is the point past which nothing improves.
15. **`sargam disasm`** prints a program as `.sasm` (loops indented, `push c outc` runs folded back into
    `print "..."`, the final cadence `nop` dropped). **`sargam convert --raag R`** re-composes a program into
    another raga via its instructions; converting `hello_yaman` to Malkauns reproduces `hello_malkauns`
    exactly. **`sargam verify`** renders, transcribes and compares one program byte for byte, then runs
    both versions (output and runtime errors must match); exit 0 only if both checks pass.
16. **`sargam check` reports every problem** (up to 50), sorted by position, then a count. Compilation for
    `run`/`play` still stops at the first error. A phrase containing a bad token is dropped while checking,
    so one mistake does not cascade into false errors. Header errors stop checking (no raga, no grammar).
17. **Suggestions:** misspelled ragas, header keys (also `raga`, `tonic`, `speed`) and `.sasm`
    instructions get "did you mean"; spoken note names (`Sa`, `Re`, `dha`) get their one-letter token.
18. **Asymmetric Raag Khamaj.** Positions count the 8-note union scale (S R G m P D n N), so decoding is
    unchanged; the grammar adds the direction rule (§5.2). Digits are scale indices 0-4 (S R G m P) as in
    every raga. Consequence: Re can only be reached from above, so a base-5 number with digit 0 followed by
    digit 1 cannot be sung. The composer then pushes it as two singable numbers and adds them
    (`push 26` → `push 25 push 1 add`; about 18% of numbers below 20,000), the way a compiler substitutes
    instructions. The prelude plays the aaroh (S G m P D N S'), which also identifies the raga.
19. **Functions** (`fn n` / `ret` / `call n`) use the one free family of the opcode table: a note sustained three
    times, then moved from. `S S S` alone stays `READ`, so every earlier program means the same. Labels are base-5
    digit notes like `push`, numbered by the assembler in order of first mention (`fn NAME`, `call NAME`). No
    nesting, one `RET` per function (early exit is an `if`); calls are resolved before the program starts, so an
    undefined function is an error at `check` time, not when it is reached.
20. **Static stack analysis** (`sargam/analysis.py`, run by `sargam check`). Abstract interpretation of stack
    depth as an interval per phrase, propagated through loops (widened after 3 passes) and calls. Functions
    get a summary (values needed, net change) computed to a fixed point, so recursion is handled. Reports:
    *stack error* when a phrase needs more values than the stack can hold on any path (it fails whenever
    reached; `check` exits 1), *warning* when it may on some path, when a repeating loop's body is not
    stack-neutral, and for functions never called. A loop whose `end` follows `push 0` never repeats (the
    `if`/`not` macros) and is treated as a branch. When unsure (e.g. a function's effect never settles) it
    stays silent. A property test runs 300 random programs and checks no stack error is a false alarm.
    Widening happens only at loop heads; recursive function summaries start from "never returns" and are
    refined to a fixed point (the first pass sees only base cases, so the result is exact). The quine's
    data-draining loop (runs until it meets a 0) gets warnings: depth analysis cannot see values.
21. **Bandish**, a high-level language compiled to `.sasm` (§8b), so real programs can be written: examples
    `primes` (sieve), `hanoi` (recursion), `sort` (insertion sort), `guess` (interactive binary search),
    `rot13` (text filter) and `collatz`. Their golden outputs come from independent Python implementations.
    Examples longer than 250 phrases round-trip in `make roundtrip` and the slow tests, keeping `make test` fast.
22. **Brainfuck interpreter in Bandish** (`examples/bf_interpreter.bandish`): input is a Brainfuck program, `!`,
    then its input; brackets are paired before running; 8-bit cells, 300 cells, EOF stores 0. Tested against
    the reference interpreter on 25 random programs. Together with `sargam bf` this shows Turing completeness
    both ways: Brainfuck compiles into ragas, and a raga interprets Brainfuck.
23. **Quines** (`sargam quine`, `sargam/quine.py`): data section (a `push 0` sentinel, then one push per
    character of the code section, spelled with a fixed template: Sa, the next note, then one middle-octave
    note per base-5 digit) followed by the code section (composed normally). Grammar is per phrase, so the
    two texts join without re-composing. Symmetric ragas only: in Khamaj the template would need
    direction-dependent spellings. `examples/quine_yaman.sargam` round-trips through 36 minutes of audio.
24. **Ragas as data; vakra ragas** (`sargam/ragas.toml`): the five original ragas moved from Python into TOML
    (stdlib `tomllib`, no new dependency), with user files via `sargam --ragas FILE`. The grammar's direction
    check became a move check (`Raga.allows_move(from, to, step)`), which also covers forbidden direct moves,
    so a zig-zag raga needs no new code path. Gaud Sarang is modelled, simplified, as aaroh S R G m M P D,
    avroh S R G m M P D N, with G→m and P→D forbidden going up. Its opening phrase is its chalan
    `S G R m G P M D P S'` instead of the aaroh, which also shows that recognition does not need the plain
    scale. The composer needs no change: its graph search only follows moves `allows_move` accepts.
25. **Mono and over-the-air recordings** (features 1 and 2): rather than forbid a mono mix, the transcriber
    detects a non-silent background and switches to spectral subtraction + harmonic sum (§7.2); clean
    recordings keep YIN unchanged. Two synth changes make the drone separable without changing any source:
    its peak halved (0.3 → 0.15) and pluck attacks softened (10 → 80 ms), so a pluck never looks like a
    note's attack. The loudness window grew from 6 to 10 ms (a 65 Hz note flickered in 6 ms windows once a
    background raised the threshold). Onset splitting handles reverberation. Stress result: every note of
    every raga at tonics C3–B4, tempos 0.1–1.0 s, 8–48 kHz and 15–30 dB noise, all byte-exact in mono.
26. **Tihai and file encoding** (`sargam/tihai.py`, `sargam/encode.py`): a seal is `push (0x7A1 << 16 | CRC-16)`
    of the canonical body (raga name and notes only; tonic and tempo are performance), composed as 1–3
    phrases (asymmetric ragas may need `push a push b add`) and repeated three times. Reading tries block
    sizes 1–3 and accepts a value two copies agree on, so one damaged copy is outvoted. A mismatch makes
    `check` and `listen` exit 1, and `listen --run` and `decode` refuse to run. `encode` packs 12 bytes per
    number (with a leading 1 so trailing zero bytes survive), unpacked by one function; about 5.7 notes per
    byte in pentatonic and heptatonic ragas. Unsingable constants are now split by a digit-wise search
    for `a + b = value` with carries (linear in the number of digits), replacing a search over every split,
    which never finished for the large numbers seals and encoding use.
27. **Taal** (`sargam/taal.py`, `audio/tabla.py`, `audio/rhythm.py`): optional header `taal NAME`
    (teentaal 16, jhaptaal 10, rupak 7, keherwa 8, dadra 6). With a taal, every note is one matra (the
    tempo) and every phrase rest `max(1, ceil(0.15 s / tempo))` matras; the body starts on sam. A tabla
    plays the theka on the right channel: dayan modes tuned to Sa (raised by octaves to at least 260 Hz,
    keeping it out of the bass band), bayan at 95 Hz rising 15% with two overtones (so small speakers
    still carry it). Recognition: least-squares fit of the matra grid to the body's note onsets (absorbs
    tempo rounding and clock drift), then at each matra the log ratio of 60–240 Hz energy in the 50 ms
    after vs before; Welch's t between the taal's bayan matras and the rest must exceed 4.5. In mono, the
    band stops a semitone below the lowest melody note; if that leaves under 115 Hz, no taal is claimed.
    Drone plucks were moved from every 0.9 s to every 1.13 s: 0.9 s is 4.5 matras at tempo 0.2, which
    put a periodic pattern on the grid. Lint: a warning if the last note is not on sam;
    `compose --taal` pads with nops (1 note) and `push 0` (2 notes) to land there.
28. **Onsets, hardened** (while testing taal in mono and rooms): onset loudness uses a 20 ms window (a
    full period of the lowest note) and a 30 ms rise. An onset is *firm* if the 30 ms before it dip 3.5 dB
    below the note's median level; otherwise (a low note beating against a drone partial swells the
    same way) it splits the note only if the pitch changes across it. Mono stress 52/52, rooms with
    RT60 up to 0.8 s 9/9, taal stress (5 taals × stereo/mono/room, tonics C3–B4, tempos 0.1–1.0) 66/66.
29. **Meend** (`play --meend`, `verify --meend`): within a phrase, consecutive notes 1–4 semitones apart
    are joined in one breath; the pitch moves along a raised cosine over the first 35% of the arriving
    note, with phase accumulated from the frequency so the tone is continuous. Repeated notes and leaps
    over 4 semitones are articulated as usual; the prelude is never glided, and a one-note group is
    rendered exactly as without meend. The transcriber always (no flag) splits legato stretches: from the
    prelude it takes the beat and the median sounding part of a beat; a stretch's span (to the next
    stretch's start, or its end plus the silent part) divided by the beat, rounded, is its note count.
    Each piece is measured after skipping 30% of a beat (the glide), keeping at least half a beat; equal
    neighbouring pitches are merged back. Stress: 40/40 (6 examples × stereo/mono/room, Sa C3 and B4 at
    tempos 0.1–1.0, every raga's full scale).
30. **Robustness is measured** (`tools/robustness.py` → `docs/ROBUSTNESS.md`, `make robustness`): one axis
    varied at a time from the defaults, four programs per condition, byte-exact or not, the first
    failure reason recorded. Deterministic. The README's limits section quotes it.
31. **MIDI export** (`sargam midi`, `sargam/midi.py`): type-1 SMF, 480 ticks per beat at 60 bpm (a tick is
    1/480 s). Track 1 melody (GM 20 reed organ), track 2 tanpura (GM 104 sitar, the synth's pluck cycle),
    track 3 the theka on channel 10 (dayan as bongo/conga keys 60–63, bayan as low conga 64). Timing
    comes from `sargam/performance.py`, the timeline shared with the score. Meend: a group of close
    notes is one held key with raised-cosine pitch bends (range 12 semitones via RPN 0); a group that
    would drift beyond 12 semitones re-strikes. Hand-written to keep numpy the only dependency.
32. **Visual score** (`sargam score`, `sargam/score.py`): self-contained HTML with one SVG per 10 s; staff
    lines are the raga's notes; phrases are coloured by instruction kind and labelled; taal matras with
    their marks (`Taal.marks`). `--listen F.wav` adds the left channel's spectrogram (~90 ms Hann,
    100 columns per second, resampled onto the score's semitone axis, −60 dB floor, a hand-encoded PNG)
    and outlines the segments `listen` detected.
33. **Debugger** (`sargam debug`, `sargam/debug.py`): commands from a stream (scriptable, testable); a
    prompt only on a terminal. Breakpoints are source lines; `next` runs until the call depth returns;
    program input comes from `--input`, never from the command stream.
34. **Human performance** (`play --human SEED`, `audio/human.py`): onsets jitter N(0, 5% of a beat, at
    most 25 ms) clipped at 2σ; tempo wanders ±4% over a 23 s cycle (not with a taal: the tabla keeps
    time); each note's pitch N(0, 0.08 semitone) clipped at 2σ; tuning starts on the drone's Sa and
    drifts ±0.35 semitone over a 41 s cycle; vibrato 0.18 semitone at 5.5 Hz on notes ≥ 0.3 s; level
    0.75–1; attack 8–24 ms; a silence of a fifth of a beat (at most 40 ms) before each note (a
    repeated note is re-sung, and in a room its echo must not fill the break).
    Drone and tabla stay the machine's. `listen`:
    (a) `Tuning` names each note against Sa + the median error of the notes of the last 2.5 s (at
        least 3), seeded from the prelude; a machine performance has zero error, so nothing changes;
    (b) a pitch between a raga note and a non-raga note, within 0.6 semitone of the raga note, is
        heard as the raga note (as a listener does); otherwise nearest within 0.4 as before;
    (c) the beat is the median prelude onset gap; the prelude, too, is split into beats, and its
        notes are judged against a linear drift from Sa to upper Sa;
    (d) the spectral (mono) pitch of a long note is the median over ~0.15 s pieces: one FFT over a
        long note resolves vibrato into sidebands, and a peak can land on one.
    Measured: 72/72 (6 examples × stereo/mono/room × 4 seeds); Sa C3/B4 × tempo 0.1/0.4/1.0 × 2 seeds
    × stereo/mono 22/24 (the two failures: B4, 1 s per note, mono, notes judged ~0.45 semitone off).
    With 0.1 semitone intonation the extremes drop to about 20/24: the model is a careful singer.
35. **Browser playground** (`docs/playground/`, `sargam/web.py`): Pyodide 0.26.4 (pinned, from jsDelivr)
    with numpy, Python 3.12. The package and seven examples are zipped by `tools/build_playground.py`
    (sorted, fixed timestamps, LF line endings: reproducible) because GitHub Pages serving `docs/`
    cannot reach `sargam/`; `tests/test_playground.py` fails if the zip is stale. `web.py` returns
    `Result(ok, output, messages)` for every command, with errors formatted exactly as the CLI prints
    them; `check` and `score` in the CLI call the same functions. The microphone path records raw
    floats (echo cancellation, noise suppression and gain control off: they would remove or reshape the
    very sound being listened to) and passes them to `web.listen_samples`.
36. **The website** (`site/` → `docs/`, `tools/build_site.py`): GitHub Pages serves `docs/`, so the site
    is generated into it. The look is taken from Ragamala miniatures (a painted folio on a lapis margin,
    vermilion and gold rules, each raga painted at its hour, read from the end of its mood line), with
    Devanagari only as ornament: programs and notation stay in Latin letters, as the language is. Facts
    are never typed twice: the notes, instruction and command tables come from `ragas.py`,
    `decoder.py` and `cli.COMMANDS`; every terminal session is the CLI's real output, captured at build
    time; the home page demo is `hello_bhupali` rendered at 16 kHz mono (962 KiB, under the 1 MB limit
    for committed audio, and `listen` still reads it exactly), with each note's time from
    `performance.timeline` and each printed character from stepping the VM. `tests/test_site.py`
    checks links, completeness and the demo; a slow test checks the site is up to date. The playground
    now bundles every example and its input, and opens one with `?example=NAME`.
    The judges' walkthrough is browser-first: each step runs in the page (`site/sargam.js` loads the
    package on Pyodide on the first press, and the playground shares it), with the terminal command
    folded beneath. Explain in the browser is drawn, not printed: `explain.walkthrough` gives a card
    per phrase (notes, steps, instruction, a plain-English meaning, loop depth) and the run replayed
    step by step (the stack's top and what each step printed, capped at 5,000 steps), sent to the
    page as JSON by `web.explain_data`. A music primer (`music.html`) explains, for judges new to Indian
    music, each idea the language borrows and what Sargam does with it; its examples play in the page
    (Web Audio, Sa = C#4 over a Sa-Pa drone), with pitches computed from the package's note table.
