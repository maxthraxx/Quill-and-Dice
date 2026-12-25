"""The game's lines say "you" for whoever the player is playing. When something happens to the other one (a monster
goes for the partner, the GM hurts the hero while the partner's turn is on), its lines are told about them
instead: "vs your AC" -> "vs Wisp's AC", "You are prone. You're on the ground" -> "Wisp is prone. They're on the
ground". The first mention in a line is their name, the rest their pronouns (they, she or he; for any other
pronouns, always the name, so the game never guesses). The GM's line, which says "PC", gets their name."""

from __future__ import annotations

import re

from .events import Event

# subject, object, possessive, reflexive, and whether the verb after it is plural ("they are", "she is")
KNOWN = {"they": ("they", "them", "their", "themself", True), "she": ("she", "her", "her", "herself", False),
         "he": ("he", "him", "his", "himself", False)}
# Words that, after "you", show it's the subject ("you take", "if you drop"); anything else, "you" is the object.
MODALS = {"can", "can't", "cannot", "could", "couldn't", "will", "won't", "would", "wouldn't", "must", "may",
          "might", "should", "shouldn't", "need", "needn't"}
IRREGULAR = {"are": "is", "were": "was", "have": "has", "do": "does", "aren't": "isn't", "weren't": "wasn't",
             "haven't": "hasn't", "don't": "doesn't", "go": "goes"}
VERBS = MODALS | set(IRREGULAR) | {
    "fail", "drop", "finish", "take", "turn", "throw", "regain", "keep", "make", "lose", "spend", "get", "stand",
    "move", "fall", "cling", "feel", "see", "hear", "resist", "struggle", "walk", "roll", "start", "succeed",
    "avoid", "try", "break", "shake", "dodge", "slip", "sink", "float", "catch", "land", "wake", "come", "stay",
    "hold", "breathe", "notice", "die", "gain", "suffer", "recover", "escape", "pull", "push", "hit", "miss",
    "attack", "save", "fly", "swim", "crawl", "end", "begin", "use", "cast", "lie", "rise", "freeze", "burn",
    "choke", "drown", "reel", "stagger", "collapse", "vanish", "return", "snap", "jolt", "shrug", "manage",
    "count", "act", "know", "want", "look", "seem", "become", "remain", "sense"}


def _s(verb: str) -> str:
    low = verb.lower()
    if low in IRREGULAR:
        out = IRREGULAR[low]
    elif low in MODALS:
        out = low
    elif re.search(r"(s|sh|ch|x|z|o)$", low):
        out = low + "es"
    elif re.search(r"[^aeiou]y$", low):
        out = low[:-1] + "ies"
    else:
        out = low + "s"
    return out.capitalize() if verb[:1].isupper() else out


def _cap(word: str, like: str) -> str:
    return word[:1].upper() + word[1:] if like[:1].isupper() else word


_WORD = re.compile(r"\b([Yy]ourself|[Yy]ou're|[Yy]our|[Yy]ou)\b(?:(\s+)((?:already|also|still|now|just|only|never|"
                   r"barely|automatically)\s+)?([A-Za-z']+))?")
# After one of these, "you" is the object, whatever comes next ("attacks against you have advantage").
PREPOSITIONS = {"against", "at", "on", "to", "over", "with", "from", "for", "near", "beside", "toward", "towards",
                "past", "into", "inside", "around", "onto", "upon", "behind", "by", "of", "about", "through"}


def told_about(text: str, name: str, pronouns: str) -> str:
    """The line, told about them instead of to "you"."""
    if not text or not re.search(r"\b[Yy]ou", text):
        return text
    known = KNOWN.get((pronouns or "they/them").split("/")[0].strip().lower())
    named = [False]
    single = [False]  # (this sentence's subject is singular: "Wisp drops ... and falls")

    def subject(like: str) -> tuple[str, bool]:
        """Who's doing it: their name the first time (a singular verb), then their pronoun."""
        if not named[0] or not known:
            named[0] = True
            single[0] = True
            return name, False
        single[0] = single[0] or not known[4]
        return _cap(known[0], like), known[4]

    def swap(m: re.Match) -> str:
        word, gap, adverb, nxt = m.group(1), m.group(2) or "", m.group(3) or "", m.group(4) or ""
        low, rest = word.lower(), gap + adverb + nxt
        if low == "yourself":
            return (known[3] if known else name) + rest
        if low == "your":
            if not named[0] or not known:
                named[0] = True
                return f"{name}'s" + rest
            return _cap(known[2], word) + rest
        if low == "you're":
            who, plural = subject(word)
            return (f"{who}'re" if plural else f"{who} is") + rest
        before = re.search(r"([A-Za-z']+)\s*$", m.string[:m.start()])
        after_preposition = bool(before and before.group(1).lower() in PREPOSITIONS)
        if (nxt.lower() in VERBS or adverb) and not after_preposition:  # (you take -> Wisp takes, they take)
            who, plural = subject(word)
            if nxt.lower() in MODALS:  # ("she can't move or act": the verbs after it stay as they are)
                single[0] = False
            return f"{who}{gap}{adverb}{nxt if plural else _s(nxt)}"
        if not named[0] or not known:  # (the object: "hits you", "against you")
            named[0] = True
            return name + rest
        return known[1] + rest

    out = []
    for sentence in re.split(r"([.!?](?:\[[^\]]*\])*\s+)", text):  # (a sentence, then its stop and space)
        single[0] = False
        told = _WORD.sub(swap, sentence)
        if single[0]:  # ("... and fall unconscious" -> "and falls")
            told = re.sub(r"\b(and|or|then) ([a-z']+)\b", lambda m: f"{m.group(1)} {_s(m.group(2))}"
                          if m.group(2) in VERBS and m.group(2) not in MODALS else m.group(0), told)
        out.append(told)
    return "".join(out)


def gm_about(text: str | None, name: str) -> str | None:
    """The GM's line, which calls the one it happened to "PC", with their name (it has both sheets)."""
    return re.sub(r"\bPC\b", name, text) if text else text


def about(events: list[Event], name: str, pronouns: str) -> list[Event]:
    """These events, told about someone the player isn't playing right now (in place, and returned)."""
    for e in events:
        e.text = told_about(e.text, name, pronouns)
        e.gm = gm_about(e.gm, name)
    return events
