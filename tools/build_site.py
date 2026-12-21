"""Build the Sargam website (docs/, served by GitHub Pages) from the templates in site/.

The prose lives in site/pages/*.html. Everything that is a fact about the language is generated here
from the package itself, so the site cannot drift from the code:

- the notes, instruction and command tables come from ragas.py, decoder.py and cli.COMMANDS;
- the raga cards and the examples gallery come from the raga registry and examples/;
- every terminal session on the site, written {{run: sargam ...}}, is the CLI's real output;
- the home page demo is hello_bhupali rendered by the synthesiser, with each note's time taken from
  the same timeline `sargam play` uses, and each printed character from stepping the VM.

    python tools/build_site.py          (or: make site)
"""

from __future__ import annotations

import html
import os
import re
import shlex
import subprocess
import sys
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sargam.audio.synth import render  # noqa: E402
from sargam.cli import COMMANDS  # noqa: E402
from sargam.decoder import REPEAT_OPS, STEP_OPS, SUSTAIN_OPS, Op, decode  # noqa: E402
from sargam.lexer import parse  # noqa: E402
from sargam.performance import timeline  # noqa: E402
from sargam.ragas import RAGAS, SWARA_NAMES, SWARA_TOKENS, Raga, note_token  # noqa: E402
from sargam.vm import Machine  # noqa: E402

SITE = ROOT / "site"
DOCS = ROOT / "docs"
EXAMPLES = ROOT / "examples"
DEMO = "hello_bhupali"
DEMO_WAV = DOCS / "assets" / f"{DEMO}.wav"
DEMO_RATE = 16_000  # mono at 16 kHz keeps the clip under 1 MB, and `listen` still reads it exactly

# (template, output, title, navigation label or None)
SITE_URL = "https://theseriouscoder123.github.io/code_olympics_2026/"

PAGES = [
    ("index.html", "index.html", "Sargam: every program is a raga", "Home"),
    ("judges.html", "judges.html", "Judges' walkthrough · Sargam", "Judges"),
    ("music.html", "music.html", "The music behind Sargam · Sargam", "Music"),
    ("learn.html", "learn.html", "Learn Sargam", "Learn"),
    ("reference.html", "reference.html", "Language reference · Sargam", "Reference"),
    ("how.html", "how-it-works.html", "How it works · Sargam", "How it works"),
    ("ragas.html", "ragas.html", "The ragas · Sargam", "Ragas"),
    ("examples.html", "examples.html", "Example programs · Sargam", "Examples"),
    ("playground.html", "playground/index.html", "Playground · Sargam", "Playground"),
]

# Ornament only: the site's notation and every program stay in Latin letters, as the language is.
DEVANAGARI_RAGA = {
    "bhupali": "भूपाली",
    "malkauns": "मालकौंस",
    "yaman": "यमन",
    "bhairav": "भैरव",
    "khamaj": "खमाज",
    "gaud-sarang": "गौड़ सारंग",
}
# Bhatkhande's convention: a komal note is underlined (॒), tivra Ma carries a stroke above (॑).
DEVANAGARI_SWARA = {
    0: "सा", 1: "रे॒", 2: "रे", 3: "ग॒", 4: "ग", 5: "म",
    6: "म॑", 7: "प", 8: "ध॒", 9: "ध", 10: "नि॒", 11: "नि",
}  # fmt: skip
DEVANAGARI_DIGITS = "०१२३४५६७८९"

# What each instruction does, for the reference page (the step that selects it comes from decoder).
OP_MEANING = {
    Op.PUSH: "push the number spelled by the digit notes that follow",
    Op.POP: "drop the top value",
    Op.ADD: "a b → a+b",
    Op.SUB: "a b → a−b",
    Op.MUL: "a b → a×b",
    Op.DIV: "a b → a÷b, rounded down (division by zero is a runtime error)",
    Op.LOOP: "if the top is 0, jump past the matching end",
    Op.END: "if the top is not 0, jump back to the matching loop",
    Op.DUP: "a → a a",
    Op.SWAP: "a b → b a",
    Op.OVER: "a b → a b a",
    Op.MOD: "a b → a mod b",
    Op.OUTC: "print the top as a character (Unicode code point)",
    Op.OUTN: "print the top as a number",
    Op.STORE: "value address → memory[address] = value",
    Op.LOAD: "address → memory[address]",
    Op.READ: "push the next input character, or −1 at the end of input",
    Op.CALL: "call function n (n spelled in digit notes)",
    Op.RET: "return from the current function",
    Op.FN: "define function n: everything up to its ret is skipped until called",
}

