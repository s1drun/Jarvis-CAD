"""What a tool did, said by the tool itself: a reply that changed something is a `Changed`.

`Changed` is a `str`, so every caller and test that compares replies keeps working, and `registry.run_tool` hands
the model a plain `str` of the same bytes. Joining strings drops the subclass without a word, so code that builds
a reply from a marked sentence carries the mark on with `same_mark` (or wraps the joined text in `Changed`).

A second fact rides on the mark: `partial`, a change that didn't all get done (a batch that stopped on a failed
step after an earlier one built something, a build whose save then failed). The brain says "Some of that is done"
rather than "That's done" when it keeps such a turn."""

from __future__ import annotations

from dataclasses import dataclass


class Changed(str):
    """A tool reply that says it changed something (set a timer, opened a program, built a feature); `partial`: only
    some of what was asked got done. The text is the same either way."""

    partial: bool = False

    def __new__(cls, text: object = "", partial: bool = False) -> "Changed":
        self = super().__new__(cls, text)
        if partial:
            self.partial = True
        return self


@dataclass(frozen=True)
class ToolOutcome:
    content: str | list  # what the model gets: a plain str, or the content blocks of a picture
    changed: bool  # the tool changed something (the brain keeps such a turn when a later model call fails)
    partial: bool = False  # ... but not all of what was asked (the kept turn then says "Some of that is done")


def same_mark(source: str, text: str, partial: bool = False) -> str:
    """`text` marked as `source` is: a `Changed` if `source` is one (partial if `source` is, or `partial`), else a
    plain `str`."""
    if isinstance(source, Changed):
        return Changed(text, partial=partial or source.partial)
    return str(text)


def steps_mark(said: list[str], text: str, stopped: bool = False) -> str:
    """The reply of a batch of steps (cad_build, cad_assembly), `text`, built from the sentences `said` of the
    steps that worked: a `Changed` if any of them changed something (a first step that only looked, like a
    plane at 0 or a clash check, doesn't hide what the later ones built). Partial if the batch `stopped` on a
    failed step after that, or a step was partial itself."""
    marks = [s for s in said if isinstance(s, Changed)]
    if not marks:
        return str(text)
    return Changed(text, partial=stopped or any(s.partial for s in marks))
