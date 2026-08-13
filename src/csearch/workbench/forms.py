"""Widget forms, GENERATED from the pydantic cartridge models.

Spec D2: the fields a merchandiser fills in are the fields `experience/model.py`
declares. Re-declaring them as Django fields would put one schema in two type
systems, and the drift would show up as a form that accepts something the API
then refuses -- or worse, one that refuses something the API accepts, so the
merchandiser cannot author a page that is perfectly valid.

So the generated Django fields are for RENDERING ONLY. Validation authority stays
with pydantic: `clean()` builds the payload and hands it to
`CartridgeRegistry.validate`, which is the same call `PageService.save` makes.
BoostBuryWidget's "factor must not be 1.0" rule therefore reaches the screen
without being restated anywhere.

Adding a cartridge type gets a form for free. That is the point of the registry
holding a class per type rather than a dispatch table of hand-written forms.
"""

from typing import Any

from django import forms

from csearch.experience.registry import CartridgeRegistry, default_registry

# Fields whose content is long enough that a single-line input is hostile.
_MULTILINE = {"html"}


def _core_type(schema: dict) -> str:
    """The JSON-schema type, seeing through `str | None`.

    pydantic renders an optional field as `anyOf: [{type: string}, {type: null}]`
    rather than as a nullable string, so a naive `schema["type"]` lookup raises a
    KeyError on every optional field in the registry.
    """
    if "type" in schema:
        return schema["type"]
    for option in schema.get("anyOf", []):
        if option.get("type") and option["type"] != "null":
            return option["type"]
    return "string"


def _items_type(schema: dict) -> str:
    if "items" in schema:
        return _core_type(schema["items"])
    for option in schema.get("anyOf", []):
        if option.get("type") == "array":
            return _items_type(option)
    return "string"


class ListField(forms.CharField):
    """An ordered list of strings, entered one per line.

    A Textarea rather than a repeated input because the ORDER is the
    merchandiser's intent for `doc_ids` -- pinned products render in the order
    given -- and dragging text lines is something every editor already does.

    Blank lines are dropped. A trailing newline is a typing artefact, and an
    empty doc_id would be stored, indexed against nothing, and render as a
    missing product with no error.
    """

    widget = forms.Textarea(attrs={"rows": 4, "class": "wb-list"})

    def to_python(self, value: Any) -> list[str]:
        if value in self.empty_values:
            return []
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return [line.strip() for line in str(value).splitlines() if line.strip()]

    def prepare_value(self, value: Any) -> Any:
        if isinstance(value, list):
            return "\n".join(value)
        return value

    def validate(self, value: Any) -> None:
        # Emptiness is checked here rather than left to CharField, whose notion
        # of empty is the empty string and would accept "\n\n" as filled in.
        if self.required and not value:
            raise forms.ValidationError("this field is required")


def _field_for(name: str, schema: dict, required: bool) -> forms.Field:
    kind = _core_type(schema)
    label = schema.get("title") or name.replace("_", " ")
    help_text = schema.get("description", "")

    if kind == "array" and _items_type(schema) == "string":
        return ListField(
            required=required,
            label=label,
            help_text=help_text or "one per line; order is preserved",
        )
    if kind == "number":
        return forms.FloatField(required=required, label=label, help_text=help_text)
    if kind == "integer":
        return forms.IntegerField(required=required, label=label, help_text=help_text)
    if kind == "boolean":
        return forms.BooleanField(required=False, label=label, help_text=help_text)
    if name in _MULTILINE:
        return forms.CharField(
            required=required,
            label=label,
            help_text=help_text,
            widget=forms.Textarea(attrs={"rows": 6}),
        )
    return forms.CharField(required=required, label=label, help_text=help_text)


