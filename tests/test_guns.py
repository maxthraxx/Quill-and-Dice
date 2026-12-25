"""Guns: each holds Reload N shots, the game counts them, and /reload (a Bonus Action in a fight) fills it again
from your bullets. After a fight there's time to reload them all."""

from quill import combat, commands, gm_tools
from quill import weapons as W
from quill.character import premade
from quill.data import equipment as E
from quill.dice import Dice
from quill.state import GameState
from tests.test_engine import Scripted


def armed(gun="shotgun", bullets=20):
    s = GameState(premade(), location="Test")  # (a ranger: trained with martial weapons)
    ch = s.character
    ch.add_item(gun)
    if bullets:
        ch.add_item("bullets", bullets)
    ch.weapon = gun
    return s


def fight(s):
    d = Dice(Scripted([20, 1] + [12] * 200))  # (initiative: the hero first)
    combat.start_combat(s, d, [{"kind": "goblin", "range": "far"}])
    gob = s.encounter.enemies()[0]
    gob.hp = gob.hp_max = 500  # (it stands up to a few shots)
    return d, gob


def test_the_guns_and_what_they_hold():
    assert {g: E.WEAPONS[g]["reload"] for g in E.WEAPONS if E.WEAPONS[g].get("reload")} == {
        "handgun": 15, "revolver": 6, "rifle": 5, "shotgun": 2, "automatic rifle": 30}
    assert "holds 15 shots (/reload, a Bonus Action)" in E.describe("handgun")
    assert W.magazine("rifle +1") == 5 and W.magazine("pistol") == 0 and W.magazine("longbow") == 0


def test_a_gun_runs_dry_and_reloading_takes_the_bonus_action():
    s = armed()
    ch = s.character
    d, _ = fight(s)
    commands.handle(s, d, "/attack goblin")
    assert W.shots_left(ch, "shotgun") == 1 and ch.find_item("bullets").qty == 19
    commands.handle(s, d, "/end")
    commands.handle(s, d, "/attack goblin")
    assert W.shots_left(ch, "shotgun") == 0
    commands.handle(s, d, "/end")
    out = commands.handle(s, d, "/attack goblin")
    assert out.events[0].kind == "error" and "empty: /reload" in out.events[0].text
    out = commands.handle(s, d, "/reload")
    assert "reload your Shotgun: 2 shots" in out.events[0].text and s.encounter.bonus_used
    assert W.shots_left(ch, "shotgun") == 2
    commands.handle(s, d, "/attack goblin")  # (the action's still free: reload, then shoot)
    assert W.shots_left(ch, "shotgun") == 1
    assert commands.handle(s, d, "/reload").events[0].kind == "error"  # (no bonus action left)


def test_reloading_needs_bullets_and_a_gun_that_isnt_full():
    s = armed(bullets=0)
    s.character.fired["shotgun"] = 2
    out = commands.handle(s, Dice(), "/reload")
    assert out.events[0].kind == "error" and "no bullets left" in out.events[0].text
    s = armed()
    assert "is full" in commands.handle(s, Dice(), "/reload").events[0].text
    s.character.fired["shotgun"] = 1
    out = commands.handle(s, Dice(), "/reload")  # (outside a fight: no action needed)
    assert "Bonus Action" not in out.events[0].text and W.shots_left(s.character, "shotgun") == 2
    s.character.weapon = "longbow"
    assert "no gun" not in commands.handle(s, Dice(), "/reload shotgun").events[0].text  # (named: full)
    lone = GameState(premade())
    assert "no gun that reloads" in commands.handle(lone, Dice(), "/reload").events[0].text


def test_after_a_fight_every_gun_is_reloaded():
    s = armed("handgun")
    d, _ = fight(s)
    commands.handle(s, d, "/attack goblin")
    assert W.shots_left(s.character, "handgun") == 14
    events = combat.end_combat(s, "victory")
    assert W.shots_left(s.character, "handgun") == 15 and any("You reload" in e.text for e in events)


def test_shots_are_saved_and_the_gm_sees_them():
    s = armed("revolver")
    s.character.fired = {"revolver": 4, "longbow": 3, "rifle": 99, "nonsense": 1}
    s.character.sanitize()
    assert s.character.fired == {"revolver": 4, "rifle": 5}
    assert "Revolver in hand (2/6 shots)" in s.character.gm_sheet()
    back = GameState.from_dict(s.to_dict())
    assert back.character.fired == {"revolver": 4, "rifle": 5}
    gm_tools.dispatch(s, Dice(), "player_action", {"action": "reload"})
    assert W.shots_left(s.character, "revolver") == 6
    assert "/reload" in commands.help_text(s.character) and "/reload" not in commands.help_text(premade())