# Ragamala paintings set each raga at its hour; the raga cards do too. The hour is read from the
# end of the raga's mood line, so a raga added in TOML gets a sky without touching this script.
HOURS = {
    "dawn": dict(
        sky=("#f0b77f", "#fbe6c3"), body="sun-low", glow="#e8742c", hills="day", birds=True
    ),
    "afternoon": dict(
        sky=("#e2a743", "#f8e1a2"), body="sun-high", glow="#fff3c4", hills="day", birds=False
    ),
    "evening": dict(
        sky=("#a8331a", "#ec9a4b"), body="sun-set", glow="#ffd27a", hills="dusk", birds=True
    ),
    "night": dict(
        sky=("#18306a", "#3b5c9e"), body="moon-full", glow="#f4ecd0", hills="night", birds=False
    ),
    "late night": dict(
        sky=("#0a1534", "#1e3a78"), body="moon-crescent", glow="#f1e6c2", hills="night", birds=False
    ),
}
HILLS = {
    "day": ("#7aa06a", "#3f7a56"),
    "dusk": ("#6b7e52", "#2f5a44"),
    "night": ("#2e4b63", "#18323f"),
}
STARS = [
    (100, 52),
    (78, 80),
    (122, 70),
    (60, 104),
    (146, 98),
    (92, 118),
    (44, 136),
    (160, 128),
    (110, 92),
]
# Three ways to place the trees and birds, so ragas that share an hour still get their own painting.
LAYOUTS = [
    dict(trees=[(46, 46), (150, 54), (164, 40)], birds=[(60, 92), (74, 84), (132, 100)]),
    dict(trees=[(38, 52), (56, 38), (158, 46)], birds=[(120, 86), (134, 80), (146, 92)]),
    dict(trees=[(132, 40), (148, 56), (164, 44)], birds=[(52, 100), (66, 92), (86, 104)]),
]

ORNAMENT = """<div class="ornament" aria-hidden="true"><svg viewBox="0 0 40 40"><g fill="#c9a03a"
stroke="#8d6a1f" stroke-width=".7"><path d="M20 5c4 5 4 12 0 18c-4-6-4-13 0-18z"/><path
d="M6 13c6 1 10.5 5.5 12.2 11.5c-6-.4-11-4.8-12.2-11.5z"/><path d="M34 13c-6 1-10.5 5.5-12.2
11.5c6-.4 11-4.8 12.2-11.5z"/><path d="M5 29h30c-2.6 4-8 6-15 6S7.6 33 5 29z"/></g></svg></div>"""


def esc(text: str) -> str:
    return html.escape(text, quote=True)


# ---------------------------------------------------------------------------------------------
# Painted scenes
# ---------------------------------------------------------------------------------------------


def hour_of(raga: Raga) -> str:
    """'dawn' from 'komal Re and komal Dha; solemn, dawn'; unknown hours paint as evening."""
    hour = re.split(r"[;,]", raga.mood)[-1].strip().lower()
    return hour if hour in HOURS else "evening"


def scene(hour: str, ident: str, variant: int = 0, tanpura: bool = False) -> str:
    """A miniature in a jharokha (arched window): the raga's hour as sky, hills, trees and a "
    "pond."""
    look = HOURS[hour]
    top, bottom = look["sky"]
    far, near = HILLS[look["hills"]]
    layout = LAYOUTS[variant % len(LAYOUTS)]
    arch = "M24 252V118C24 76 62 58 100 24C138 58 176 76 176 118V252Z"
    parts = [
        f'<svg class="scene" viewBox="0 0 200 270" role="img" aria-label="a painted {hour} scene">',
        "<defs>",
        f'<linearGradient id="sky-{ident}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{top}"/><stop offset="1" '
        f'stop-color="{bottom}"/></linearGradient>',
        f'<clipPath id="arch-{ident}"><path d="{arch}"/></clipPath>',
        "</defs>",
        # The painted page: vermilion border, lapis spandrels with gold flowers.
        '<rect width="200" height="270" fill="#c23b1e"/>',
        '<rect x="5" y="5" width="190" height="260" fill="#13285a" stroke="#ecd189" '
        'stroke-width="1.5"/>',
    ]
    for x, y in [(30, 40), (170, 40), (22, 80), (178, 80), (52, 22), (148, 22)]:
        parts.append(_flower(x, y))
    parts.append(f'<g clip-path="url(#arch-{ident})">')
    parts.append(f'<rect width="200" height="270" fill="url(#sky-{ident})"/>')
    if look["body"].startswith("moon"):
        for x, y in STARS:
            parts.append(f'<circle cx="{x}" cy="{y}" r="1.3" fill="#f7eed9" opacity=".85"/>')
    parts.append(_celestial(look["body"], look["glow"], top))
    if look["birds"]:
        for x, y in layout["birds"]:
            parts.append(
                f'<path d="M{x - 5} {y}q5-4 5 0q0-4 5 0" fill="none" stroke="#2a1c10" '
                'stroke-width="1.2"/>'
            )
    parts += [
        f'<path d="M0 182C30 150 58 160 84 170C112 146 150 150 200 176V270H0Z" fill="{far}"/>',
        f'<path d="M0 204C40 182 80 196 110 200C140 186 170 188 200 198V270H0Z" fill="{near}"/>',
    ]
    for x, height in layout["trees"]:
        parts.append(_cypress(x, 206, height, near))
    parts += [
        '<rect x="0" y="226" width="200" height="44" fill="#1e3a78"/>',
        '<path d="M0 226H200" stroke="#ecd189" stroke-width="1"/>',
        '<path d="M14 236h30M120 240h40M60 250h44" stroke="#9fb1d6" stroke-width=".8" '
        'opacity=".7"/>',
    ]
    for x, y in [(70, 236), (128, 248), (168, 234)]:
        parts.append(_lotus(x, y))
    if tanpura:
        parts.append(_tanpura())
    parts += [
        "</g>",
        f'<path d="{arch}" fill="none" stroke="#ecd189" stroke-width="3"/>',
        f'<path d="{arch}" fill="none" stroke="#962a13" stroke-width="1" '
        f'transform="translate(100 140)'
        ' scale(.955) translate(-100 -140)"/>',
        "</svg>",
    ]
    return "".join(parts)


