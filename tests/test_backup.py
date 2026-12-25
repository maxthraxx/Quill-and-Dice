"""Backing up: in a world with partners, each of the pair is, in every fight, either in it or backing the other up
from out of reach (only helping: hacks, the Help action, healing); and, with hacking, a partner can fight through a
machine's body, which takes the hits for them."""

import json

from quill import backup, combat, commands, gm, gm_tools, hacking
from quill.dice import Dice
from quill.state import GameState
from tests.test_engine import Scripted
from tests.test_hacking import game
from tests.test_partner import pair


def fight(s, backing="", enemies=None, faces=()):
    d = Dice(Scripted(list(faces) + [10] * 200))
    gm_tools.dispatch(s, d, "start_combat", {"enemies": enemies or [{"kind": "goblin", "range": "close"}],
                                             **({"backing": backing} if backing else {})})
    return d


def turn_of(s, d, who):
    """Play on (ending turns) until it's the hero's or the partner's turn."""
    for _ in range(12):
        if s.encounter and s.encounter.is_player_turn and s.acting == who:
            return
        commands.handle(s, d, "/end")
    raise AssertionError(f"never {who}'s turn")


def test_the_gm_says_who_backs_up_and_the_enemies_cant_reach_them(tmp_path):
    s = game(tmp_path)
    wisp = s.the_partner
    d = fight(s, "partner", enemies=[{"kind": "goblin", "range": "close", "count": 3}])
    assert backup.backing(wisp) and not backup.backing(s.hero)
    for _ in range(4):  # (round after round, every goblin goes for Mara)
        assert not combat._goes_for_partner(s, d, s.encounter.enemies()[0])
        commands.handle(s, d, "/end")
    assert wisp.hp == wisp.hp_max
    blocks, _ = gm.user_blocks(s, None, "hi", None)  # (the GM is told)
    assert any("IN THIS FIGHT: Wisp backing up" in b.get("text", "") for b in blocks)
    s.encounter.combatants = [c for c in s.encounter.combatants if c.ally or c.is_player]
    combat.end_combat(s, "victory")
    assert not backup.backing(wisp)  # (only for that fight)


def test_no_fight_no_one_backing_up(tmp_path):
    s = game(tmp_path)
    out = gm_tools.dispatch(s, Dice(), "start_combat", {"enemies": [{"kind": "no such thing"}], "backing": "hero"})
    assert not s.encounter and not backup.backing(s.hero), out


def test_backing_up_only_helps(tmp_path):
    s = game(tmp_path)
    d = fight(s, "hero")
    turn_of(s, d, "hero")
    out = commands.handle(s, d, "/attack goblin").events
    assert out[0].kind == "error" and "backing up" in out[0].text
    out = commands.handle(s, d, "/assist").events
    assert "advantage on their next attack" in out[0].text and s.encounter.action_used
    turn_of(s, d, "partner")
    assert s.encounter.helped  # (Wisp's own turn: the help is theirs)
    out = commands.handle(s, d, "/attack goblin").events
    assert any("helped" in e.text for e in out) and not s.encounter.helped


def test_a_backer_heals_the_other_but_casts_nothing_at_enemies(tmp_path):
    s = game(tmp_path)
    wisp = s.the_partner
    d = fight(s, "partner")
    turn_of(s, d, "partner")
    known = wisp.spells
    if "fire bolt" in known:
        out = commands.handle(s, d, "/cast fire bolt goblin").events
        assert out[0].kind == "error" and "can't cast a spell at the enemies" in out[0].text
    s.hero.hp = 3
    wisp.add_item("potion of healing")
    count = (lambda ch: sum(i.qty for i in ch.inventory if i.name == "potion of healing"))
    had, hers = count(wisp), count(s.hero)
    out = commands.handle(s, d, "/send potion").events
    assert s.hero.hp > 3 and count(wisp) == had - 1 and count(s.hero) == hers  # (from Wisp's own pack)
    assert any("sends Mara" in e.text for e in out) and not any("You regain" in e.text for e in out)
    assert any("Mara Vell regains" in e.text for e in out)


def test_stepping_out_costs_the_action_and_a_free_swing(tmp_path):
    s = game(tmp_path)
    d = fight(s, enemies=[{"kind": "goblin", "range": "close"}])
    turn_of(s, d, "hero")
    out = commands.handle(s, d, "/step out").events
    assert backup.backing(s.hero) and s.encounter.action_used
    assert any("opportunity attack" in e.text for e in out)
    commands.handle(s, d, "/end")
    turn_of(s, d, "hero")
    commands.handle(s, d, "/step in")
    assert not backup.backing(s.hero) and s.encounter.action_used