class WidgetForm(forms.Form):
    """Base for every generated form. `widget_type` is set by the factory."""

    widget_type: str = ""
    registry: CartridgeRegistry

    def clean(self) -> dict:
        """Pydantic has the final word.

        The generated fields have already coerced types and caught missing
        required values -- that is what produces per-field error messages. This
        then runs the real model, so any validator the fields cannot express
        (factor != 1.0, min_length on a list, a future cross-field rule) is
        enforced by the SAME code path the API uses.
        """
        cleaned = super().clean()
        if self.errors:
            # Pydantic would raise on missing keys and its message would be less
            # useful than the per-field errors already collected.
            return cleaned
        payload = self.to_payload()
        try:
            self.registry.validate(payload)
        except Exception as exc:
            raise forms.ValidationError(str(exc)) from exc
        return cleaned

    def to_payload(self) -> dict:
        """The dict to store on the page. `type` is added here, not exposed as a
        field: it is the cartridge's identity, not a merchandiser's choice."""
        payload: dict[str, Any] = {"type": self.widget_type}
        for name in self.fields:
            value = self.cleaned_data.get(name)
            # Omit absent optionals rather than storing nulls, so a stored
            # payload round-trips through the model unchanged.
            if value in (None, "", []):
                continue
            payload[name] = value
        return payload


def widget_form_class(
    widget_type: str, registry: CartridgeRegistry | None = None
) -> type[WidgetForm]:
    """Build the Django form class for a cartridge type.

    Raises UnknownCartridgeError for a type nothing can render, rather than
    returning an empty form that would silently store an unrenderable widget.
    """
    registry = registry or default_registry()
    # model_for raises UnknownCartridgeError with the same message the API uses,
    # so an unknown type reads identically wherever it is hit.
    model = registry.model_for(widget_type)

    schema = model.model_json_schema()
    required = set(schema.get("required", ()))
    attrs: dict[str, Any] = {"widget_type": widget_type, "registry": registry}
    for name, prop in schema.get("properties", {}).items():
        # `type` is a Literal with a default: it identifies the cartridge and is
        # never the merchandiser's to choose.
        if name == "type":
            continue
        attrs[name] = _field_for(name, prop, required=name in required)

    return type(f"{model.__name__}Form", (WidgetForm,), attrs)


def field_specs(registry: CartridgeRegistry | None = None) -> dict[str, list[dict]]:
    """A JSON-serialisable description of every cartridge's fields.

    The editor renders widget forms in the browser, inside a dialog, because a
    round trip per widget would make placing five widgets five page loads. So the
    field list has to cross into JavaScript -- and it is DERIVED from the same
    pydantic models rather than hand-written there, which is the only way the JS
    cannot drift from the API (spec D2).

    The browser gets enough to render and to catch the obvious mistakes. It is
    NOT the authority: `save` revalidates through PageService, so a payload
    assembled by hand still meets the same rules.
    """
    registry = registry or default_registry()
    out: dict[str, list[dict]] = {}
    for name in registry.names():
        schema = registry.model_for(name).model_json_schema()
        required = set(schema.get("required", ()))
        fields = []
        for field_name, prop in schema.get("properties", {}).items():
            if field_name == "type":
                continue
            kind = _core_type(prop)
            fields.append(
                {
                    "name": field_name,
                    "label": prop.get("title") or field_name.replace("_", " "),
                    "kind": "list"
                    if kind == "array"
                    else "number"
                    if kind in ("number", "integer")
                    else "textarea"
                    if field_name in _MULTILINE
                    else "text",
                    "required": field_name in required,
                    # Marks the fields that get a product picker rather than a
                    # free-text box. A merchandiser typing `acme!US!B07X3Y6B1V`
                    # by hand is the failure mode that kills the migration.
                    "picker": field_name == "doc_ids",
                    "help": prop.get("description", ""),
                }
            )
        out[name] = fields
    return out


def form_for_payload(payload: dict, registry: CartridgeRegistry | None = None) -> WidgetForm:
    """A bound-for-display form for an already-stored widget."""
    registry = registry or default_registry()
    form_class = widget_form_class(payload.get("type", ""), registry)
    initial = {k: v for k, v in payload.items() if k != "type"}
    return form_class(initial=initial)
