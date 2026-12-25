"""The names the game shows, in the world (setting) being played: "Ranger = Hunter" shows Hunter, and the rules
underneath stay the D&D ones. Everything is stored under its D&D name; this turns a name into the world's one on
the way out (rules.titled, a monster's name) and a world's name back into the D&D one on the way in (what the GM
or the player types: "fog wolf" finds the wolf). Empty, as in Fantasy, it changes nothing.

No imports from the rest of the game, so the data modules can use it."""

from __future__ import annotations

import re

_SHOWN: dict[str, str] = {}  # D&D name (lower case) -> the world's name, as its author wrote it
_REAL: dict[str, dict[str, str]] = {}  # kind -> the world's name (lower case) -> D&D name
_GONE: dict[str, set[str]] = {}  # kind -> D&D names not in this world
_MONEY: dict[str, str] = {}  # "gp" / "sp" / "cp" -> the world's name for it
KINDS = ("class", "species", "background", "gear", "spell", "monster")


def clean(text: str) -> str:
    return " ".join(str(text).lower().replace("_", " ").replace("’", "'").split())


def use(world: dict | None) -> None:
    """Play in this world (a GameState.world dict), or in plain Fantasy for {} / None."""
    _SHOWN.clear()
    _REAL.clear()
    _GONE.clear()
    _MONEY.clear()
    for r in (world or {}).get("renames", []):
        _SHOWN[r["old"]] = r["new"]
        _REAL.setdefault(r["kind"], {})[clean(r["new"])] = r["old"]
        for extra in r.get("also", []):  # ("leather armor" as well as "leather"; "wood elf" for "elf (wood elf)")
            _SHOWN.setdefault(extra, r["new"])
    for kind, names in (world or {}).get("removed", {}).items():
        _GONE[kind] = set(names)
    _MONEY.update((world or {}).get("money", {}))


def active() -> bool:
    return bool(_SHOWN or _GONE or _MONEY)


def shown(name: str) -> str:
    """The world's name for this D&D name ("Chill Touch" -> "Grave Chill", "Dagger +1" -> "Hunting knife +1"),
    or the name as it is."""
    if not _SHOWN:
        return name
    low = clean(name)
    if low in _SHOWN:
        return _SHOWN[low]
    m = re.fullmatch(r"(.+?)(\s*\+\d)", low)
    if m and m.group(1) in _SHOWN:
        return _SHOWN[m.group(1)] + m.group(2)
    return name


def real(name: str, kind: str) -> str:
    """The D&D name a world's name stands for ("fog wolf" -> "wolf"), cleaned up, or the name cleaned up."""
    low = clean(name)
    names = _REAL.get(kind)
    if not names:
        return low
    if low in names:
        return names[low]
    m = re.fullmatch(r"(.+?)(\s*\+\d)", low)
    if m and m.group(1) in names:
        return names[m.group(1)] + m.group(2)
    return low


def gone(kind: str, name: str) -> bool:
    """Whether this D&D name is "Not in this world"."""
    return clean(name) in _GONE.get(kind, ())


def money(text: str) -> str:
    """Coins in the world's own names: "20 gp" -> "20 Crowns" ("1 Crown" for one, if the name ends in s)."""
    if not _MONEY:
        return text

    def swap(m: re.Match) -> str:
        new = _MONEY.get(m.group(2).lower())
        if not new:
            return m.group(0)
        if m.group(1).replace(",", "") == "1" and new.endswith("s") and not new.endswith("ss"):
            new = new[:-3] + "y" if new.endswith("ies") else new[:-1]  # ("1 Penny", "1 Crown")
        return f"{m.group(1)} {new}"

    return re.sub(r"(\d[\d,]*)\s?(gp|sp|cp|GP|SP|CP)\b", swap, text)
