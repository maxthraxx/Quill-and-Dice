"""A partner's upgrades. Partners are code, so they can be upgraded: an upgrade file (an item, found or bought) is
installed for good, into a few slots that grow with their level (2, then one more at levels 5, 11 and 17). A full
set of slots means one comes out, and it's gone.

Each is worth about a feat, and most are one: a Toughness Module is the Tough feat, a Reflex Module is Alert, and
so on, so they play exactly as those do (Character.all_feats has them)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from . import naming, rules
from .data import origins as O
from .events import Event, error, escape, info

if TYPE_CHECKING:
    from .state import GameState

HACKING = "hacking module"
SKILL = "skill module"
PROGRAM = "program module"
TOUGHNESS = "toughness module"
REFLEX = "reflex module"
FIREWALL = "firewall module"
TARGETING = "targeting module"
FOCUS = "focus module"
NIGHT_VISION = "night-vision module"
NIGHT_VISION_FEET = 60

# kind -> (the feat it is, if it's one; what it does, for the GM and the item's description)
KINDS = {
    HACKING: (None, "trains them with the hacking kit (in a world with hacking)"),
    SKILL: (None, "trains them in one skill, named on it: a Skill Module (Stealth)"),
    PROGRAM: ("magic initiate", ("two cantrips and a 1st-level spell, that spell free once a day (the Magic "
                                 "Initiate feat): a Program Module (Wizard) or a Program Module (Cleric)")),
    TOUGHNESS: ("tough", "+2 max HP for every level (the Tough feat)"),
    REFLEX: ("alert", "adds their proficiency bonus to initiative (the Alert feat)"),
    FIREWALL: ("resilient", "trained in one kind of saving throw, named on it: a Firewall Module (CON)"),
    TARGETING: ("archery", "+2 to hit with ranged attacks (the Archery fighting style)"),
    FOCUS: ("war caster", "advantage on the saves to keep a spell going when hit (as the War Caster feat)"),
    NIGHT_VISION: (None, f"sees in the dark, {NIGHT_VISION_FEET} feet (darkvision)"),
}
_NAMED = {SKILL: "a skill", PROGRAM: "wizard or cleric", FIREWALL: "an ability"}  # (the ones with a part in brackets)


def _real(name: str) -> str:
    """The D&D name of an upgrade file, from this world's name for it ("Skill Chip (Stealth)" too)."""
    n = re.sub(r"\s+", " ", str(name or "").lower().strip())
    base, _, rest = n.partition(" (")
    whole = naming.real(n, "gear")
    if whole != n:
        return whole
    return naming.real(base, "gear") + (f" ({rest}" if rest else "")


def upgrade_of(name: str) -> tuple[str, str] | None:
    """An upgrade file's kind, and what's named in its brackets (a skill, a spell list, an ability), or None."""
    n = _real(name).replace("night vision module", NIGHT_VISION)
    if n in KINDS and n not in _NAMED:
        return n, ""
    m = re.fullmatch(r"(skill module|program module|firewall module)\s*\(([^)]+)\)", n)
    if not m:
        return None
    kind, what = m.group(1), m.group(2).strip().replace("_", " ")
    if kind == SKILL:
        return (kind, what) if what in rules.SKILLS else None
    if kind == PROGRAM:
        return (kind, what) if what in O.MAGIC_INITIATE else None
    try:
        stat = rules.resolve_stat(what)
    except ValueError:
        return None
    return (kind, stat[1].lower()) if stat[0] == "ability" else None


def label(kind: str, what: str = "") -> str:
    """How an installed upgrade is kept: "toughness module", "skill module (stealth)", "firewall module (con)"."""
    return f"{kind} ({what})" if what else kind


def shown(upgrade: str) -> str:
    """An upgrade's name for the player: "Skill Module (Stealth)", "Firewall Module (CON)", in this world's names."""
    up = upgrade_of(upgrade)
    if not up:
        return rules.titled(upgrade)
    kind, what = up
    return rules.titled(kind) + (f" ({what.upper() if kind == FIREWALL else rules.titled(what)})" if what else "")


