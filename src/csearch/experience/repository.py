from typing import Protocol, runtime_checkable

from csearch.audit.model import Actor
from csearch.experience.model import Page
from csearch.experience.trigger import PageTrigger

__all__ = ["Page", "PageRepository", "PageTrigger"]


@runtime_checkable
class PageRepository(Protocol):
    """Where authored pages live.

    A Protocol so the store can be replaced: a CMS-backed page store is the
    expected second implementation (spec D2a). PageStage depends on this, never
    on a concrete store, so swapping the backing store touches the composition
    root and nothing else.

    Every method is tenant AND site scoped. Not tidiness -- the tenant filter is
    a security boundary. doc_ids were namespaced while the QUERY was not, once,
    and two tenants sharing a site_id saw each other's products.

    NOTE on @runtime_checkable: isinstance() checks that the METHODS EXIST. It
    does not check signatures or return types, so an object whose get() takes no
    arguments still passes. It is a smoke test, not a contract.
    """

    def put(self, page: Page, actor: Actor | None = None) -> None: ...

    def get_by_trigger(
        self, tenant_id: str, site_id: str, trigger: PageTrigger
    ) -> Page | None: ...

    def list_active(self, tenant_id: str, site_id: str) -> list[Page]: ...

    # list_all and list_active are separate METHODS, not one method with a flag.
    # list_active is what the query pipeline calls; list_all is the workbench's.
    # A boolean argument would put "should this caller see drafts?" at every call
    # site, and the site that gets it wrong shows an unpublished page to a
    # shopper.
    def list_all(self, tenant_id: str, site_id: str) -> list[Page]: ...

    def delete(
        self, tenant_id: str, site_id: str, trigger: PageTrigger, actor: Actor | None = None
    ) -> None: ...
