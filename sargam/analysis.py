"""Static stack analysis: find stack bugs before the music starts.

A Sargam program is a melody, so running it to find a bug can mean listening for a minute first.
This module predicts, without running anything, how deep the stack can be before every phrase. It
follows every path through loops and function calls (abstract interpretation over depth intervals),
and reports:

- a stack error where a phrase needs more values than the stack can possibly hold;
- a warning where it needs more than the stack holds on *some* path;
- a warning for a loop that grows or shrinks the stack on every pass (usually a missing `pop`);
- a warning for a function that is never called.

It knows nothing about values, so it cannot tell how many times a loop runs; it only reasons about
depths, which is enough for most real stack mistakes. When it cannot be sure (for example, recursion
whose stack effect it cannot pin down) it stays silent rather than guess.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from sargam.decoder import Instruction, Op, phrase_width
from sargam.errors import SargamError, SargamWarning, StackError
from sargam.vm import STACK_NEEDS

INF = math.inf
# Passes through a loop before assuming it can repeat forever (widening). Real loops settle in 1-2.
WIDEN_AFTER = 3

# Net change in stack depth for each op (CALL is looked up per function).
NET: dict[Op, int] = {
    Op.NOP: 0, Op.PUSH: 1, Op.READ: 1, Op.POP: -1, Op.DUP: 1, Op.OVER: 1, Op.SWAP: 0,
    Op.ADD: -1, Op.SUB: -1, Op.MUL: -1, Op.DIV: -1, Op.MOD: -1, Op.OUTC: -1, Op.OUTN: -1,
    Op.STORE: -2, Op.LOAD: 0, Op.LOOP: 0, Op.END: 0, Op.FN: 0, Op.RET: 0, Op.CALL: 0,
}  # fmt: skip


@dataclass(frozen=True)
class Depth:
    """The possible stack depths at a point: every whole number from `low` to `high`."""

    low: float
    high: float

    def join(self, other: Depth) -> Depth:
        return Depth(min(self.low, other.low), max(self.high, other.high))

    def shift(self, amount: float) -> Depth:
        return Depth(self.low + amount, self.high + amount)

    @property
    def exact(self) -> bool:
        return self.low == self.high


@dataclass(frozen=True)
class Effect:
    """What calling a function does: it needs `needs` values and changes the depth by `net`."""

    needs: float
    net: Depth


_NEVER_RETURNS = Effect(0, Depth(0, 0))  # identity-compared marker, never used as an effect


def analyze(instructions: list[Instruction]) -> list[SargamError]:
    """Stack errors and warnings for a decoded (linked) program, in source order."""
    effects = _function_effects(instructions)
    flow = _Flow(instructions, effects, start=0, entry=Depth(0, 0), relative=False)
    problems = flow.run()
    for index, ins in enumerate(instructions):
        if ins.op is Op.FN and not any(
            other.op is Op.CALL and other.target == index for other in instructions
        ):
            problems.append(_problem(SargamWarning, f"function {ins.operand} is never called", ins))
    problems.sort(key=lambda problem: (problem.line or 0, problem.col or 0))
    return problems


def _function_effects(instructions: list[Instruction]) -> dict[int, Effect | None]:
    """The stack effect of every function (FN index -> Effect, or None if it cannot be pinned down).

    Recursive functions depend on their own effect, so start from "never returns" (no entry: a
    path through a call to it goes nowhere) and re-analyse until nothing changes. The first pass
    then sees only the base cases, which are exact; each pass adds paths that recurse once more.
    """
    starts = [index for index, ins in enumerate(instructions) if ins.op is Op.FN]
    effects: dict[int, Effect | None] = {}
    for _ in range(10):
        updated = {
            start: effect
            for start in starts
            if (effect := _effect_of(instructions, effects, start)) is not _NEVER_RETURNS
        }
        if updated == effects:
            return effects
        effects = updated
    return {start: None for start in starts}


def _effect_of(
    instructions: list[Instruction], effects: dict[int, Effect | None], start: int
) -> Effect | None:
    flow = _Flow(instructions, effects, start=start + 1, entry=Depth(0, 0), relative=True)
    flow.run()
    if flow.unknown:
        return None
    if flow.exit is None:
        return _NEVER_RETURNS  # so far no path reaches 'ret' (e.g. only the recursive one)
    return Effect(flow.needs, flow.exit)


class _Flow:
    """Propagate depth intervals through the control-flow graph until they stop changing.

    In `relative` mode (a function body) depths count from the depth at the call, may go negative
    (the function consumes its arguments), and the largest shortfall becomes the function's `needs`.
    """

    def __init__(
        self,
        instructions: list[Instruction],
        effects: dict[int, Effect | None],
        start: int,
        entry: Depth,
        relative: bool,
        stop: int | None = None,
    ) -> None:
        self.instructions = instructions
        self.effects = effects
        self.start = start
        self.entry = entry
        self.relative = relative
        self.stop = stop  # treat this index as the exit (to measure one loop body)
        self.before: dict[int, Depth] = {}
        self.visits: dict[int, int] = {}
        self.needs = 0.0
        self.exit: Depth | None = None
        self.unknown = False
        # Widen only where loops jump back to; everything else follows from those exactly.
        self.loop_heads = {ins.target + 1 for ins in instructions if ins.op is Op.END}

    def run(self) -> list[SargamError]:
        work = [(self.start, self.entry)]
        while work and not self.unknown:
            index, depth = work.pop()
            for successor, after in self._step(index, depth):
                work.append((successor, after))
        return [] if self.unknown else self._report()

    def _step(self, index: int, depth: Depth) -> list[tuple[int, Depth]]:
        """Merge `depth` into the state before `index`; if it changed, return the successors."""
        if index == self.stop:
            self.exit = depth if self.exit is None else self.exit.join(depth)
            return []
        if index >= len(self.instructions):
            return []
        old = self.before.get(index)
        new = depth if old is None else old.join(depth)
        if new == old:
            return []
        self.visits[index] = self.visits.get(index, 0) + 1
        if old is not None and index in self.loop_heads and self.visits[index] > WIDEN_AFTER:
            # A depth still falling or rising after several passes can go arbitrarily far. In the
            # main program it can never go below 0 (the VM stops first), so the floor is 0.
            floor = -INF if self.relative else 0
            low = floor if new.low < old.low else new.low
            new = Depth(low, INF if new.high > old.high else new.high)
            if self.relative and new.low == -INF:
                self.unknown = True  # a loop that keeps consuming arguments: give up quietly
                return []
        self.before[index] = new
        return self._successors(index, new)

    def _successors(self, index: int, depth: Depth) -> list[tuple[int, Depth]]:
        ins = self.instructions[index]
        needs, net = STACK_NEEDS[ins.op], Depth(NET[ins.op], NET[ins.op])
        if ins.op is Op.CALL:
            if ins.target not in self.effects:
                return []  # the function is not known to return yet (see _function_effects)
            effect = self.effects[ins.target]
            if effect is None:
                self.unknown = True
                return []
            needs, net = effect.needs, effect.net
        if self.relative:
            self.needs = max(self.needs, needs - depth.low)
            after = Depth(depth.low + net.low, depth.high + net.high)
        else:
            # Paths that would underflow stop here (the VM raises), so continue only with the rest.
            low = max(depth.low, needs)
            after = Depth(low + net.low, max(depth.high, needs) + net.high)
        if ins.op is Op.RET:
            self.exit = after if self.exit is None else self.exit.join(after)
            return []
        if ins.op is Op.FN:
            return [(ins.target + 1, after)]
        if ins.op is Op.LOOP:
            return [(index + 1, after), (ins.target + 1, after)]
        if ins.op is Op.END and not _never_repeats(self.instructions, index):
            return [(ins.target + 1, after), (index + 1, after)]
        return [(index + 1, after)]

    def _report(self) -> list[SargamError]:
        if self.relative:
            return []
        problems: list[SargamError] = []
        for index, depth in sorted(self.before.items()):
            ins = self.instructions[index]
            needs = STACK_NEEDS[ins.op]
            if ins.op is Op.CALL:
                effect = self.effects.get(ins.target)
                needs = effect.needs if effect else 0
            if needs == 0 or depth.low >= needs:
                pass
            elif depth.high < needs:
                problems.append(_underflow(StackError, ins, needs, depth, "always"))
            else:
                problems.append(_underflow(SargamWarning, ins, needs, depth, "may"))
            if ins.op is Op.LOOP and not _never_repeats(self.instructions, ins.target):
                problems.extend(self._loop_balance(index))
        return problems

    def _loop_balance(self, start: int) -> list[SargamError]:
        # A real loop's body should leave the stack as deep as it found it, or the stack grows (or
        # drains) with every pass. Measure the body alone, from just inside LOOP to its END.
        loop = self.instructions[start]
        body = _Flow(
            self.instructions, self.effects, start + 1, Depth(0, 0), True, stop=loop.target
        )
        body.run()
        if body.unknown or body.exit is None or not body.exit.exact or body.exit.low == 0:
            return []
        change = int(body.exit.low)
        return [
            _problem(
                SargamWarning,
                f"each pass through this loop leaves the stack {abs(change)} "
                f"{'deeper' if change > 0 else 'shallower'}",
                loop,
                "usually a missing 'pop' (or an extra one); a loop body should be stack-neutral",
            )
        ]


def _never_repeats(instructions: list[Instruction], end: int) -> bool:
    """An END right after `push 0` never jumps back; the `if` and `not` macros use this."""
    previous = instructions[end - 1] if end > 0 else None
    return previous is not None and previous.op is Op.PUSH and previous.operand == 0


def _underflow(
    kind: type[SargamError], ins: Instruction, needs: float, depth: Depth, how: str
) -> SargamError:
    if how == "may":
        have = f"as few as {int(depth.low)}" if depth.low > 0 else "nothing on some paths"
    else:
        have = "nothing" if depth.high <= 0 else f"at most {int(depth.high)}"
    message = f"'{ins.op.value}' needs {int(needs)} value(s) but the stack holds {have} here"
    hint = (
        "this phrase fails every time it is reached"
        if how == "always"
        else "on at least one path through the program the stack is too shallow here"
    )
    return _problem(kind, message, ins, hint)


def _problem(
    kind: type[SargamError], message: str, ins: Instruction, hint: str | None = None
) -> SargamError:
    phrase = ins.phrase
    return kind(message, line=phrase.line, col=phrase.col, length=phrase_width(phrase), hint=hint)
