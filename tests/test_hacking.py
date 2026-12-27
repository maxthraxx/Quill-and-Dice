"""Hacking, a setting's own rule: the tool rule (you need a hacking kit), one roll for a small thing, a contest
of several for a guarded system with an alarm that climbs, security the game remembers, hacks that change a
fight, and a partner's upgrade files."""

import shutil

import pytest

from quill import actions, combat, commands, gm_tools, hacking, upgrades, worlds
from quill.dice import Dice
from quill.state import GameState
from tests.test_engine import Scripted
from tests.test_partner import PARTNERS
from tests.test_worlds import MARCHES


def wired(tmp_path, lines="Hacking: yes\nTrained in hacking: Scholar, Gravedigger\n", partner=True):
    """The Grey Marches with computers: hacking, and (by default) a partner each."""
    folder = tmp_path / "Wired Marches"
    shutil.copytree(MARCHES, folder)
    world = (folder / "world.md").read_text()
    head = lines + ("Partner: yes\n" if partner else "")
    (folder / "world.md").write_text(world.replace("\n", "\n" + head, 1))
    if partner:
        (folder / "heroes.md").write_text((folder / "heroes.md").read_text() + PARTNERS)
    return worlds.read(folder)


def game(tmp_path, kit=True, **kw):
    world, problems = wired(tmp_path, **kw)
    assert problems == []
    s = GameState(worlds.make_hero(world.heroes[0]))  # (Mara Vell: a Hunter, a Gravedigger: trained)
    if world.partner:
        s.partner = worlds.make_hero(world.partners[0])  # (Wisp: a Scholar, so trained)
    worlds.begin(s, world)
    s.hero.heroic_inspiration = False  # (no rerolls in these tests)
    if kit:
        s.hero.add_item("hacking kit")
        if s.the_partner:
            s.the_partner.add_item("hacking kit")
    return s


def rolls(*faces):
    return Dice(Scripted(list(faces)))


def test_a_setting_says_it_has_hacking_and_who_is_trained(tmp_path):
    world, problems = wired(tmp_path)
    assert problems == [] and world.hacking and world.hackers == ["wizard", "criminal"]
    assert world.blurb.startswith("A land of fog")  # (the lines aren't in the blurb)
    saved = world.as_saved()
    assert saved["hacking"] is True and saved["hackers"] == ["wizard", "criminal"]
    _, problems = wired(tmp_path / "b", "Hacking: yes\nTrained in hacking: Scholar, Netrunner\n")
    assert any("doesn't know a class or background called \"Netrunner\"" in p for p in problems)
    _, problems = wired(tmp_path / "c", "Trained in hacking: Scholar\n")
    assert any("not \"Hacking: yes\"" in p for p in problems)


def test_no_hacking_without_the_rule_or_a_kit(tmp_path):
    plain = GameState(worlds.make_hero(worlds.read(MARCHES)[0].heroes[0]))
    assert hacking.hack(plain, Dice(), "the door", "open")[0].kind == "error"
    s = game(tmp_path, kit=False)
    out = hacking.hack(s, Dice(), "the door", "open")
    assert out[0].kind == "error" and "needs a hacking kit" in out[0].text
    with pytest.raises(ValueError, match="security the first time"):
        hacking.hack(game(tmp_path / "b"), Dice(), "the door")


def test_a_small_hack_is_one_roll_and_trained_heroes_add_their_bonus(tmp_path):
    s = game(tmp_path)
    mara = s.hero
    assert hacking.trained(s, mara) and dict(hacking.bonus(s, mara)) == {"INT": mara.mod("INT"),
                                                                       "hacking kit": mara.prof}
    out = hacking.hack(s, rolls(1), "the door", "open")  # (a 1: fails, but an open thing has no alarm)
    assert any("No luck" in e.text for e in out) and not any("Alarm" in e.text for e in out)
    start = s.clock
    out = hacking.hack(s, rolls(19), "the door")  # (the game remembers it's open)
    assert any("has control of" in e.text for e in out) and s.clock == start + 1  # (a minute a try)
    assert not s.systems["the door"]["open"]  # (an open thing is one roll every time)