def slots(ch) -> int:
    """A partner's upgrade slots: 2, then one more at levels 5, 11 and 17 (5 at most)."""
    return 2 + sum(ch.level >= n for n in (5, 11, 17))


def feats_of(upgrades: list[str]) -> list[str]:
    """The feats these installed upgrades are ("tough", "magic initiate (wizard)")."""
    out = []
    for u in upgrades:
        up = upgrade_of(u)
        feat = KINDS[up[0]][0] if up else None
        if feat:
            out.append(f"{feat} ({up[1]})" if up[0] == PROGRAM else feat)
    return out


def _refused(state: GameState, ch, kind: str, what: str) -> str:
    """Why this can't go in (they have it already, one way or another), or ""."""
    from . import hacking
    name = ch.name
    if kind == HACKING:
        if not hacking.on(state):
            return "There's no hacking in this world: a Hacking Module would do nothing here."
        return f"{name} is already trained with the hacking kit." if hacking.trained(state, ch) else ""
    if kind == SKILL:
        return f"{name} is already trained in {rules.titled(what)}." if what in ch.trained_skills else ""
    if kind == PROGRAM:
        return (f"{name} already has a set of Magic Initiate spells: one is all anyone gets."
                if any(f.startswith("magic initiate") for f in ch.all_feats) else "")
    if kind == FIREWALL:
        return (f"{name} is already trained in {rules.ABILITY_NAMES[what.upper()]} saving throws."
                if what.upper() in ch.save_profs else "")
    if kind == NIGHT_VISION:
        return f"{name} already sees in the dark." if ch.darkvision >= NIGHT_VISION_FEET else ""
    feat = KINDS[kind][0]
    return f"{name} already has {rules.titled(feat)}, which this would give them." if ch.has_feat(feat) else ""


def _apply(ch, upgrade: str, on: bool) -> None:
    """What an upgrade changes on the sheet itself when it goes in (on) or comes out."""
    kind, what = upgrade_of(upgrade) or ("", "")
    if kind == TOUGHNESS:
        more = 2 * ch.level * (1 if on else -1)
        ch.hp_max = max(1, ch.hp_max + more)
        ch.hp = max(0, min(ch.hp_max, ch.hp + more)) if on else min(ch.hp, ch.hp_max)
    elif kind == FIREWALL:
        from .data import classes as C
        ab = what.upper()
        if on and ab not in ch.save_profs:
            ch.save_profs.append(ab)
        elif not on and ab in ch.save_profs and ab not in C.CLASSES[ch.cls]["saves"]:
            ch.save_profs.remove(ab)
    elif kind == PROGRAM:
        grant = O.MAGIC_INITIATE[what]
        if on:
            added = [s for s in grant["cantrips"] + [grant["spell"]] if s not in ch.spells]
            ch.spells += added
            ch.choices[upgrade] = ",".join(added)  # (taken out again with it: not ones they knew already)
        else:
            for s in str(ch.choices.pop(upgrade, "")).split(","):
                if s in ch.spells:
                    ch.spells.remove(s)


def _does(ch, kind: str, what: str) -> str:
    """What it's done, for the line saying it's in: "has 6 more max HP (2 for every level)"."""
    if kind == HACKING:
        return "is trained with the hacking kit now"
    if kind == SKILL:
        return f"is trained in {rules.titled(what)} now"
    if kind == PROGRAM:
        grant = O.MAGIC_INITIATE[what]
        spells = [rules.titled(s) for s in grant["cantrips"] + [grant["spell"]]]
        return (f"knows {', '.join(spells[:-1])} and {spells[-1]} now ({spells[-1]} is free once a day, back after "
                "a long rest)")
    if kind == TOUGHNESS:
        return f"has {2 * ch.level} more max HP (2 for every level)"
    if kind == REFLEX:
        return "adds their proficiency bonus to initiative now (they act sooner in fights)"
    if kind == FIREWALL:
        return f"is trained in {rules.ABILITY_NAMES[what.upper()]} saving throws now"
    if kind == TARGETING:
        return "gets +2 to hit with ranged attacks now"
    if kind == FOCUS:
        return "has advantage on the saves to keep a spell going when they're hit"
    return f"sees in the dark now ({NIGHT_VISION_FEET} feet)"


