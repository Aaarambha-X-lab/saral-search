"""Resolve unknown query words against the catalogue's OWN attribute values.

WHY THIS EXISTS. A shopper types "blackish shoes" and gets nothing. The
alternatives all fail:

  - lexical: `blackish` appears in no title. 0 results.
  - stemming: no English stemmer strips `-ish` -- not Porter, not Porter2, not
    KStem, and certainly not EnglishMinimalStem, which only removes plurals.
  - the speller: `blackest` is 2 edits from `blackish` and `black` is 3, so on
    an 8-character word `black` is not even a candidate. It suggested
    "blackest", which is worse than nothing.
  - whole-query semantic: MEASURED, it returned "Racism without Racists:
    Color-Blind Racism" four times. Embeddings capture TOPIC similarity, and
    "blackish" is topically near "black" the subject, not black the colour.
  - manual synonyms: they work, and they do not scale. Nobody is going to hand
    write blackish, greenish, reddish, smallish, largish, off-white, charcoal.

What DOES work is matching the unknown word against the values the catalogue
actually holds. Measured over 40 real colour values:

    blackish -> black 0.914   greenish -> Green 0.914   reddish -> Red 0.921
    dark     -> Black 0.921   navy blue -> Navy 0.912   off white -> white 0.929

Three properties make this safe where whole-query semantic was not:
  1. It cannot invent. The only possible outputs are values that exist in the
     index, so it can be wrong but never hallucinate.
  2. It is automatic. The vocabulary is the catalogue's own facet values, so a
     new colour needs no work at all.
  3. It is explainable. `diag` records "blackish -> attr_s_color: black".
"""

import pytest

from csearch.query.attributes import AttributeVocabulary, resolve


class _FakeEmbedder:
    """Deterministic stand-in: colour words that share a prefix are near.

    A real embedder is exercised in the live test at the bottom of this file;
    here the point is the RESOLUTION LOGIC -- thresholds, no-match behaviour,
    and the refusal to touch words the index already knows.
    """

    def _encode(self, texts):
        import math

        out = []
        for t in texts:
            word = t.split(":")[-1].strip().lower()
            # Only the first 5 characters matter, so "black" and "blackish"
            # embed identically. That is the whole point of the stand-in:
            # the real embedding quality is proven by the live test below,
            # and these tests are about the resolution LOGIC.
            v = [0.0] * 5
            for i, ch in enumerate(word[:5]):
                v[i] = (ord(ch) % 13) + 1
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out

    def embed_query(self, q):
        return self._encode([q])[0]


def _vocab(values=("Black", "White", "Red")) -> AttributeVocabulary:
    return AttributeVocabulary(field="attr_s_color", values=list(values))


def test_a_word_the_index_already_knows_is_never_rewritten():
    """The single most important rule. "black" is a real catalogue value; a
    resolver that "helpfully" rewrote it would break a working query."""
    v = _vocab()
    assert resolve("black", [v], _FakeEmbedder(), known_terms={"black"}) is None


def test_an_unknown_word_resolves_to_a_catalogue_value():
    hit = resolve("blackish", [_vocab()], _FakeEmbedder(), known_terms=set())
    assert hit is not None
    assert hit.field == "attr_s_color" and hit.value == "Black"


def test_a_word_close_to_nothing_is_left_alone():
    """Refusing is the correct answer far more often than guessing. A resolver
    that always returns its nearest neighbour will map "kayak" to a colour."""
    hit = resolve("zzzzqqq", [_vocab()], _FakeEmbedder(), known_terms=set(), threshold=0.99)
    assert hit is None


def test_the_threshold_is_enforced_not_advisory():
    v = _vocab()
    assert resolve("blackish", [v], _FakeEmbedder(), known_terms=set(), threshold=0.0) is not None
    assert resolve("blackish", [v], _FakeEmbedder(), known_terms=set(), threshold=1.01) is None


def test_the_best_field_wins_across_several_attributes():
    colour = AttributeVocabulary(field="attr_s_color", values=["Black"])
    size = AttributeVocabulary(field="attr_s_size", values=["Large"])
    hit = resolve("blackish", [colour, size], _FakeEmbedder(), known_terms=set())
    assert hit.field == "attr_s_color"


