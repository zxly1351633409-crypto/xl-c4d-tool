"""Restore metadata for this add-on's public Geometry Nodes assets only."""

from __future__ import annotations

import json
import re
from pathlib import Path

import bpy

from .paths import CATALOGS_DIR


SCHEMA = "xl-c4d-asset-metadata/v1"
REVISION_KEY = "xl_c4d_tool_asset_revision"
METADATA_PATH = CATALOGS_DIR / "asset_metadata.json"
_BACKUP_SUFFIX = re.compile(r" \[旧版备份\](?: \d+)?$")


def _report(status, **details):
    return {"status": status, **details}


def load_asset_metadata(path: Path = METADATA_PATH):
    """Load and validate the small, shipped metadata manifest."""
    try:
        with path.open("r", encoding="utf-8") as stream:
            payload = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        return _report("error", reason="metadata_unavailable", message=str(exc), entries={})
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        return _report("error", reason="metadata_schema", message="unsupported asset metadata schema", entries={})
    groups = payload.get("groups")
    if not isinstance(groups, list):
        return _report("error", reason="metadata_groups", message="groups must be a list", entries={})
    entries = {}
    for entry in groups:
        if not isinstance(entry, dict):
            return _report("error", reason="metadata_entry", message="group entry must be an object", entries={})
        name, revision = entry.get("name"), entry.get("revision")
        if not isinstance(name, str) or not name or not isinstance(revision, str) or not revision:
            return _report("error", reason="metadata_entry", message="group entry needs name and revision", entries={})
        if name in entries:
            return _report("error", reason="metadata_duplicate", message=f"duplicate group: {name}", entries={})
        tags = entry.get("tags", [])
        if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
            return _report("error", reason="metadata_entry", message=f"invalid tags for: {name}", entries={})
        entries[name] = entry
    older = payload.get("legacy_groups", [])
    if not isinstance(older, list):
        return _report("error", reason="metadata_legacy", message="invalid previous revisions", entries={})
    legacy = {}
    for row in older:
        if not isinstance(row, dict) or not all(isinstance(row.get(key), str) and row[key] for key in ("name", "revision")):
            return _report("error", reason="metadata_legacy", message="invalid group revision", entries={})
        name, revision = row["name"], row["revision"]
        tags = row.get("tags", [])
        if (name not in entries or entries[name]["revision"] == revision or revision in legacy.get(name, {})
                or not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)):
            return _report("error", reason="metadata_legacy", message="ambiguous asset metadata", entries={})
        legacy.setdefault(name, {})[revision] = row
    return _report("ok", entries=entries, legacy=legacy)


def _set_if_present(asset_data, key, value):
    if isinstance(value, str) and value:
        setattr(asset_data, key, value)


def _apply_entry(group, entry):
    group.asset_mark()
    asset_data = group.asset_data
    for key in ("author", "description", "copyright", "license"):
        _set_if_present(asset_data, key, entry.get(key))
    catalog_id = entry.get("catalog_id")
    if isinstance(catalog_id, str) and catalog_id:
        asset_data.catalog_id = catalog_id
    for tag in entry.get("tags", []):
        if tag:
            asset_data.tags.new(tag)


def restore_missing_asset_metadata(groups=None, metadata_path: Path = METADATA_PATH):
    """Mark only matching local public groups that have no metadata yet."""
    manifest = load_asset_metadata(metadata_path)
    if manifest["status"] != "ok":
        return manifest
    restored, skipped = [], []
    candidates = bpy.data.node_groups if groups is None else groups
    for group in candidates:
        name = getattr(group, "name", "")
        if _BACKUP_SUFFIX.search(name) or getattr(group, "library", None) is not None:
            skipped.append(name)
            continue
        entry = manifest["entries"].get(name)
        if entry is None or group.asset_data is not None:
            skipped.append(name)
            continue
        revision = group.get(REVISION_KEY)
        if revision != entry["revision"]:
            entry = manifest["legacy"].get(name, {}).get(revision) if isinstance(revision, str) else None
            if entry is None:
                skipped.append(name)
                continue
        try:
            _apply_entry(group, entry)
        except (AttributeError, RuntimeError, TypeError, ValueError) as exc:
            return _report("error", reason="metadata_apply", message=f"{name}: {exc}", restored=restored, skipped=skipped)
        restored.append(name)
    return _report("ok", restored=restored, skipped=skipped)
