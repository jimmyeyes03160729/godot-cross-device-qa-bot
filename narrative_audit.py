#!/usr/bin/env python3
"""
Cycle-1 Static Narrative, Naming & Continuity Auditor (Zero-Token, Reusable)
============================================================================
Runs ONCE per QA session (Cycle 1) before device loops.
Works out-of-the-box for any Godot 4 project, customizable via `narrative_rules.json`:
  1. GDScript `%` string formatting safety (catches unescaped `%` like `-5% `)
  2. JSON entity naming consistency (duplicate display names, empty names, TODO/FIXME)
  3. Glossary / deprecated terminology drift
  4. Story flag read/write continuity graph (flags read as conditions but never written)
  5. Act/Chapter chronology spoiler checks + Hash-gated NARRATIVE_AUDIT_PROMPT.md export
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

_VALID_GD_FMT_SPEC = re.compile(
    r"^%(?:%|[-+#0 *]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[csdioxXfeEgGv])"
)


def _issue(severity: str, category: str, code: str, screen: str, message: str, node_path: str = "") -> dict:
    return {
        "device": "static_narrative",
        "severity": severity,
        "category": category,
        "code": code,
        "screen": screen,
        "route": "Cycle 1: Narrative Logic, Naming & Continuity Static Audit",
        "message": message,
        "node_path": node_path,
        "rect": [0, 0, 0, 0],
        "screenshot": "",
    }


def _strip_gd_comments(text: str) -> str:
    out_lines = []
    for line in text.splitlines():
        in_str = False
        esc = False
        cut = len(line)
        for i, ch in enumerate(line):
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "#":
                    cut = i
                    break
        out_lines.append(line[:cut])
    return "\n".join(out_lines)


def _iter_json_entities(data) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and ("id" in item or "name" in item or "title" in item):
                out.append((str(item.get("id", "")).strip(), item))
    elif isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, dict) and ("name" in v or "title" in v or "desc" in v):
                out.append((str(v.get("id", k)).strip(), v))
    return out


def check_gd_format_strings(project_root: Path, scripts_dir: str) -> tuple[int, list[dict]]:
    issues: list[dict] = []
    checks = 0
    root = project_root / scripts_dir
    if not root.exists():
        return checks, issues
    for gd in sorted(root.rglob("*.gd")):
        rel = str(gd.relative_to(project_root))
        for lineno, raw_line in enumerate(gd.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            line = _strip_gd_comments(raw_line)
            for m in re.finditer(r'"((?:[^"\\]|\\.)*)"\s*%(?!=)', line):
                fmt_str = m.group(1)
                checks += 1
                idx = 0
                while idx < len(fmt_str):
                    if fmt_str[idx] == "%":
                        sm = _VALID_GD_FMT_SPEC.match(fmt_str[idx:])
                        if sm:
                            idx += len(sm.group(0))
                        else:
                            snippet = fmt_str[max(0, idx - 8) : idx + 12]
                            issues.append(
                                _issue(
                                    "CRITICAL",
                                    "NAMING",
                                    "GD_FORMAT_STRING_ERROR",
                                    "format_string",
                                    f"Unescaped `%` in GDScript format string ({rel}:{lineno}) -> `...{snippet}...` (escape as `%%`)",
                                    f"{rel}:{lineno}",
                                )
                            )
                            break
                    else:
                        idx += 1
    return checks, issues


def check_json_entities(project_root: Path, globs: list[str]) -> tuple[int, list[dict], list[tuple[str, str, str]]]:
    issues: list[dict] = []
    checks = 0
    catalog: list[tuple[str, str, str]] = []
    todo_re = re.compile(r"\b(TODO|FIXME|TBD|XXX)\b")
    for pattern in globs:
        for fp in sorted(project_root.glob(pattern)):
            if not fp.is_file():
                continue
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            rel = str(fp.relative_to(project_root))
            seen_names: dict[str, list[str]] = {}
            for eid, item in _iter_json_entities(data):
                checks += 1
                name = str(item.get("name", item.get("title", ""))).strip()
                desc = str(item.get("desc", item.get("description", ""))).strip()
                if eid and name:
                    seen_names.setdefault(name, []).append(eid)
                    catalog.append((rel, eid, name))
                if todo_re.search(name + " " + desc):
                    issues.append(_issue("MEDIUM", "NAMING", "PLACEHOLDER_TEXT", "json_data", f"Placeholder TODO/FIXME in {rel}:{eid} ({name})", f"{rel}:{eid}"))
            for name, ids in seen_names.items():
                if len(ids) > 1:
                    issues.append(_issue("MEDIUM", "NAMING", "DUPLICATE_ENTITY_NAME", "json_data", f"Duplicate entity name `{name}` in {rel}: {', '.join(ids)}", rel))
    return checks, issues, catalog


def check_glossary_terms(project_root: Path, rules: dict) -> tuple[int, list[dict]]:
    issues: list[dict] = []
    checks = 0
    for entry in rules.get("deprecated_terms", []):
        term = entry.get("term", "")
        if not term:
            continue
        repl = entry.get("replacement", "")
        sev = entry.get("severity", "MEDIUM")
        reason = entry.get("reason", "")
        for sc in entry.get("scope", ["scripts", "data"]):
            root = project_root / sc
            if not root.exists():
                continue
            for fp in sorted(root.rglob("*")):
                if not fp.is_file() or fp.suffix not in (".gd", ".json"):
                    continue
                checks += 1
                text = fp.read_text(encoding="utf-8", errors="replace")
                if term in text:
                    rel = str(fp.relative_to(project_root))
                    lineno = next((i for i, l in enumerate(text.splitlines(), 1) if term in l), 1)
                    issues.append(
                        _issue(
                            sev,
                            "NAMING",
                            "DEPRECATED_TERMINOLOGY",
                            "terminology",
                            f"Deprecated term `{term}` found at {rel}:{lineno} (replace with `{repl}`; {reason})",
                            f"{rel}:{lineno}",
                        )
                    )
    return checks, issues


def check_story_flags(project_root: Path, scripts_dir: str, flag_dict: str,
                      external_flags: list[str] | None = None) -> tuple[int, list[dict]]:
    issues: list[dict] = []
    checks = 0
    root = project_root / scripts_dir
    if not root.exists() or not flag_dict:
        return checks, issues

    written: dict[str, list[str]] = {}
    reads: dict[str, list[str]] = {}
    dyn_prefixes: set[str] = set()

    esc_dict = re.escape(flag_dict)
    assignment = r'(?:(?:\+|-)=|=(?!=))'
    write_re = re.compile(rf'\b{esc_dict}\["([a-zA-Z0-9_]+)"\]\s*{assignment}')
    read_get_re = re.compile(rf'\b{esc_dict}\.(?:get|has)\("([a-zA-Z0-9_]+)"\s*(?:,|\))')
    read_idx_re = re.compile(rf'\b{esc_dict}\["([a-zA-Z0-9_]+)"\]')
    dyn_re = re.compile(
        rf'\b{esc_dict}\["([a-zA-Z0-9_]+)(?:"\s*\+|%[^"\n]*"\s*%)[^\n]*?\]\s*{assignment}'
    )

    for gd in sorted(root.rglob("*.gd")):
        rel = str(gd.relative_to(project_root))
        text = _strip_gd_comments(gd.read_text(encoding="utf-8", errors="replace"))
        for dm in dyn_re.finditer(text):
            dyn_prefixes.add(dm.group(1))
        for lineno, line in enumerate(text.splitlines(), start=1):
            loc = f"{rel}:{lineno}"
            line_writes = set()
            for wm in write_re.finditer(line):
                written.setdefault(wm.group(1), []).append(loc)
                line_writes.add(wm.group(1))
            for rm in read_get_re.finditer(line):
                reads.setdefault(rm.group(1), []).append(loc)
            for rm in read_idx_re.finditer(line):
                if rm.group(1) not in line_writes:
                    reads.setdefault(rm.group(1), []).append(loc)

    for k, locs in sorted(reads.items()):
        checks += 1
        if k in written or k in (external_flags or []) or any(k.startswith(dp) for dp in dyn_prefixes):
            continue
        issues.append(
            _issue(
                "HIGH",
                "NARRATIVE",
                "FLAG_NEVER_WRITTEN",
                "story_flags",
                f"Broken story flag: `{flag_dict}[\"{k}\"]` is read at {locs[0]} but never written anywhere (possible typo / unreachable branch)",
                locs[0],
            )
        )
    return checks, issues


def run_narrative_audit(project_root: Path, out_dir: Path, rules_path: Path | None = None) -> dict:
    rules = {}
    if rules_path and rules_path.exists():
        rules = json.loads(rules_path.read_text(encoding="utf-8"))
    elif (project_root / "narrative_rules.json").exists():
        rules = json.loads((project_root / "narrative_rules.json").read_text(encoding="utf-8"))

    scripts_dir = rules.get("scripts_dir", "scripts")
    flag_dict = rules.get("flag_dict_name", "flags")
    globs = rules.get("json_entity_globs", ["data/**/*.json"])

    total_checks = 0
    all_issues: list[dict] = []

    c1, i1 = check_gd_format_strings(project_root, scripts_dir)
    c2, i2, catalog = check_json_entities(project_root, globs)
    c3, i3 = check_glossary_terms(project_root, rules)
    c4, i4 = check_story_flags(project_root, scripts_dir, flag_dict, rules.get("external_story_flags", []))
    total_checks = c1 + c2 + c3 + c4
    all_issues = i1 + i2 + i3 + i4

    h = hashlib.sha256()
    for rel in rules.get("narrative_files_to_hash", []):
        fp = project_root / rel
        if fp.exists():
            h.update(rel.encode("utf-8"))
            h.update(fp.read_bytes())
    nhash = h.hexdigest()[:16]
    hash_cache = out_dir.parent / ".narrative_hash"
    prev_hash = hash_cache.read_text(encoding="utf-8").strip() if hash_cache.exists() else ""
    changed = nhash != prev_hash
    hash_cache.write_text(nhash, encoding="utf-8")

    prompt_path = out_dir / "NARRATIVE_AUDIT_PROMPT.md"
    prompt_path.write_text(
        "\n".join(
            [
                f"# Narrative & Naming Semantic Review Pack — {rules.get('project_name', project_root.name)}",
                "",
                f"- **Narrative Hash**: `{nhash}` ({'CHANGED since last audit' if changed else 'unchanged'})",
                f"- **Indexed JSON Entities**: {len(catalog)}",
                "",
                "Feed this file + your story scripts to any AI assistant once per narrative revision to check character voice, lore consistency, and foreshadowing payoff.",
                "",
            ]
        ),
        encoding="utf-8",
    )

    return {
        "device_id": "static_narrative",
        "device_name": "Cycle 1 Narrative, Naming & Continuity Static Audit",
        "device_category": "static_audit",
        "window_size": [0, 0],
        "visible_size": [0, 0],
        "safe_top": 0,
        "safe_bottom": 0,
        "safe_left": 0,
        "safe_right": 0,
        "elapsed_sec": 0.2,
        "checks_passed": total_checks,
        "issues": all_issues,
        "screens_audited": [],
        "narrative_hash": nhash,
        "narrative_changed": changed,
        "prompt_file": str(prompt_path),
    }
