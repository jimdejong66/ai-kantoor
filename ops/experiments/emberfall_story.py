"""Emberfall episodes (Jim's series, 16 Dec 2026). One entry per part: the shots the pilot engine renders.

Shot = (voice, line, picture, kind). voice: n = narrator, r = Rook. kind: img = new picture, rook = Rook from his
fixed reference picture (same face every part), anim = 5 s animation that starts from the picture of shot `anim_from`.
Parts 1-2 are written here by hand; later parts are written by Claude (emberfall_writer) and saved as JSON in
data/emberfall/scripts/partN.json, in the same shape plus a 'char' and 'motion' per shot. `shots(n)` turns both
into one list of dicts for the render engine (hybrid: only the hook, the cliffhanger and 1 action shot move).
Our own world: no names, places, looks or lines from existing series or games."""
import json
from pathlib import Path

WORLD = ("a cold medieval mountain kingdom, slate roofs dusted with snow, stone town square, "
         "heraldic banners, torchlight and grey winter sky")
ROOK_LOOK = ("Rook, an 18-year-old tailor's apprentice, lean, messy dark brown hair, grey-green eyes, "
             "thin scar through his left eyebrow, patched mustard-brown linen tunic, "
             "a leather measuring cord around his neck")
ALDRIC_LOOK = ("Aldric Vane, a young nobleman with slicked-back dark auburn hair and a sharp cold face, black fur-trimmed "
               "coat with a gold ember-shaped clasp, a small slate-blue dragon perched on his shoulder")
WARDEN_LOOK = "a Bone Warden knight in bone-white plate armour with a ridged skull-like helm and a long grey cloak"
CINDER_LOOK = ("Cinder, a tiny newborn dragon hatchling the size of a cat, charcoal-grey scales with glowing orange "
               "ember cracks, bright amber eyes")
FATHER_LOOK = "Rook's father Tomas, a thin grey-bearded tailor in a worn apron, spectacles, needle cushion on his wrist"
EGG = "a plain dull grey egg the size of a melon, with faint hairline cracks"
ELOWEN_LOOK = ("Princess Elowen, 18, long copper-red braid, freckles, sharp green eyes, dark green riding coat with a "
               "silver ember brooch, a sleek silver dragon the size of a horse at her side")

# Fixed characters (Jim 16 Dec: same look in every part). Key = file name of the reference picture in
# assets/characters/ (or sent with /karakter in Telegram). Without a picture, the engine makes one portrait once
# from this description and keeps reusing it.
CHARACTERS = {
    "rook": ROOK_LOOK,
    "cinder": CINDER_LOOK,
    "aldric": ALDRIC_LOOK,
    "tomas": FATHER_LOOK,
    "warden": WARDEN_LOOK,
    "elowen": ELOWEN_LOOK,
}

# Story bible for the scriptwriter (Jim's own story, 16 Dec 2026; kept in the concept doc too).
BIBLE = """EMBERFALL: an original animated fantasy series for YouTube Shorts (60-75 s per part, 9:16).
World: Emberfall, a cold medieval mountain kingdom. Every child is born with an egg; on the 18th birthday it hatches
and the creature decides your rank for life: Dust (worms), Iron (beetles, wolves), Silver (hawks), Gold (great beasts),
Ember (dragons, only ever nobles). The Bone Wardens (bone-white armour) keep order; the High Warden leads them.
Hero: Rook (18), a tailor's son from the lower town, dry humour, stubborn, always looked down on for his birth.
His egg hatched Cinder, a tiny charcoal-grey dragon with glowing ember cracks: the first dragon a commoner ever got.
Rival: Aldric Vane, cold noble with a slate-blue dragon, accuses Rook of stealing the egg.
Father: Tomas, the tailor. Later love interest: Princess Elowen (silver dragon), who sees Rook as a person.
Arc over 4 seasons: from tailor to king. Season 1 = the Ascension Trials (to prove the dragon chose him and to join the
elite Ember Court). Secret revealed slowly: for centuries the Hatchery has swapped dragon eggs away from common
children to keep dragons for the nobles. Rook is NOT a hidden prince; the point is that commoners were robbed.
Tone: fast, emotional, a cliffhanger at the end of every part, simple words, no gore, family friendly."""


