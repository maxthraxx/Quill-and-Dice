"""Hacking: a setting's own rule ("Hacking: yes" in its world.md), for a net world or any cyber-punk style one.

It's the tool rule, like Thieves' Tools: to try at all you need a hacking kit, and you roll an Intelligence check,
adding your training bonus if you're trained with it (from your class or background, as the setting says, from
the Skilled feat, or from a Hacking Module upgrade). A small thing (a door, a camera) is one roll; a guarded
system takes several successes before three failures, and each failure raises the alarm a step. The GM names a
system's security once, and the game remembers it, so the same camera is always as hard.

In a fight a hack roll costs the turn's action, and a system broken into can change the fight, from a short list
the game knows: the lights go out, a door shuts, a turret or drone fights for you, an enemy's weapon jams.

Partners are code, so they can be upgraded: an upgrade file (a Hacking Module, a Skill Module) is installed for
good, into a few slots that grow with their level."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from . import naming, rules
from .events import Event, error, escape, info

if TYPE_CHECKING:
    from .dice import Dice
    from .state import GameState

KIT = "hacking kit"
TOOLS = (KIT,)  # tools a hero can be trained with (the ones the game knows the rules of)
# Security: its target number (DC) and the successes it takes to get in. Past Open, three failures lock you out.
LEVELS = {"open": (12, 1), "guarded": (15, 3), "secure": (18, 5), "fortress": (21, 7)}
FAILS = 3
ALARM = ("noticed", "guards coming", "locked out")
ALARM_GM = ("someone or something on the system has noticed: they're looking",
            "guards (people or programs) are on their way: send them, or start a fight",
            "locked out: this system can't be hacked again until tomorrow")
EFFECTS = {"lights out": "the lights go out: enemies that can't see in the dark are Blinded until the end of the "
                         "next round (your side knew it was coming)",
           "shut a door": "a door slams shut between you and one enemy: it's cut off, far away, and loses its "
                          "next turn",
           "take over": "a turret or drone in the room fights for you for 3 rounds",
           "jam": "one enemy's gun or program jams: no ranged or program attacks on its next turn"}
TURRET_TURNS = 3
MODULE = "hacking module"
SKILL_MODULE = "skill module"
UPGRADES = {MODULE: "Trains its partner with the hacking kit, for good",
            SKILL_MODULE: "Trains its partner in one skill, for good: a Skill Module (Stealth)"}


def on(state: GameState | None = None) -> bool:
    """Whether this world has hacking."""
    world = state.world if state is not None else naming.current() or {}
    return bool((world or {}).get("hacking"))


def upgrade_of(name: str) -> tuple[str, str] | None:
    """An upgrade file's kind and its skill (for a Skill Module), or None if it isn't one."""
    n = naming.real(name, "gear") if name else ""
    n = re.sub(r"\s+", " ", n.lower().strip())
    if n == MODULE:
        return MODULE, ""
    m = re.fullmatch(rf"{SKILL_MODULE}\s*\(([^)]+)\)", n)
    if m:
        skill = m.group(1).strip().replace("_", " ")
        return (SKILL_MODULE, skill) if skill in rules.SKILLS else None
    return None


def shown(upgrade: str) -> str:
    """An upgrade's name for the player: "Skill Module (Stealth)", in this world's names."""
    up = upgrade_of(upgrade)
    if not up:
        return rules.titled(upgrade)
    return rules.titled(up[0]) + (f" ({rules.titled(up[1])})" if up[1] else "")


def slots(ch) -> int:
    """A partner's upgrade slots: 2, then one more at levels 5, 11 and 17 (5 at most)."""
    return 2 + sum(ch.level >= n for n in (5, 11, 17))


def trained(state: GameState, ch) -> bool:
    """Trained with the hacking kit: the setting's classes and backgrounds, the Skilled feat, a Hacking Module."""
    hackers = (state.world or {}).get("hackers") or []
    return ch.cls in hackers or (ch.background or "") in hackers or KIT in ch.tools or MODULE in ch.upgrades


def has_kit(ch) -> bool:
    return bool(ch.find_item(KIT))


def bonus(state: GameState, ch) -> list[tuple[str, int]]:
    """A hack roll's bonus: Intelligence, the training bonus if trained, and what helps every check."""
    return ([("INT", ch.mod("INT"))] + ([("hacking kit", ch.prof)] if trained(state, ch) else [])
            + ch.item_parts("checks"))


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", naming.clean(name or "")).strip()


def system(state: GameState, name: str) -> dict | None:
    return state.systems.get(_key(name))


