from csearch.audit.model import Actor
from csearch.experience.model import Page
from csearch.experience.registry import CartridgeRegistry, validate_page
from csearch.experience.repository import PageRepository
from csearch.experience.trigger import PageTrigger


class PageService:
    """The ONE way a page is written.

    `validate_page` used to be called in `api/app.py`, at the API boundary. That
    was correct for exactly as long as the API was the only writer. The
    merchandiser workbench is the second one, and a view calling
    `store.put(page)` directly would have stored an unrenderable page that failed
    later on a shopper's request with no clue which page caused it -- which is
    precisely the failure `put_page`'s own docstring says it exists to prevent.

    This is trap #8 in CLAUDE.md wearing a new costume: the tenant filter that
    lived in one code path and not the other. Validation placed at *an* entry
    point is correct only until a second entry point exists.

    Takes the registry as an argument rather than reaching for the default, for
    the same reason `validate_page` does: a per-tenant or per-deployment
    cartridge set stays possible without redesigning anything.
    """

    def __init__(self, pages: PageRepository, registry: CartridgeRegistry) -> None:
        self._pages = pages
        self._registry = registry

    def save(self, page: Page, actor: Actor) -> Page:
        """Validate, THEN write, and record WHO.

        `actor` is required rather than defaulted. An audit entry with an
        unknown actor answers none of the questions an audit exists to answer,
        and a default would make "we could not determine who" indistinguishable
        from a real one.

        The order is the whole point. A store that has already been written to
        cannot be un-written by raising afterwards, so a validate-after-write
        version would leave exactly the broken page this class exists to refuse.
        """
        validate_page(page, self._registry)
        self._pages.put(page, actor=actor)
        return page

    def delete(
        self, tenant_id: str, site_id: str, trigger: PageTrigger, actor: Actor
    ) -> None:
        """Removal needs no validation, but it belongs here anyway: a caller that
        had to reach past the service to delete would soon reach past it to
        write."""
        self._pages.delete(tenant_id, site_id, trigger, actor=actor)
