from __future__ import annotations

import copy
import importlib
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import jsonschema
from ai_review.anchors import context_hash_from_unified_diff
from ai_review.config import ReviewConfig, load_config, validate_config
from ai_review.consensus import build_consensus
from ai_review.memory import decode_state_note_body, encode_state_note
from ai_review.notes import parse_marker
from ai_review.post import exit_code_for_status
from ai_review.posting import post_consensus
from ai_review.render import render_body
from ai_review.schema import load_json_file, validate_instance

TESTS_ROOT = Path(__file__).resolve().parents[1]
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))
FakeGitLabClient = importlib.import_module("support.fake_gitlab").FakeGitLabClient
FakeGitHubClient = importlib.import_module("support.fake_github").FakeGitHubClient
_e2e_bundle = importlib.import_module("support.e2e_bundle")
SHIPPED_CONFIG_PATH = importlib.import_module("support.config_yaml").SHIPPED_CONFIG_PATH
FIXTURE_ROOT = _e2e_bundle.FIXTURE_ROOT
prepare_simple_bundle = _e2e_bundle.prepare_simple_bundle


class PublishEndToEndTests(unittest.TestCase):
    """End-to-end proof that the pipeline publishes and reports only publication.

    `post` is the terminal stage: its exit status is the pipeline's whole report,
    and a finding of any severity — `blocker` included — exits zero.
    """

    def test_supported_blocker_posts_inline_without_blocking(self) -> None:
        client, consensus, post_result, exit_code = self._run_e2e(self._blocking_batches())

        self.assertEqual(consensus["summary"]["surface_count"], 1)
        self.assertEqual(consensus["groups"][0]["final_severity"], "blocker")
        self.assertEqual(post_result["status"], "success")
        self.assertEqual(post_result["created_discussions"], 1)
        # The summary carries only run health: the surfaced finding is a thread.
        self.assertEqual(post_result["summary_comment"]["action"], "created")
        self.assertEqual(post_result["summary_comment"]["surface_findings"], 0)
        self.assertEqual(client.discussion_count(), 1)
        self.assertEqual(len(client.summary_notes), 1)
        # A blocker is an impact label. Publication succeeded, so the job passes.
        self.assertEqual(exit_code, 0)

    def test_historical_multiline_threads_are_reused_and_accept_commands(self) -> None:
        for mode in ("gitlab_discussions", "github_reviews"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                config, manifest, diff_text = self._prepare_bundle(Path(tmp))
                config = replace(config, posting=replace(config.posting, mode=mode))
                if mode == "github_reviews":
                    manifest = dict(manifest, project_id="octo/repo")
                    client = FakeGitHubClient(
                        head_sha=manifest["head_sha"],
                        diff_text=diff_text,
                        user_permissions={7: 40},
                    )
                else:
                    client = FakeGitLabClient(head_sha=manifest["head_sha"], diff_text=diff_text)
                consensus = build_consensus(manifest, self._blocking_batches(), config)
                group = consensus["groups"][0]
                anchor = group["representative_anchor"]
                anchor["end"] = {**anchor["start"], "new_line": anchor["start"]["new_line"] + 1}
                project, change = manifest["project_id"], manifest["merge_request_iid"]
                position = client.build_position(anchor, client.fetch_version(project, change))
                # Raw historical API positions: new code must read these even
                # though it no longer constructs them for new comments.
                if mode == "gitlab_discussions":
                    position["line_range"] = {
                        "start": {**anchor["start"], "type": "new"},
                        "end": {**anchor["end"], "type": "new"},
                    }
                legacy_body = (
                    f"**AI review: BLOCKER correctness**\n\nTitle: `Legacy range`\n\n"
                    f"<!-- ai-review:v1 issue_id={group['issue_id']} run_id={manifest['run_id']} "
                    f"body_hash={'0' * 64} source={'b' * 64} -->"
                )
                thread = client.create_inline_comment(project, change, legacy_body, position)
                root_id = client.root_note_id_from_thread(thread)
                if mode == "github_reviews":
                    client._comments[0].update(
                        start_line=anchor["start"]["new_line"], start_side="RIGHT"
                    )
                original_position = copy.deepcopy(position)
                for expected_updates in (1, 0):
                    result = post_consensus(client, config, manifest, consensus)
                    self.assertEqual(result["created_discussions"], 0)
                    self.assertEqual(result["updated_discussions"], expected_updates)
                    self.assertEqual(result["summary_comment"]["surface_findings"], 0)
                    ledger = decode_state_note_body(client.state_notes[0]["body"])
                    self.assertEqual(ledger["records"][0]["discussion_id"], str(thread["id"]))
                expected_body, _ = render_body(group, manifest["run_id"], posting_mode=mode)
                roots = [
                    t
                    for t in client.list_threads(project, change)
                    if str(t["id"]) == str(thread["id"])
                ]
                self.assertEqual(roots[0]["notes"][0]["body"], expected_body)
                if mode == "github_reviews":
                    client.add_reply(
                        root_id, "/ai-review wontfix", author_id=7, author_login="writer"
                    )
                else:
                    self.assertEqual(roots[0]["notes"][0]["position"], original_position)
                    client.discussions[0]["notes"].append(
                        {
                            "id": 500,
                            "body": "/ai-review wontfix",
                            "author": {"id": 7, "username": "writer"},
                        }
                    )
                result = post_consensus(client, config, manifest, consensus)
                self.assertEqual(result["created_discussions"], 0)
                ledger = decode_state_note_body(client.state_notes[0]["body"])
                self.assertEqual(ledger["records"][0]["status"], "wontfix")
                self.assertEqual(ledger["records"][0]["root_note_id"], root_id)

    def test_refuted_lifecycle_and_rollback_conversion_on_both_platforms(self) -> None:
        old_schema = json.loads(
            (FIXTURE_ROOT / "compatibility/state-pre-refuted.schema.json").read_text()
        )

        for mode in ("gitlab_discussions", "github_reviews"):
            for earlier in ("resolve", "wontfix", "reopen"):
                for absent in (False, True):
                    with (
                        self.subTest(mode=mode, earlier=earlier, absent=absent),
                        tempfile.TemporaryDirectory() as tmp,
                    ):
                        config, manifest, diff_text = self._prepare_bundle(Path(tmp))
                        config = replace(config, posting=replace(config.posting, mode=mode))
                        if mode == "github_reviews":
                            manifest = dict(manifest, project_id="octo/repo")
                            client = FakeGitHubClient(
                                head_sha=manifest["head_sha"],
                                diff_text=diff_text,
                                user_permissions={7: 40},
                            )
                        else:
                            client = FakeGitLabClient(
                                head_sha=manifest["head_sha"], diff_text=diff_text
                            )
                        consensus = build_consensus(manifest, self._blocking_batches(), config)
                        project, change = manifest["project_id"], manifest["merge_request_iid"]
                        post_consensus(client, config, manifest, consensus)
                        thread = client.list_threads(project, change)[0]
                        root = thread["notes"][0]["id"]
                        identity = str(thread["id"])
                        sequence = [earlier, "refuted", "reopen", "refuted", "wontfix"]
                        for index, command in enumerate(sequence):
                            if mode == "github_reviews":
                                client.add_reply(
                                    root,
                                    f"/ai-review {command}",
                                    author_id=7,
                                    author_login="writer",
                                )
                            else:
                                client.discussions[0]["notes"].append(
                                    {
                                        "id": 10000 + index,
                                        "body": f"/ai-review {command}",
                                        "author": {"id": 7, "username": "writer"},
                                    }
                                )
                            current = (
                                dict(consensus, groups=[]) if absent and index >= 3 else consensus
                            )
                            result = post_consensus(client, config, manifest, current)
                            self.assertEqual(result["status"], "success")
                            ledger = decode_state_note_body(client.state_notes[0]["body"])
                            record = ledger["records"][0]
                            expected = {"resolve": "resolved", "reopen": "open"}.get(
                                command, command
                            )
                            self.assertEqual(record["status"], expected)
                            self.assertEqual(record["human_disposition"], command)
                            self.assertEqual(record["discussion_id"], identity)
                            self.assertEqual(record["root_note_id"], root)
                            threads = [
                                t
                                for t in client.list_threads(project, change)
                                if parse_marker(t["notes"][0]["body"])
                            ]
                            self.assertEqual(len(threads), 1)
                            self.assertEqual(threads[0]["resolved"], command != "reopen")
                            if command == "refuted":
                                with self.assertRaises(jsonschema.ValidationError):
                                    jsonschema.validate(ledger, old_schema)
                                # After the first refutation, model the next revision.
                                if index == 1:
                                    manifest = dict(manifest, head_sha="d" * 40, run_id="next-run")
                                    client.head_sha = manifest["head_sha"]
                                    consensus = dict(
                                        consensus,
                                        head_sha=manifest["head_sha"],
                                        run_id=manifest["run_id"],
                                    )
                                current = dict(
                                    current,
                                    head_sha=manifest["head_sha"],
                                    run_id=manifest["run_id"],
                                )
                                rerun = post_consensus(client, config, manifest, current)
                                for field in (
                                    "created_discussions",
                                    "updated_discussions",
                                    "resolved_discussions",
                                ):
                                    self.assertEqual(rerun[field], 0)
                            if index == len(sequence) - 1:
                                jsonschema.validate(ledger, old_schema)
                                # Historical refuted commands precede the rollback command.
                                rerun = post_consensus(client, config, manifest, current)
                                self.assertEqual(rerun["status"], "success")
                                self.assertEqual(
                                    decode_state_note_body(client.state_notes[0]["body"])[
                                        "records"
                                    ][0]["status"],
                                    "wontfix",
                                )

    def test_fyi_only_consensus_posts_summary_and_exits_zero(self) -> None:
        client, consensus, post_result, exit_code = self._run_e2e(self._fyi_batches())

        self.assertEqual(consensus["summary"]["surface_count"], 0)
        self.assertEqual(consensus["summary"]["fyi_count"], 1)
        self.assertEqual(post_result["status"], "success")
        self.assertEqual(post_result["created_discussions"], 0)
        self.assertEqual(client.discussion_count(), 0)
        self.assertEqual(post_result["summary_comment"]["action"], "created")
        self.assertEqual(len(client.summary_notes), 1)
        self.assertEqual(exit_code, 0)

    def test_github_reviews_posts_inline_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config, manifest, diff_text = self._prepare_bundle(Path(tmp))
            config = replace(config, posting=replace(config.posting, mode="github_reviews"))
            manifest = dict(manifest, project_id="octo-org/octo-repo", merge_request_iid="17")
            client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
            consensus = build_consensus(manifest, self._blocking_batches(), config)
            validate_instance(consensus, "consensus.schema.json")

            post_result = post_consensus(client, config, manifest, consensus)

        validate_instance(post_result, "post_result.schema.json")
        self.assertEqual(post_result["status"], "success")
        self.assertEqual(post_result["created_discussions"], 1)
        self.assertEqual(client.review_comment_count(), 1)
        self.assertEqual(len(client.state_notes), 1)
        self.assertEqual(exit_code_for_status(post_result["status"]), 0)

    def test_github_fyi_summary_updates_on_rerun(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config, manifest, diff_text = self._prepare_bundle(Path(tmp))
            config = replace(config, posting=replace(config.posting, mode="github_reviews"))
            manifest = dict(manifest, project_id="octo-org/octo-repo", merge_request_iid="17")
            client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
            consensus = build_consensus(manifest, self._fyi_batches(), config)

            # The ledger timestamp is part of the summary hash, so keep a clock tick
            # between the two posts out of the comparison.
            with patch("ai_review.posting.now_iso", return_value="2026-06-29T00:00:00Z"):
                first_post = post_consensus(client, config, manifest, consensus)
                second_post = post_consensus(client, config, manifest, consensus)

        validate_instance(first_post, "post_result.schema.json")
        validate_instance(second_post, "post_result.schema.json")
        self.assertEqual(first_post["summary_comment"]["action"], "created")
        self.assertEqual(second_post["summary_comment"]["action"], "unchanged")
        self.assertEqual(client.review_comment_count(), 0)
        self.assertEqual(len(client.summary_notes), 1)
        self.assertEqual(len(client.state_notes), 1)
        self.assertEqual(exit_code_for_status(second_post["status"]), 0)

    def test_github_rerun_with_unchanged_state_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config, manifest, diff_text = self._prepare_bundle(Path(tmp))
            config = replace(config, posting=replace(config.posting, mode="github_reviews"))
            manifest = dict(manifest, project_id="octo-org/octo-repo", merge_request_iid="17")
            client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
            consensus = build_consensus(manifest, self._blocking_batches(), config)

            first_post = post_consensus(client, config, manifest, consensus)
            second_post = post_consensus(client, config, manifest, consensus)

        validate_instance(first_post, "post_result.schema.json")
        validate_instance(second_post, "post_result.schema.json")
        self.assertEqual(first_post["created_discussions"], 1)
        self.assertEqual(second_post["created_discussions"], 0)
        self.assertGreaterEqual(second_post["skipped_unchanged"], 1)
        self.assertEqual(client.review_comment_count(), 1)
        self.assertEqual(len(client.state_notes), 1)

    def test_hostile_literal_body_rerun_is_idempotent_on_both_platforms(self) -> None:
        for posting_mode in ("gitlab_discussions", "github_reviews"):
            with self.subTest(posting_mode=posting_mode), tempfile.TemporaryDirectory() as tmp:
                config, manifest, diff_text = self._prepare_bundle(Path(tmp))
                batches = self._blocking_batches()
                for batch in batches:
                    finding = batch["findings"][0]
                    finding["title"] = "# hostile `title` $math$"
                    finding["body"] = (
                        "> not a quote\n- not a list\n```python\n"
                        "echo $total;\n````\n<!-- not a marker -->"
                    )
                    finding["evidence"] = ["records[0] runs before the guard\n> still literal"]
                    finding["suggestion"] = "```python\nreturn records[0]\n"

                if posting_mode == "github_reviews":
                    config = replace(config, posting=replace(config.posting, mode=posting_mode))
                    manifest = dict(
                        manifest,
                        project_id="octo-org/octo-repo",
                        merge_request_iid="17",
                    )
                    client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
                else:
                    client = FakeGitLabClient(head_sha=manifest["head_sha"], diff_text=diff_text)

                consensus = build_consensus(manifest, batches, config)
                first = post_consensus(client, config, manifest, consensus)
                second = post_consensus(client, config, manifest, consensus)

                if posting_mode == "github_reviews":
                    self.assertEqual(client.review_comment_count(), 1)
                    body = client.inline_comment_bodies()[0]
                else:
                    self.assertEqual(client.discussion_count(), 1)
                    body = client.created_discussion_bodies[0]
                self.assertEqual(first["created_discussions"], 1)
                self.assertEqual(second["created_discussions"], 0)
                self.assertGreaterEqual(second["skipped_unchanged"], 1)
                self.assertIsNotNone(parse_marker(body))
                self.assertEqual(body.count("<!--"), 1)

    def test_summary_marker_from_another_author_is_never_adopted(self) -> None:
        # SPEC-68 fix 2: on both platforms the bot creates and then keeps its own
        # summary, and the participant's note is neither edited nor mistaken for it.
        planted = f"<!-- ai-review-summary:v1 run_id=forged body_hash={'0' * 64} -->"
        for posting_mode in ("gitlab_discussions", "github_reviews"):
            with self.subTest(posting_mode=posting_mode), tempfile.TemporaryDirectory() as tmp:
                config, manifest, diff_text = self._prepare_bundle(Path(tmp))
                client: Any
                if posting_mode == "github_reviews":
                    config = replace(config, posting=replace(config.posting, mode=posting_mode))
                    manifest = dict(
                        manifest, project_id="octo-org/octo-repo", merge_request_iid="17"
                    )
                    client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
                else:
                    client = FakeGitLabClient(head_sha=manifest["head_sha"], diff_text=diff_text)
                planted_id = client.add_foreign_note(planted)
                consensus = build_consensus(manifest, self._fyi_batches(), config)

                # The ledger timestamp is part of the summary hash, so keep a clock tick
                # between the two posts out of the comparison.
                with patch("ai_review.posting.now_iso", return_value="2026-06-29T00:00:00Z"):
                    first = post_consensus(client, config, manifest, consensus)
                    second = post_consensus(client, config, manifest, consensus)

                # The fakes refuse to edit a note the bot did not author, so both
                # runs succeeding also proves the planted note was left alone.
                validate_instance(second, "post_result.schema.json")
                self.assertEqual(first["summary_comment"]["action"], "created")
                self.assertEqual(second["summary_comment"]["action"], "unchanged")
                self.assertEqual(
                    second["summary_comment"]["note_id"], first["summary_comment"]["note_id"]
                )
                self.assertIn(
                    f"ignored summary note {planted_id} from non-bot author 99", second["warnings"]
                )
                self.assertEqual(len(client.summary_notes), 2)
                self.assertEqual(len(client.state_notes), 1)

    def test_rerun_with_unchanged_state_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config, manifest, diff_text = self._prepare_bundle(Path(tmp))
            client = FakeGitLabClient(head_sha=manifest["head_sha"], diff_text=diff_text)
            consensus = build_consensus(manifest, self._blocking_batches(), config)
            validate_instance(consensus, "consensus.schema.json")

            # The ledger timestamp is part of the summary hash, so keep a clock tick
            # between the two posts out of the comparison.
            with patch("ai_review.posting.now_iso", return_value="2026-06-29T00:00:00Z"):
                first_post = post_consensus(client, config, manifest, consensus)
                second_post = post_consensus(client, config, manifest, consensus)

        validate_instance(first_post, "post_result.schema.json")
        validate_instance(second_post, "post_result.schema.json")
        self.assertEqual(first_post["created_discussions"], 1)
        self.assertEqual(second_post["created_discussions"], 0)
        self.assertEqual(second_post["updated_discussions"], 0)
        self.assertGreaterEqual(second_post["skipped_unchanged"], 1)
        self.assertEqual(client.discussion_count(), 1)
        self.assertEqual(second_post["summary_comment"]["action"], "unchanged")
        self.assertEqual(len(client.summary_notes), 1)
        self.assertEqual(len(client.state_notes), 1)
        self.assertEqual(exit_code_for_status(second_post["status"]), 0)

    def test_post_matches_current_state_without_rebuilding_consensus(self) -> None:
        for mode in ("gitlab_discussions", "github_reviews"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                config, manifest, diff_text = self._prepare_bundle(Path(tmp))
                config = replace(config, posting=replace(config.posting, mode=mode))
                client: Any = (
                    FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
                    if mode == "github_reviews"
                    else FakeGitLabClient(head_sha=manifest["head_sha"], diff_text=diff_text)
                )
                batches = self._blocking_batches()
                old = build_consensus(manifest, batches, config)
                for batch in batches:
                    finding = batch["findings"][0]
                    finding["fingerprints"]["title_fingerprint"] = "e" * 64
                    finding["candidate_issue_signature"]["title_fingerprint"] = "e" * 64
                    finding["body"] = "Updated body with the same underlying defect."
                current = build_consensus(manifest, batches, config)
                original = copy.deepcopy(current)
                old_id = old["groups"][0]["issue_id"]
                self.assertNotEqual(current["groups"][0]["issue_id"], old_id)
                validate_instance(current, "consensus.schema.json")

                # Historical state appears after the current artifact was built.
                first = post_consensus(client, config, manifest, old)
                updated = post_consensus(client, config, manifest, current)
                self.assertEqual(first["created_discussions"], 1)
                self.assertEqual(updated["created_discussions"], 0)
                self.assertEqual(updated["updated_discussions"], 1)
                self.assertEqual(updated["posted_discussions"][0]["issue_id"], old_id)
                state = decode_state_note_body(client.state_notes[0]["body"])
                self.assertEqual(state["records"][0]["issue_id"], old_id)
                self.assertEqual(state["records"][0]["status"], "open")

                # A later state change makes the same artifact ambiguous. A
                # settled candidate stays settled, and the open thread is safe.
                settled = dict(
                    copy.deepcopy(state["records"][0]),
                    issue_id="f" * 64,
                    discussion_id=None,
                    root_note_id=None,
                    status="wontfix",
                    human_disposition="wontfix",
                )
                state["records"].append(settled)
                client.update_state_note(
                    manifest["project_id"],
                    manifest["merge_request_iid"],
                    client.state_notes[0]["id"],
                    encode_state_note(state),
                )
                for _ in range(2):
                    result = post_consensus(client, config, manifest, current)
                    validate_instance(result, "post_result.schema.json")
                    self.assertEqual(result["status"], "success")
                    self.assertEqual(result["created_discussions"], 0)
                    self.assertEqual(result["updated_discussions"], 0)
                    self.assertEqual(result["resolved_discussions"], 0)
                    self.assertEqual(result["summary_comment"]["surface_findings"], 1)
                    state = decode_state_note_body(client.state_notes[0]["body"])
                    statuses = {r["issue_id"]: r["status"] for r in state["records"]}
                    self.assertEqual(statuses, {old_id: "stale", "f" * 64: "wontfix"})
                self.assertEqual(current, original)

    def _run_e2e(
        self, batches: list[dict[str, Any]]
    ) -> tuple[FakeGitLabClient, dict[str, Any], dict[str, Any], int]:
        with tempfile.TemporaryDirectory() as tmp:
            config, manifest, diff_text = self._prepare_bundle(Path(tmp))
            client = FakeGitLabClient(head_sha=manifest["head_sha"], diff_text=diff_text)
            consensus = build_consensus(manifest, batches, config)
            validate_instance(consensus, "consensus.schema.json")
            post_result = post_consensus(client, config, manifest, consensus)
            validate_instance(post_result, "post_result.schema.json")
            return client, consensus, post_result, exit_code_for_status(post_result["status"])

    def _prepare_bundle(self, tmp: Path) -> tuple[ReviewConfig, dict[str, Any], str]:
        bundle = prepare_simple_bundle(tmp)
        config = load_config(SHIPPED_CONFIG_PATH).to_dict()
        config["panel"]["min_successful_reviewers_for_resolution"] = 1
        config["state"]["retention"] = {"max_records": 200}
        manifest = load_json_file(bundle / "manifest.json")
        diff_text = (bundle / "mr.diff").read_text(encoding="utf-8")
        return validate_config(config), manifest, diff_text

    def _blocking_batches(self) -> list[dict[str, Any]]:
        first = self._finding(
            "claude",
            "1" * 64,
            title="Missing guard before records access",
            body="The new code reads records[0] before checking whether records is empty.",
            evidence_fingerprint="b" * 64,
            severity="blocker",
        )
        second = self._finding(
            "codex",
            "2" * 64,
            title="Missing guard before records access",
            body="The new code reads records[0] before checking whether records is empty.",
            evidence_fingerprint="b" * 64,
            severity="blocker",
        )
        return [self._batch("claude", first), self._batch("codex", second)]

    def _fyi_batches(self) -> list[dict[str, Any]]:
        finding = self._finding(
            "claude",
            "3" * 64,
            title="Missing guard before records access",
            body="The new code reads records[0] before checking whether records is empty.",
            evidence_fingerprint="c" * 64,
        )
        return [self._batch("claude", finding)]

    def _batch(self, reviewer: str, finding: dict[str, Any]) -> dict[str, Any]:
        findings = [copy.deepcopy(finding)]
        return {
            "schema_version": "finding_batch.v2",
            "duration_ms": 0,
            "error_class": None,
            "error_message_redacted": None,
            "run_id": "integration-run",
            "reviewer": reviewer,
            "adapter_status": "success",
            "model": "fixture-model",
            "started_at": "2026-07-11T00:00:00Z",
            "completed_at": "2026-07-11T00:00:01Z",
            "raw_finding_count": len(findings),
            "dropped_finding_count": 0,
            "effective_config_sha256": "0" * 64,
            "findings": findings,
        }

    def _finding(
        self,
        reviewer: str,
        source_id: str,
        *,
        title: str,
        body: str,
        evidence_fingerprint: str,
        severity: str = "major",
    ) -> dict[str, Any]:
        anchor = {
            "new_path": "src/foo.py",
            "old_path": "src/foo.py",
            "side": "new",
            "start": {"old_line": None, "new_line": 2, "line_code": None},
            "end": {"old_line": None, "new_line": 2, "line_code": None},
            "hunk_header": "@@ -1,4 +1,7 @@",
            "context_hash": "",
            "symbol": "extract_name",
        }
        anchor["context_hash"] = context_hash_from_unified_diff(
            (FIXTURE_ROOT / "diffs" / "simple.diff").read_text(encoding="utf-8"), anchor
        )
        return {
            "source_finding_id": source_id,
            "run_local_id": f"{reviewer}-1",
            "anchor": anchor,
            "severity": severity,
            "category": "correctness",
            "title": title,
            "body": body,
            "evidence": ['value = records[0]["name"]'],
            "suggestion": "Move the empty-records guard before indexing records[0].",
            "fingerprints": {
                "title_fingerprint": "d" * 64,
                "evidence_fingerprint": evidence_fingerprint,
            },
            "candidate_issue_signature": {
                "path_key": "src/foo.py",
                "category": "correctness",
                "side": "new",
                "context_hash": anchor["context_hash"],
                "title_fingerprint": "d" * 64,
                "symbol": "extract_name",
            },
        }


if __name__ == "__main__":
    unittest.main()