def _flower(x: float, y: float) -> str:
    petals = "".join(
        f'<ellipse cx="{x}" cy="{y - 3.2}" rx="1.6" ry="3" fill="#c9a03a" '
        f'transform="rotate({angle} {x} {y})"/>'
        for angle in (0, 90, 180, 270)
    )
    return petals + f'<circle cx="{x}" cy="{y}" r="1.2" fill="#ecd189"/>'


def _celestial(body: str, glow: str, sky: str) -> str:
    if body == "sun-low":
        return f'<circle cx="100" cy="176" r="20" fill="{glow}"/>'
    if body == "sun-high":
        return (
            f'<circle cx="136" cy="80" r="22" fill="{glow}" opacity=".35"/>'
            f'<circle cx="136" cy="80" r="13" fill="{glow}"/>'
        )
    if body == "sun-set":
        return (
            f'<circle cx="104" cy="150" r="30" fill="{glow}" opacity=".3"/>'
            f'<circle cx="104" cy="150" r="17" fill="{glow}"/>'
        )
    if body == "moon-full":
        return (
            f'<circle cx="134" cy="76" r="13" fill="{glow}"/><circle cx="130" cy="72" '
            f'r="2.4" fill="#d8cfa8"/>'
        )
    return (
        f'<circle cx="132" cy="74" r="12" fill="{glow}"/><circle cx="138" cy="69" r="11" '
        f'fill="{sky}"/>'
    )


def _cypress(x: float, base: float, height: float, colour: str) -> str:
    return (
        f'<rect x="{x - 1}" y="{base - 6}" width="2" height="8" fill="#5a3a1c"/>'
        f'<path d="M{x} {base - height}C{x + 9} {base - height * .6} {x + 8} {base - 8} {x} '
        f"{base - 4}"
        f'C{x - 8} {base - 8} {x - 9} {base - height * .6} {x} {base - height}Z" fill="#1b3a2a" '
        f'stroke="{colour}" stroke-width=".6"/>'
    )


def _lotus(x: float, y: float) -> str:
    return (
        f'<ellipse cx="{x - 6}" cy="{y + 2}" rx="6" ry="1.8" fill="#2f6e52"/>'
        f'<path d="M{x} {y - 6}c2.5 2.5 2.5 5 0 6c-2.5-1-2.5-3.5 0-6z" fill="#e2a0ae"/>'
        f'<path d="M{x - 5} {y - 2}c2.5 0 4.2 1.3 5 2.2c-2.6.3-4.4-.6-5-2.2z" fill="#c8687c"/>'
        f'<path d="M{x + 5} {y - 2}c-2.5 0-4.2 1.3-5 2.2c2.6.3 4.4-.6 5-2.2z" fill="#c8687c"/>'
    )


