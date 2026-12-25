"""Hacking: a setting's own rule ("Hacking: yes" in its world.md), for a net world or any cyber-punk style one.

It's the tool rule, like Thieves' Tools: to try at all you need a hacking kit, and you roll an Intelligence check,
adding your training bonus if you're trained with it (from your class or background, as the setting says, from
the Skilled feat, or from a Hacking Module upgrade). A small thing (a door, a camera) is one roll; a guarded
system takes several successes before three failures, and each failure raises the alarm a step. The GM names a
system's security once, and the game remembers it, so the same camera is always as hard.

In a fight a hack roll costs the turn's action, and a system broken into can change the fight, from a short list
the game knows: the lights go out, a door shuts, a turret or drone fights for you, an enemy's weapon jams.

A partner can learn it from a Hacking Module (see upgrades.py)."""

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
           "shut a door": "a door slams shut (or a car swerves into the way) between you and one enemy: it's cut "
                          "off, far away, and loses its next turn",
           "take over": "a turret or drone in the room fights for you for 3 rounds",
           "jam": "one enemy's gun or program jams: no ranged or program attacks on its next turn",
           "ram": "a car in the scene drives into one enemy: a Dexterity save against the hacker's DC (8 + INT + "
                  "their training bonus), 2d10 bludgeoning and knocked prone if it fails, half if it succeeds",
           "crash": "one enemy program (an AI, a virus, someone's partner) crashes: it loses its next turn",
           "scramble": "one enemy program is scrambled: on its next turn it attacks one of its own side",
           "cameras": "the camera system: whoever's backing up can see the fight again (in a fight that started "
                      "with no cameras: shielding and help are back)",
           "ride": "the partner, backing up, goes into a machine in the scene (target: drone, robot or heavy "
                   "machine) and fights through it from their next turn; it's open security (one roll, DC 12), "
                   "and only the machine gets hurt"}
# What a hack can do outside a fight that the game itself plays (any other, the GM tells).
OUTSIDE = {"cash out": "empties a cash machine (an ATM): at least guarded, once each, the money rolled by the app "
                       "(2d6 x 10 gp, for the hero). It's theft: the bank and the police may come looking"}
CASH = "2d6"  # x 10 gp, from a cash machine
PROGRAM = "program"  # (an enemy's trait: code, so a hack can crash or scramble it)
TURRET_TURNS = 3


def on(state: GameState | None = None) -> bool:
    """Whether this world has hacking."""
    world = state.world if state is not None else naming.current() or {}
    return bool((world or {}).get("hacking"))


