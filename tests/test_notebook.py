"""The GM's hidden notebook: secrets it keeps so a mystery it makes up stays the same, never shown to the player."""

from quill import gm_tools, notebook
from quill.character import premade
from quill.dice import Dice
from quill.gm import recap_prompt, system_prompt, user_blocks
from quill.state import GameState

LENS = "The keeper's son took the lens to pay a gambling debt."


def secret(s, **a):
    return gm_tools.dispatch(s, Dice(), "secret", a)


def test_the_gm_keeps_a_secret_and_it_stays_as_written():
    s = GameState(premade())
    text, events = secret(s, action="keep", name="Who took the lens", answer=LENS)
    assert not text.startswith("error:") and events == []
    assert s.secrets == [{"name": "Who took the lens", "answer": LENS, "revealed": False}]
    again, events = secret(s, action="keep", name="who took the lens", answer="A gull did.")
    assert again.startswith("error:") and "stays as written" in again and events == []
    assert s.secrets[0]["answer"] == LENS
    text, _ = secret(s, action="add", name="The who took the lens", answer="He hid it in the boathouse.")
    assert not text.startswith("error:")
    assert s.secrets[0]["answer"] == LENS + " He hid it in the boathouse."
    text, _ = secret(s, action="revealed", name="Who took the lens")
    assert not text.startswith("error:") and s.secrets[0]["revealed"] is True


def test_nothing_of_the_notebook_reaches_the_screen():
    s = GameState(premade())
    for a in ({"action": "keep", "name": "Who took the lens", "answer": LENS},
              {"action": "keep", "name": "Who took the lens", "answer": "A gull."},  # (a refusal)
              {"action": "add", "name": "Nobody", "answer": "x"},
              {"action": "revealed", "name": "Who took the lens"},
              {"action": "keep", "name": "", "answer": LENS},
              {"action": "keep", "name": 5}):  # (wrong input: refused by its schema)
        assert secret(s, **a)[1] == []
    assert not any("lens" in e["text"].lower() for e in s.log)


def test_the_notebook_is_in_the_gms_state_every_turn_and_saved():
    s = GameState(premade())
    assert "NOTEBOOK" not in s.summary_for_gm()  # (empty: not sent)
    secret(s, action="keep", name="Who took the lens", answer=LENS)
    blocks, _ = user_blocks(s, None, "I look around.", None)
    state = next(b["text"] for b in blocks if b["text"].startswith("<state>"))
    assert "YOUR NOTEBOOK" in state and LENS in state
    loaded = GameState.from_dict(s.to_dict())
    assert loaded.secrets == s.secrets
    assert GameState.from_dict({k: v for k, v in s.to_dict().items() if k != "secrets"}).secrets == []  # (old save)


def test_a_hand_edited_notebook_in_a_save_is_checked():
    d = GameState(premade()).to_dict()
    d["secrets"] = [{"name": "Ok", "answer": "Yes.", "revealed": "yes"}, {"name": 5, "answer": "x"},
                    {"name": "No answer"}, "a line", {"name": " ", "answer": "x"}]
    assert GameState.from_dict(d).secrets == [{"name": "Ok", "answer": "Yes.", "revealed": False}]
    d["secrets"] = "not a list"
    assert GameState.from_dict(d).secrets == []


def test_the_notebook_stays_short():
    s = GameState(premade())
    for n in range(notebook.OPEN_MAX):
        assert not secret(s, action="keep", name=f"secret {n}", answer="x" * 1000)[0].startswith("error:")
    assert all(len(x["answer"]) == notebook.ANSWER_MAX for x in s.secrets)  # (one long word: cut where it must)
    long = "The keeper's son took the lens to pay a gambling debt, and hid it in the boathouse. " * 8
    told, _ = secret(s, action="keep", name="secret 0", answer=long)  # (refused: the name's taken)
    assert told.startswith("error:")
    full, _ = secret(s, action="keep", name="one too many", answer="x")
    assert full.startswith("error:") and "mark one revealed" in full
    secret(s, action="add", name="secret 0", answer="y" * 1000)
    secret(s, action="add", name="secret 0", answer="y" * 1000)
    assert len(s.secrets[0]["answer"]) == notebook.TOTAL_MAX
    too_long, _ = secret(s, action="add", name="secret 0", answer="more")
    assert too_long.startswith("error:")
    for n in range(notebook.OPEN_MAX):  # (found-out ones: only the newest few are kept)
        secret(s, action="revealed", name=f"secret {n}")
    assert [x["name"] for x in s.secrets] == [f"secret {n}" for n in range(5, 10)]
    assert not secret(s, action="keep", name="one too many", answer="x")[0].startswith("error:")


def test_a_long_secret_ends_at_a_full_sentence_and_the_gm_is_told():
    s = GameState(premade())
    one = "The keeper's son took the lens to pay a gambling debt, and hid it in the boathouse."
    told, _ = secret(s, action="keep", name="lens", answer=" ".join([one] * 8))
    kept = s.secrets[0]["answer"]
    assert len(kept) <= notebook.ANSWER_MAX and kept.endswith("boathouse.") and kept.startswith(one)
    assert "too long" in told and "action add" in told
    told, _ = secret(s, action="keep", name="short", answer=one)
    assert "too long" not in told and s.secrets[1]["answer"] == one


def test_the_gm_is_told_to_keep_its_secrets_and_the_recap_keeps_their_clues():
    assert "the secret tool" in system_prompt() and any(t["name"] == "secret" for t in gm_tools.TOOLS)
    s = GameState(premade())
    assert "secrets" not in recap_prompt("", "GM: Hello.", notebook.gm_text(s))
    secret(s, action="keep", name="Who took the lens", answer=LENS)
    prompt = recap_prompt("", "GM: Hello.", notebook.gm_text(s))
    assert LENS in prompt and "point to these" in prompt