EPISODES = {
    1: {
        "title": "THE TAILOR'S EGG",
        "yt_title": "He Was Supposed to Get a Worm… #shorts",
        "next": "PART 2\\NFRIDAY",  # Jim 16 Dec: Part 1 goes live today, Part 2 on Friday
        "slam": (8, "RANK:\\NEMBER"),
        "anim_from": 5,
        "keywords": {"EGG", "DRAGONS", "RULE", "ROOK", "HOT", "WARDENS", "EMBER", "SILENT", "EMBERFALL", "EVERYONE"},
        "shots": [
            ("n", "In Emberfall, you're born with an egg. On your eighteenth birthday, it decides who you are.",
             f"close-up of {EGG} resting on a wooden tailor's table between needles, thread spools and folded cloth", "img"),
            ("n", "Worms dig. Wolves trade. Dragons rule.",
             f"wide shot of a crowded town square in {WORLD}, rows of 18-year-olds each holding an egg, "
             "nobles in rich furs watching from a high stone balcony", "img"),
            ("r", "I'm Rook. Tailor's son. Everyone already knows what I'll get.",
             f"{ROOK_LOOK}, sitting in a small cluttered tailor workshop, needle and thread in hand, the grey egg on the "
             "bench beside him, he looks up at the camera with a tired half smile", "rook"),
            ("n", "A beetle. A hawk. Another worm. The crowd loves it.",
             "town square, eggs cracking open in young people's hands, a shiny black beetle and a brown hawk emerging, "
             "the crowd laughing and cheering", "img"),
            ("n", "Up there, the nobles wait for their dragons. They always get them.",
             f"{ALDRIC_LOOK}, standing on a high stone balcony above the square, looking down with a smug smirk", "img"),
            ("r", "Then my egg got hot. Too hot.",
             f"{ROOK_LOOK}, standing in the snowy town square, holding the grey egg in both hands as it glows bright "
             "orange from inside through its cracks, his face lit orange, eyes wide with shock", "rook"),
            ("n", "The Wardens don't like surprises.",
             f"{WARDEN_LOOK} stepping forward through the crowd in the town square, gloved hand on the hilt of his sword",
             "img"),
            ("r", "Oh no. Not here... not in front of everyone!",  # Jim 16 Dec: "no, no, no" sounded robotic
             "the glowing egg cracks open in the young man's hands, bright sparks and embers burst out, "
             "the crowd behind him flinches back, camera slowly pushes in", "anim"),
            ("n", "Rank: Ember.",
             f"extreme close-up of {CINDER_LOOK}, sitting in broken eggshell, wisps of smoke", "img"),
            ("n", "And the whole square went silent.",
             f"close-up of {ALDRIC_LOOK}, his face twisted in fury, knuckles white on the balcony railing", "img"),
        ],
    },
    2: {
        "title": "ACCUSED",
        "yt_title": "They Said He Stole the Dragon… #shorts",
        "next": "PART 3\\NMONDAY",
        "slam": (6, "THE\\NTRIALS"),
        "anim_from": 3,
        "keywords": {"THIEF", "STOLE", "DRAGON", "CINDER", "TRIALS", "WIN", "BURNS", "ROOK", "NOBODY", "SURVIVED"},
        "shots": [
            ("n", "A tailor's son with a dragon. In Emberfall, that's not a miracle. That's a crime.",
             f"{CINDER_LOOK} perched on the shoulder of a young man in a mustard-brown tunic, in the silent snowy town "
             f"square of {WORLD}, hundreds of people staring", "img"),
            ("n", "Aldric didn't wait. Thief, he said. That egg was stolen from a noble house.",
             f"{ALDRIC_LOOK}, pointing down from the stone balcony with an outstretched arm, shouting, nobles behind him "
             "murmuring", "img"),
            ("r", "I didn't steal anything. It's been on our shelf for eighteen years!",
             f"{ROOK_LOOK}, standing in the snowy town square, shielding a tiny glowing grey dragon against his chest, "
             "angry and scared, crowd around him", "rook"),
            ("n", "Two Wardens grabbed his arms.",
             f"two Bone Warden knights in bone-white plate armour seizing a young man in a mustard-brown tunic by the arms "
             "in the snowy town square, a tiny charcoal-grey dragon on his shoulder baring its teeth", "img"),
            ("n", "Cinder had other plans.",
             "the tiny charcoal-grey dragon hatchling spits a burst of sparks and small flames at the gauntlet of a "
             "bone-armoured knight, the knight recoils, embers swirling, camera slowly pushes in", "anim"),
            ("n", "Then a voice from the stands. The High Warden.",
             "an old towering High Warden in ornate bone armour with a long white beard and a staff topped with a dragon "
             "skull, raising one hand for silence on a stone stage above the square", "img"),
            ("n", "If the dragon chose him, let him prove it. In the Trials.",
             "a huge stone arena carved into a snowy mountain, empty stands, torches and banners, seen from above at dusk",
             "img"),
            ("n", "Win, and the dragon is yours. Lose, and it burns.",
             f"close-up of {CINDER_LOOK}, looking up with big worried eyes, reflected firelight", "img"),
            ("r", "Dad... what do I do?",
             f"{ROOK_LOOK} and {FATHER_LOOK} standing together in their small dim tailor workshop at night, the father's "
             "hand on Rook's shoulder, both looking worried", "rook"),
            ("n", "Nobody from the lower town has ever survived the first round.",
             f"{ALDRIC_LOOK}, in a dark stone hall, smiling coldly while stroking his small slate-blue dragon", "img"),
        ],
    },
}


