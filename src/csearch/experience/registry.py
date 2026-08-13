from pydantic import BaseModel

from csearch.experience.model import (
    BannerCartridge,
    BoostBuryWidget,
    Page,
    PinnedProductsWidget,
    ProductCarouselCartridge,
    RichTextCartridge,
)


class UnknownCartridgeError(ValueError):
    """A cartridge type nothing can render.

    A distinct type, not a bare ValueError, so the API can turn it into a 422
    without also swallowing pydantic's validation errors and reporting the
    wrong cause.
    """


class DuplicateCartridgeError(ValueError):
    """A cartridge name was registered twice."""


class CartridgeRegistry:
    """Cartridge types, as an INSTANCE rather than a module-level dict.

    This is the extension point of the whole layer (spec D2a): adding a
    cartridge type -- from a plugin, a CMS, or a customer build -- is a
    register() call, not an edit to shared core state.

    An instance rather than a global for two reasons. A global is process-wide,
    so a test that registers a type would change production behaviour for
    everything else in the process. And a per-tenant or per-deployment registry
    becomes possible later without redesigning anything.
    """

    def __init__(self) -> None:
        self._types: dict[str, type[BaseModel]] = {}

    def register(self, name: str, model: type[BaseModel]) -> None:
        """Add a cartridge type.

        Refuses to overwrite. A silent overwrite would let a late-loading plugin
        redefine 'banner' and change what every existing page renders, with
        nothing in any log to say so.
        """
        if name in self._types:
            raise DuplicateCartridgeError(f"cartridge {name!r} is already registered")
        self._types[name] = model

    def names(self) -> list[str]:
        return sorted(self._types)

    def model_for(self, name: str) -> type[BaseModel]:
        """The pydantic class behind a cartridge type.

        Exists so the workbench can GENERATE its forms from the same models the
        API validates against (spec D2) without reaching into `_types`. Raises
        rather than returning None, with the same message `validate` uses, so an
        unknown type reads identically wherever it is hit.
        """
        model = self._types.get(name)
        if model is None:
            raise UnknownCartridgeError(
                f"unknown cartridge type {name!r}; known types: {', '.join(self.names())}"
            )
        return model

    def validate(self, payload: dict) -> BaseModel:
        """The ONE place a cartridge payload becomes a typed object.

        Every write path comes through here. A second parsing path is how a
        cartridge ends up valid on one endpoint and invalid on another.
        """
        kind = payload.get("type")
        model = self._types.get(kind) if isinstance(kind, str) else None
        if model is None:
            known = ", ".join(self.names())
            raise UnknownCartridgeError(
                f"unknown cartridge type {kind!r}; known types: {known}"
            )
        return model.model_validate(payload)


def _build_default() -> CartridgeRegistry:
    registry = CartridgeRegistry()
    registry.register("banner", BannerCartridge)
    registry.register("rich_text", RichTextCartridge)
    registry.register("product_carousel", ProductCarouselCartridge)
    # Merchandising widgets. These were Effect kinds on rules; in the Endeca
    # model they are widgets a merchandiser places on a page, and a page may
    # carry several (behaviour model §4).
    registry.register("pinned_products", PinnedProductsWidget)
    registry.register("boost_bury", BoostBuryWidget)
    return registry


_DEFAULT = _build_default()


def default_registry() -> CartridgeRegistry:
    """The built-in cartridge types.

    A function, not a bare module attribute, so callers cannot rebind it, and so
    the composition root can hand a different registry to anything that accepts
    one as an argument.
    """
    return _DEFAULT


def validate_page(page: Page, registry: CartridgeRegistry) -> Page:
    """Validate every cartridge on a page against the GIVEN registry.

    Takes the registry as an argument rather than reaching for the default: that
    is what makes a custom or per-tenant cartridge set possible, and it is why
    Page itself does not self-validate.

    Returns the page so it can be used inline at a boundary. The zone and index
    are in the message because "a cartridge is invalid" is not actionable on a
    page carrying twenty of them.
    """
    for zone, cartridges in page.zones.items():
        for index, payload in enumerate(cartridges):
            try:
                registry.validate(payload)
            except UnknownCartridgeError as exc:
                raise UnknownCartridgeError(
                    f"zone {zone!r} item {index}: {exc}"
                ) from exc
            except Exception as exc:
                raise ValueError(f"zone {zone!r} item {index}: {exc}") from exc
    return page
