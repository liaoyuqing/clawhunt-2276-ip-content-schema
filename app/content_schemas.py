"""Loader and validator for the four ``schemas/*.schema.json`` files.

The schemas are the contract between this work order (storage) and the
generation / rendering work orders that produce and display ``content``.
They ship as plain files in the repository so the same bytes can be handed to
another service without importing Python.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema

from app.models.enums import OutputType

#: Repository root -> schemas/. Kept relative so a clone anywhere still works.
SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


class ContentSchemaError(ValueError):
    """Raised when a version payload does not match its output-type schema."""

    def __init__(self, output_type: str, errors: list[str]) -> None:
        self.output_type = output_type
        self.errors = errors
        super().__init__(
            f"content does not match schema {output_type}.schema.json: "
            + "; ".join(errors[:5])
        )


def schema_path(output_type: OutputType | str) -> Path:
    """Path of the JSON Schema file for one output type."""
    value = output_type.value if isinstance(output_type, OutputType) else str(output_type)
    return SCHEMA_DIR / f"{value}.schema.json"


@lru_cache(maxsize=None)
def load_schema(output_type: OutputType | str) -> dict[str, Any]:
    """Read and cache one schema document."""
    path = schema_path(output_type)
    if not path.is_file():
        raise FileNotFoundError(f"no schema for output_type={output_type}: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def validate_content(output_type: OutputType | str, content: Any) -> None:
    """Raise :class:`ContentSchemaError` unless ``content`` matches the schema."""
    schema = load_schema(output_type)
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(content), key=lambda e: list(e.absolute_path))
    if errors:
        rendered = [
            "/".join(str(p) for p in err.absolute_path) + f": {err.message}" for err in errors
        ]
        raise ContentSchemaError(
            output_type.value if isinstance(output_type, OutputType) else str(output_type),
            rendered,
        )