def _tanpura() -> str:
    """The drone instrument, leaning in the window: a gourd, a long neck, four pegs."""
    pegs = "".join(
        f'<rect x="{x}" y="{y}" width="6" height="2" fill="#2a1c10"/>'
        for x, y in [(68, 92), (68, 100), (55, 96), (55, 104)]
    )
    return (
        '<g transform="rotate(-8 64 200)">'
        '<rect x="60" y="88" width="9" height="104" fill="#8a5a2b" stroke="#2a1c10" '
        'stroke-width=".8"/>'
        '<path d="M64.5 96V214" stroke="#ecd189" stroke-width=".5"/>'
        '<path d="M62.5 96V214M66.5 96V214" stroke="#ecd189" stroke-width=".35"/>'
        f"{pegs}"
        '<circle cx="64.5" cy="212" r="22" fill="#b8762a" stroke="#2a1c10" stroke-width="1"/>'
        '<path d="M46 206q18.5 10 37 0" fill="none" stroke="#ecd189" stroke-width="1"/>'
        '<circle cx="64.5" cy="212" r="3" fill="#ecd189"/>'
        "</g>"
    )


# ---------------------------------------------------------------------------------------------
# Generated blocks
# ---------------------------------------------------------------------------------------------


def demo_block() -> str:
    """hello_bhupali as beads that light up in time with its recording, and what it prints."""
    text = (EXAMPLES / f"{DEMO}.sargam").read_text(encoding="utf-8")
    program = parse(text)
    performance = timeline(program)
    instructions = decode(program)
    assert len(instructions) == len(program.phrases), "the demo needs one instruction per phrase"
    printed_after = _printed_after_each_phrase(instructions)

    def bead(note_text: str, start: float, length: float) -> str:
        return (
            f'<span class="swara" data-t="{start:.3f}" data-e="{start + length:.3f}">'
            f"{esc(note_text)}</span>"
        )

    prelude = "".join(
        bead(note_token(n.pc, n.octave), n.start, n.length) for n in performance.prelude
    )
    rows = [
        f'<span class="phrase prelude" title="the announcement: Raag Bhupali\'s '
        f'ascent">{prelude}</span>'
    ]
    for phrase, timed, printed in zip(program.phrases, performance.phrases, printed_after):
        beads = "".join(bead(n.text, t.start, t.length) for n, t in zip(phrase.notes, timed))
        done = timed[-1].start + timed[-1].length
        rows.append(
            f'<span class="phrase" data-done="{done:.3f}" data-out="{esc(printed)}">{beads}'
            '<span class="comma">,</span></span>'
        )
    return "\n".join(rows)


def _printed_after_each_phrase(instructions: list) -> list[str]:
    machine = Machine(instructions)
    printed: list[str] = [""] * len(instructions)
    while not machine.halted:
        at = machine.ip
        machine.step()
        printed[at] = "".join(machine.output)
    # A phrase that was never reached shows what had been printed before it.
    for i in range(1, len(printed)):
        printed[i] = printed[i] or printed[i - 1]
    return printed


def write_demo_wav() -> None:
    """The recording the demo plays, mixed to mono at 16 kHz (about 1 MB; `listen` reads it)."""
    text = (EXAMPLES / f"{DEMO}.sargam").read_text(encoding="utf-8")
    samples, rate = render(parse(text), sample_rate=DEMO_RATE)
    mono = np.round(samples.astype(float).mean(axis=1)).astype("<i2")
    DEMO_WAV.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(DEMO_WAV), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(mono.tobytes())


def notes_table() -> str:
    rows = "".join(
        f'<tr><td><span class="swara">{esc(SWARA_TOKENS[pc])}</span></td><td>{SWARA_NAMES[pc]}</td>'
        f'<td class="num">{pc}</td><td><span class="deva" '
        f'lang="hi">{DEVANAGARI_SWARA[pc]}</span></td></tr>'
        for pc in range(12)
    )
    return (
        '<div class="table-wrap"><table><thead><tr><th>Token</th><th>Name</th>'
        '<th class="num">Semitones above Sa</th><th>In Devanagari</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>"
    )


def op_tables() -> str:
    def table(title: str, by_step: dict[int, Op], lead: str) -> str:
        rows = "".join(
            f'<tr><td class="num">{_signed(step)}</td><td><code>{op.value}</code></td>'
            f"<td>{esc(OP_MEANING[op])}</td></tr>"
            for step, op in sorted(by_step.items(), key=lambda item: (abs(item[0]), -item[0]))
        )
        return (
            f'<h4>{title}</h4><p>{lead}</p><div class="table-wrap"><table><thead><tr>'
            '<th class="num">Step</th><th>Instruction</th><th>Effect</th></tr></thead>'
            f"<tbody>{rows}</tbody></table></div>"
        )

    return "".join(
        [
            table("A moving phrase", STEP_OPS, "The first step picks the instruction."),
            table(
                "A repeated first note",
                REPEAT_OPS,
                "If the first two notes are the same, the second step picks it.",
            ),
            table(
                "A sustained first note",
                SUSTAIN_OPS,
                "If the first three notes are the same, the third step picks a function "
                "instruction.",
            ),
        ]
    )


