from __future__ import annotations

import base64
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from .anchors import anchor_path_key
from .canonical import canonical_json, canonical_json_text, sha256_hex
from .notes import LEDGER_CONTAINER_RE, STATE_MARKER_RE, SUMMARY_MARKER_RE, note_author_id
from .redact import redact_text
from .schema import now_iso, validate_instance
from .types import (
    FindingGroup,
    MatchPrecedence,
    State,
    StateMatchStatus,
    StateRecord,
    StateRecordStatus,
)

# Human dispositions that become the record status and persist across reruns.
HUMAN_HELD_STATUSES: frozenset[StateRecordStatus] = frozenset({"wontfix", "refuted"})
# Settled findings post no inline thread and resolve their discussion.
SETTLED_STATUSES: frozenset[StateRecordStatus] = HUMAN_HELD_STATUSES | {"resolved"}
# Keys are the HumanDisposition values accepted as /ai-review commands.
COMMAND_STATUS: dict[str, StateRecordStatus] = {
    "resolve": "resolved",
    "wontfix": "wontfix",
    "refuted": "refuted",
    "reopen": "open",
}

MATCH_PRECEDENCE: tuple[MatchPrecedence, ...] = (
    "exact_issue_id",
    "source_finding_id",
    "context_hash",
)
# Anyone who can read the change can decode the ledger, so a record's anchor
# keeps only location data. The hunk header and symbol copy source text and
# nothing reads them back. Paths stay exact because matching compares them.
_STORED_ANCHOR_KEYS = ("old_path", "new_path", "side", "start", "end", "context_hash")
STATE_NOTE_RE = re.compile(r"<!--\s*ai-review-state:v2\s+(?P<payload>[A-Za-z0-9_-]+)\s*-->")


@dataclass(frozen=True)
class StateMatchResult:
    status: StateMatchStatus
    record: StateRecord | None
    records: list[StateRecord]
    precedence: MatchPrecedence | None


def compute_state_hash(state: dict[str, Any]) -> str:
    without_hash = {key: value for key, value in state.items() if key != "state_hash"}
    return sha256_hex(canonical_json(without_hash))


def attach_state_hash(state: dict[str, Any]) -> dict[str, Any]:
    copied = dict(state)
    copied["state_hash"] = compute_state_hash(copied)
    return copied


def validate_state_hash(state: dict[str, Any]) -> bool:
    state_hash = state.get("state_hash")
    return isinstance(state_hash, str) and state_hash == compute_state_hash(state)


def empty_state(
    *,
    project_id: str,
    merge_request_iid: str,
    head_sha: str,
    pipeline_id: str = "",
    updated_at: str | None = None,
) -> dict[str, Any]:
    return attach_state_hash(
        {
            "state_schema_version": 2,
            "project_id": str(project_id),
            "merge_request_iid": str(merge_request_iid),
            "last_head_sha": str(head_sha),
            "written_by_pipeline_id": str(pipeline_id),
            "updated_at": updated_at or now_iso(),
            "records": [],
        }
    )


def normalize_state_record(
    record: dict[str, Any],
    *,
    manifest: dict[str, Any] | None = None,
    pipeline_id: str = "",
) -> dict[str, Any]:
    raw_anchor = record.get("anchor")
    anchor = raw_anchor if isinstance(raw_anchor, dict) else {}
    raw_aliases = record.get("aliases")
    aliases = raw_aliases if isinstance(raw_aliases, dict) else {}
    # Alias lists keep their stored order (newest first once this release writes
    # them) so ``state_plan`` can bound them by recency.
    normalized_aliases = {
        "source_finding_ids": ordered_unique(aliases.get("source_finding_ids")),
        "context_hashes": ordered_unique(aliases.get("context_hashes")),
    }
    head_sha = str((manifest or {}).get("head_sha") or record.get("last_seen_sha") or "")
    created_pipeline = str(record.get("created_by_pipeline_id") or pipeline_id)
    return {
        "issue_id": str(record["issue_id"]),
        "category": str(record.get("category") or "other"),
        # Redacted as in the visible comment; see ``render.sanitize_model_text``.
        "title": redact_text(str(record.get("title") or ""), preserve_pem_header_prose=True),
        "aliases": normalized_aliases,
        "discussion_id": (
            str(record["discussion_id"]) if record.get("discussion_id") is not None else None
        ),
        "root_note_id": record.get("root_note_id")
        if isinstance(record.get("root_note_id"), int)
        else None,
        "status": str(record.get("status") or "open"),
        "last_seen_sha": str(record.get("last_seen_sha") or head_sha),
        "first_seen_sha": str(record.get("first_seen_sha") or head_sha),
        "anchor": {key: anchor[key] for key in _STORED_ANCHOR_KEYS if key in anchor},
        "last_posted_body_hash": str(record.get("last_posted_body_hash") or ("0" * 64)),
        "last_decision": str(record.get("last_decision") or "surface"),
        "last_final_severity": str(record.get("last_final_severity") or "major"),
        "created_by_pipeline_id": created_pipeline,
        "updated_by_pipeline_id": str(record.get("updated_by_pipeline_id") or pipeline_id),
        "human_disposition": record.get("human_disposition"),
        "last_matched_run_id": record.get("last_matched_run_id"),
    }