def test_modern_guns_only_in_a_world_that_says_guns_yes(tmp_path):
    import shutil

    from quill import naming, worlds
    from tests.test_worlds import MARCHES
    s = armed("longbow")
    out, _ = gm_tools.dispatch(s, Dice(), "change_inventory", {"item": "revolver", "qty": 1})
    assert "isn't in this world" in out and not s.character.find_item("revolver")  # (plain fantasy: no revolvers)
    out, _ = gm_tools.dispatch(s, Dice(), "change_inventory", {"item": "pistol", "qty": 1})
    assert not out.startswith("error")  # (the old pistol is in every world)
    folder = tmp_path / "Gunmetal Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "world.md").write_text((folder / "world.md").read_text().replace("\n", "\nGuns: yes\n", 1))
    world, problems = worlds.read(folder)
    assert problems == [] and world.guns and world.as_saved()["guns"] is True
    worlds.begin(s, world)
    assert naming.current()["guns"]
    out, _ = gm_tools.dispatch(s, Dice(), "change_inventory", {"item": "revolver", "qty": 1})
    assert not out.startswith("error") and s.character.find_item("revolver")
    assert "Modern guns are in this world" in worlds.gm_text(s)
    s.save()
    assert GameState.load(s.save_path()).world["guns"] is True


def test_a_loading_weapon_fires_once_per_action_even_with_extra_attack():
    s = armed("light crossbow", bullets=0)
    s.character.add_item("bolts", 20)
    s.character.add_item("dagger")
    s.character.level = 5  # (a level-5 ranger: Extra Attack, two attacks with the Attack action)
    assert s.character.attacks_per_action == 2
    d, gob = fight(s)
    assert not any(e.kind == "error" for e in combat.player_attack(s, d, gob.name, "light crossbow"))
    assert s.encounter.attacks_left == 1
    again = combat.player_attack(s, d, gob.name, "light crossbow")
    assert again[0].kind == "error" and "Loading weapon" in again[0].text and s.encounter.attacks_left == 1
    gob.range = "close"
    assert not any(e.kind == "error" for e in combat.player_attack(s, d, gob.name, "dagger"))  # (the other attack)
    s.encounter.extra_actions = 1  # (Action Surge: a new action, a new shot)
    gob.range = "far"
    assert not any(e.kind == "error" for e in combat.player_attack(s, d, gob.name, "light crossbow"))


def test_an_enemy_with_a_gun_reloads_with_its_bonus_action_and_shoots_on(tmp_path):
    import shutil

    from quill import naming, worlds
    from tests.test_worlds import MARCHES
    s = armed("longbow")
    out = combat.start_combat(s, Dice(), [{"kind": "gunman", "custom": {"hp": 20, "gun": "shotgun"}}])
    assert out[0].kind == "error" and "Guns: yes" in out[0].text  # (plain fantasy: no shotguns)
    folder = tmp_path / "Gunmetal Marches"
    shutil.copytree(MARCHES, folder)
    (folder / "world.md").write_text((folder / "world.md").read_text().replace("\n", "\nGuns: yes\n", 1))
    worlds.begin(s, worlds.read(folder)[0])
    assert naming.current()["guns"]
    d = Dice(Scripted([20, 1] + [1] * 200))  # (the hero first; then every shot misses)
    stats = {"hp": 20, "dex": 14, "attack_bonus": 4, "gun": "shotgun", "multiattack": 3}
    combat.start_combat(s, d, [{"kind": "gunman", "range": "far", "custom": stats}])
    gunman = s.encounter.enemies()[0]
    atk = gunman.attacks[0]
    assert (atk["name"], atk["damage"], atk["ranged"], atk["reload"]) == ("Shotgun", "2d6+2", True, 2)
    texts = []
    for _ in range(2):
        s.encounter.action_used = True
        texts += [e.text for e in commands.handle(s, d, "/end").events]
    shots = sum("Gunman[/] · Shotgun" in t for t in texts)
    assert shots == 6 and sum("reloads its Shotgun" in t for t in texts) == 2  # (2, reload, 1; then 1, reload, 2)
    gunman.multiattack = 5  # (more shots than two loads)
    s.encounter.action_used = True
    texts = [e.text for e in commands.handle(s, d, "/end").events]
    assert sum("Gunman[/] · Shotgun" in t for t in texts) == 2  # (reload, 2 shots: one reload a turn)
    assert any("is empty: it reloaded already this turn" in t for t in texts)
    s.save()
    back = GameState.load(s.save_path())
    assert back.encounter.enemies()[0].attacks[0]["fired"] == atk["fired"]
