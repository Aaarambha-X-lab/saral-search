"""Tools an agent can call, generated from the capability contract.

Tools, not endpoints. An agent picks a tool by its DESCRIPTION, so the
description is the interface -- and the parameters are generated from the
contract rather than hand-written, because a hand-written tool schema is one
more thing that drifts from the engine it describes.

⚠️ Scope. This is the TOOL LAYER: definitions and dispatch, served over HTTP in
the shape MCP's tools/list and tools/call take. It is not an MCP transport --
stdio would be a thin adapter over this, and it needs a dependency that a
self-hosting customer would have to accept. The half that carries the value and
the risk is here.

🔴 Every tool runs through the QUERY PIPELINE, never straight to Solr. A second
retrieval path is a second set of bugs and a fourth place a merchandiser's
exclusion can leak -- and search itself was found not honouring that exclusion on
2026-08-16, so the concern is measured rather than theoretical.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from csearch.capability.contract import Contract

# The capability contract's value shapes, in JSON Schema's vocabulary.
_JSON_TYPE = {
    "string": "string", "text": "string", "boolean": "boolean",
    "integer": "integer", "number": "number", "date": "string",
}


@dataclass(frozen=True)
class ToolDef:
    name: str
    description: str
    input_schema: dict

    def as_dict(self) -> dict:
        return {"name": self.name, "description": self.description,
                "input_schema": self.input_schema}


def tool_definitions(contract: Contract) -> list[ToolDef]:
    """The tools this deployment offers, shaped by what it can actually do."""
    filters = {
        name: {"type": _JSON_TYPE.get(shape, "string"),
               "description": f"Filter on {name}."}
        for name, shape in sorted(contract.value_shapes.items())
    }

    unsupported = "; ".join(f"{k}: {v}" for k, v in contract.unsupported.items())

    return [ToolDef(
        name="search_products",
        # The description is the interface. It says what this CANNOT do, because
        # an agent that knows there is no recommendations endpoint asks
        # elsewhere, and one that finds out by 404 has wasted the shopper's turn.
        description=(
            "Search a product catalogue and return products with enough detail "
            "to cite: title, identifier, price and availability. Supports "
            f"{', '.join(contract.query_modes)} retrieval. "
            f"NOT supported -- {unsupported}."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string",
                          "description": "What the shopper is looking for."},
                "filters": {
                    "type": "object",
                    "description": "Exact-match filters. Only these fields are "
                                   "filterable, and the types are enforced.",
                    "properties": filters,
                    "additionalProperties": False,
                },
                "limit": {"type": "integer", "default": 10,
                          "description": "How many products to return."},
                "semantic": {"type": "boolean", "default": False,
                             "description": "Use vector retrieval as well as "
                                            "lexical. Better for descriptive "
                                            "queries, slower."},
            },
            # 🔴 No tenant_id. A tool that accepts one is a door into every
            # catalogue; the tenant comes from the credential, as it does for
            # /search and for the feed.
            "required": ["query"],
            "additionalProperties": False,
        },
    )]


def product_for_agent(hit) -> dict:
    """What an agent needs to RECOMMEND a product.

    A result it cannot cite is a result that does not exist: it needs a title to
    say, an identifier to link, a price to compare and availability to know
    whether recommending it wastes the shopper's time.
    """
    display = {}
    raw = hit.fields.get("display_min_s")
    if raw:
        try:
            display = json.loads(raw)
        except (ValueError, TypeError):
            display = {}
    return {
        "doc_id": hit.doc_id,
        "sku": hit.fields.get("sku"),
        "title": display.get("title"),
        "brand": hit.fields.get("brand_exact"),
        "price": display.get("price"),
        # A bare number is not comparable across a multi-currency catalogue,
        # and "compare these prices" is the whole reason an agent asked.
        "currency": display.get("currency"),
        # Present only when the product is discounted, so an agent can say so.
        "list_price": display.get("list_price"),
        "image": display.get("image"),
        # Never defaulted to "in_stock". An agent recommending something
        # unbuyable is worse than one recommending nothing, and a cheerful
        # default is how that happens.
        "availability": hit.fields.get("availability_s"),
        "score": hit.score,
    }
