"""The GM's hidden notebook: secrets it has decided, so a mystery it makes up stays the same all game.

In a random adventure nothing else holds what the GM has in mind (who's really behind it, a hidden motive, where
the thing really is): its story is shown to the player, the quest diary holds only what they've found, and the
recap only what happened. So the GM writes a secret down with its secret tool as soon as it decides one. The game
saves it with the hero and sends it to the GM in <state> every turn, and never shows it to the player: the tool's
results and refusals carry none of it to the screen. A secret stays as written (a detail can be added, never
swapped), and is marked revealed once the player finds it out. A written story's own mysteries are kept by its
story tool instead (stories.gm_action)."""

from __future__ import annotations

from .events import Event, info
from .state import GameState

OPEN_MAX = 10  # secrets not yet found out, at most (the notebook is in every turn's state: it stays short)
REVEALED_KEPT = 5  # found-out ones kept after that, newest last (older ones are in the story itself by then)
NAME_MAX = 80
ANSWER_MAX = 500  # letters (the GM is told; a longer one ends at its last full sentence, and the GM is told so)
DETAIL_MAX = 200
TOTAL_MAX = ANSWER_MAX + 2 * (DETAIL_MAX + 1)  # an answer with two full details, each after a space


def _plain(text) -> str:
    return " ".join(str(text or "").split())


def _fit(text: str, most: int) -> tuple[str, bool]:
    """The text, cut to at most this many letters at its last full sentence (or word) if it's longer, and
    whether it was cut."""
    if len(text) <= most:
        return text, False
    part = text[:most + 1]
    end = max(part.rfind(". "), part.rfind("! "), part.rfind("? "))
    return (part[:end + 1] if end >= most // 2 else part[:part.rfind(" ")] if " " in part else text[:most]), True


def _cut(text: str, cut: bool, then: str = "add what's missing with action add, in a sentence") -> str:
    """What the GM is told when its words were too long."""
    return f" It was too long, so it ends at \"...{text[-40:].strip()}\": {then}." if cut else ""


def _key(name: str) -> str:
    name = _plain(name).lower().strip(" .:;!?\"'")
    return name.removeprefix("the ")


def find(state: GameState, name: str) -> dict | None:
    """The secret in the notebook with this name (any case, with or without "the"), or None."""
    key = _key(name)
    return next((s for s in state.secrets if _key(s["name"]) == key), None)


def gm_action(state: GameState, a: dict) -> list[Event]:
    """The GM's secret tool: keep a new secret, add a detail to one, or mark one revealed. Nothing it says
    reaches the player's screen, refusals included: the GM sees its notebook in <state>."""
    action, name = a.get("action"), _plain(a.get("name"))[:NAME_MAX]
    if not name:
        raise ValueError("give the secret a short name (like \"who took the lens\")")
    mine = find(state, name)
    if action == "keep":
        answer, cut = _fit(_plain(a.get("answer")), ANSWER_MAX)
        if not answer:
            raise ValueError("give the secret's answer: what's really true, in a sentence or two")
        if mine:
            raise ValueError("a secret with that name is in your notebook already, and it stays as written: "
                             "use action add for a new detail, or give a new secret its own name")
        if sum(not s["revealed"] for s in state.secrets) >= OPEN_MAX:
            raise ValueError(f"your notebook has {OPEN_MAX} secrets the player hasn't found yet: mark one revealed "
                             "(found out, or no longer part of the story) before keeping another")
        state.secrets.append({"name": name, "answer": answer, "revealed": False})
        return [info("", f"Kept in your notebook: {name}. It's true from now on: let your clues point to it."
                         + _cut(answer, cut))]
    if not mine:
        raise ValueError("nothing in your notebook has that name: use one as it's written in YOUR NOTEBOOK in "
                         "<state>, or keep a new secret with action keep")
    if action == "add":
        detail, cut = _fit(_plain(a.get("answer")), DETAIL_MAX)
        if not detail:
            raise ValueError("give the detail to add, in the answer")
        if len(mine["answer"]) + len(detail) + 1 > TOTAL_MAX:
            raise ValueError("that secret is as long as it can be: keep the rest in the story itself")
        mine["answer"] = mine["answer"].rstrip() + " " + detail
        return [info("", f"Added to your secret {mine['name']}. The rest of it stays as written."
                         + _cut(detail, cut, "the rest belongs in the story itself"))]
    if action == "revealed":
        if mine["revealed"]:
            return [info("", f"{mine['name']} is marked as found out already.")]
        mine["revealed"] = True
        state.secrets.remove(mine)  # (the found-out ones go after the rest, newest last; the oldest drop off)
        state.secrets.append(mine)
        found = [s for s in state.secrets if s["revealed"]]
        for old in found[:-REVEALED_KEPT]:
            state.secrets.remove(old)
        return [info("", f"{mine['name']} is marked as found out. It's still true: keep to it.")]
    raise ValueError("action is keep, add or revealed")


def gm_text(state: GameState) -> str:
    """The notebook as one line of the GM's <state>, or "" when it's empty."""
    if not state.secrets:
        return ""
    return ("YOUR NOTEBOOK (your secrets: the player never sees this. Keep them true, and let your clues point to "
            "them): " + "; ".join(f"{s['name']}: {s['answer']}" + (" (found out)" if s["revealed"] else "")
                                  for s in state.secrets))