def script_file(n: int) -> Path:
    from ops.workflows import config
    return config.DATA / "emberfall" / "scripts" / f"part{n}.json"


def has_script(n: int) -> bool:
    return n in EPISODES or script_file(n).exists()


def episode(n: int) -> dict:
    if n in EPISODES:
        return EPISODES[n]
    ep = json.loads(script_file(n).read_text())
    ep["slam"] = tuple(ep["slam"]) if ep.get("slam") else (-1, "")
    ep["keywords"] = set(ep.get("keywords") or [])
    ep["shots"] = [tuple(s) if isinstance(s, list) else s for s in ep["shots"]]
    return ep


def _char_of(kind: str, picture: str) -> str | None:
    if kind in CHARACTERS:
        return kind
    for key, look in CHARACTERS.items():
        if look in picture:
            return key
    low = picture.lower()
    return "cinder" if "dragon hatchling" in low or "cinder" in low else None


def shots(n: int) -> list[dict]:
    """The shots of part n as dicts: voice, line, picture (still prompt), char (fixed character on the picture or
    None), still_from (reuse the still of another shot), animate (True = 5 s image-to-video) and motion (what moves).
    Hybrid (Jim 16 Dec): the first shot (hook) and the last shot (cliffhanger) always move, plus at most one action
    shot in the middle; the rest are stills with soft cross-fades."""
    ep = episode(n)
    out = []
    for i, s in enumerate(ep["shots"]):
        if isinstance(s, dict):  # written by Claude
            out.append({"voice": s["voice"], "line": s["line"], "picture": s["picture"],
                        "char": s.get("char") if s.get("char") in CHARACTERS else None, "still_from": None,
                        "animate": bool(s.get("action")), "motion": s.get("motion") or ""})
            continue
        voice, line, picture, kind = s
        if kind == "anim":  # hand-written parts: the animation starts from the picture of shot anim_from
            src = ep["anim_from"]
            k = ep["shots"][src][3]
            out.append({"voice": voice, "line": line, "picture": ep["shots"][src][2], "char": _char_of(k, ep["shots"][src][2]),
                        "still_from": src, "animate": True, "motion": picture})
        else:
            out.append({"voice": voice, "line": line, "picture": picture, "char": _char_of(kind, picture),
                        "still_from": None, "animate": False, "motion": ""})
    middle = [i for i, s in enumerate(out) if s["animate"] and 0 < i < len(out) - 1]
    for i in middle[1:]:  # at most one action shot in the middle
        out[i]["animate"] = False
    for i in (0, len(out) - 1):
        out[i]["animate"] = True
        out[i]["motion"] = out[i]["motion"] or ("slow cinematic camera push-in, subtle natural movement, "
                                                "hair and cloth moving, embers drifting")
    return out
