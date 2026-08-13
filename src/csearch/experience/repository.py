from typing import Protocol, runtime_checkable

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

    def put(self, page: Page) -> None: ...

    def get_by_trigger(
        self, tenant_id: str, site_id: str, trigger: PageTrigger
    ) -> Page | None: ...

    def list_active(self, tenant_id: str, site_id: str) -> list[Page]: ...