def _signed(step: int) -> str:
    return "0" if step == 0 else f"{step:+d}".replace("-", "−")


def commands_table() -> str:
    rows = "".join(
        f"<tr><td><code>sargam {name}</code></td><td>{esc(summary)}</td>"
        f"<td>{esc(file_help) if file_help else '—'}</td></tr>"
        for name, _, summary, file_help, _ in COMMANDS
    )
    return (
        '<div class="table-wrap"><table><thead><tr><th>Command</th><th>What it does</th>'
        f"<th>Takes</th></tr></thead><tbody>{rows}</tbody></table></div>"
    )


def raga_cards() -> str:
    cards = []
    for index, (name, raga) in enumerate(RAGAS.items()):
        hour = hour_of(raga)
        up = " ".join(note_token(pc, 0) for pc in raga.aaroh) + " S'"
        down = "S' " + " ".join(note_token(pc, 0) for pc in reversed(raga.avroh))
        rules = []
        if raga.vakra:
            moves = ", ".join(
                f"{note_token(a, 0)} {'→' if d > 0 else '←'} {note_token(b, 0)}"
                for a, b, d in sorted(raga.vakra)
            )
            rules.append(f"<dt>vakra</dt><dd>no straight move {moves}</dd>")
        if raga.chalan:
            rules.append(
                f"<dt>chalan</dt><dd>{_beads(note_token(pc, o) for pc, o in raga.chalan)}</dd>"
            )
        programs = sorted(p.stem for p in EXAMPLES.glob(f"*_{name}.sargam"))
        links = ", ".join(
            f'<a href="playground/?example={p}.sargam">{esc(p.rsplit("_", 1)[0])}</a>'
            for p in programs
        )
        deva = DEVANAGARI_RAGA.get(name)
        cards.append(
            f'<article class="raga" id="{name}">{scene(hour, name, index)}'
            f"<h3>{esc(raga.title)}</h3>"
            + (f'<span class="deva" lang="hi">राग {deva}</span>' if deva else "")
            + f'<div class="hour">{esc(hour)}</div><dl>'
            f"<dt>aaroh</dt><dd>{_beads(up.split())}</dd>"
            f"<dt>avroh</dt><dd>{_beads(down.split())}</dd>"
            f"{''.join(rules)}<dt>scale</dt><dd>{raga.size} notes"
            f"{'' if raga.symmetric else ', different up and down'}</dd></dl>"
            f"<p>{esc(raga.mood)}.</p>"
            + (f'<p class="small">Programs: {links}</p>' if links else "")
            + "</article>"
        )
    return '<div class="ragas">' + "".join(cards) + "</div>"


def _beads(tokens) -> str:
    return (
        '<span class="notes">'
        + "".join(f'<span class="swara">{esc(t)}</span>' for t in tokens)
        + "</span>"
    )


EXAMPLE_ORDER = [
    "hello_bhupali", "fizzbuzz_yaman", "hanoi_bhupali", "primes_malkauns", "sort_bhairav",
    "factorial_khamaj", "fibonacci_bhairav", "collatz_bhupali", "countdown_malkauns",
    "guess_yaman", "rot13_khamaj", "cat_bhupali", "quine_yaman", "bf_hello_bhairav",
    "bf_interpreter_malkauns",
]  # fmt: skip
FALLBACK_STORY = {
    "quine": "A raga that prints its own source, byte for byte: made by `sargam quine`."
}


def example_cards() -> str:
    names = sorted(p.stem for p in EXAMPLES.glob("*.sargam"))
    ordered = [n for n in EXAMPLE_ORDER if n in names] + [
        n for n in names if n not in EXAMPLE_ORDER
    ]
    cards = []
    for name in ordered:
        base, raga_name = name.rsplit("_", 1)
        text = (EXAMPLES / f"{name}.sargam").read_text(encoding="utf-8")
        program = parse(text)
        minutes = timeline(program).end / 60
        story = _story(base)
        output = _first_lines(EXAMPLES / f"{base}.out", 8)
        given = EXAMPLES / f"{base}.in"
        source = "\n".join(text.splitlines()[:14]) + ("\n…" if text.count("\n") > 14 else "")
        cards.append(
            f'<article class="example" id="{name}"><div><h3>{esc(base.replace("_", " "))}'
            f' <span class="muted small">in {esc(program.header.raga.title)}</span></h3>'
            f'<p class="meta">{len(program.phrases):,} phrases · about {minutes:.1f} minutes '
            f"of music"
            + (" · reads input" if given.exists() else "")
            + f"</p><p>{_inline_code(esc(story))}</p>"
            f'<pre class="console">{esc(output) or "(prints nothing)"}</pre>'
            f'<div class="actions"><a class="btn small" href="playground/?example={name}.sargam">'
            "Open in the playground</a>"
            f'<a class="btn quiet small" '
            f'href="https://github.com/theseriouscoder123/code_olympics_2026'
            f'/blob/main/examples/{name}.sargam">Source</a></div></div>'
            f'<pre class="notation">{esc(source)}</pre></article>'
        )
    return '<div class="gallery">' + "".join(cards) + "</div>"