def test_a_guarded_system_takes_several_successes_and_the_alarm_climbs(tmp_path):
    s = game(tmp_path)
    for n in range(2):
        hacking.hack(s, rolls(20), "the school server", "guarded")
    assert s.systems["the school server"]["wins"] == 2 and "2/3 successes" in hacking.describe(
        s.systems["the school server"])
    out = hacking.hack(s, rolls(1), "the school server", "secure")  # (a fail; it stays guarded)
    assert any("is Guarded, as before" in e.text for e in out) and any("Alarm: noticed" in e.text for e in out)
    assert any("send them" in (e.gm or "") for e in hacking.hack(s, rolls(1), "the school server"))
    out = hacking.hack(s, rolls(1), "the school server")
    assert s.systems["the school server"]["locked"] == s.day and any("locked out" in e.text for e in out)
    assert hacking.hack(s, rolls(20), "the school server")[0].kind == "error"
    s.advance(24 * 60)  # (a new day: they can try again, from the start)
    hacking.hack(s, rolls(20), "the school server")
    sys = s.systems["the school server"]
    assert (sys["wins"], sys["fails"], sys["locked"]) == (1, 0, 0)
    hacking.hack(s, rolls(20), "the school server")
    out = hacking.hack(s, rolls(20), "the school server")
    assert sys["open"] and any("has control of" in e.text for e in out)
    out = hacking.hack(s, Dice(), "the school server")  # (in already: no roll)
    assert any("already in" in e.text for e in out)


def test_untrained_heroes_try_without_the_bonus(tmp_path):
    s = game(tmp_path, lines="Hacking: yes\n")  # (nobody trained by class or background)
    assert not hacking.trained(s, s.hero) and "hacking kit" not in dict(hacking.bonus(s, s.hero))


def fight(s, *faces, enemies=None):
    d = Dice(Scripted(list(faces) + [10] * 60))
    combat.start_combat(s, d, enemies or [{"kind": "goblin", "range": "far"}])
    return d


def test_in_a_fight_a_hack_costs_the_action_and_the_lights_go_out(tmp_path):
    s = game(tmp_path, partner=False)
    fight(s, 20, 1, 1, 1, enemies=[{"kind": "bandit"}, {"kind": "bandit"}, {"kind": "goblin"}])
    assert s.encounter.is_player_turn
    goblins = [e for e in s.encounter.enemies() if e.kind == "bandit"]  # (and a goblin: they see in the dark)
    events = hacking.hack(s, rolls(20), "the lights", "open", "lights out", sees_in_dark=[goblins[1].name])
    assert s.encounter.action_used and any("The lights go out" in e.text for e in events)
    assert "blinded" in goblins[0].conditions and "blinded" not in goblins[1].conditions  # (the GM's word)
    goblin = next(e for e in s.encounter.enemies() if e.kind == "goblin warrior")
    assert "blinded" not in goblin.conditions and any("can see in the dark" in e.text for e in events)
    assert hacking.hack(s, rolls(20), "the lights")[0].kind == "error"  # (no action left)
    d = Dice(Scripted([10] * 80))
    commands.handle(s, d, "/end")  # (round 2, the player's turn)
    assert "blinded" in goblins[0].conditions
    commands.handle(s, d, "/end")  # (the end of round 2: the lights are back)
    assert "blinded" not in goblins[0].conditions


def test_a_shut_door_costs_an_enemy_its_turn(tmp_path):
    s = game(tmp_path, partner=False)
    fight(s, 20, 1, enemies=[{"kind": "goblin"}])
    gob = s.encounter.enemies()[0]
    hp = s.hero.hp
    hacking.hack(s, rolls(20), "the blast door", "open", "shut_a_door", gob.name)
    assert gob.range == "far" and "shut out" in gob.flags
    out = commands.handle(s, Dice(Scripted([20] * 40)), "/end")
    assert any("stuck behind the door" in e.text for e in out.events) and s.hero.hp == hp
    assert "shut out" not in gob.flags


def test_a_jammed_enemy_cant_shoot(tmp_path):
    s = game(tmp_path, partner=False)
    fight(s, 20, 1, enemies=[{"kind": "goblin", "range": "far"}])
    gob = s.encounter.enemies()[0]
    hacking.hack(s, rolls(20), "the goblin's bow", "open", "jam", gob.name)
    out = commands.handle(s, Dice(Scripted([20] * 40)), "/end")
    text = " ".join(e.text for e in out.events)
    assert "jammed: no shots" in text and "Shortbow" not in text
    assert any(a.get("ranged") for a in gob.attacks)  # (its bow works again after)


def test_a_hacked_turret_fights_for_you_then_switches_off(tmp_path):
    s = game(tmp_path, partner=False)
    fight(s, 20, 1, enemies=[{"kind": "brown bear", "range": "far"}])
    assert s.encounter and s.encounter.is_player_turn
    hacking.hack(s, rolls(20), "the security turret", "open", "take_over")
    enc = s.encounter
    turret = next(c for c in enc.combatants if c.name == "Hacked turret")
    assert turret.ally and enc.combatants[enc.turn + 1] is turret
    turret.hp = turret.hp_max = 500  # (a sturdy one: it lasts its 3 rounds, against a sturdy bear)
    enc.enemies()[0].hp = enc.enemies()[0].hp_max = 500
    d = Dice(Scripted([10] * 300))
    seen = []
    for _ in range(3):
        seen += commands.handle(s, d, "/end").events
        s.hero.hp = s.hero.hp_max  # (Mara keeps standing)
        assert s.encounter
    assert sum("Hacked turret" in e.text and "Burst" in e.text for e in seen) == 3
    assert turret.status == "switched off" and any("switches off" in e.text for e in seen)
    assert not s.encounter.active_allies()


