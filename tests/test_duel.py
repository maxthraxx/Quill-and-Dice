"""Duels: the GM starts a fight as one; nobody dies (0 HP is just out of it), and the app pays the bet."""

import json

from quill import combat, commands, gm_tools
from quill.dice import Dice
from quill.state import GameState
from tests.test_engine import Scripted
from tests.test_hacking import game
from tests.test_partner import pair


def duel(s, faces=(), **bout):
    d = Dice(Scripted(list(faces) + [10] * 300))
    _, out = gm_tools.dispatch(s, d, "start_combat", {"enemies": [{"kind": "goblin", "range": "close"}],
                                                      "duel": {"rival": "Jax", **bout}})
    return d, out


def test_a_duel_is_started_with_a_bet_and_winning_pays_it(tmp_path):
    s = pair(tmp_path)
    s.hero.copper = 5000
    d, out = duel(s, bet_gp=20, rival_item="toughness module")
    assert s.encounter.duel["gp"] == 20 and any("A duel with Jax" in e.text for e in out)
    goblin = s.encounter.enemies()[0]
    goblin.hp = 1
    events = combat.damage_monster(s, d, goblin, {"slashing": 5})
    assert goblin.status == "knocked out" and any("out of the duel" in e.text for e in events)  # (not killed)
    events += combat._check_end(s)
    assert not s.encounter
    assert s.hero.copper == 7000 and s.hero.find_item("toughness module")
    assert any("You win the duel" in e.text for e in events)
    back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
    assert back.hero.copper == 7000


def test_losing_a_duel_nobody_dies_and_the_bet_is_lost(tmp_path):
    s = pair(tmp_path)
    s.hero.copper = 5000
    s.hero.add_item("skill module (stealth)")
    d, _ = duel(s, bet_gp=10, player_item="skill module (stealth)")
    with s.acting_as("hero"):
        from quill import actions
        out = actions.damage_player(s, d, s.hero.hp + s.hero.hp_max)  # (massive damage: would kill outright)
    assert not s.hero.death.dead and s.hero.death.stable and any("out of the duel" in e.text for e in out)
    s.the_partner.hp = 0  # (Wisp's down too: nobody's left in it)
    out = commands.handle(s, d, "/end").events
    assert not s.encounter and any("You lose the duel" in e.text for e in out), [e.text for e in out]
    assert s.hero.hp == 1 and "unconscious" not in s.hero.conditions and not s.hero.death.dead
    assert s.hero.copper == 4000 and not s.hero.find_item("skill module (stealth)")


def test_the_bet_is_checked_first(tmp_path):
    s = pair(tmp_path)
    s.hero.copper = 500
    _, out = gm_tools.dispatch(s, Dice(), "start_combat", {"enemies": [{"kind": "goblin"}], "duel": {"bet_gp": 50}})
    assert not s.encounter and "only has" in out[0].text
    _, out = gm_tools.dispatch(s, Dice(), "start_combat", {"enemies": [{"kind": "goblin"}],
                                                           "duel": {"rival_item": "a golden crown"}})
    assert not s.encounter and "isn't an upgrade file" in out[0].text
    _, out = gm_tools.dispatch(s, Dice(), "start_combat", {"enemies": [{"kind": "goblin"}],
                                                           "duel": {"player_item": "toughness module"}})
    assert not s.encounter and "Neither of the pair has" in out[0].text


def test_a_rival_program_crashes_and_the_partner_backing_wins_it(tmp_path):
    s = game(tmp_path)  # (Solace-like: hacking; the hero backs up while Wisp duels in the net)
    d = Dice(Scripted([10] * 300))
    gm_tools.dispatch(s, d, "start_combat", {"enemies": [{"kind": "goblin", "range": "close", "program": True}],
                                             "backing": "hero", "duel": {"rival": "Jax"}})
    goblin = s.encounter.enemies()[0]
    goblin.hp = 1
    out = combat.damage_monster(s, d, goblin, {"force": 3})
    assert any("crashes: out of the duel" in e.text for e in out) and goblin.status == "knocked out"


def test_a_real_fight_still_kills(tmp_path):
    s = pair(tmp_path)
    d = Dice(Scripted([10] * 300))
    gm_tools.dispatch(s, d, "start_combat", {"enemies": [{"kind": "goblin", "range": "close"}]})
    goblin = s.encounter.enemies()[0]
    goblin.hp = 1
    combat.damage_monster(s, d, goblin, {"slashing": 5})
    assert goblin.status == "dead"


def test_the_partner_fights_on_when_the_hero_is_out(tmp_path):
    s = pair(tmp_path)
    d, _ = duel(s)
    from quill import actions
    with s.acting_as("hero"):
        actions.damage_player(s, d, s.hero.hp)
    for _ in range(6):  # (turns go round: the duel isn't lost while Wisp stands)
        s.the_partner.hp = s.the_partner.hp_max  # (the goblin goes for her now: keep her up)
        out = commands.handle(s, d, "/end").events
        assert s.encounter, [e.text for e in out]
    goblin = s.encounter.enemies()[0]
    goblin.hp = 1
    combat.damage_monster(s, d, goblin, {"fire": 3})
    out = combat._check_end(s)
    assert any("You win the duel" in e.text for e in out) and s.hero.hp == 1