def examples_readme() -> str:
    """examples/README.md: what each program is, described as the website's gallery describes it."""
    by_base: dict[str, list[str]] = {}
    for path in sorted(EXAMPLES.glob("*.sargam")):
        base, raga_name = path.stem.rsplit("_", 1)
        by_base.setdefault(base, []).append(path.name)
    order = [n.rsplit("_", 1)[0] for n in EXAMPLE_ORDER]
    bases = [b for b in order if b in by_base] + sorted(b for b in by_base if b not in order)
    rows = []
    for base in bases:
        files = ", ".join(f"[`{name}`]({name})" for name in by_base[base])
        story = _story(base).replace("|", "\\|")
        rows.append(f"| {files} | {story} |")
    errors = "\n".join(
        f"- [`errors/{path.name}`](errors/{path.name}): "
        + path.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
        for path in sorted((EXAMPLES / "errors").glob("*.sargam"))
    )
    return f"""# Examples

<!-- Generated by tools/build_site.py (make site); edit the sources and descriptions there. -->

Every program here runs with `sargam run FILE` and round-trips through audio (`sargam verify FILE`).
Each one also opens in the [browser playground]({SITE_URL}playground/), and the
[examples page]({SITE_URL}examples.html) shows its output.

## The programs

| Program | What it is |
| --- | --- |
{chr(10).join(rows)}

## How the files fit together

- **`.sargam`** files are the programs themselves, written in notes. They are never edited by hand:
  `make examples` ([`generate.py`](generate.py)) composes each one from its source.
- **`.sasm`** is Sargam assembly (instructions and macros), **`.bandish`** the high-level language
  (functions, recursion, arrays), **`.bf`** Brainfuck. `<name>_<raga>.sargam` is composed from
  `<name>.sasm`, `<name>.bandish` or `<name>.bf`, in that raga.
- **`.out`** is the expected output, checked by the tests; **`.in`** is the input, for programs that
  read.

## Deliberate mistakes

`errors/` holds programs that are wrong on purpose, to show the error messages
(`sargam check FILE`):

{errors}
"""


def _story(base: str) -> str:
    for suffix in (".bandish", ".sasm", ".bf"):
        source = EXAMPLES / f"{base}{suffix}"
        if source.exists():
            line = source.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
            line += "" if line.endswith((".", "?", "!")) else "."
            kind = {".bandish": "Bandish", ".sasm": "assembly", ".bf": "Brainfuck"}[suffix]
            command = "sargam bf" if suffix == ".bf" else "sargam compose"
            return f"{line} Written in {kind} ({base}{suffix}), made with `{command}`."
    return FALLBACK_STORY.get(base, "")


def _inline_code(text: str) -> str:
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)


def _first_lines(path: Path, count: int) -> str:
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(lines[:count]) + ("\n…" if len(lines) > count else "")


