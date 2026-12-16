"""Emberfall episodes (Jim's series, 16 Dec 2026). One entry per part: the shots the pilot engine renders.

Shot = (voice, line, picture, kind). voice: n = narrator, r = Rook. kind: img = new picture, rook = Rook from his
fixed reference picture (same face every part), anim = 5 s animation that starts from the picture of shot `anim_from`.
Our own world: no names, places, looks or lines from existing series or games."""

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


def episode(n: int) -> dict:
    return EPISODES[n]
