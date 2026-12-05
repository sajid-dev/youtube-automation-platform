"""Mock fixtures (fixtures/) stay in step with the prompts and their output schemas (T038).

cap-llm's mock path returns a fixture's `json` as the provider's structured output, so a fixture that
drifts from its prompt's schema would hide a broken prompt contract. A small validator covers the
JSON Schema keywords the prompt schemas use (type, properties, required, additionalProperties, items,
anyOf); a schema using any other keyword fails this test so the validator is extended with it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"
PROMPTS = ROOT / "prompts"
KNOWN = {"type", "properties", "required", "additionalProperties", "items", "anyOf", "description",
         "enum", "minimum", "maximum", "minItems", "maxItems", "minLength", "maxLength"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
STOP_REASONS = {"end_turn", "max_tokens", "refusal", "pause_turn", "stop_sequence", "tool_use"}


def errors(value, schema: dict, path: str = "$") -> list[str]:
    unknown = set(schema) - KNOWN
    if unknown:
        return [f"{path}: schema keyword(s) {sorted(unknown)} not supported by this validator"]
    if "anyOf" in schema:
        options = [errors(value, s, path) for s in schema["anyOf"]]
        return [] if any(not o for o in options) else [f"{path}: matches no anyOf option ({options})"]
    out: list[str] = []
    t = schema.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        ok = any(
            (isinstance(value, (int, float)) and not isinstance(value, bool)) if x == "number"
            else (isinstance(value, int) and not isinstance(value, bool)) if x == "integer"
            else isinstance(value, TYPES[x]) for x in types)
        if not ok:
            return [f"{path}: expected {t}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            out.append(f"{path}: {value} < {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            out.append(f"{path}: {value} > {schema['maximum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 10**9):
            out.append(f"{path}: string length {len(value)} out of range")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 10**9):
            out.append(f"{path}: {len(value)} items out of range")
        if "items" in schema:
            for i, item in enumerate(value):
                out += errors(item, schema["items"], f"{path}[{i}]")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                out.append(f"{path}: missing required {key!r}")
        for key, item in value.items():
            if key in props:
                out += errors(item, props[key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                out.append(f"{path}: unexpected property {key!r}")
    return out


def llm_fixtures() -> list[Path]:
    return sorted((FIXTURES / "llm").rglob("*.json"))


def prompt_for(fixture: Path, base: Path) -> tuple[str, str | None]:
    """fixtures/<kind>/<area>/<name>[--variant].json -> ('area/name', variant)."""
    rel = fixture.relative_to(base).with_suffix("")
    name, _, variant = rel.name.partition("--")
    return f"{rel.parent.as_posix()}/{name}", variant or None


def latest(prompt: str, suffix: str) -> Path | None:
    area, name = prompt.split("/")
    found = sorted((PROMPTS / area).glob(f"{name}.v*{suffix}"),
                   key=lambda p: int(re.search(r"\.v(\d+)", p.name).group(1)))
    return found[-1] if found else None


def test_there_are_fixtures():
    assert llm_fixtures() and list((FIXTURES / "web_research").rglob("*.json"))


@pytest.mark.parametrize("fixture", llm_fixtures(), ids=lambda p: p.relative_to(FIXTURES).as_posix())
def test_llm_fixture_matches_its_prompt(fixture: Path):
    data = json.loads(fixture.read_text())
    prompt, variant = prompt_for(fixture, FIXTURES / "llm")
    assert latest(prompt, ".md"), f"{fixture}: no prompt {prompt} under prompts/"
    assert data.get("stop_reason") in STOP_REASONS, fixture
    assert isinstance(data.get("usage", {}).get("input_tokens"), int), f"{fixture}: usage.input_tokens"
    schema_file = latest(prompt, ".schema.json")
    if "json" in data:
        assert schema_file, f"{fixture}: structured output without {prompt} schema"
        assert errors(data["json"], json.loads(schema_file.read_text())) == []
    elif data.get("stop_reason") == "end_turn" and variant is None:
        # A plain-text prompt; a prompt with a schema must answer with json unless the variant tests a failure.
        assert schema_file is None, f"{fixture}: {prompt} has an output schema but the fixture has no json"


@pytest.mark.parametrize("fixture", sorted((FIXTURES / "web_research").rglob("*.json")),
                         ids=lambda p: p.relative_to(FIXTURES).as_posix())
def test_web_research_fixture_shape(fixture: Path):
    data = json.loads(fixture.read_text())
    prompt, _ = prompt_for(fixture, FIXTURES / "web_research")
    assert latest(prompt, ".md"), f"{fixture}: no prompt {prompt} under prompts/"
    turns = data.get("turns", [data])
    for turn in turns:
        assert turn.get("stop_reason") in STOP_REASONS, fixture
        assert "error_code" in turn or (isinstance(turn.get("notes"), str) and isinstance(turn.get("results"), list))
        for r in turn.get("results", []):
            assert re.match(r"^https?://", r["url"]) and r.get("title"), r


def test_youtube_research_fixtures_have_items():
    for f in sorted((FIXTURES / "youtube_research").glob("*.json")):
        data = json.loads(f.read_text())
        assert isinstance(data.get("items"), list), f
        for item in data["items"]:
            assert {"video_id", "title", "channel_id", "published_at"} <= set(item), (f, item)


def test_validator_catches_drift():
    schema = {"type": "object", "required": ["a"], "additionalProperties": False,
              "properties": {"a": {"type": "array", "items": {"type": "integer"}}}}
    assert errors({"a": [1, 2]}, schema) == []
    assert errors({"a": [1, "2"]}, schema)
    assert errors({}, schema)
    assert errors({"a": [], "b": 1}, schema)
    assert errors({"a": []}, {"type": "object", "patternProperties": {}})  # unsupported keyword