def describe(sys: dict) -> str:
    """A system's state in a few words: "Secure, 2/5 successes, alarm: noticed"."""
    dc, need = LEVELS[sys["level"]]
    if sys.get("locked"):
        return f"{sys['level'].title()} (DC {dc}): locked out until tomorrow"
    if sys.get("open"):
        return f"{sys['level'].title()} (DC {dc}): you're in"
    bits = [f"{sys['level'].title()} (DC {dc})"]
    if need > 1:
        bits.append(f"{sys['wins']}/{need} successes")
    if sys["fails"]:
        bits.append(f"alarm: {ALARM[sys['fails'] - 1]}")
    return ", ".join(bits)


def hack(state: GameState, dice: Dice, name: str, level: str = "", effect: str = "", target: str = "",
         sees_in_dark: list[str] | None = None) -> list[Event]:
    """One hack at a system (the acting hero's): a roll, unless they're in already. In a fight it costs the
    action, and effect says what the hack does to the fight once they're in."""
    from . import actions
    ch, enc = state.character, state.encounter
    if not on(state):
        return [error("There's no hacking in this world.")]
    name = (name or "").strip()[:60]
    if not name:
        return [error("Which system? Name it, like \"the door\" or \"the plant's network\".")]
    effect = (effect or "").strip().lower().replace("_", " ")
    effect = {"shut door": "shut a door", "take over turret": "take over", "turret": "take over",
              "drone": "take over", "jam weapon": "jam", "lights": "lights out"}.get(effect, effect)
    if effect and effect not in EFFECTS:
        raise ValueError(f"effect must be one of: {', '.join(EFFECTS)}")
    if effect and not enc:
        effect = ""  # (outside a fight, the GM tells what happens)
    foe = None
    if effect in ("shut a door", "jam"):
        from .combat import _named_foe
        foe = _named_foe(enc, target) if target else None
        if not foe:
            return [error(f"Which enemy? ({', '.join(e.name for e in enc.active_enemies())})")]
    if enc:
        if not enc.is_player_turn:
            return [error("It's not your turn.")]
        if enc.action_used:
            return [error("You've already used your action this turn: a hack takes one.")]
    if not has_kit(ch):
        return [error(f"{ch.name} needs a hacking kit to hack.")]
    key = _key(name)
    sys = state.systems.get(key)
    level = (level or "").strip().lower()
    if sys is None:
        if level not in LEVELS:
            raise ValueError(f"name {name}'s security the first time: one of {', '.join(LEVELS)} (the game "
                             "remembers it from then on)")
        sys = state.systems[key] = {"name": name, "level": level, "wins": 0, "fails": 0, "open": False, "locked": 0}
    events: list[Event] = []
    if level and level in LEVELS and level != sys["level"]:
        events.append(info(f"[dim]({escape(sys['name'])} is {sys['level'].title()}, as before.)[/dim]",
                           f"{sys['name']} keeps its security, {sys['level']} (named before): ignored {level}"))
    if sys["locked"] and sys["locked"] < state.day:  # (a new day: they can try again)
        sys.update(wins=0, fails=0, locked=0)
    if sys["locked"]:
        return [error(f"{sys['name']} has locked {ch.name} out: try again tomorrow.")]
    dc, need = LEVELS[sys["level"]]
    if enc:
        enc.action_used = True
    if sys["open"] and sys["level"] != "open":  # (they own it: no roll, just the action)
        events.append(info(f"💻 {escape(ch.name)} is already in {escape(sys['name'])}.",
                           f"{ch.name} is already in {sys['name']}: no roll needed"))
        return events + _effect(state, dice, effect, foe, sees_in_dark or [])
    parts = bonus(state, ch)
    adv = rules.combine(rules.condition_effect(ch.conditions, "check"), ch.armor_penalty("INT"))
    r, notes = actions.d20_test(state, dice, parts, adv, dc, bless=False, label=f"Hacking check: {sys['name']}",
                                stakes="If it fails, the system may notice." if need > 1 else "")
    rolled, ok = actions._resolve_d20(f"💻 Hacking check ({sys['name']})", r, dc, notes, 0)
    events += rolled
    if not enc:
        state.advance(1)  # (a minute a try)
        events += actions.expire_conditions(state)
    if ok:
        sys["wins"] += 1
        if sys["wins"] >= need:
            sys["open"] = sys["level"] != "open"  # (an open one is one roll each time)
            sys["wins"] = 0 if sys["level"] == "open" else sys["wins"]
            events.append(Event("info", f"[#9ece6a]💻 {escape(ch.name)} has control of {escape(sys['name'])}.[/]",
                                f"{ch.name} hacked {sys['name']} ({sys['level']}): in. Say what it does" + (
                                    "" if effect else " (the story's call)")))
            return events + _effect(state, dice, effect, foe, sees_in_dark or [])
        events.append(info(f"   [dim]{sys['wins']}/{need} successes. Keep going.[/dim]",
                           f"{sys['name']}: {sys['wins']}/{need} successes, not in yet"))
        return events
    if need == 1:
        return events + [info("   [dim]No luck this time.[/dim]", f"{ch.name} fails to hack {sys['name']}")]
    sys["fails"] += 1
    step = sys["fails"] - 1
    if sys["fails"] >= FAILS:
        sys["locked"], sys["wins"] = state.day, 0
    return events + [Event("info", f"[#f7768e]🚨 Alarm: {ALARM[step]}.[/] [dim]({sys['fails']}/{FAILS} failures)[/dim]",
                           f"{sys['name']} alarm, step {sys['fails']}/{FAILS}: {ALARM_GM[step]}")]


