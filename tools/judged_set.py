"""A judged set with enough distractors to actually discriminate.

WHY THIS FILE EXISTS: the first harness used 2 queries over 4 products and every
configuration scored nDCG@10 = 1.000 -- lexical only, vector only, RRF and
weighted alike. With four documents the right answer has nowhere else to go, so
the measurement could not tell any two systems apart. A metric that cannot
separate a good system from a bad one is not evidence, however precise it looks.

This set is built to break ties on purpose:
  - NEAR MISSES. "running shoe" has a running sandal, a running jacket and a
    walking shoe competing with it. A system that matches on one token ranks
    them wrongly and loses nDCG.
  - VOCABULARY MISMATCH. Several queries use words that appear in NO product
    title ("sneakers", "trainers", "cans"), so lexical scores zero and only the
    vector branch can answer. These are what separate fusion from lexical-only.
  - LEXICAL TRAPS. "chair mat" and "office chair" share a token, so a
    vector-only system that reads them as similar concepts ranks the wrong one.
  - GRADED RELEVANCE, not binary. 3 = what the shopper meant, 2 = they would
    plausibly buy it, 1 = same category, wrong item.

STILL NOT A BENCHMARK. These judgements are authored, not observed from real
shoppers, and 40 products is small. It is good enough to catch a regression and
to rank two candidate configurations against each other; it is not good enough
to quote as production recall. Replace with observed judgements before doing so.
"""

# (sku, title) -- deliberately full of near neighbours
CORPUS: list[tuple[str, str]] = [
    ("S01", "Nike Air Zoom Running Shoe"),
    ("S02", "Adidas Ultraboost Running Shoe"),
    ("S03", "Trail Running Sandal"),
    ("S04", "Waterproof Running Jacket"),
    ("S05", "Leather Walking Shoe"),
    ("S06", "Kids Waterproof Rain Boots"),
    ("S07", "Steel Toe Work Boot"),
    ("S08", "Wireless Bluetooth Headphones"),
    ("S09", "Wired Studio Headphones"),
    ("S10", "Bluetooth Portable Speaker"),
    ("S11", "Noise Cancelling Earbuds"),
    ("S12", "Leather Office Chair"),
    ("S13", "Mesh Ergonomic Office Chair"),
    ("S14", "Office Chair Floor Mat"),
    ("S15", "Standing Desk Converter"),
    ("S16", "Non-stick Frying Pan"),
    ("S17", "Cast Iron Skillet"),
    ("S18", "Stainless Steel Cookware Set"),
    ("S19", "Ceramic Coffee Mug Set"),
    ("S20", "Electric Coffee Grinder"),
    ("S21", "Cordless Drill 20V"),
    ("S22", "Corded Hammer Drill"),
    ("S23", "Drill Bit Set 100 Piece"),
    ("S24", "Adjustable Wrench Set"),
    ("S25", "Red Floral Summer Dress"),
    ("S26", "Blue Denim Jacket"),
    ("S27", "Black Cocktail Dress"),
    ("S28", "Cotton Crew Neck T-Shirt"),
    ("S29", "Memory Foam Mattress"),
    ("S30", "Cooling Gel Pillow"),
    ("S31", "Flannel Bed Sheet Set"),
    ("S32", "Weighted Blanket 15lb"),
    ("S33", "Stainless Steel Water Bottle"),
    ("S34", "Insulated Travel Mug"),
    ("S35", "Yoga Mat Non Slip"),
    ("S36", "Adjustable Dumbbell Set"),
    ("S37", "Resistance Band Kit"),
    ("S38", "Digital Kitchen Scale"),
    ("S39", "Air Fryer 5 Quart"),
    ("S40", "Stand Mixer 5 Quart"),
]

# query -> {sku: graded relevance}. 3 = meant it, 2 = would plausibly buy,
# 1 = right category wrong item.
JUDGEMENTS: dict[str, dict[str, int]] = {
    # Near misses: sandal and jacket share a token but are not shoes.
    "running shoe": {"S01": 3, "S02": 3, "S03": 2, "S05": 1, "S04": 1},
    # Vocabulary mismatch: "sneakers" appears in no title at all.
    "sneakers": {"S01": 3, "S02": 3, "S05": 2, "S03": 1},
    # Lexical trap: the floor mat shares both tokens with the chairs.
    "office chair": {"S12": 3, "S13": 3, "S14": 1},
    "ergonomic seating": {"S13": 3, "S12": 2},
    # "cans" is slang no title contains.
    "headphones": {"S08": 3, "S09": 3, "S11": 2, "S10": 1},
    "wireless earbuds": {"S11": 3, "S08": 2, "S09": 1},
    "power drill": {"S21": 3, "S22": 3, "S23": 2, "S24": 1},
    "cordless tools": {"S21": 3, "S22": 1},
    "frying pan": {"S16": 3, "S17": 3, "S18": 2},
    "cookware": {"S18": 3, "S16": 2, "S17": 2, "S39": 1},
    "coffee": {"S19": 3, "S20": 3, "S34": 2},
    "summer dress": {"S25": 3, "S27": 2, "S28": 1},
    "mattress": {"S29": 3, "S31": 2, "S30": 1},
    "home gym equipment": {"S36": 3, "S37": 3, "S35": 2},
    "rain boots": {"S06": 3, "S07": 2, "S04": 1},
}

__all__ = ["CORPUS", "JUDGEMENTS"]
