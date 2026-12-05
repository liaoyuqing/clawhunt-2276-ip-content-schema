"""AC-4: the four schema files exist and each validates its fictitious sample."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from app.content_schemas import SCHEMA_DIR, ContentSchemaError, load_schema, validate_content
from app.models.enums import OutputType

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "samples"

# The four artefact kinds named in the work order. Spelled out instead of derived
# from the enum so deleting a member cannot silently shrink this test.
EXPECTED = ("chapters", "show_notes", "quote_card", "clip_script")


@pytest.mark.parametrize("name", EXPECTED)
def test_schema_file_exists(name: str) -> None:
    path = SCHEMA_DIR / f"{name}.schema.json"
    assert path.is_file(), f"missing schema file: {path}"
    assert path.stat().st_size > 0


@pytest.mark.parametrize("name", EXPECTED)
def test_schema_is_valid_json_schema(name: str) -> None:
    schema = load_schema(name)
    # Raises SchemaError if the document itself is not a legal 2020-12 schema.
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


@pytest.mark.parametrize("name", EXPECTED)
def test_sample_passes_validation(name: str) -> None:
    sample = json.loads((SAMPLE_DIR / f"{name}.sample.json").read_text(encoding="utf-8"))
    validate_content(name, sample)  # must not raise


@pytest.mark.parametrize("name", EXPECTED)
def test_sample_rejected_when_a_required_field_is_dropped(name: str) -> None:
    """Reverse control: prove the validator is not a no-op."""
    sample = json.loads((SAMPLE_DIR / f"{name}.sample.json").read_text(encoding="utf-8"))
    schema = load_schema(name)
    required = schema["required"]
    dropped = required[0]
    broken = {k: v for k, v in sample.items() if k != dropped}
    with pytest.raises(ContentSchemaError) as excinfo:
        validate_content(name, broken)
    assert dropped in str(excinfo.value)


@pytest.mark.parametrize("name", EXPECTED)
def test_sample_rejected_when_an_unknown_field_appears(name: str) -> None:
    """``additionalProperties: false`` keeps generator output from smuggling fields."""
    sample = json.loads((SAMPLE_DIR / f"{name}.sample.json").read_text(encoding="utf-8"))
    broken = dict(sample)
    broken["unexpected_extra"] = True
    with pytest.raises(ContentSchemaError):
        validate_content(name, broken)


def test_every_output_type_has_a_schema() -> None:
    """No enum member may exist without a contract file."""
    for member in OutputType:
        assert (SCHEMA_DIR / f"{member.value}.schema.json").is_file()
    assert len(list(SCHEMA_DIR.glob("*.schema.json"))) == len(EXPECTED)