def robustness_report() -> str:
    """docs/ROBUSTNESS.md (written by tools/robustness.py), as HTML: headings, notes and tables."""
    out, table = [], []
    for line in (DOCS / "ROBUSTNESS.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            table.append([cell.strip() for cell in line.strip("|").split("|")])
            continue
        if table:
            out.append(_robustness_table(table))
            table = []
        if line.startswith("## "):
            out.append(f"<h4>{esc(line[3:])}</h4>")
        elif line and not line.startswith("# ") and not line.startswith("Generated by"):
            out.append(f'<p class="small muted">{_inline_code(esc(line))}</p>')
    if table:
        out.append(_robustness_table(table))
    return "\n".join(out)


def _robustness_table(rows: list[list[str]]) -> str:
    head, body = rows[0], [r for r in rows[2:]]
    cells = []
    for condition, exact, failure in body:
        got, total = exact.split("/")
        verdict = "pass" if got == total else "fail"
        cells.append(
            f'<tr><td>{esc(condition)}</td><td class="num {verdict}">{esc(exact)}</td>'
            f'<td class="small">{esc(failure)}</td></tr>'
        )
    return (
        f'<div class="table-wrap"><table><thead><tr><th>{esc(head[0])}</th><th class="num">'
        f"{esc(head[1])}</th><th>{esc(head[2])}</th></tr></thead><tbody>{''.join(cells)}"
        "</tbody></table></div>"
    )


# ---------------------------------------------------------------------------------------------
# Terminal sessions: {{run: sargam ...}} runs the real CLI and shows what it printed
# ---------------------------------------------------------------------------------------------


def console(spec: str) -> str:
    """Commands separated by ';;'. 'sargam ...' runs (output shown, '| head -N' trims it);
    any other command (install, make) is shown without running."""
    body = []
    for command in (c.strip() for c in spec.split(";;")):
        shown, limit = command, None
        head = re.search(r"\s*\|\s*head\s+-(\d+)\s*$", command)
        if head:
            limit, command = int(head.group(1)), command[: head.start()]
        body.append(f'<span class="prompt">$ </span><span class="cmd">{esc(shown)}</span>')
        if command.startswith("sargam "):
            output = _run_cli(command)
            lines = output.splitlines()
            if limit is not None and len(lines) > limit:
                lines = lines[:limit] + ["…"]
            if lines:
                body.append(esc("\n".join(lines)))
    return '<pre class="console">' + "\n".join(body) + "</pre>"


TRY_LABELS = {
    "run": "Run it here",
    "check": "Check it here",
    "explain": "Explain it here",
    "quine": "Run it, and compare with its source",
    "convert": "Convert it, then run it",
    "roundtrip": "Play it, hear it back, compare",
}


def try_block(spec: str) -> str:
    """A runner that does ACTION to a program in the page itself (see site/sargam.js).

    'run examples/x.sargam input=examples/x.in raag=malkauns seed=7 expect=examples/y.sargam
    label="..."'. The program's text is embedded, editable, so a judge can change a note and try
    again; `expect` embeds a file the result is compared with.
    """
    action, path, *pairs = shlex.split(spec)
    options = dict(pair.split("=", 1) for pair in pairs)
    assert action in TRY_LABELS, f"unknown runner action {action!r}"
    label = options.pop("label", TRY_LABELS[action])
    source = (ROOT / path).read_text(encoding="utf-8")
    data = "".join(
        f' data-{key}="{esc(options[key])}"' for key in ("raag", "seed") if key in options
    )
    rows = max(4, min(14, source.count("\n") + 1))
    parts = [
        f'<div class="try" data-action="{action}" data-name="{esc(Path(path).name)}"{data}>',
        '  <div class="try-bar">',
        f'    <button class="btn small try-go">▶ {esc(label)}</button>',
        '    <span class="try-status" role="status"></span>',
        "  </div>",
        f'  <details class="try-source"><summary>The program, <code>{esc(path)}</code>: open it to'
        " change a note and try again</summary>",
        f'    <textarea class="src" spellcheck="false" rows="{rows}">{esc(source)}</textarea>',
    ]
    if "input" in options:
        given = (ROOT / options["input"]).read_text(encoding="utf-8")
        parts.append(f'    <label>Input, from <code>{esc(options["input"])}</code></label>')
        parts.append(
            f'    <textarea class="in" spellcheck="false" rows="2">{esc(given)}</textarea>'
        )
    parts.append("  </details>")
    if "expect" in options:
        expected = (ROOT / options["expect"]).read_text(encoding="utf-8")
        name = f"the checked-in {Path(options['expect']).name}"
        hidden = f'<textarea class="expected" hidden data-name="{esc(name)}">'
        parts.append(f"  {hidden}{esc(expected)}</textarea>")
    parts += ['  <div class="try-out"></div>', "</div>"]
    return "\n".join(parts)


def terminal(spec: str) -> str:
    """The same step done in a terminal, folded away under the browser runner."""
    return (
        '<details class="terminal"><summary>Or in your terminal</summary>\n'
        + console(spec)
        + "\n</details>"
    )


def _run_cli(command: str) -> str:
    args = shlex.split(command)[1:]
    result = subprocess.run(
        [sys.executable, "-m", "sargam.cli", *args],
        cwd=ROOT,
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    # The CLI writes diagnostics to stderr and results to stdout; show them as a terminal would,
    # diagnostics first (they are printed before the results in every command).
    text = result.stderr.decode("utf-8") + result.stdout.decode("utf-8")
    return text.replace("\r\n", "\n").rstrip("\n")


# ---------------------------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------------------------


def hear(spec: str) -> str:
    """A button that plays notes in the page (site/site.js has the player): 'LABEL | S R G P D S''
    [| glide]'. Notes are Sargam tokens with octave marks, read with the package's own table."""
    label, notes, *style = (part.strip() for part in spec.split("|"))
    pitch = {token: pc for pc, token in SWARA_TOKENS.items()}
    semitones, beads = [], []
    for token in notes.split():
        octave = token.count("'") - token.count(".")
        name = token.strip(".'")
        assert name in pitch, f"unknown note {token!r} in {{{{hear: {spec}}}}}"
        semitones.append(str(pitch[name] + 12 * octave))
        beads.append(f'<span class="swara">{esc(token)}</span>')
    glide = ' data-glide="yes"' if style == ["glide"] else ""
    return (
        f'<span class="listen"><button class="btn small lapis hear" type="button" '
        f'data-semitones="{" ".join(semitones)}"{glide}>▶ {esc(label)}</button> '
        f'<span class="beads">{"".join(beads)}</span></span>'
    )


def generators() -> dict[str, Callable[[], str]]:
    return {
        "demo": demo_block,
        "notes_table": notes_table,
        "op_tables": op_tables,
        "commands_table": commands_table,
        "raga_cards": raga_cards,
        "example_cards": example_cards,
        "robustness": robustness_report,
        "ornament": lambda: ORNAMENT,
        "hero_scene": lambda: scene("evening", "hero", variant=1, tanpura=True),
        "example_count": lambda: str(len(list(EXAMPLES.glob("*.sargam")))),
        "raga_count": lambda: str(len(RAGAS)),
    }


def render_page(template: str, output: str, title: str, label: str | None, made: dict) -> str:
    depth = output.count("/")
    root = "../" * depth
    source = (SITE / "pages" / template).read_text(encoding="utf-8")
    head, scripts = "", ""
    blocks = re.match(r"(?s)\s*<!--head-->(.*?)<!--/head-->\s*(.*)", source)
    if blocks:
        head, source = blocks.group(1).strip(), blocks.group(2)
    split = re.split(r"(?s)<!--scripts-->", source, maxsplit=1)
    if len(split) == 2:
        source, scripts = split

    def fill(match: re.Match) -> str:
        key = match.group(1).strip()
        if key.startswith("run:"):
            return console(key[4:].strip())
        if key.startswith("try:"):
            return try_block(key[4:].strip())
        if key.startswith("hear:"):
            return hear(key[5:].strip())
        if key.startswith("terminal:"):
            return terminal(key[9:].strip())
        if key == "root":
            return root
        if key not in made:
            made[key] = generators()[key]()
        return made[key]

    content = re.sub(r"\{\{(.+?)\}\}", fill, source)
    page = (SITE / "layout.html").read_text(encoding="utf-8")
    values = {
        "title": esc(title),
        "root": root,
        "head": head,
        "nav": _nav(output, root),
        "content": content.strip(),
        "scripts": scripts.strip(),
    }
    page = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], page)
    # Links in templates are written from the site root; make them relative to this page.
    if root:
        page = re.sub(
            r'(href|src)="(?!https?:|#|data:|\.\./|mailto:)([^"]+)"', rf'\1="{root}\2"', page
        )
        page = page.replace(f'href="{root}{root}', f'href="{root}')
    return page


