import re
import unicodedata

from csearch.model.context import QueryContext

_WS = re.compile(r"\s+")


def strip_accents(text: str) -> str:
    """NFKD then drop combining marks.

    NOTE: this folds 'ñ' to 'n'. The Solr-side Spanish analyzer needs a
    MappingCharFilterFactory that folds Spanish accents but PRESERVES ñ
    (año -> ano is an obscenity). That is an index-side concern handled in a
    later plan when the Spanish analyzer lands. This query-side helper is
    deliberately simple.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class ParseStage:
    name = "parse"

    def run(self, ctx: QueryContext) -> QueryContext:
        normalized = _WS.sub(" ", ctx.input.raw.strip()).lower()
        ctx.derived.corrected = strip_accents(normalized)
        ctx.derived.language = ctx.input.locale.split("-")[0]
        return ctx
