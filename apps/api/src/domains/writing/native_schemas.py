"""Public native-editor representation; no engine or storage internals cross this seam."""

from pydantic import BaseModel, ConfigDict, Field


class NativeAnchor(BaseModel):
    """One exact physical paragraph's interval in a saved logical paragraph."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    node_id: str = Field(description="OOXML paragraph identity understood by the editor")
    block_id: int = Field(ge=0, description="Saved logical paragraph")
    start: int = Field(ge=0, description="UTF-16 start in the saved logical paragraph")
    end: int = Field(ge=0, description="UTF-16 end in the saved logical paragraph")


class NativeEditorDocument(BaseModel):
    """A private, exact-version editor source with verifiable selection bindings."""

    revision: int = Field(ge=1, description="Saved revision of this representation")
    file_base64: str | None = Field(
        default=None,
        description="Editor package, absent on a save acknowledgement",
        repr=False,
        exclude_if=lambda value: value is None,
    )
    anchors: tuple[NativeAnchor, ...] = Field(description="Exact selection bindings", repr=False)
