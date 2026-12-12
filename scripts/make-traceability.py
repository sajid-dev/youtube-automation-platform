#!/usr/bin/env python3
"""Writes docs/traceability.md: every FR, AC and SC of the specification, the tasks that cover its feature,
and the files that name it (a static search; nothing is run).

Usage: python3 scripts/make-traceability.py
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_DIRS = sorted((ROOT / "specs").glob("[0-9][0-9][0-9]-*"))  # the archive is not read
IMPLEMENTATION = ["workflows", "db/migrations", "renderer/app", "web/src", "scripts", "docker-compose.yml", "prompts"]
TESTS = ["tests", "renderer/tests", "web/tests"]
SUFFIXES = {".py", ".sql", ".json", ".ts", ".tsx", ".sh", ".yml", ".md"}
ID = re.compile(r"\b(FR|AC|SC)-(\d{3,4})\b")
# Test files that exercise each feature (kept by hand; used because many tests cite tasks, not requirement IDs).
FEATURE_TESTS = {
    1: ["e2e/test_niche_discovery", "e2e/test_scheduling", "web/test_niches"],
    2: ["e2e/test_channels", "db/test_constraints", "web/test_channels"],
    3: ["db/test_scheduling_functions", "e2e/test_scheduling", "e2e/test_full_day"],
    4: ["e2e/test_production_m4", "e2e/test_production_m5"],
    5: ["e2e/test_caps_text", "e2e/test_production_m4"],
    6: ["e2e/test_caps_media", "e2e/test_production_m4"],
    7: ["renderer/test_audio", "renderer/test_captions", "e2e/test_production_m4"],
    8: ["renderer/test_thumbnail", "e2e/test_production_m4"],
    9: ["renderer/test_render", "renderer/test_segments", "renderer/test_jobs", "e2e/test_production_m5"],
    10: ["e2e/test_production_m5"],
    11: ["e2e/test_int_drive", "e2e/test_production_m5"],
    12: ["db/test_publishing", "e2e/test_publishing", "web/test_review_flow"],
    13: ["e2e/test_publishing", "e2e/test_upload_idempotency"],
    14: ["db/test_budget_functions", "db/test_reliability", "e2e/test_budget"],
    15: ["lint/test_compose_config", "smoke/test_stack_health", "smoke/test_restore"],
    16: ["db/test_reliability", "e2e/test_resilience", "e2e/test_core_workflows"],
    17: ["web/test_auth", "web/test_pages", "web/test_integration", "web/test_settings"],
}
RANGE = re.compile(r"\b(FR|AC)-(\d{3,4})\s*(?:-|–|\.\.)\s*(?:(?:FR|AC)-)?(\d{3,4})\b")


def ids_in(text: str) -> set[str]:
    found = {f"{k}-{n}" for k, n in ID.findall(text)}
    for kind, first, last in RANGE.findall(text):
        if 0 <= int(last) - int(first) <= 20:
            found |= {f"{kind}-{n}" for n in range(int(first), int(last) + 1)}
    return found


def files(roots: list[str]):
    for name in roots:
        path = ROOT / name
        for f in [path] if path.is_file() else sorted(path.rglob("*")):
            if f.is_file() and f.suffix in SUFFIXES and not {"node_modules", ".next", "__pycache__"} & set(f.parts) \
                    and f.name != "make-traceability.py":
                yield f


def index(roots: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for f in files(roots):
        for i in ids_in(f.read_text(errors="ignore")):
            out.setdefault(i, []).append(str(f.relative_to(ROOT)))
    return out


def feature_tests(feature: int | None) -> str:
    out = []
    for name in FEATURE_TESTS.get(feature or 0, []):
        area, stem = name.split("/")
        path = f"renderer/tests/{stem}.py" if area == "renderer" else f"tests/{area}/{stem}.py"
        if (ROOT / path).is_file():
            out.append(f"`{name}`")
    return ", ".join(out) or "—"


def short(paths: list[str]) -> str:
    shown = ", ".join(f"`{p.removeprefix('workflows/').removesuffix('.json')}`" for p in paths[:3])
    return shown + (f" +{len(paths) - 3}" if len(paths) > 3 else "") if paths else "—"


def main() -> None:
    specs = {d.name: (d / "spec.md").read_text() for d in SPEC_DIRS}
    tasks = "".join((d / "tasks.md").read_text() for d in SPEC_DIRS if (d / "tasks.md").is_file())  # specified-only features have none
    coverage = {}  # feature number -> tasks cell of the "Requirements Coverage" table
    for number, cell in re.findall(r"^\| F(\d+) [^|]*\| ([^|]+) \|$", tasks, re.M):
        coverage[int(number)] = cell.strip()
    states = {t: mark for mark, t in re.findall(r"^- \[([ X])\] (T\d{3})", tasks, re.M)}
    requirements = [(rid, text, name) for name, spec in specs.items()
                    for rid, text in re.findall(r"^- \*\*((?:FR|AC|SC)-\d{3,4})\*\*:\s*(.+)$", spec, re.M)]
    requirements.sort(key=lambda r: (r[0].startswith("SC"), int(r[0].split("-")[1]) // 100, r[0].startswith("AC"), int(r[0].split("-")[1])))
    assert len({r[0] for r in requirements}) == len(requirements), "a requirement is defined in two specs"
    impl, tests = index(IMPLEMENTATION), index(TESTS)

    rows, unnamed, unimplemented = [], [], []
    for rid, text, where in requirements:
        number = int(rid.split("-")[1])
        feature = number // 100 if not rid.startswith("SC") else None
        cell = coverage.get(feature, "no tasks yet") if feature else "see tasks.md"
        listed = re.findall(r"T\d{3}", cell)
        open_tasks = sorted({t for t in listed if states.get(t) == " "})
        if rid not in tests:
            unnamed.append(rid)
        if rid not in impl:
            unimplemented.append(rid)
        summary = text.strip().replace("|", "/")
        rows.append(f"| {rid} | [{where[:3]}](../specs/{where}/spec.md) | {summary[:70]}{'…' if len(summary) > 70 else ''} | {cell} | {len(open_tasks)} | "
                    f"{short(impl.get(rid, []))} | {short(tests.get(rid, []))} | {feature_tests(feature)} |")

    out = ["# Requirements traceability", "",
           "Generated by `scripts/make-traceability.py` from the specification, the task list and the repository.",
           "It is a **static search**: a file listed here names the requirement; it does not show that a test",
           "passes. Tasks that are still unchecked in",
           "the feature's `tasks.md` ([index](../specs/README.md)) are not verified.", "",
           f"- Requirements and criteria: {len(requirements)}",
           f"- Not named by any test file: {len(unnamed)}",
           f"- Not named by any implementation file: {len(unimplemented)}", "",
           "A requirement that no file names may still be covered by the tasks of its feature (third column).", "",
           "## Without a test that names it", "", ", ".join(unnamed) or "none", "",
           "## Without an implementation file that names it", "", ", ".join(unimplemented) or "none", "",
           "## All requirements", "",
           "| ID | Spec | Requirement | Feature tasks | Unchecked | Named in implementation | Named in tests | Feature tests |",
           "| -- | ---- | ----------- | ------------- | --------- | ----------------------- | -------------- | ------------- |", *rows,
           "", "## Success criteria that need real use", "",
           "SC criteria measured over days of operation (for example SC-001, SC-003) cannot be shown by a test; they are",
           "checked from the daily summaries after the real-provider run (docs/validation/2026-real-provider-run.md).", ""]
    (ROOT / "docs" / "traceability.md").write_text("\n".join(out))
    print(f"{len(requirements)} requirements, {len(unnamed)} not named by a test, {len(unimplemented)} not named by an implementation file")


if __name__ == "__main__":
    main()
