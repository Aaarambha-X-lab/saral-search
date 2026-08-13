"""Page templates: which zones a page_type has, and what may go in each.

Phase 3a of the workbench. The template is the baseplate and the widgets are the
Lego: the editor's palette offers only what the focused zone allows, so an
invalid combination is impossible to author rather than merely rejected
afterwards.

Deliberately mirrors registry.py, including the choice of an INSTANCE over a
module-level dict. Same two reasons: a test that registers a template must not
change production behaviour process-wide, and a per-tenant template set must
stay possible without redesigning anything.
"""

from pydantic import BaseModel, Field, model_validator

from csearch.experience.registry import default_registry
from csearch.experience.trigger import PageType


class UnknownTemplateError(KeyError):
    """No template for a page_type.

    A distinct type, not a bare KeyError, so the workbench can render "this page
    type has no template" instead of failing three frames away on None.
    """


class DuplicateTemplateError(ValueError):
    """A page_type was registered twice."""


class PageTemplate(BaseModel):
    """The zones of one page_type, and the widgets each zone accepts.

    `zones` is ORDERED and that order is the AUTHORING order -- what the editor
    shows top to bottom. It is NOT render order, which stays _ZONE_ORDER in
    PresentStage. Two orders exist, one the merchandiser's and one the shopper's;
    conflating them would silently reorder live pages the first time someone
    reordered a template for editing convenience.

    A zone absent from `allowed` accepts nothing. That is the safe default: a
    zone whose allow-list was forgotten should refuse widgets, not accept every
    type in the registry.
    """

    model_config = {"frozen": True}

    page_type: PageType
    zones: list[str] = Field(min_length=1)
    allowed: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_against_the_cartridge_registry(self) -> "PageTemplate":
        """Validated at CONSTRUCTION, which for the defaults means at import.

        A widget name typo would otherwise produce a palette that is silently
        empty in one zone -- a failure the merchandiser cannot diagnose and will
        not report, because an empty palette looks like a design decision.
        """
        undeclared = set(self.allowed) - set(self.zones)
        if undeclared:
            raise ValueError(
                f"allowed names undeclared zone(s) {sorted(undeclared)}; "
                f"declared zones are {self.zones}"
            )
        known = set(default_registry().names())
        for zone, widgets in self.allowed.items():
            unknown = set(widgets) - known
            if unknown:
                raise ValueError(
                    f"zone {zone!r} allows unregistered widget(s) {sorted(unknown)}; "
                    f"known types: {', '.join(sorted(known))}"
                )
        return self

    def allows(self, zone: str) -> list[str]:
        """What the palette may offer in this zone.

        Returns a COPY. The default registry is process-wide, so a view that
        appended to the returned list would change the palette for every later
        request in that process.

        An unknown zone yields nothing rather than raising: a stale bookmark
        naming a zone that a template edit removed is not an error the
        merchandiser can act on.
        """
        return list(self.allowed.get(zone, ()))


class TemplateRegistry:
    """Templates by page_type. An instance, not a module dict -- see the module
    docstring."""

    def __init__(self) -> None:
        self._templates: dict[str, PageTemplate] = {}

    def register(self, template: PageTemplate) -> None:
        """Refuses to overwrite, for the same reason CartridgeRegistry does: a
        silent overwrite would change what every existing page of that type can
        hold, with nothing in any log to say so."""
        if template.page_type in self._templates:
            raise DuplicateTemplateError(
                f"template for page_type {template.page_type!r} is already registered"
            )
        self._templates[template.page_type] = template

    def get(self, page_type: str) -> PageTemplate:
        try:
            return self._templates[page_type]
        except KeyError:
            raise UnknownTemplateError(
                f"no template for page_type {page_type!r}; "
                f"known: {', '.join(self.names())}"
            ) from None

    def names(self) -> list[str]:
        return sorted(self._templates)

    def all(self) -> list[PageTemplate]:
        return [self._templates[name] for name in self.names()]


# The three widgets that shape RESULTS. Named once so the search-like page types
# cannot drift apart by an edit to one of them.
_RESULTS_WIDGETS = ["pinned_products", "boost_bury", "product_carousel"]

# left_nav is declared with an EMPTY allow-list rather than omitted. The zone
# exists -- guided_navigation belongs there -- but that widget type is not built
# yet (screens spec S4 marks it not built). Declaring the zone and allowing
# nothing says "known, empty" where omitting it would say "no such zone".
_SEARCH_LIKE_ZONES = ["header", "left_nav", "main", "rail", "footer"]
_SEARCH_LIKE_ALLOWED = {
    "header": ["banner"],
    "left_nav": [],
    "main": _RESULTS_WIDGETS,
    "rail": ["banner", "product_carousel"],
    "footer": ["rich_text"],
}


def _build_default() -> TemplateRegistry:
    registry = TemplateRegistry()
    # category and search share a shape deliberately: both are result surfaces
    # differing only in how the result set was chosen, and a merchandiser moving
    # between them should not have to relearn the page.
    registry.register(
        PageTemplate(
            page_type="category",
            zones=list(_SEARCH_LIKE_ZONES),
            allowed=dict(_SEARCH_LIKE_ALLOWED),
        )
    )
    registry.register(
        PageTemplate(
            page_type="search",
            zones=list(_SEARCH_LIKE_ZONES),
            allowed=dict(_SEARCH_LIKE_ALLOWED),
        )
    )
    registry.register(
        PageTemplate(
            page_type="plp",
            zones=["header", "main", "footer"],
            allowed={
                "header": ["banner"],
                "main": _RESULTS_WIDGETS,
                "footer": ["rich_text"],
            },
        )
    )
    # A product page has no result set, so none of the result widgets apply. A
    # carousel in the rail is the "customers also bought" slot.
    registry.register(
        PageTemplate(
            page_type="pdp",
            zones=["header", "main", "rail"],
            allowed={
                "header": ["banner"],
                "main": ["rich_text"],
                "rail": ["product_carousel"],
            },
        )
    )
    # Typeahead is a dropdown, not a page: one zone, and only a curated strip
    # makes sense in it.
    registry.register(
        PageTemplate(
            page_type="typeahead",
            zones=["main"],
            allowed={"main": ["product_carousel"]},
        )
    )
    return registry


_DEFAULT = _build_default()


def default_templates() -> TemplateRegistry:
    """The built-in templates.

    A function, not a bare module attribute, so callers cannot rebind it and so
    the composition root can hand a different registry to anything that accepts
    one as an argument.
    """
    return _DEFAULT
