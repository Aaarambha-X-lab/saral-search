from pydantic import BaseModel, Field, model_validator


class RefinementValue(BaseModel):
    value: str
    count: int = Field(ge=0)


class Refinement(BaseModel):
    """One navigable dimension and the values still available within it."""

    dimension: str
    values: list[RefinementValue] = Field(default_factory=list)
    implicitly_selected: bool = False


class PrecedenceRule(BaseModel):
    """Reveal `reveal` only once `when_selected` has been narrowed.

    Endeca's answer to refinement overload: do not show Shoe Size until the
    shopper is actually looking at shoes.
    """

    when_selected: str
    reveal: str

    @model_validator(mode="after")
    def _no_self_reveal(self) -> "PrecedenceRule":
        if self.when_selected == self.reveal:
            raise ValueError(
                f"{self.reveal!r} would gate itself and could never be reached"
            )
        return self