def test_the_partner_hacks_and_the_gm_sees_the_rules(tmp_path):
    s = game(tmp_path)
    gm_tools.dispatch(s, rolls(20), "hack", {"system": "the lab door", "security": "open", "for_partner": True})
    assert s.acting == "hero" and "the lab door" in s.systems
    text = worlds.gm_text(s)
    assert "Hacking is a rule here" in text and "Trained with the kit: Scholar, Gravedigger" in text
    assert "The partner usually does the hacking" in text and "the lab door: Open (DC 12)" in text
    assert "/hack" in commands.help_text(s.character) and "/install" in commands.help_text(s.character)
    out = commands.handle(s, Dice(), "/hack")
    assert "the lab door" in out.events[0].text and "Wisp's upgrades (0/2 slots)" in out.events[0].text
    s.save()
    back = GameState.load(s.save_path())
    assert back.systems == s.systems and back.world["hacking"] and back.world["hackers"] == ["wizard", "criminal"]


def test_partners_install_upgrades_into_a_few_slots(tmp_path, monkeypatch):
    s = game(tmp_path, lines="Hacking: yes\n")
    wisp = s.the_partner
    assert not hacking.trained(s, wisp)
    for item in ("hacking module", "skill module (stealth)", "skill module (athletics)"):
        wisp.add_item(item)
    assert commands.handle(s, Dice(), "/install hacking module").events[0].kind != "error"
    assert hacking.trained(s, wisp) and "hacking module" in wisp.upgrades and not wisp.find_item("hacking module")
    stealth = wisp.skill_bonus("stealth")
    commands.handle(s, Dice(), "/install skill module (stealth)")
    assert wisp.skill_bonus("stealth") == stealth + wisp.prof and "stealth" in wisp.trained_skills
    monkeypatch.setattr(actions, "ask_choice", lambda title, body, options: 0)  # (full: remove the first)
    out = commands.handle(s, Dice(), "/install skill module (athletics)")
    assert wisp.upgrades == ["skill module (stealth)", "skill module (athletics)"]
    assert any("removed, and gone" in e.text for e in out.events) and not hacking.trained(s, wisp)
    s.hero.add_item("hacking module")  # (Mara found it: she plugs it into the handheld Wisp lives in)
    out = gm_tools.dispatch(s, Dice(), "install_upgrade", {"item": "hacking module"})[1]  # (the GM: the partner's)
    assert out[-1].kind != "error" and "hacking module" in wisp.upgrades and not s.hero.find_item("hacking module")
    out = gm_tools.dispatch(s, Dice(), "install_upgrade", {"item": "toughness module"})[1]
    assert out[0].kind == "error" and "Neither" in out[0].text and "Mara" in out[0].text  # (in neither bag)
    with s.acting_as("hero"):
        assert upgrades.install(s, "hacking module")[0].kind == "error"  # (heroes aren't code)
    wisp.upgrades = ["junk", "hacking module", "skill module (nonsense)", "skill module (stealth)",
                     "skill module (arcana)", "skill module (history)"] * 2
    wisp.tools = ["hacking kit", "a spoon"]  # (human: Skilled, so a tool can be one of its picks)
    wisp.sanitize()  # (a hand-edited save: only real upgrades, as many as the slots)
    assert wisp.upgrades == ["hacking module", "skill module (stealth)"] and wisp.tools == ["hacking kit"]
    wisp.feats.remove("skilled")
    wisp.sanitize()
    assert wisp.tools == []  # (without Skilled, no tools of their own)
    assert [upgrades.slots(type("C", (), {"level": n})) for n in (1, 5, 11, 17)] == [2, 3, 4, 5]


def test_skilled_at_a_level_up_can_teach_the_hacking_kit(tmp_path, monkeypatch):
    s = game(tmp_path, lines="Hacking: yes\n", partner=False)  # (a hillfolk this time: a human has Skilled)
    s.character = worlds.make_hero(worlds.Hero("Tam Reed", "rogue", "halfling", None, "soldier", "he/him", {
        "STR": 8, "DEX": 15, "CON": 14, "INT": 13, "WIS": 12, "CHA": 10}))
    mara = s.hero
    picks = iter([0, 1, 0])  # (the kit, then two skills)

    def ask(title, body, options):
        if "Pick a feat" in title:
            return next(i for i, o in enumerate(options) if o.startswith("Skilled"))
        if title.startswith("⬆ Ability Score Improvement"):
            return 0  # (take a feat instead)
        return next(picks, 0)
    monkeypatch.setattr(actions, "ask_choice", ask)
    skills = len(mara.skill_profs)
    actions.gain_xp(s, 2700 - mara.xp)  # (level 4)
    assert mara.level == 4 and "skilled" in mara.feats and mara.tools == ["hacking kit"]
    assert hacking.trained(s, mara) and len(mara.skill_profs) == skills + 2
    s.save()
    back = GameState.load(s.save_path())
    assert back.hero.tools == ["hacking kit"] and len(back.hero.skill_profs) == len(mara.skill_profs)


