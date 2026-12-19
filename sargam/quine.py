"""Quines: Sargam programs that perform their own source code.

`sargam quine --raag yaman` writes a raga whose output, when run, is exactly its own text. Played
and transcribed, it still prints itself: a melody that sings its own score.

The construction is the classic one (data, then code that prints the data twice), adapted to notes:

1. **Data.** A `push 0` sentinel, then one `push` phrase per character of the code section's text.
   Data phrases use a fixed template, the push head (Sa, then the next note up) followed by one
   middle-octave note per base-5 digit, so the code can regenerate their exact spelling. Any two
   middle-octave digit notes are at most 4 degrees apart, so the template is always grammatical in a
   symmetric raga.
2. **Code.** Moves the characters from the stack into memory, prints the header, prints every data
   phrase again from its number, then prints the characters themselves, which are the code section.

Grammar applies within a phrase only, so the two sections can be joined as text without
re-composing them.
"""

from __future__ import annotations

from sargam.assembler import compose_source
from sargam.errors import SargamError
from sargam.formatter import render
from sargam.lexer import DEFAULT_TEMPO
from sargam.pitch import DEFAULT_SA
from sargam.ragas import DIGIT_BASE, SWARA_TOKENS, Raga

DATA_BASE = 100  # characters are stored from this memory address; variables use 0, 1, 2 ...
TABLE_BASE = 10  # mem[10 + d] holds the character code of the note for digit d


def make_quine(raga: Raga, sa: str = DEFAULT_SA, tempo: float = DEFAULT_TEMPO) -> str:
    """A canonical Sargam program in `raga` that prints its own source, byte for byte."""
    if not raga.symmetric:
        raise SargamError(
            f"a quine needs a raga with the same notes up and down; {raga.title} is asymmetric",
            hint="its data phrases would need direction-dependent spellings; try bhupali or yaman",
        )
    header = render(raga.name, sa, tempo, [])
    head = f"{SWARA_TOKENS[raga.scale[0]]} {SWARA_TOKENS[raga.scale[1]]}"
    digits = [SWARA_TOKENS[pc] for pc in raga.scale[:DIGIT_BASE]]
    code = compose_source(_code_sasm(header, head, digits), raga, sa, tempo)[len(header) :]
    data = f"{head} ,\n" + "".join(_data_phrase(ord(char), head, digits) for char in code)
    return header + data + code


def _data_phrase(value: int, head: str, digits: list[str]) -> str:
    spelled = []
    while value:
        value, digit = divmod(value, DIGIT_BASE)
        spelled.insert(0, digits[digit])
    return f"{head} {' '.join(spelled)} ,\n"


def _code_sasm(header: str, head: str, digits: list[str]) -> str:
    """The code section, as assembly. Every line is written out so the construction can be read."""
    table = "\n".join(
        f"push {ord(token)} push {TABLE_BASE + digit} store" for digit, token in enumerate(digits)
    )
    return f"""
# 1. Stack: 0 c1 c2 ... cn (cn on top).
#    Store them as mem[{DATA_BASE}] = cn ... mem[{DATA_BASE}+n-1] = c1.
push 0 set n
loop
  get n push {DATA_BASE} add store
  get n push 1 add set n
end
pop

# The notes that spell digits 0-4 in this raga.
{table}

# digits: v -> prints " T" for each base-5 digit of v, most significant first.
fn digits
  dup push 5 div
  dup if
    call digits push 0
  endif
  pop
  push 5 mod push {TABLE_BASE} add load
  push 32 outc outc
ret

# 2. The header, the sentinel phrase, then every data phrase rebuilt from its number.
print {_quoted(header)}
print {_quoted(head + " ,")} push 10 outc
get n set k
get k loop pop
  get k push 1 sub set k
  print {_quoted(head)}
  get k push {DATA_BASE} add load call digits
  print " ," push 10 outc
get k end pop

# 3. The characters themselves: this code section.
get n set k
get k loop pop
  get k push 1 sub set k
  get k push {DATA_BASE} add load outc
get k end pop
"""


def _quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