def test_an_empty_vocabulary_is_not_an_error():
    """A catalogue with no facet values yet must not break search."""
    assert resolve("blackish", [], _FakeEmbedder(), known_terms=set()) is None
    assert resolve("blackish", [AttributeVocabulary(field="f", values=[])],
                   _FakeEmbedder(), known_terms=set()) is None


def test_the_resolution_carries_its_score_for_diagnostics():
    """A merchandiser asking "why did blackish become Black" needs the number,
    not just the answer."""
    hit = resolve("blackish", [_vocab()], _FakeEmbedder(), known_terms=set())
    # cosine of unit vectors can land a hair over 1.0 in float arithmetic
    assert 0.0 < hit.score <= 1.0001


@pytest.mark.live
def test_real_colour_words_resolve_against_a_real_catalogue(solr_url):
    """The measurement that justified building this, pinned as a test.

    Uses the REAL embedder and the REAL facet values. If this ever stops
    holding, the feature is not working however green the unit tests are.
    """
    import pathlib

    model = pathlib.Path("models/multilingual-e5-small-onnx")
    if not (model / "model.onnx").exists():
        pytest.skip("run ./ops/bin/fetch-models.sh first")

    from csearch.enrich.embedder import TextEmbedder

    embedder = TextEmbedder(model)
    vocab = AttributeVocabulary(
        field="attr_s_color",
        values=["Black", "White", "Red", "Green", "Navy", "Charcoal", "Silver"],
    )
    for word, expected in [("blackish", "Black"), ("greenish", "Green"),
                           ("reddish", "Red"), ("off white", "White")]:
        hit = resolve(word, [vocab], embedder, known_terms=set())
        assert hit is not None, f"{word} resolved to nothing"
        assert hit.value == expected, f"{word} -> {hit.value}, expected {expected}"


@pytest.mark.live
def test_the_false_positives_that_forced_the_lexical_gate(solr_url):
    """Every one of these was ACCEPTED by embedding similarity alone.

    Measured over 4,998 real products with 89 colour and 293 brand values:
        kayak    -> brand: Knock Knock  (0.935)
        xyzzy    -> brand: cciyu        (0.920)
        qwertyu  -> brand: cciyu        (0.929)
        blackish -> brand: BLACKMYTH    (0.933)   <- beat color:Black
    The first three are noise: with 293 arbitrary brand strings, the nearest
    neighbour of ANY word scores high by chance. The fourth is worse than noise
    -- a brand genuinely named BLACKMYTH out-scored the colour a shopper meant.
    """
    import pathlib

    model = pathlib.Path("models/multilingual-e5-small-onnx")
    if not (model / "model.onnx").exists():
        pytest.skip("run ./ops/bin/fetch-models.sh first")

    from csearch.enrich.embedder import TextEmbedder

    embedder = TextEmbedder(model)
    vocabs = [
        AttributeVocabulary(field="attr_s_color",
                            values=["Black", "White", "Red", "Green", "Pink", "Grey", "Navy"]),
        AttributeVocabulary(field="brand_exact",
                            values=["BLACKMYTH", "cciyu", "Knock Knock", "Nike",
                                    "Honeywell Ceiling Fans", "Regal Jewelry Displays"]),
    ]

    # Nonsense must be refused, not mapped to whatever happens to be nearest.
    for junk in ("kayak", "xyzzy", "qwertyu"):
        assert resolve(junk, vocabs, embedder, known_terms=set()) is None, \
            f"{junk} was resolved; the lexical gate is not holding"

    # A colour word must reach the COLOUR field even when a brand contains it.
    hit = resolve("blackish", vocabs, embedder, known_terms=set())
    assert hit is not None and hit.field == "attr_s_color" and hit.value == "Black"

    # Spelling variants across both kinds of field.
    for word, field, value in [
        ("greenish", "attr_s_color", "Green"),
        ("pinkish", "attr_s_color", "Pink"),
        ("whitish", "attr_s_color", "White"),
        ("nikee", "brand_exact", "Nike"),
        ("honeywel", "brand_exact", "Honeywell Ceiling Fans"),
    ]:
        hit = resolve(word, vocabs, embedder, known_terms=set())
        assert hit is not None, f"{word} resolved to nothing"
        assert (hit.field, hit.value) == (field, value), f"{word} -> {hit.field}:{hit.value}"