def install(state: GameState, name: str, remove: str = "") -> list[Event]:
    """Install an upgrade file into the partner (the one acting): it's used up, and stays in for good. When their
    slots are full, one must come out (remove names it, or the player picks): it's gone."""
    from .actions import choose
    ch = state.character
    if state.acting != "partner" or not state.the_partner:
        return [error("Only a partner can be upgraded: they're code. (In a game with one, flip to them first: F3.)")]
    up = upgrade_of(name)
    bags = [ch] + ([state.hero] if state.hero is not ch else [])  # (the hero carries it, and plugs it into the
    holder, item = None, None  # handheld the partner lives in: from either bag)
    for who in bags:
        item = who.find_item(name) if name else None
        if not item and up:  # (the item is kept under its D&D name)
            item = who.find_item(label(*up)) or who.find_item(_real(name))
        if item:
            holder = who
            break
    if not up or not item or holder is None:
        have = sorted({i.name for who in bags for i in who.inventory if upgrade_of(i.name)})
        said = (f"Neither {' nor '.join(w.name for w in bags)} has an upgrade file called that." if len(bags) > 1
                else f"{ch.name} has no upgrade file called that.")
        return [error(said + (f" There's: {', '.join(shown(h) for h in have)}." if have else ""))]
    kind, what = up
    new = label(kind, what)
    if new in ch.upgrades:
        return [error(f"{ch.name} already has a {shown(new)}.")]
    refused = _refused(state, ch, kind, what)
    if refused:
        return [error(refused)]
    events: list[Event] = []
    if len(ch.upgrades) >= slots(ch):
        out = next((u for u in ch.upgrades if remove and upgrade_of(remove) and u == label(*upgrade_of(remove))), None)
        if out is None:
            i = choose(f"💾 {ch.name}'s upgrade slots are full ({slots(ch)})",
                       "One has to come out to make room, and it's gone for good.",
                       [f"Remove {shown(u)}" for u in ch.upgrades] + ["Cancel"], default=len(ch.upgrades))
            if i >= len(ch.upgrades):
                return [info("[dim]Nothing installed.[/dim]", "The player kept their upgrades: nothing installed")]
            out = ch.upgrades[i]
        ch.upgrades.remove(out)
        _apply(ch, out, on=False)
        events.append(info(f"[dim]{escape(shown(out))} removed, and gone.[/dim]",
                           f"{ch.name}'s {out} upgrade removed (gone)"))
    holder.remove_item(item.name, 1)
    ch.upgrades.append(new)
    _apply(ch, new, on=True)
    does = _does(ch, kind, what)
    return events + [Event("info", f"💾 [b]{escape(shown(new))}[/b] installed: {escape(ch.name)} {does}. "
                                   f"[dim]({len(ch.upgrades)}/{slots(ch)} upgrade slots)[/dim]",
                           f"{ch.name} (the partner) installed {new}: {does} ({len(ch.upgrades)}/{slots(ch)} slots)")]


def gm_text(state: GameState) -> str:
    """The upgrade rules, for the GM's setting block (in a game with a partner)."""
    if not state.the_partner:
        return ""
    from . import hacking
    kinds = [k for k in KINDS if k != HACKING or hacking.on(state)]
    files = "; ".join(f"{rules.titled(k)}: {KINDS[k][1]}" for k in kinds)
    return ("The partner is code, so they can be upgraded: upgrade files are items, found, bought or earned (rare "
            "rewards, about as valuable as an uncommon magic item), that the partner installs for good "
            f"(install_upgrade), in a few slots (2, more at levels 5, 11, 17; a full set means one comes out, gone). "
            f"The files: {files}.")
