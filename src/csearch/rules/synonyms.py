import re

from csearch.rules.model import SynonymSet

_TOKEN = re.compile(r"\S+")


def _quoted(term: str) -> str:
    """Multi-word terms stay phrases.

    Unquoted, "running shoe" becomes two loose clauses, and `mm` then counts
    them separately -- quietly changing what MatchAll means for that query.
    """
    return f'"{term}"' if " " in term else term


def _group(terms: set[str]) -> str:
    # Sorted so the same query always produces the same string. An unstable
    # expansion would miss Solr's query cache on every single request.
    return "(" + " OR ".join(_quoted(t) for t in sorted(terms)) + ")"


def _matches(candidate: str, s: SynonymSet) -> set[str] | None:
    """Terms this set contributes when `candidate` is present, or None."""
    if not s.enabled:
        return None
    if s.expansion == "one_way":
        if candidate == s.source:
            return {s.source, *s.terms}
        return None
    if candidate in s.terms:
        return set(s.terms)
    return None


def expand_query(
    query: str, sets: list[SynonymSet], require_all: bool = False
) -> str:
    """Expand a query against the synonym sets. Returns Solr-compatible text.

    Expansion is SINGLE-PASS. If a->b and b->c both exist, a query for `a`
    expands to (a OR b) and stops -- it does not chain on to c. Chained
    expansion is how a synonym file quietly grows until every query matches the
    entire catalogue, and it is very hard to notice because each individual set
    looks reasonable.

    Multi-word sources are matched against the whole query first, so
    "running shoe" is recognised before its individual tokens are.

    `require_all` emits explicit `+` on every clause. This is NOT cosmetic:
    measured against Solr, `(shoe OR sneakers)` with `mm=100%` returns ZERO,
    because edismax applies mm to the OR'd clauses and demands both. Under the
    default MatchAll, enabling a synonym would therefore silently break the
    query it was meant to fix. With explicit operators the same search returns
    2, and `+running +(sandal)` still returns 0, so MatchAll survives.
    """
    if not sets:
        return query

    # Whole-query phrase match first: a multi-word source cannot be found by
    # looking at tokens one at a time.
    prefix = "+" if require_all else ""

    whole = query.strip()
    for s in sets:
        expanded = _matches(whole, s)
        if expanded is not None and any(" " in t for t in expanded):
            return prefix + _group(expanded)

    out: list[str] = []
    changed = False
    for token in _TOKEN.findall(query):
        expanded: set[str] = set()
        for s in sets:
            found = _matches(token, s)
            if found:
                expanded |= found
        if expanded:
            changed = True
            out.append(prefix + _group(expanded))
        else:
            out.append(prefix + token)

    # An untouched query is returned verbatim. Rewriting it with `+` operators
    # anyway would change nothing semantically but would make every query in
    # the logs look expanded, which is a debugging trap.
    if not changed:
        return query
    return " ".join(out)