def test_a_partner_rides_a_machine_and_only_it_gets_hurt(tmp_path):
    s = game(tmp_path)
    wisp = s.the_partner
    d = fight(s, "partner")
    turn_of(s, d, "hero")
    assert commands.handle(s, d, "/ride drone").events[0].kind == "error"  # (Mara isn't code)
    turn_of(s, d, "partner")
    out = commands.handle(s, Dice(Scripted([20] + [10] * 20)), "/ride drone").events
    drone = backup.body(s)
    assert drone and drone.hp == 4 * wisp.level and drone.ac == 13, out
    assert any("is in the drone" in e.text for e in out)
    commands.handle(s, d, "/end")
    turn_of(s, d, "partner")
    out = commands.handle(s, Dice(Scripted([15, 5] + [10] * 20)), "/attack goblin").events
    assert any("Zap" in e.text for e in out), [e.text for e in out]
    goblin = s.encounter.enemies()[0]
    combat.damage_ally(s, d, drone, 99, "bludgeoning")
    assert drone.status == "dead" and not backup.body(s) and backup.backing(wisp) and wisp.hp == wisp.hp_max
    assert goblin  # (the fight goes on)


def test_leaving_a_machine_and_only_hacking_worlds_have_them(tmp_path):
    s = game(tmp_path)
    d = fight(s, "partner")
    turn_of(s, d, "partner")
    commands.handle(s, Dice(Scripted([20] + [10] * 20)), "/ride robot")
    robot = backup.body(s)
    assert robot.ac == 16
    commands.handle(s, d, "/end")
    turn_of(s, d, "partner")
    commands.handle(s, d, "/eject")
    assert robot.status == "fled" and not backup.body(s) and backup.backing(s.the_partner)
    assert hacking.EFFECTS["ride"]
    s.world["hacking"] = False
    assert "machine" not in backup.gm_text(s) and "backing up" in backup.gm_text(s)


def test_any_world_with_partners_backs_up_but_only_hacking_rides(tmp_path):
    s = pair(tmp_path)  # (the Grey Marches with Wisp in a lantern: no hacking)
    wisp = s.the_partner
    d = fight(s, "hero")
    assert backup.backing(s.hero)
    for _ in range(3):
        assert combat._goes_for_partner(s, d, s.encounter.enemies()[0])  # (Mara's out of reach)
        commands.handle(s, d, "/end")
    turn_of(s, d, "hero")
    if "cure wounds" in s.hero.spells:
        wisp.hp = 2
        commands.handle(s, d, "/cast cure wounds wisp")
        assert wisp.hp > 2
    turn_of(s, d, "partner")
    out = commands.handle(s, d, "/ride drone").events
    assert out[0].kind == "error" and "no hacking" in out[0].text


def test_a_ride_survives_saving_and_loading(tmp_path):
    s = game(tmp_path)
    d = fight(s, "partner")
    turn_of(s, d, "partner")
    commands.handle(s, Dice(Scripted([20] + [10] * 20)), "/ride heavy machine")
    commands.handle(s, d, "/assist")
    back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
    assert backup.backing(back.the_partner if back.acting == "hero" else back.character)
    ride = backup.body(back)
    assert ride and ride.hp == 10 * s.the_partner.level and ride.kind == "heavy machine"


def test_with_hacking_the_handheld_partner_joins_only_through_a_machine(tmp_path):
    s = game(tmp_path)
    d = fight(s, "partner")  # (the real world)
    turn_of(s, d, "partner")
    out = commands.handle(s, d, "/step in").events
    assert out[0].kind == "error" and "only join through a machine" in out[0].text
    s2 = game(tmp_path / "b")
    d = fight(s2, "hero")  # (a network fight: Mara backs Wisp up from outside)
    turn_of(s2, d, "hero")
    out = commands.handle(s2, d, "/step in").events
    assert out[0].kind == "error" and "can't go into the network" in out[0].text
    turn_of(s2, d, "partner")
    commands.handle(s2, d, "/step out")
    commands.handle(s2, d, "/end")
    turn_of(s2, d, "partner")
    commands.handle(s2, d, "/step in")  # (the partner's own fight: back in)
    assert not backup.backing(s2.the_partner)


def test_a_machine_pulling_away_takes_the_free_swing(tmp_path):
    s = game(tmp_path)
    wisp = s.the_partner
    d = fight(s, "partner", enemies=[{"kind": "goblin", "range": "close"}])
    turn_of(s, d, "partner")
    commands.handle(s, Dice(Scripted([20] + [10] * 20)), "/ride robot")
    commands.handle(s, d, "/end")
    turn_of(s, d, "partner")
    robot = backup.body(s)
    before = robot.hp
    out = commands.handle(s, Dice(Scripted([19] + [6] * 20)), "/move away").events
    assert any("pulls away" in e.text for e in out), [e.text for e in out]
    assert robot.hp < before and wisp.hp == wisp.hp_max