def test_a_hacked_turret_can_be_wrecked(tmp_path):
    s = game(tmp_path, partner=False)
    fight(s, 20, 1, enemies=[{"kind": "brown bear", "range": "far"}])
    hacking.hack(s, rolls(20), "the security turret", "open", "take_over")
    turret = next(c for c in s.encounter.combatants if c.name == "Hacked turret")
    events = combat.damage_ally(s, Dice(), turret, 999, "bludgeoning")
    assert turret.status == "dead" and any("is wrecked" in e.text for e in events)


def test_a_new_hero_with_skilled_can_pick_the_hacking_kit():
    from quill.character import build_character
    scores = {"STR": 10, "DEX": 14, "CON": 12, "INT": 15, "WIS": 13, "CHA": 8}
    ch = build_character("Jo Okafor", "human", "fighter", scores, skilled=[hacking.KIT, "stealth", "arcana"])
    assert ch.tools == [hacking.KIT] and {"stealth", "arcana"} <= set(ch.skill_profs)
    before = list(ch.skill_profs)
    ch.sanitize()  # (a save keeps it: Skilled's three picks, one of them the kit)
    assert ch.tools == [hacking.KIT] and ch.skill_profs == before
    twice = build_character("Jo Okafor", "human", "fighter", scores, skilled=["stealth", "arcana", "nature"])
    assert twice.tools == []


def test_a_hacked_car_rams_an_enemy(tmp_path):
    s = game(tmp_path, partner=False)
    fight(s, 20, 1, enemies=[{"kind": "bandit"}])
    bandit = s.encounter.enemies()[0]
    bandit.hp = bandit.hp_max = 40
    out = hacking.hack(s, rolls(20, 2, 10, 10), "the parked car", "open", "ram", target=bandit.name)
    text = " ".join(e.text for e in out)  # (the hack, its DEX save fails, 2d10 = 20)
    assert "rams Bandit" in text and bandit.hp == 20 and "prone" in bandit.conditions and s.encounter.action_used


def test_only_programs_crash_or_scramble(tmp_path):
    s = game(tmp_path, partner=False)
    fight(s, 20, 1, 1, enemies=[{"kind": "bandit"}, {"kind": "bandit", "program": True, "name": "Virus"}])
    bandit, virus = s.encounter.enemies()
    refused = hacking.hack(s, rolls(20), "its core", "open", "crash", target=bandit.name)
    assert refused[0].kind == "error" and "isn't a program" in refused[0].text and not s.encounter.action_used
    hacking.hack(s, rolls(20), "the virus", "open", "scramble", target=virus.name)
    assert "scrambled" in virus.flags
    bandit.hp = bandit.hp_max = 100
    events = hacking.hacked_turn(s, Dice(Scripted([20] + [3] * 10)), virus)
    assert "turns on Bandit" in events[0].text and bandit.hp < 100 and "scrambled" not in virus.flags
    virus.flags["crashed"] = ["hack", 0]
    assert "rebooting" in hacking.hacked_turn(s, Dice(), virus)[0].text
    assert hacking.hacked_turn(s, Dice(), virus) is None  # (the turn after: itself again)


def test_a_cash_machine_pays_out_once_and_is_never_open(tmp_path):
    s = game(tmp_path, partner=False)
    with pytest.raises(ValueError, match="never open"):
        hacking.hack(s, rolls(20), "the ATM", "open", "cash out")
    copper = s.hero.copper
    for _ in range(2):
        hacking.hack(s, rolls(20), "the ATM", "guarded", "cash out")
    out = hacking.hack(s, rolls(20, 6, 6), "the ATM", "guarded", "cash out")  # (the third success: 12 x 10)
    assert s.hero.copper == copper + 120 * 100 and any("pays out" in e.text for e in out)
    again = hacking.hack(s, rolls(20), "the ATM", effect="cash out")
    assert again[0].kind == "error" and "emptied already" in again[0].text
    s.save()
    assert GameState.load(s.save_path()).systems["the atm"]["cashed"] is True
    fight(s, 20, 1)
    assert hacking.hack(s, rolls(20), "the ATM", effect="cash out")[0].kind == "error"  # (not in a fight)
