"""Did-You-Mean over the index's OWN vocabulary.

Not a dictionary. A catalogue is full of brand names, model codes and material
names no dictionary contains, and a speller that "corrects" Asics to Basics is
worse than having no speller at all -- it converts a working query into a
broken one and tells the shopper it helped.

Two rules follow from that, and both are tested:
  - A term that EXISTS in the index is never corrected, however rare it is.
  - Frequency only breaks ties between equally-close candidates. It never
    promotes a distant popular word over a near rare one.
"""

from dataclasses import dataclass, field


@dataclass
class Vocabulary:
    """Terms observed in the index, with document frequencies."""

    terms: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_terms(cls, terms: dict[str, int]) -> "Vocabulary":
        return cls(terms=dict(terms))

    def __contains__(self, term: str) -> bool:
        return term in self.terms


def _edit_distance(a: str, b: str, cap: int) -> int:
    """Damerau-Levenshtein, bailing out once the distance exceeds `cap`.

    Transposition matters: "hsoe" for "shoe" is one keyboard slip, and plain
    Levenshtein scores it 2, the same as two unrelated errors.
    """
    if abs(len(a) - len(b)) > cap:
        return cap + 1

    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, start=1):
            cur[j] = min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (ca != cb),
            )
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[-1]


def _budget(term: str) -> int:
    """Edit budget by length.

    A 3-character word is one edit from a large slice of any vocabulary, so a
    flat distance of 2 turns short queries into nonsense. Longer words earn a
    bigger budget because there is more evidence in them.
    """
    if len(term) <= 4:
        return 1
    return 2


def suggest(term: str, vocab: Vocabulary) -> str | None:
    """Best correction for one term, or None to leave it alone."""
    # A term the index knows is not a mistake, however rare. This is the rule
    # that protects brand names.
    if term in vocab:
        return None

    cap = _budget(term)
    best: tuple[int, int, str] | None = None
    for candidate, freq in vocab.terms.items():
        distance = _edit_distance(term, candidate, cap)
        if distance > cap or distance == 0:
            continue
        # Closest first; frequency only breaks ties; then alphabetical so the
        # answer is deterministic.
        key = (distance, -freq, candidate)
        if best is None or key < best:
            best = key
    return best[2] if best else None


def suggest_query(query: str, vocab: Vocabulary) -> str | None:
    """Correct a whole query, or None if nothing needed fixing.

    Corrects token by token so a query with one typo keeps its good terms --
    replacing the entire query would throw away the parts that already worked.
    """
    tokens = query.split()
    fixed = [suggest(t, vocab) or t for t in tokens]
    return " ".join(fixed) if fixed != tokens else None