def _nav(current: str, root: str) -> str:
    links = []
    for _, output, _, label in PAGES:
        if label is None:
            continue
        target = "playground/" if output == "playground/index.html" else output
        here = ' aria-current="page"' if output == current else ""
        css = "cta" if label == "Playground" else "link"
        links.append(f'    <a class="{css}" href="{root}{target}"{here}>{label}</a>')
    links.append(
        '    <a class="link" '
        'href="https://github.com/theseriouscoder123/code_olympics_2026">GitHub</a>'
    )
    return "\n".join(links)


def build() -> dict[Path, bytes]:
    """Every generated file and its bytes (the demo WAV is written separately: it is binary)."""
    made: dict[str, str] = {}
    files: dict[Path, bytes] = {}
    for template, output, title, label in PAGES:
        page = render_page(template, output, title, label, made)
        files[DOCS / output] = page.encode("utf-8")
    files[DOCS / "assets" / "style.css"] = (SITE / "style.css").read_bytes().replace(b"\r\n", b"\n")
    files[EXAMPLES / "README.md"] = examples_readme().encode("utf-8")
    for script in ("site.js", "sargam.js"):
        files[DOCS / "assets" / script] = (SITE / script).read_bytes().replace(b"\r\n", b"\n")
    return files


def main() -> None:
    write_demo_wav()
    for path, data in build().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"wrote {path.relative_to(ROOT).as_posix()}")
    print(f"wrote {DEMO_WAV.relative_to(ROOT).as_posix()}: {DEMO_WAV.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()
