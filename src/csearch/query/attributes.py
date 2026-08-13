"""Resolve query words against the catalogue's own attribute values.

The scaling answer to "blackish shoes returns nothing". Not stemming (no
English stemmer strips `-ish`), not the speller (`blackest` is closer than
`black`), not whole-query semantic (measured: it returned "Racism without
Racists" for `blackish`), and not hand-written synonyms, which work and do not
scale.

The vocabulary is the catalogue's own facet values, so it grows by itself and
the resolver can only ever produce a value that genuinely exists in the index.
It can be wrong; it cannot invent.
"""

import difflib
from dataclasses import dataclass


def _label(field: str) -> str:
    """`attr_s_color` -> `color`. The FIELD NAME becomes the prefix, so this
    works for size, material, brand and anything else a feed carries -- an
    earlier version hard-coded "color" and would have mapped "large" into the
    colour space."""
    for prefix in ("attr_s_", "attr_ms_", "attr_t_", "attr_i_", "attr_f_", "attr_b_"):
        if field.startswith(prefix):
            return field[len(prefix):].replace("_", " ")
    return field.removesuffix("_exact").removesuffix("_s").replace("_", " ")


@dataclass(frozen=True)
class AttributeVocabulary:
    """One facetable field and the values the catalogue actually holds."""

    field: str
    values: list[str]


def discover(adapter, collection: str, fields: list[str], min_count: int = 3,
             limit: int = 300) -> list[AttributeVocabulary]:
    """Read the vocabularies straight out of the index.

    THIS is what makes the feature scale: nobody writes a list. Colour was only
    the example -- whatever attributes a feed carries (size, material, finish,
    capacity, brand) become resolvable the moment they are indexed, and a new
    value works on the next query with no rule and no deploy.

    `min_count` drops one-off values: a single mistyped colour in one product
    should not become something every query can be pulled towards.
    """
    out: list[AttributeVocabulary] = []
    for field in fields:
        try:
            counts = adapter.facet_values(field, collection, min_count, limit)
        except Exception:
            # A field that does not exist yet is not an error -- a catalogue
            # simply may not carry it. Skipping beats failing every search.
            continue
        if counts:
            out.append(AttributeVocabulary(field=field, values=list(counts)))
    return out


@dataclass(frozen=True)
class Resolution:
    term: str
    field: str
    value: str
    score: float


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _lexical(term: str, value: str) -> float:
    """How much of the SPELLING the two share, best token of a multi-word value.

    This is the half that stops the resolver hallucinating, and it took a
    measurement to learn that. Embedding similarity alone accepted
    `kayak -> Navy`, `qwertyu -> White` and `xyzzy -> cciyu`, because every word
    embeds SOMEWHERE and somewhere is always near something -- with 293 brand
    values the nearest neighbour is high by chance alone.

    What we are actually looking for is a spelling variant of a value the
    catalogue holds, not an arbitrary semantic neighbour. So the embedding
    proposes and the spelling disposes.
    """
    lowered = term.lower()
    return max(
        (difflib.SequenceMatcher(None, lowered, tok).ratio() for tok in value.lower().split()),
        default=0.0,
    )


def resolve(
    term: str,
    vocabularies: list[AttributeVocabulary],
    embedder,
    known_terms: set[str],
    threshold: float = 0.86,
    lexical_floor: float = 0.55,
    combined_floor: float = 0.55,
) -> Resolution | None:
    """Nearest catalogue attribute value for `term`, or None to leave it alone.

    `known_terms` is the index's own vocabulary. A term the index already
    contains is NEVER rewritten -- this is the rule that keeps the feature from
    breaking working queries, and it is the same rule the speller follows.

    Scoring is SEMANTIC x LEXICAL, evaluated over every candidate rather than
    taking the semantic winner and then vetting it. That ordering matters:
    picking first gave `blackish -> BLACKMYTH`, because a brand really is named
    BLACKMYTH and it beat the colour on embedding alone. Combining first puts
    `color: Black` ahead of it.

    All three floors are enforced and all three came from measurement over
    4,998 real products:
      - `threshold` (semantic): below this the word is not plausibly the value
      - `lexical_floor`: kills `kayak -> Navy` and `xyzzy -> cciyu`
      - `combined_floor`: 0.55, the gap between the worst true positive
        (`reddish -> Red`, 0.555) and the best false one
        (`qwertyu -> Regal Jewelry`, 0.498)
    """
    lowered = term.lower()
    if lowered in known_terms:
        return None

    candidates = [(v, value) for v in vocabularies for value in v.values]
    if not candidates:
        return None

    # One query embedding PER FIELD, because the field name is part of the
    # text: "colour: blackish" and "size: blackish" are different questions.
    fields = {v.field for v, _ in candidates}
    query_vecs = {
        f: embedder._encode([f"query: {_label(f)}: {lowered}"])[0] for f in fields
    }
    value_vecs = embedder._encode(
        [f"passage: {_label(v.field)}: {value.lower()}" for v, value in candidates]
    )

    best: Resolution | None = None
    for (vocab, value), vec in zip(candidates, value_vecs, strict=True):
        semantic = _dot(list(query_vecs[vocab.field]), list(vec))
        if semantic < threshold:
            continue
        lexical = _lexical(lowered, value)
        if lexical < lexical_floor:
            continue
        combined = float(semantic) * lexical
        if combined < combined_floor:
            continue
        if best is None or combined > best.score:
            best = Resolution(term=term, field=vocab.field, value=value, score=combined)
    return best
