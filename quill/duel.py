"""Duels: a fight the GM starts as one (start_combat duel), for money or pride. Nobody dies in a duel: anyone who
drops to 0 HP is just out of it (a partner crashes, the hero is knocked out; both are fine after), and the rival
stays on the People list. An optional bet is agreed first, and the app pays it to the winner: money (both put it
up), an upgrade file the rival puts up, and/or one of the pair's own things.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.markup import escape

from . import upgrades
from .events import Event, info

if TYPE_CHECKING:
    from .state import GameState

WON = ("victory", "enemies_surrendered", "enemies_fled")  # (the rival yields or runs: a win)
LOST = ("duel_lost", "player_fled")  # (out of it, or walked away: a forfeit)
MAX_GP = 1000  # (a bet's money: at most this, and what the hero has)


def make(state: GameState, a) -> tuple[dict, str]:
    """The duel a start_combat asked for, checked: (the duel, "") or ({}, why not)."""
    if not isinstance(a, dict):
        a = {}
    hero = state.hero
    rival = " ".join(str(a.get("rival") or "").split())[:60]
    gp = a.get("bet_gp") or 0
    if not isinstance(gp, (int, float)) or gp < 0:
        return {}, "bet_gp must be a number of gp, 0 or more."
    gp = min(int(gp), MAX_GP)
    if gp * 100 > hero.copper:
        return {}, (f"{hero.name} only has {hero.gold_str}: they can't put up {_money(gp)}. Agree a smaller bet "
                    "(or none: then it's for pride).")
    theirs = " ".join(str(a.get("rival_item") or "").split())[:60]
    if theirs and not upgrades.upgrade_of(theirs):
        return {}, (f"\"{theirs}\" isn't an upgrade file: the rival's stake is money or one of those (like "
                    "\"toughness module\" or \"skill module (stealth)\").")
    ours = " ".join(str(a.get("player_item") or "").split())[:60]
    if ours and not _holder(state, ours):
        return {}, f"Neither of the pair has \"{ours}\" to put up."
    return {"rival": rival, "gp": gp, "rival_item": theirs, "player_item": ours}, ""


def _holder(state: GameState, name: str):
    """Which of the pair holds an item (the hero first)."""
    return next((c for c in (state.hero, state.the_partner) if c and c.find_item(name)), None)


def _money(gp: int) -> str:
    from . import naming
    return naming.money(f"{gp} gp")


def begin(duel: dict) -> list[Event]:
    if not duel:
        return []
    stakes = [_money(duel["gp"])] if duel["gp"] else []
    stakes += [f"their {duel['rival_item']}"] if duel["rival_item"] else []
    mine = [f"your {duel['player_item']}"] if duel["player_item"] else []
    bet = (f" The bet: {' and '.join(stakes + mine)}" + (" (each side puts the money up)" if duel["gp"] else "") +
           ", to the winner." if stakes or mine else " No bet: it's for pride.")
    who = f" with {escape(duel['rival'])}" if duel["rival"] else ""
    return [Event("combat", f"🤺 [b]A duel{who}![/b] Nobody dies: at 0 HP you're just out of it.{escape(bet)}",
                  f"This fight is a duel{who}: nobody dies (0 HP = out of it, fine after).{bet}")]


def lost(state: GameState) -> bool:
    """Nobody on the player's side is still in the duel: the one(s) in it are down, and no ally stands."""
    from . import backup
    enc = state.encounter
    if not enc or not enc.duel:
        return False
    standing = [c for c in (state.hero, state.the_partner) if c and c.hp > 0 and not backup.backing(c)]
    return not standing and not enc.active_allies()


def finish(state: GameState, duel: dict, outcome: str) -> list[Event]:
    """The duel's over: the bet changes hands, the hero comes round, and the GM is told to play the rival."""
    if not duel:
        return []
    hero = state.hero
    events: list[Event] = []
    if hero.hp <= 0 and not hero.death.dead:  # (out of the duel, not dying: they come round)
        hero.hp = 1
        hero.death.reset()
        if "unconscious" in hero.conditions:
            hero.conditions.remove("unconscious")
        events.append(info(f"[dim]{escape(hero.name)} comes round with 1 HP.[/dim]", f"{hero.name} back on 1 HP"))
    won, rival = outcome in WON, duel["rival"] or "the rival"
    if outcome not in WON + LOST:
        return events + [info("", f"The duel ended another way ({outcome}): no bet changes hands unless you "
                                  "decide so (change_inventory). Play out what the rival does.")]
    paid: list[str] = []
    if duel["gp"]:
        hero.copper = max(0, hero.copper + (duel["gp"] if won else -duel["gp"]) * 100)
        paid.append(_money(duel["gp"]))
    if won and duel["rival_item"]:
        hero.add_item(duel["rival_item"])
        paid.append(f"the {duel['rival_item']}")
    if not won and duel["player_item"]:
        holder = _holder(state, duel["player_item"])
        if holder:
            holder.remove_item(holder.find_item(duel["player_item"]).name)
            paid.append(f"the {duel['player_item']}")
    if won:
        text = "🏅 [b]You win the duel![/b]" + (f" {escape(rival)} pays up: {escape(' and '.join(paid))}."
                                                if paid else " The pride is yours.")
    else:
        text = "[b #e0af68]You lose the duel.[/]" + (f" {escape(rival)} takes {escape(' and '.join(paid))}."
                                                     if paid else " No bet: only pride lost.")
    events.append(Event("combat", text, f"Duel {'won' if won else 'lost'} against {rival}" + (
        f": the app has paid the bet ({', '.join(paid)})" if paid else ": no bet") + ". Nobody died. Play out how "
        f"{rival} takes it, and if it changes how they feel about the pair (respect, a grudge, a rematch), "
        "set_attitude."))
    return events


def gm_text(state: GameState) -> str:
    return ("Duels: a contest, not a real fight (a rival's partner against yours for money or pride, a sparring "
            "match). Start it with start_combat duel {rival, and if a bet was agreed first: bet_gp (both put it "
            "up), rival_item (an upgrade file the rival puts up), player_item (one of the pair's things)}. Nobody "
            "dies in a duel: at 0 HP anyone is just out of it (a partner crashes), and the app pays the bet when it "
            "ends (the rival yielding or running is a win; enemies_surrendered). Never pay a bet yourself. In a "
            "real fight an enemy's partner can be destroyed for good, unless you say it gets away. Once the player "
            "accepts a duel, start it in that same reply: don't ask again.")
