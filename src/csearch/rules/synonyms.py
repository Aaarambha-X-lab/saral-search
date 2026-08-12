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


def expand_query(query: str, sets: list[SynonymSet]) -> str:
    """Expand a query against the synonym sets. Returns Solr-compatible text.

    Expansion is SINGLE-PASS. If a->b and b->c both exist, a query for `a`
    expands to (a OR b) and stops -- it does not chain on to c. Chained
    expansion is how a synonym file quietly grows until every query matches the
    entire catalogue, and it is very hard to notice because each individual set
    looks reasonable.

    Multi-word sources are matched against the whole query first, so
    "running shoe" is recognised before its individual tokens are.
    """
    if not sets:
        return query

    # Whole-query phrase match first: a multi-word source cannot be found by
    # looking at tokens one at a time.
    whole = query.strip()
    for s in sets:
        expanded = _matches(whole, s)
        if expanded is not None and any(" " in t for t in expanded):
            return _group(expanded)

    out: list[str] = []
    for token in _TOKEN.findall(query):
        expanded: set[str] = set()
        for s in sets:
            found = _matches(token, s)
            if found:
                expanded |= found
        out.append(_group(expanded) if expanded else token)
    return " ".join(out)