def trained(state: GameState, ch) -> bool:
    """Trained with the hacking kit: the setting's classes and backgrounds, the Skilled feat, a Hacking Module."""
    hackers = (state.world or {}).get("hackers") or []
    return ch.cls in hackers or (ch.background or "") in hackers or KIT in ch.tools or "hacking module" in ch.upgrades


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
        return f"{sys['level'].title()} (DC {dc}): you're in" + (", emptied" if sys.get("cashed") else "")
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
              "drone": "take over", "jam weapon": "jam", "lights": "lights out", "car": "ram",
              "atm": "cash out", "cash": "cash out", "body": "ride", "borrow": "ride", "possess": "ride",
              "ride machine": "ride", "borrow a body": "ride", "camera": "cameras", "camera system": "cameras",
              "cameras on": "cameras"}.get(effect, effect)
    if effect and effect not in EFFECTS and effect not in OUTSIDE:
        raise ValueError(f"effect must be one of: {', '.join([*EFFECTS, *OUTSIDE])}")
    if effect in EFFECTS and not enc:
        effect = ""  # (outside a fight, the GM tells what happens)
    if effect in OUTSIDE and enc:
        return [error("Emptying a cash machine takes longer than a turn: after the fight.")]
    foe = None
    if effect in ("shut a door", "jam", "ram", "crash", "scramble"):
        from .combat import _named_foe
        foe = _named_foe(enc, target) if target else None
        if not foe:
            return [error(f"Which enemy? ({', '.join(e.name for e in enc.active_enemies())})")]
        if effect in ("crash", "scramble") and PROGRAM not in foe.traits:
            return [error(f"{foe.name} isn't a program: only code (an AI, a virus, someone's partner) can be "
                          f"{'crashed' if effect == 'crash' else 'scrambled'}.")]
    if effect == "ride":
        from . import backup
        if state.acting != "partner":
            return [error(f"Only {state.the_partner.name if state.the_partner else 'a partner'} can go into a "
                          "machine: they're code.")]
        if not backup.backing(ch) or backup.body(state):
            return [error(f"{ch.name} can only go into a machine while backing up" + (
                " (they're in one already: eject first)." if backup.body(state) else "."))]
        foe = backup.body_kind(target)
        if not foe:
            return [error("Which kind of machine? A drone, a robot, or a heavy machine (a loader, a forklift).")]
        level = "open"  # (a machine to ride: always one roll, DC 12)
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
        if effect == "cash out" and level == "open":
            raise ValueError("a cash machine is never open: name its security guarded, secure or fortress")
        sys = state.systems[key] = {"name": name, "level": level, "wins": 0, "fails": 0, "open": False, "locked": 0,
                                    "cashed": False}
    if effect == "cash out" and sys["level"] == "open":
        return [error(f"{sys['name']} is open security: a cash machine never is, so there's no money in it.")]
    if effect == "cash out" and sys.get("cashed"):
        return [error(f"{sys['name']} has been emptied already.")]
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
        return events + _effect(state, dice, effect, foe, sees_in_dark or [], sys)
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
                                    "" if effect else " (the story's call; a cash machine's money comes only from "
                                                      "hack again with effect cash_out, never change_inventory)")))
            return events + _effect(state, dice, effect, foe, sees_in_dark or [], sys)
        events.append(info(f"   [dim]{sys['wins']}/{need} successes. Keep going.[/dim]",
                           f"{sys['name']}: {sys['wins']}/{need} successes, not in yet"))
        return events
    if need == 1:
        return events + [info("   [dim]No luck this time.[/dim]", f"{ch.name} fails to hack {sys['name']} (open "
                                                              "security: no alarm, nothing locks; they can try "
                                                              "again" + (" on their next turn)" if enc else ")"))]
    sys["fails"] += 1
    step = sys["fails"] - 1
    if sys["fails"] >= FAILS:
        sys["locked"], sys["wins"] = state.day, 0
    return events + [Event("info", f"[#f7768e]🚨 Alarm: {ALARM[step]}.[/] [dim]({sys['fails']}/{FAILS} failures)[/dim]",
                           f"{sys['name']} alarm, step {sys['fails']}/{FAILS}: {ALARM_GM[step]}")]


def _effect(state: GameState, dice: Dice, effect: str, foe, sees_in_dark: list[str], sys: dict | None = None) \
        -> list[Event]:
    """What a hack in a fight does (or a cash machine, after one), once in."""
    from . import combat
    enc = state.encounter
    if effect == "cash out" and sys:
        return _cash(state, dice, sys)
    if not effect or not enc:
        return []
    if effect == "ride":  # (foe: the kind of machine)
        from . import backup
        return backup.ride(state, foe)
    if effect == "cameras":
        from . import backup
        return backup.cameras_back(state, "The cameras are yours!") or [
            Event("combat", "📷 The cameras are yours.", "Cameras hacked (they could be seen already)")]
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
    if effect == "ram":
        return _ram(state, dice, foe)
    if effect == "crash":
        foe.flags["crashed"] = ["hack", 0]
        return [Event("combat", f"💥 [b]{escape(foe.name)} crashes![/b] It loses its next turn.",
                      f"{foe.name} crashed (hacked program): it loses its next turn")]
    if effect == "scramble":
        foe.flags["scrambled"] = ["hack", 0]
        return [Event("combat", f"🌀 [b]{escape(foe.name)}'s code scrambles![/b] On its next turn it turns on its "
                                "own side.", f"{foe.name} scrambled (hacked program): on its next turn it attacks "
                                             "one of its own side")]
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