def test_a_buff_cast_on_the_other_one_lasts_while_the_caster_concentrates(tmp_path):
    s = pair(tmp_path)
    mara, wisp = s.hero, s.the_partner
    wisp.spells += ["shield of faith", "bless"]
    ac = mara.ac
    commands.handle(s, Dice(), "/partner")
    out = commands.handle(s, Dice(), "/cast shield of faith on mara").events
    assert mara.ac == ac + 2 and "shield of faith" not in wisp.effects and wisp.concentration == "shield of faith"
    assert not any("+2 AC for you" in e.text for e in out)
    back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))  # (kept on loading: Wisp still holds it)
    assert "shield of faith" in back.hero.effects
    commands.handle(s, Dice(), "/cast bless mara")  # (a new concentration spell: the shield ends)
    assert mara.ac == ac and "bless" in mara.effects and "shield of faith" not in mara.effects
    wisp.concentration = None  # (as if lost without the game noticing: a hand-edited save)
    back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))
    assert "bless" not in back.hero.effects


def test_time_passes_for_the_one_not_being_played(tmp_path):
    s = pair(tmp_path)
    wisp = s.the_partner
    commands.handle(s, Dice(), "/partner")
    commands.handle(s, Dice(), "/cast mage armor")
    assert "mage armor" in wisp.effects
    commands.handle(s, Dice(), "/partner")  # (back to Mara: Wisp's Mage Armor still runs out after 8 hours)
    gm_tools.dispatch(s, Dice(), "set_scene", {"advance_minutes": 9 * 60})
    assert "mage armor" not in wisp.effects


def test_with_no_cameras_the_one_backing_up_can_only_heal_and_hack(tmp_path):
    s = game(tmp_path)
    wisp = s.the_partner
    wisp.spells += ["shield of faith", "cure wounds", "detect magic"]
    d = Dice(Scripted([10] * 200))
    _, out = gm_tools.dispatch(s, d, "start_combat", {"enemies": [{"kind": "goblin", "range": "close"}],
                                                      "backing": "partner", "no_cameras": True})
    assert not s.encounter.cameras and any("No cameras here" in e.text for e in out)
    blocks, _ = gm.user_blocks(s, None, "hi", None)
    assert any("NO CAMERAS" in b.get("text", "") for b in blocks)
    turn_of(s, d, "partner")
    said = [c for _part, cmds in combat.turn_options(s) for c in cmds]
    assert "/assist" not in said and "/cast shield of faith on mara" not in said
    assert "/cast cure wounds on mara" in said and "/cast detect magic" in said
    for line in ("/assist", "/cast shield of faith on mara"):
        out = commands.handle(s, d, line).events
        assert out[0].kind == "error" and "no cameras" in out[0].text and not s.encounter.action_used, line
    back = GameState.from_dict(json.loads(json.dumps(s.to_dict())))  # (kept in the save)
    assert back.encounter.cameras is False
    out = commands.handle(s, d, "/cast detect magic").events  # (Detect Signals: hidden ones turn up)
    assert s.encounter.cameras and any("Hidden cameras found" in e.text for e in out)
    assert "/assist" in [c for _part, cmds in combat.turn_options(s) for c in cmds] or s.encounter.action_used


def test_hacking_the_cameras_or_the_gm_brings_them_back(tmp_path):
    s = game(tmp_path)
    d = Dice(Scripted([15] * 200))
    gm_tools.dispatch(s, d, "start_combat", {"enemies": [{"kind": "goblin", "range": "close"}],
                                             "backing": "partner", "no_cameras": True})
    turn_of(s, d, "partner")
    out = hacking.hack(s, d, "the cameras", "open", "camera")
    assert s.encounter.cameras and any("The cameras are yours" in e.text for e in out), [e.text for e in out]
    gm_tools.dispatch(s, d, "set_scene", {"cameras": False})
    assert not s.encounter.cameras
    gm_tools.dispatch(s, d, "set_scene", {"cameras": True})
    assert s.encounter.cameras


def test_no_cameras_only_with_hacking(tmp_path):
    s = pair(tmp_path)  # (a fantasy world with a partner: no cameras to speak of)
    gm_tools.dispatch(s, Dice(), "start_combat", {"enemies": [{"kind": "goblin"}], "backing": "partner",
                                                  "no_cameras": True})
    assert s.encounter.cameras


def test_in_a_hacking_world_someone_always_backs_up(tmp_path):
    s = game(tmp_path)
    _, out = gm_tools.dispatch(s, Dice(), "start_combat", {"enemies": [{"kind": "goblin"}]})
    assert backup.backing(s.the_partner) and s.encounter.backed == "partner"  # (the real world: the partner)
    assert any("No backing given" in (e.gm or "") for e in out) and any("set_scene cameras" in (e.gm or "")
                                                                         for e in out)
    s.encounter.combatants = [c for c in s.encounter.combatants if c.ally or c.is_player]
    combat.end_combat(s, "victory")
    gm_tools.dispatch(s, Dice(), "start_combat", {"enemies": [{"kind": "goblin"}], "duel": {"rival": "Jax"}})
    assert backup.backing(s.hero) and not backup.backing(s.the_partner)  # (a duel: partner against partner)
    assert hacking.PROGRAM in s.encounter.enemies()[0].traits  # (the rival's partner: code)