def _effect(state: GameState, dice: Dice, effect: str, foe, sees_in_dark: list[str]) -> list[Event]:
    """What a hack in a fight does, once in."""
    from . import combat
    enc = state.encounter
    if not effect or not enc:
        return []
    if effect == "lights out":
        from .data.monster_senses import sees_in_dark as dark_sight
        seers = {_key(n) for n in sees_in_dark}  # (the GM's word, for an enemy it made up)
        hit = [e for e in enc.active_enemies() if _key(e.name) not in seers and "blinded" not in e.conditions
               and not dark_sight(e.kind)]
        for e in hit:
            combat._add_condition(e, "blinded")
            e.flags["lights out"] = ["rounds", enc.round + 1]
        names = ", ".join(e.name for e in hit) or "nobody"
        seeing = [e.name for e in enc.active_enemies() if e not in hit and "blinded" not in e.conditions]
        still = f" [dim]({escape(', '.join(seeing))} can see in the dark.)[/dim]" if seeing else ""
        return [Event("combat", f"🌑 [b]The lights go out![/b] Blinded until the end of next round: {escape(names)}."
                                + still, f"Lights out (hacked): blinded until the end of round {enc.round + 1}: "
                                         f"{names}" + (f"; not {', '.join(seeing)} (they see in the dark)" if seeing
                                                       else ""))]
    if effect == "shut a door":
        foe.range = "far"
        foe.flags["shut out"] = ["hack", 0]
        return [Event("combat", f"🚪 [b]A door slams shut[/b] in front of {escape(foe.name)}: it's cut off, and loses "
                                "its next turn.", f"{foe.name} is shut out (hacked door): far, loses its next turn")]
    if effect == "jam":
        foe.flags["jammed"] = ["hack", 0]
        return [Event("combat", f"⚙ [b]{escape(foe.name)}'s weapon jams![/b] No shots or programs on its next turn.",
                      f"{foe.name} is jammed (hacked): no ranged or program attacks on its next turn")]
    ch = state.character
    n = len(enc.combatants) + 1
    turret = combat.make_monster("turret", "Hacked turret", f"hack-{n}", custom={
        "ac": 15, "hp": 5 * ch.level, "attack_bonus": 3 + ch.prof, "damage": f"2d6+{ch.prof}",
        "damage_type": "piercing", "ranged": True, "speed": 0, "attack_name": "Burst", "type": "construct"})
    turret.ally, turret.xp, turret.range = True, 0, "close"
    turret.flags["hacked"] = ["turns", TURRET_TURNS]
    enc.combatants.insert(enc.turn + 1, turret)  # (it acts right after the hacker)
    return [Event("combat", f"🤖 [b]The turret is yours![/b] It fights for you for {TURRET_TURNS} rounds.",
                  f"A hacked turret fights for the PC's side for {TURRET_TURNS} of its turns")]


def hacked_turn(state: GameState, dice: Dice, m) -> list[Event] | None:
    """An enemy's turn changed by a hack: shut out (it loses it). None when it takes its turn as usual."""
    if m.flags.pop("shut out", None) is not None:
        return [Event("combat", f"[dim]{m.name} is stuck behind the door.[/dim]",
                      f"{m.name} loses its turn (shut out by a hacked door)")]
    return None


def turret_done(enc, a) -> list[Event]:
    """After a hacked turret's turn: one fewer left, and switched off after the last."""
    mark = a.flags.get("hacked")
    if not mark:
        return []
    mark[1] -= 1
    if mark[1] > 0:
        return []
    a.status = "switched off"
    return [Event("combat", f"[dim]{a.name} switches off: the hack has worn off.[/dim]",
                  f"{a.name} switches off (its hacked rounds are up)")]