def _ram(state: GameState, dice: Dice, foe) -> list[Event]:
    """A hacked car drives into one enemy: a DEX save against the hacker's DC, 2d10 and prone, or half."""
    from . import combat
    ch = state.character
    dc = 8 + ch.mod("INT") + (ch.prof if trained(state, ch) else 0)
    events = [Event("combat", f"🚗 [b]A car lurches forward[/b] and rams {escape(foe.name)}!",
                    f"A hacked car rams {foe.name} (DEX save DC {dc})")]
    ev, ok = combat._monster_save(dice, foe, "DEX", dc)
    r = dice.roll("2d10")
    events += [ev, Event("roll", f"   💥 {r.detail()}" + (" [dim](half: it dived aside)[/dim]" if ok else ""))]
    events += combat.damage_monster(state, dice, foe, r.total // 2 if ok else r.total, "bludgeoning")
    if not ok and foe.active and "prone" not in foe.conditions:
        combat._add_condition(foe, "prone")
        events.append(Event("combat", f"   {escape(foe.name)} is knocked flat.", f"{foe.name} is knocked prone"))
    return events


def _cash(state: GameState, dice: Dice, sys: dict) -> list[Event]:
    """A cash machine hacked open: the money (rolled, never the GM's guess), for the hero, once."""
    r = dice.roll(CASH)
    gp = r.total * 10
    sys["cashed"] = True
    hero = state.hero
    hero.copper += gp * 100
    got = naming.money(f"{gp} gp")
    return [Event("info", f"💰 [b]{escape(sys['name'])} pays out[/b] · {r.detail()} × 10: {escape(got)}, for "
                          f"{escape(hero.name)}.", f"{sys['name']} emptied: {gp} gp to {hero.name}. It's theft: "
                                                   "the bank and police may come looking (your call when)")]


def hacked_turn(state: GameState, dice: Dice, m) -> list[Event] | None:
    """An enemy's turn changed by a hack: shut out or crashed (it loses it), scrambled (it attacks its own side).
    None when it takes its turn as usual."""
    if m.flags.pop("shut out", None) is not None:
        return [Event("combat", f"[dim]{m.name} is stuck behind the door.[/dim]",
                      f"{m.name} loses its turn (shut out by a hacked door)")]
    if m.flags.pop("crashed", None) is not None:
        return [Event("combat", f"[dim]{m.name} is still rebooting.[/dim]",
                      f"{m.name} loses its turn (crashed by a hack)")]
    if m.flags.pop("scrambled", None) is not None:
        return _scrambled(state, dice, m)
    return None


def _scrambled(state: GameState, dice: Dice, m) -> list[Event]:
    """A scrambled program's turn: one attack on one of its own side (one beside it, if it can)."""
    from . import combat
    mates = [e for e in state.encounter.active_enemies() if e is not m]
    if not mates or rules.cannot_act(m.conditions):
        return [Event("combat", f"[dim]{m.name} glitches, with no one of its own to turn on.[/dim]",
                      f"{m.name} (scrambled) loses its turn: nobody on its side to attack")]
    near = [e for e in mates if e.range == m.range] or mates
    t = near[dice.roll(f"1d{len(near)}").total - 1] if len(near) > 1 else near[0]
    atk, adv = combat._choose_attack(state, m, m.range == "close" and t.range == "close")
    if not atk:
        return [Event("combat", f"[dim]{m.name} glitches, but can't reach {t.name}.[/dim]",
                      f"{m.name} (scrambled) can't reach {t.name}: turn lost")]
    return [Event("combat", f"🌀 [#e0af68]{m.name} is scrambled, and turns on {t.name}![/]",
                  f"{m.name} (scrambled) attacks {t.name}")] + combat._ally_attack(state, dice, m, t, atk, adv)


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
             f"and effect is one of: {effects}. Take over only if there is a turret or drone in the scene, ram "
             "only if there's a car; crash and scramble only work on an enemy you started with program true (code: "
             "an AI, a virus, a rival's partner; never a person or an animal). Outside a fight, effect cash out "
             f"{OUTSIDE['cash out']}; never hand out a cash machine's money yourself."),
             "Trained with the kit: " + (", ".join(rules.titled(h) for h in hackers) if hackers else "no class or "
                                         "background") + ", plus anyone with the Skilled feat's pick or a Hacking "
             "Module. Untrained heroes can still try, with no training bonus."]
    if state.the_partner:
        lines.append("The partner usually does the hacking (for_partner true outside fights).")
    systems = [f"{s['name']}: {describe(s)}" for s in state.systems.values()]
    if systems:
        lines.append("Systems so far: " + "; ".join(systems) + ".")
    return "\n".join(lines)