def normalize_state(
    state: dict[str, Any] | None,
    *,
    manifest: dict[str, Any],
    pipeline_id: str = "",
) -> State:
    """Coerce any state-shaped mapping -- or ``None`` -- into a complete ``State``.

    ``None`` yields the same document ``empty_state`` builds from the manifest,
    which is why callers with nothing loaded normalize rather than branching.
    Returning ``State`` rather than a bare dict keeps the cast at this one
    boundary instead of at every call site.
    """
    base = state if isinstance(state, dict) else {}
    normalized = {
        "state_schema_version": 2,
        "project_id": str(base.get("project_id") or manifest.get("project_id") or ""),
        "merge_request_iid": str(
            base.get("merge_request_iid") or manifest.get("merge_request_iid") or ""
        ),
        "last_head_sha": str(base.get("last_head_sha") or manifest.get("head_sha") or ""),
        "written_by_pipeline_id": str(
            base.get("written_by_pipeline_id") or pipeline_id or manifest.get("run_id") or ""
        ),
        "updated_at": str(base.get("updated_at") or now_iso()),
        "records": [
            normalize_state_record(record, manifest=manifest, pipeline_id=pipeline_id)
            for record in base.get("records", [])
            if isinstance(record, dict) and isinstance(record.get("issue_id"), str)
        ],
    }
    return cast(State, attach_state_hash(normalized))


def encode_state_note(state: Mapping[str, Any]) -> str:
    hashed = attach_state_hash(dict(state))
    validate_instance(hashed, "state.schema.json")
    payload = canonical_json_text(hashed)
    encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")
    return f"<!-- ai-review-state:v2 {encoded} -->"


# COMPAT-014: point a v1 ledger at the v3.1.1 per-change converter.
_V1_STATE_ERROR = (
    "state is v1; convert it with the v3.1.1 offline converter, "
    "see docs/operations.md#convert-a-v1-ledger"
)


def decode_state_note_body(body: str) -> dict[str, Any]:
    versions = STATE_MARKER_RE.findall(body)
    if not versions:
        raise ValueError("summary has no ledger; see docs/operations.md#missing-ledger-repair")
    if not all(versions):
        raise ValueError(
            "state marker is malformed or missing a version; repair state before retrying"
        )
    if len(versions) != 1:
        raise ValueError("expected exactly one state v2 marker")
    if versions[0] == "1":
        raise ValueError(_V1_STATE_ERROR)
    if versions[0] != "2":
        raise ValueError(f"unsupported state version v{versions[0]}; expected v2")
    match = STATE_NOTE_RE.search(body)
    if match is None:
        raise ValueError("state v2 marker payload is malformed")
    encoded = match.group("payload")
    try:
        payload = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
        )
        state = json.loads(payload)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("state note payload is not valid base64url json") from exc
    if not isinstance(state, dict) or not validate_state_hash(state):
        raise ValueError("state hash mismatch")
    validate_instance(state, "state.schema.json")
    return state