# ── Upgrades (partners) ─────────────────────────────────────────────────────

def install(state: GameState, name: str, remove: str = "") -> list[Event]:
    """Install an upgrade file into the partner (the one acting): it's used up, and trains them for good. When
    their slots are full, one must come out (remove names it, or the player picks): it's gone."""
    from .actions import choose
    ch = state.character
    if state.acting != "partner" or not state.the_partner:
        return [error("Only a partner can be upgraded: they're code. (In a game with one, flip to them first: F3.)")]
    up = upgrade_of(name)
    item = ch.find_item(name) if name else None
    if not up or not item:
        have = [i.name for i in ch.inventory if upgrade_of(i.name)]
        return [error(f"{ch.name} has no upgrade file called that." + (
            f" They have: {', '.join(shown(h) for h in have)}." if have else ""))]
    kind, skill = up
    label = MODULE if kind == MODULE else f"{SKILL_MODULE} ({skill})"
    if label in ch.upgrades:
        return [error(f"{ch.name} already has a {shown(label)}.")]
    if kind == MODULE and trained(state, ch):
        return [error(f"{ch.name} is already trained with the hacking kit.")]
    if kind == SKILL_MODULE and skill in ch.skill_profs:
        return [error(f"{ch.name} is already trained in {rules.titled(skill)}.")]
    events: list[Event] = []
    if len(ch.upgrades) >= slots(ch):
        out = next((u for u in ch.upgrades if remove and _key(u) == _key(naming.real(remove, "gear"))), None)
        if out is None:
            i = choose(f"💾 {ch.name}'s upgrade slots are full ({slots(ch)})",
                       "One has to come out to make room, and it's gone for good.",
                       [f"Remove {shown(u)}" for u in ch.upgrades] + ["Cancel"], default=len(ch.upgrades))
            if i >= len(ch.upgrades):
                return [info("[dim]Nothing installed.[/dim]", "The player kept their upgrades: nothing installed")]
            out = ch.upgrades[i]
        ch.upgrades.remove(out)
        events.append(info(f"[dim]{escape(shown(out))} removed, and gone.[/dim]",
                           f"{ch.name}'s {out} upgrade removed (gone)"))
    ch.remove_item(item.name, 1)
    ch.upgrades.append(label)
    what = "trained with the hacking kit" if kind == MODULE else f"trained in {rules.titled(skill)}"
    return events + [Event("info", f"💾 [b]{escape(shown(label))}[/b] installed: {escape(ch.name)} is {what} "
                                   f"now. [dim]({len(ch.upgrades)}/{slots(ch)} upgrade slots)[/dim]",
                           f"{ch.name} (the partner) installed {label}: {what} ({len(ch.upgrades)}/{slots(ch)} slots)")]


def gm_text(state: GameState) -> str:
    """The hacking rules, for the GM's setting block."""
    if not on(state):
        return ""
    hackers = (state.world or {}).get("hackers") or []
    effects = "; ".join(f"{k} ({v})" for k, v in EFFECTS.items())
    lines = [("Hacking is a rule here (the hack tool rolls it: never ask for a request_roll instead). It needs a "
             "hacking kit in hand. Name a system's security the first time, and the game keeps it: open (DC 12, "
             "one roll: a door, a camera, the lights, a turret's controls, a guard's gun), guarded (DC 15, 3 "
             "successes before 3 failures: a shop's or school's network), secure (DC 18, 5 before 3: a power "
             "plant, police), fortress (DC 21, 7 before 3: the city's core). Each failure past open raises the "
             "alarm: noticed, guards coming, locked out until tomorrow; play each step. Outside a fight, tell what "
             "a hack does; in one, it costs the action, a hack there is nearly always of an open thing (one roll), "
             f"and effect is one of: {effects}. Take over only if there is a turret or drone in the scene."),
             "Trained with the kit: " + (", ".join(rules.titled(h) for h in hackers) if hackers else "no class or "
                                         "background") + ", plus anyone with the Skilled feat's pick or a Hacking "
             "Module. Untrained heroes can still try, with no training bonus."]
    if state.the_partner:
        lines.append("The partner usually does the hacking (for_partner true outside fights). Partners can be "
                     "upgraded: upgrade files (Hacking Module; Skill Module (a skill), like Skill Module "
                     "(Stealth)) are items, found or bought, that the partner installs for good "
                     "(install_upgrade), in a few slots (2, more at levels 5, 11, 17).")
    systems = [f"{s['name']}: {describe(s)}" for s in state.systems.values()]
    if systems:
        lines.append("Systems so far: " + "; ".join(systems) + ".")
    return "\n".join(lines)