def state_note_candidates(
    notes: list[dict[str, Any]],
    *,
    expected_author_id: int | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Return the ledger-container notes, and a warning per author mismatch."""
    candidates = []
    warnings = []
    for note in notes:
        body = note.get("body")
        # Recognize malformed and old markers too: corruption or an unconverted
        # v1 ledger must never look like an initial empty ledger.
        if not isinstance(body, str) or LEDGER_CONTAINER_RE.search(body) is None:
            continue
        if expected_author_id is not None and note_author_id(note) != expected_author_id:
            warnings.append(
                f"ignored summary note {note.get('id')} from non-bot author {note_author_id(note)}"
            )
            continue
        candidates.append(note)
    return candidates, warnings


@dataclass(frozen=True)
class PersistedLedger:
    """The bot's one summary comment and the v2 ledger it carries."""

    state: dict[str, Any]
    note_id: int
    summary_body_hash: str


def load_state_from_notes(
    notes: list[dict[str, Any]],
    *,
    project_id: str,
    change_id: str,
    bind_project_id: bool,
    expected_author_id: int | None = None,
) -> tuple[PersistedLedger | None, list[str]]:
    """Load the one bot summary's ledger, bound to ``change_id``.

    ``bind_project_id`` is false on GitHub: the authenticated comment's hosting
    PR is the repository binding, and its mutable owner/name slug is metadata,
    so renames/transfers refresh it.
    """
    candidates, warnings = state_note_candidates(notes, expected_author_id=expected_author_id)
    if not candidates:
        if warnings:
            warnings.append(
                "all state notes were rejected for author mismatch; check the bot identity"
            )
        return None, warnings
    if len(candidates) != 1:
        # COMPAT-014: a 2.1.x change keeps a ledger-free summary beside its v1 state note.
        ledgers = [v for note in candidates for v in STATE_MARKER_RE.findall(note["body"])]
        if ledgers == ["1"]:
            raise ValueError(_V1_STATE_ERROR)
        raise ValueError("multiple bot state/summary notes; repair state before retrying")
    note = candidates[0]
    if not isinstance(note.get("id"), int):
        raise ValueError("bot summary note has no numeric id")
    body = note["body"]
    state = decode_state_note_body(body)
    if state["merge_request_iid"] != str(change_id) or (
        bind_project_id and state["project_id"] != str(project_id)
    ):
        raise ValueError("persisted state belongs to another change")
    summary = SUMMARY_MARKER_RE.search(body)
    return (
        PersistedLedger(
            state=attach_state_hash(dict(state, project_id=str(project_id))),
            note_id=note["id"],
            # A ledger without a summary marker never matches, so post rewrites it.
            summary_body_hash=summary.group("body_hash") if summary else "",
        ),
        warnings,
    )


KEEP_AUTO_RESOLVED_RECORDS = 5


def is_auto_resolved(record: Mapping[str, Any]) -> bool:
    """Resolved without a human disposition: the only records compaction evicts."""
    return record.get("status") == "resolved" and not record.get("human_disposition")


def compact_state(state: Mapping[str, Any]) -> dict[str, Any]:
    # Active threads and explicit human dispositions are never evicted. Keep a
    # fixed tail of automatically resolved records; overflow fails before writes.
    records = []
    auto_resolved = []
    for record in state.get("records", []):
        if is_auto_resolved(record):
            auto_resolved.append(record)
        else:
            records.append(record)
    newest_resolved = sorted(auto_resolved, key=_retention_sort_key, reverse=True)
    return attach_state_hash(
        dict(state, records=records + newest_resolved[:KEEP_AUTO_RESOLVED_RECORDS])
    )


def state_overflow_reason(state: Mapping[str, Any], *, max_records: int) -> str | None:
    # The summary comment's platform limit bounds the ledger's size; see plan_state.
    record_count = len(state.get("records", []))
    if record_count > max_records:
        return (
            f"state has {record_count} records, exceeds state.retention.max_records ({max_records})"
        )
    return None


def _as_set(value: Any) -> set[str]:
    return set(ordered_unique(value))


def ordered_unique(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(str(item) for item in value if item is not None and str(item)))


def _run_id_sort_parts(run_id: Any) -> tuple[int, int, str]:
    text = str(run_id or "")
    match = re.fullmatch(r"gl-(\d+)-(\d+)", text)
    if match is not None:
        return int(match.group(1)), int(match.group(2)), text
    numbers = re.findall(r"\d+", text)
    if numbers:
        return int(numbers[-2]) if len(numbers) > 1 else 0, int(numbers[-1]), text
    return -1, -1, text


def _retention_sort_key(item: dict[str, Any]) -> tuple[str, int, int, str, str, str]:
    pipeline_id, job_id, run_text = _run_id_sort_parts(item.get("last_matched_run_id"))
    return (
        str(item.get("updated_at") or ""),
        pipeline_id,
        job_id,
        run_text,
        str(item.get("last_seen_sha") or ""),
        str(item.get("issue_id") or ""),
    )


def _group_match_keys(group: Mapping[str, Any]) -> dict[str, Any]:
    match_keys = group.get("match_keys")
    if isinstance(match_keys, dict):
        return match_keys
    anchor = group.get("representative_anchor") or {}
    return {
        "path_keys": [anchor_path_key(anchor)] if isinstance(anchor, dict) else [],
        "category": group.get("category"),
        "context_hashes": [anchor.get("context_hash")] if isinstance(anchor, dict) else [],
    }


def _record_category(record: Mapping[str, Any]) -> str:
    category = record.get("category")
    return str(category) if category is not None else ""


def _group_category(group: Mapping[str, Any]) -> str:
    match_keys = _group_match_keys(group)
    category = match_keys.get("category", group.get("category"))
    return str(category) if category is not None else ""


def _record_path_keys(record: Mapping[str, Any]) -> set[str]:
    anchor = record.get("anchor")
    path_key = anchor_path_key(anchor) if isinstance(anchor, dict) else ""
    return {path_key} if path_key else set()


def _record_aliases(record: Mapping[str, Any], key: str) -> set[str]:
    aliases = record.get("aliases")
    if not isinstance(aliases, dict):
        return set()
    return _as_set(aliases.get(key))


def _group_values(group: Mapping[str, Any], key: str) -> set[str]:
    match_keys = _group_match_keys(group)
    return _as_set(match_keys.get(key))


def _same_category(record: Mapping[str, Any], group: Mapping[str, Any]) -> bool:
    return bool(_record_category(record)) and _record_category(record) == _group_category(group)


def _matches_precedence(record: StateRecord, group: FindingGroup, precedence: str) -> bool:
    if precedence == "exact_issue_id":
        issue_id = group.get("issue_id")
        return isinstance(issue_id, str) and issue_id == record.get("issue_id")

    if precedence == "source_finding_id":
        source_ids = set(group.get("source_finding_ids", []))
        return bool(source_ids & _record_aliases(record, "source_finding_ids"))

    if precedence == "context_hash":
        return (
            _same_category(record, group)
            and bool(_group_values(group, "path_keys") & _record_path_keys(record))
            and bool(
                _group_values(group, "context_hashes") & _record_aliases(record, "context_hashes")
            )
        )

    raise ValueError(f"unknown state match precedence: {precedence}")


def find_matching_record(group: FindingGroup, state: State | None) -> StateMatchResult:
    """Match a consensus group to persisted state using the documented deterministic strategy."""
    raw_records: object = state.get("records", []) if state is not None else []
    if not isinstance(raw_records, list):
        raw_records = []
    records = [
        cast(StateRecord, record)
        for record in raw_records
        if isinstance(record, dict) and isinstance(record.get("issue_id"), str)
    ]
    for precedence in MATCH_PRECEDENCE:
        matches = [record for record in records if _matches_precedence(record, group, precedence)]
        if len(matches) == 1:
            return StateMatchResult(
                status="matched",
                record=matches[0],
                records=matches,
                precedence=precedence,
            )
        if len(matches) > 1:
            return StateMatchResult(
                status="ambiguous",
                record=None,
                records=matches,
                precedence=precedence,
            )
    return StateMatchResult(status="new", record=None, records=[], precedence=None)


def prior_decisions_from_state(state: dict[str, Any]) -> dict[str, Any]:
    settled = []
    open_records = []
    for record in state.get("records", []):
        if not isinstance(record, dict):
            continue
        anchor = record.get("anchor", {})
        if not isinstance(anchor, dict):
            anchor = {}
        aliases = record.get("aliases", {})
        if not isinstance(aliases, dict):
            aliases = {}
        context_hashes = aliases.get("context_hashes")
        first_context_hash = (
            context_hashes[0] if isinstance(context_hashes, list) and context_hashes else ""
        )
        item = {
            "title": record.get("title", ""),
            "category": record.get("category", ""),
            "status": record.get("status"),
            "path": anchor.get("new_path") or anchor.get("old_path") or "",
            "context_hash": first_context_hash,
        }
        if record.get("status") in SETTLED_STATUSES:
            settled.append(item)
        elif record.get("status") == "open":
            open_records.append({key: value for key, value in item.items() if key != "status"})
    return {
        "schema_version": "prior_decisions.v1",
        "settled": settled,
        "open": open_records,
    }
