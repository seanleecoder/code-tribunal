from __future__ import annotations

import contextlib
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, NamedTuple, cast
from unittest import mock

from ai_review import mock_reviewer
from ai_review.config import ReviewConfig, load_config
from ai_review.consensus import build_consensus
from ai_review.input_bundle import prepare_local_bundle
from ai_review.memory import decode_state_note_body
from ai_review.notes import parse_marker
from ai_review.platform import ReviewPlatformError
from ai_review.posting import post_consensus
from ai_review.prompt_render import build_pooled_findings
from ai_review.schema import (
    finalize_critique_batch,
    finalize_finding_batch,
    load_json_file,
    validate_instance,
)

from tests.support.outcomes import admit_batches

TESTS_ROOT = Path(__file__).resolve().parents[1]
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))
FakeGitHubClient = importlib.import_module("support.fake_github").FakeGitHubClient
FakeGitLabClient = importlib.import_module("support.fake_gitlab").FakeGitLabClient
_e2e_bundle = importlib.import_module("support.e2e_bundle")
SHIPPED_CONFIG_PATH = importlib.import_module("support.config_yaml").SHIPPED_CONFIG_PATH
FIXTURE_ROOT = _e2e_bundle.FIXTURE_ROOT
prepare_simple_bundle = _e2e_bundle.prepare_simple_bundle


OPEN, RESOLVED, DELETED = False, True, None
FAILED = "partial_failed"


class Step(NamedTuple):
    """One event, and what must hold after it.

    ``surface``, ``changed`` (another body), ``fyi``, ``absent`` and
    ``unconfirmed`` (absence without a quorum) each post a review of a new
    revision. ``resolve``, ``unresolve`` and ``delete`` are a person acting on the
    platform. ``calls`` lists the thread resolutions that posting requests and
    ``listed`` counts surfaced findings in the summary. ``warning`` is text that a
    warning must contain.
    """

    event: str
    thread: bool | None
    calls: tuple[bool, ...] = ()
    fault: str = ""
    status: str = "success"
    listed: int = 0
    warning: str = ""


FIXED = [Step("surface", OPEN), Step("absent", RESOLVED, calls=(True,))]
REOPENED = Step("surface", OPEN, calls=(False,))

JOURNEYS = {
    "returns after confirmed absence": [*FIXED, REOPENED, Step("surface", OPEN)],
    "returns as advisory first": [*FIXED, Step("fyi", RESOLVED), REOPENED],
    "resolved by a person while still reported": [
        Step("surface", OPEN),
        Step("resolve", RESOLVED),
        Step("surface", RESOLVED),
    ],
    "resolved by a person after the return": [
        *FIXED,
        REOPENED,
        Step("resolve", RESOLVED),
        Step("surface", RESOLVED),
    ],
    "resolved by a person, then confirmed absent": [
        Step("surface", OPEN),
        Step("resolve", RESOLVED),
        Step("absent", RESOLVED, calls=(True,)),
        REOPENED,
    ],
    # A thread that posting has just created is open: it needs no permission to reopen.
    "first thread after an advisory finding": [
        Step("fyi", DELETED),
        Step("absent", DELETED),
        Step("surface", OPEN, fault="resolution refused"),
    ],
    "first thread after a summary fallback": [
        Step("surface", DELETED, fault="creation refused", listed=1),
        Step("absent", DELETED),
        Step("surface", OPEN, fault="resolution refused"),
    ],
    # The thread was reopened but the ledger still says resolved.
    "summary refused, then fixed": [
        *FIXED,
        Step("surface", OPEN, calls=(False,), fault="summary refused", status="failed"),
        Step("absent", RESOLVED, calls=(True,)),
    ],
    "response lost, then fixed": [
        *FIXED,
        Step("surface", OPEN, calls=(False,), fault="response lost", status=FAILED, listed=1),
        Step("absent", RESOLVED, calls=(True,)),
    ],
    "response lost, then reported again": [
        *FIXED,
        Step("surface", OPEN, calls=(False,), fault="response lost", status=FAILED, listed=1),
        Step("surface", OPEN),
    ],
    "response lost, then absence unconfirmed": [
        *FIXED,
        Step("surface", OPEN, calls=(False,), fault="response lost", status=FAILED, listed=1),
        Step("unconfirmed", OPEN),
        Step("absent", RESOLVED, calls=(True,)),
    ],
    "reopened by a person, then still absent": [
        *FIXED,
        Step("unresolve", OPEN),
        Step("absent", RESOLVED, calls=(True,)),
    ],
    "reopening refused, then retried": [
        *FIXED,
        Step(
            "surface", RESOLVED, calls=(False,), fault="resolution refused", status=FAILED, listed=1
        ),
        REOPENED,
    ],
    "reopening refused with a changed body": [
        *FIXED,
        Step(
            "changed", RESOLVED, calls=(False,), fault="resolution refused", status=FAILED, listed=1
        ),
    ],
    # Nothing can be posted to a deleted thread, so the summary lists the finding.
    "deleted after the fix": [
        *FIXED,
        Step("delete", DELETED),
        Step("surface", DELETED, listed=1),
        Step("changed", DELETED, listed=1),
        Step("fyi", DELETED),
        Step("absent", DELETED),
    ],
    "deleted while reported": [
        Step("surface", OPEN),
        Step("delete", DELETED),
        Step("surface", DELETED, listed=1),
        Step("absent", DELETED, calls=(True,), warning="not listed"),
        Step("surface", DELETED, listed=1),
    ],
    "deleted during the run": [
        *FIXED,
        Step(
            "surface",
            DELETED,
            calls=(False,),
            fault="deleted after listing",
            status=FAILED,
            listed=1,
        ),
        Step("surface", DELETED, listed=1),
    ],
    # A truncated listing is no proof of deletion: the thread reopens once listed.
    "resolved thread missing from one listing": [
        *FIXED,
        Step("surface", RESOLVED, fault="listing truncated", listed=1),
        REOPENED,
    ],
    "open thread missing from one listing": [
        Step("surface", OPEN),
        Step("absent", RESOLVED, calls=(True,), fault="listing truncated"),
        Step("absent", RESOLVED),
    ],
    # On GitLab a thread is never listed as ours again once its root note is gone.
    "closing an unlisted thread refused, then retried": [
        Step("surface", OPEN),
        Step(
            "absent",
            OPEN,
            calls=(True,),
            fault="listing truncated, resolution refused",
            warning="not listed",
        ),
        Step("absent", RESOLVED, calls=(True,), fault="listing truncated"),
    ],
}


def _is_finding(thread: dict[str, Any]) -> bool:
    return parse_marker(str(thread["notes"][0]["body"])) is not None


def _finding_thread(client: Any) -> dict[str, Any] | None:
    threads = [item for item in client.list_threads("octo/repo", "7") if _is_finding(item)]
    assert len(threads) <= 1, f"expected at most one finding thread, got {len(threads)}"
    return threads[0] if threads else None


def _delete_thread(client: Any, thread_id: str) -> None:
    if hasattr(client, "_comments"):
        client._comments = [item for item in client._comments if str(item["id"]) != thread_id]
    else:
        client.discussions = [item for item in client.discussions if item["id"] != thread_id]


class MockScenarioLifecycleTests(unittest.TestCase):
    """End-to-end proof that the deterministic mock scenarios drive the real
    posting path: `blocking` creates one discussion, an unchanged `blocking`
    rerun is idempotent, and `blocking_alt` (same identity, different body)
    updates that same discussion in place. This locks the changed-body lifecycle
    guarantee the `blocking_alt` scenario exists for — token-free, no model."""

    REVIEWERS = ("claude", "codex", "opencode")

    # Posting/state/critique are driven through the documented AI_REVIEW_* env
    # overrides so `prepare` stamps them into the manifest's effective_config. That
    # keeps the manifest and the consensus-time config in agreement, so
    # `admit_batches` passes on inputs that could actually come from a
    # real prepare→consensus pipeline — rather than mutating the config after prepare
    # (which diverges the effective_config digest and only survives because
    # build_consensus is called directly).
    CONSENSUS_ENV = {
        # One variable selects the platform: posting.mode also selects the
        # adapter that stores persistent state, and AI_REVIEW_STATE_BACKEND is
        # retired and now rejected outright.
        "AI_REVIEW_POSTING_MODE": "github_reviews",
    }

    # Critique on, so prepare stamps it into the manifest's effective config.

    def _bundle(self, tmp: Path) -> tuple[dict[str, Any], dict[str, Any], str, Path]:
        bundle = prepare_simple_bundle(tmp)
        config = load_config(SHIPPED_CONFIG_PATH)
        manifest = dict(
            load_json_file(bundle / "manifest.json"),
            project_id="octo/repo",
            merge_request_iid="7",
        )
        diff_text = (bundle / "mr.diff").read_text(encoding="utf-8")
        return config, manifest, diff_text, bundle

    def _batches(
        self, scenario: str, input_dir: Path, manifest: dict[str, Any], config: ReviewConfig
    ) -> list[dict[str, Any]]:
        reviewers_cfg = config.reviewers
        with mock.patch.dict("os.environ", {"AI_REVIEW_MOCK_SCENARIO": scenario}):
            batches = []
            for reviewer in self.REVIEWERS:
                raw = mock_reviewer.review_batch(reviewer, input_dir)
                batches.append(
                    finalize_finding_batch(
                        raw,
                        reviewer=reviewer,
                        # Stamp the seat's configured model so the batch matches the
                        # effective config admit_batches checks against.
                        model=str(reviewers_cfg[reviewer].model),
                        run_id=manifest["run_id"],
                        started_at="2026-07-23T00:00:00Z",
                        effective_config_sha256=manifest["effective_config_sha256"],
                        input_dir=input_dir,
                    )
                )
        return batches

    @staticmethod
    def _marker_diff(*, unrelated_lines: int) -> str:
        """A src/foo.py diff whose `records[0]` marker sits mid-file with 8 stable
        context lines on each side. `unrelated_lines` inserts that many added lines
        in a separate earlier hunk, shifting the marker's line number while leaving
        its ±6 context window (and therefore its context_hash / identity) intact."""
        ctx_above = [f" ctx_above_{i}" for i in range(1, 9)]
        ctx_below = [f" ctx_below_{i}" for i in range(1, 9)]
        marker = "+    return records[0]"
        lines = [
            "diff --git a/src/foo.py b/src/foo.py",
            "--- a/src/foo.py",
            "+++ b/src/foo.py",
        ]
        if unrelated_lines:
            lines.append(f"@@ -0,0 +1,{unrelated_lines} @@")
            lines += [f"+# unrelated_{i}" for i in range(1, unrelated_lines + 1)]
            new_start = unrelated_lines + 1
        else:
            new_start = 1
        lines.append(f"@@ -1,16 +{new_start},17 @@")
        lines += ctx_above + [marker] + ctx_below
        return "\n".join(lines) + "\n"

    def _marker_bundle(self, tmp: Path, name: str, diff_text: str) -> tuple[Path, dict[str, Any]]:
        """Build a full input bundle from `diff_text` via prepare_local_bundle so the
        manifest carries a run_id consistent with the served diff — modelling a
        distinct revision rather than reusing one manifest with a
        swapped diff. Returns the bundle dir and its manifest (project/MR patched to
        the GitHub fake's coordinates)."""
        repo = tmp / f"{name}-repo"
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "foo.py").write_text(
            "def extract_name(records):\n    return records[0]\n", encoding="utf-8"
        )
        diff_file = tmp / f"{name}.diff"
        diff_file.write_text(diff_text, encoding="utf-8")
        bundle = prepare_local_bundle(
            load_config(SHIPPED_CONFIG_PATH),
            diff_file,
            repo,
            tmp / f"{name}-bundle",
        )
        manifest = dict(
            load_json_file(bundle / "manifest.json"),
            project_id="octo/repo",
            merge_request_iid="7",
        )
        return bundle, manifest

    def _source_ids(self, batch: dict[str, Any]) -> set[str]:
        return {f["source_finding_id"] for f in batch["findings"]}

    def _noise_critique(
        self,
        config: ReviewConfig,
        manifest: dict[str, Any],
        batches: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """OpenCode's validated noise vote on the first batch's finding.

        Callers pass only Claude's and Codex's batches, so OpenCode is the one
        eligible critic and its vote is a majority.
        """
        pooled = build_pooled_findings(manifest, batches, config, "opencode")
        source_id = sorted(self._source_ids(batches[0]))[0]
        target_id = next(
            short_id
            for short_id, target in pooled["source_finding_ids"].items()
            if target == source_id
        )
        noise = finalize_critique_batch(
            {
                "critiques": [
                    {
                        "target_id": target_id,
                        "duplicate_of_id": None,
                        "verdict": "noise",
                        "rationale": "Style preference, not a defect.",
                        "adjusted_severity": None,
                    }
                ]
            },
            critic="opencode",
            run_id=manifest["run_id"],
            effective_config_sha256=manifest["effective_config_sha256"],
            pooled_findings=pooled,
        )
        admit_batches(
            config=config,
            manifest=manifest,
            finding_batches=batches,
            critique_batches=[("opencode", noise)],
        )
        return noise

    def test_blocking_alt_updates_same_discussion_body_in_place(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict("os.environ", self.CONSENSUS_ENV),
        ):
            config, manifest, diff_text, bundle = self._bundle(Path(tmp))
            client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)

            blocking = self._batches("blocking", bundle, manifest, config)
            blocking_alt = self._batches("blocking_alt", bundle, manifest, config)

            # blocking and blocking_alt share finding identity (body is excluded).
            self.assertEqual(self._source_ids(blocking[0]), self._source_ids(blocking_alt[0]))

            # Inputs satisfy the real prepare→consensus integrity contract.
            admit_batches(
                config=config, manifest=manifest, finding_batches=blocking, critique_batches=[]
            )
            admit_batches(
                config=config, manifest=manifest, finding_batches=blocking_alt, critique_batches=[]
            )

            c_create = build_consensus(manifest, blocking, config)
            p_create = post_consensus(client, config, manifest, c_create)
            body_after_create = self._inline_body(client)
            c_unchanged = build_consensus(manifest, blocking, config)
            p_unchanged = post_consensus(client, config, manifest, c_unchanged)
            c_body = build_consensus(manifest, blocking_alt, config)
            p_body = post_consensus(client, config, manifest, c_body)
            body_after_change = self._inline_body(client)

        for result in (p_create, p_unchanged, p_body):
            validate_instance(result, "post_result.schema.json")
        self.assertEqual(c_create["summary"]["surface_count"], 1)
        self.assertEqual(c_body["summary"]["surface_count"], 1)
        # create
        self.assertEqual(p_create["created_discussions"], 1)
        # unchanged rerun: idempotent, no new discussion
        self.assertEqual(p_unchanged["created_discussions"], 0)
        self.assertGreaterEqual(p_unchanged["skipped_unchanged"], 1)
        # changed body: in-place update on the SAME discussion
        self.assertEqual(p_body["created_discussions"], 0)
        self.assertEqual(p_body["updated_discussions"], 1)
        self.assertEqual(client.review_comment_count(), 1)
        # the single inline comment's body actually changed (content lock, not just
        # the updated_discussions counter)
        self.assertNotEqual(body_after_create, body_after_change)

    def test_line_movement_across_revisions_remaps_to_same_discussion(self) -> None:
        # Models a real cross-revision push, not just a diff swap: two INDEPENDENT
        # bundles are prepared (one per revision) so each manifest carries its own
        # run_id matching the diff it serves.
        # Revision 1 posts a blocking finding; revision 2 advances the head SHA and
        # serves a diff that inserts unrelated lines above the marker, outside its ±6
        # context window. Identity is head-independent (source_finding_id
        # is context_hash-based), so the stored anchor remaps to the marker's new line
        # and the existing discussion updates in place instead of a second opening.
        #
        # Revision 2 uses `blocking_alt` (same identity, different body) so the second
        # post is an OBSERVABLE update, not a same-body skip: without a body change the
        # run could report created=0 merely by recognising the existing discussion and
        # skipping it, never re-persisting the anchor. Forcing updated_discussions=1
        # exercises the update path and lets us assert the stored anchor actually moved
        # to revision 2's marker line via a "remapped" remap.
        #
        # SCOPE: this proves the *internal* remap contract — finding identity is
        # preserved and the persisted state anchor follows the marker, so the run
        # updates the one existing discussion rather than opening a duplicate. It does
        # NOT prove *platform-visible* re-anchoring: updating an existing GitHub/GitLab
        # comment rewrites its body, not its original diff position, and post.py marks
        # visible placement as requiring separate live validation. That visible
        # placement remains a documented, live-optional confirmation, not something
        # this test asserts.
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict("os.environ", self.CONSENSUS_ENV),
        ):
            tmpp = Path(tmp)
            diff1 = self._marker_diff(unrelated_lines=0)
            diff2 = self._marker_diff(unrelated_lines=3)
            bundle1, manifest1 = self._marker_bundle(tmpp, "r1", diff1)
            bundle2, manifest2_raw = self._marker_bundle(tmpp, "r2", diff2)
            config = load_config(SHIPPED_CONFIG_PATH)
            head2 = "0123456789abcdef0123456789abcdef01234567"
            manifest2 = dict(manifest2_raw, head_sha=head2)
            # A genuine second revision: new head SHA, and — because each bundle was
            # prepared from its own diff — a different run_id too.
            self.assertNotEqual(manifest1["head_sha"], manifest2["head_sha"])
            self.assertNotEqual(manifest1["run_id"], manifest2["run_id"])
            client = FakeGitHubClient(head_sha=manifest1["head_sha"], diff_text=diff1)

            b1 = self._batches("blocking", bundle1, manifest1, config)
            b2 = self._batches("blocking_alt", bundle2, manifest2, config)
            marker_line_1 = b1[0]["findings"][0]["anchor"]["start"]["new_line"]
            marker_line_2 = b2[0]["findings"][0]["anchor"]["start"]["new_line"]
            # The marker moved to a different line, but identity is stable.
            self.assertNotEqual(marker_line_1, marker_line_2)
            self.assertEqual(self._source_ids(b1[0]), self._source_ids(b2[0]))

            # Both revisions satisfy the real prepare→consensus integrity contract
            # (effective_config, run_id) before we build consensus.
            admit_batches(
                config=config, manifest=manifest1, finding_batches=b1, critique_batches=[]
            )
            admit_batches(
                config=config, manifest=manifest2, finding_batches=b2, critique_batches=[]
            )

            # revision 1
            c1 = build_consensus(manifest1, b1, config)
            p1 = post_consensus(client, config, manifest1, c1)
            # revision 2: the branch head advanced and the served diff moved the marker
            client.head_sha = head2
            client.diff_text = diff2
            c2 = build_consensus(manifest2, b2, config)
            p2 = post_consensus(client, config, manifest2, c2)
            record = self._sole_state_record(client)

        validate_instance(p1, "post_result.schema.json")
        validate_instance(p2, "post_result.schema.json")
        self.assertEqual(p1["created_discussions"], 1)
        # remapped across the revision onto the existing discussion, not a new one
        self.assertEqual(p2["created_discussions"], 0)
        # blocking_alt's body change makes rev 2 an observable in-place update
        self.assertEqual(p2["updated_discussions"], 1)
        self.assertEqual(client.review_comment_count(), 1)
        # the persisted anchor actually followed the marker to revision 2's line
        self.assertEqual(record["anchor"]["start"]["new_line"], marker_line_2)
        self.assertNotEqual(record["anchor"]["start"]["new_line"], marker_line_1)

    def test_majority_noise_on_a_rerun_keeps_the_thread_open(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict("os.environ", self.CONSENSUS_ENV),
        ):
            config, manifest, diff_text, bundle = self._bundle(Path(tmp))
            client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
            batches = self._batches("blocking", bundle, manifest, config)[:2]
            noise = self._noise_critique(config, manifest, batches)

            c_surface = build_consensus(manifest, batches, config)
            post_consensus(client, config, manifest, c_surface)
            c_noise = build_consensus(manifest, batches, config, critique_batches=[noise])
            p_noise = post_consensus(client, config, manifest, c_noise)
            record = self._sole_state_record(client)
            summaries = [str(note["body"]) for note in client.summary_notes]

        self.assertEqual(c_surface["summary"]["surface_count"], 1)
        self.assertEqual([group["decision"] for group in c_noise["groups"]], ["fyi"])
        self.assertEqual(p_noise["resolved_discussions"], 0)
        self.assertEqual(client.resolved_threads, {})
        self.assertEqual(record["status"], "open")
        self.assertEqual(record["last_decision"], "fyi")
        self.assertEqual(len(summaries), 1)
        self.assertIn("— marked noise by 1 independent critic", summaries[0])

    def test_noise_demoted_body_change_still_updates_the_thread_when_it_surfaces(self) -> None:
        # Surface A, then B demoted by noise, then B surfaced. The demoted run
        # leaves the thread showing A, so the surfaced run must update it.
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict("os.environ", self.CONSENSUS_ENV),
        ):
            config, manifest, diff_text, bundle = self._bundle(Path(tmp))
            client = FakeGitHubClient(head_sha=manifest["head_sha"], diff_text=diff_text)
            blocking = self._batches("blocking", bundle, manifest, config)[:2]
            blocking_alt = self._batches("blocking_alt", bundle, manifest, config)[:2]
            noise = self._noise_critique(config, manifest, blocking_alt)

            c_a = build_consensus(manifest, blocking, config)
            post_consensus(client, config, manifest, c_a)
            body_a = self._inline_body(client)
            c_noise = build_consensus(manifest, blocking_alt, config, critique_batches=[noise])
            post_consensus(client, config, manifest, c_noise)
            body_after_noise = self._inline_body(client)
            hash_after_noise = self._sole_state_record(client)["last_posted_body_hash"]
            c_b = build_consensus(manifest, blocking_alt, config)
            p_b = post_consensus(client, config, manifest, c_b)
            body_b = self._inline_body(client)
            record = self._sole_state_record(client)

        self.assertEqual(c_noise["groups"][0]["decision"], "fyi")
        self.assertEqual(body_after_noise, body_a)
        self.assertEqual(hash_after_noise, parse_marker(body_a)["body_hash"])
        self.assertEqual(p_b["updated_discussions"], 1)
        self.assertEqual(p_b["skipped_unchanged"], 0)
        self.assertNotEqual(body_b, body_a)
        self.assertEqual(record["last_posted_body_hash"], parse_marker(body_b)["body_hash"])

    def test_thread_resolution_follows_the_finding_across_revisions(self) -> None:
        for mode in ("github_reviews", "gitlab_discussions"):
            with (
                tempfile.TemporaryDirectory() as tmp,
                mock.patch.dict("os.environ", {"AI_REVIEW_POSTING_MODE": mode}),
            ):
                config, manifest, diff_text, bundle = self._bundle(Path(tmp))
                found = self._batches("blocking", bundle, manifest, config)[:2]
                changed = self._batches("blocking_alt", bundle, manifest, config)[:2]
                nothing = self._batches("none", bundle, manifest, config)
                noise = self._noise_critique(config, manifest, found)
                consensuses = {
                    "surface": build_consensus(manifest, found, config),
                    "changed": build_consensus(manifest, changed, config),
                    "fyi": build_consensus(manifest, found, config, critique_batches=[noise]),
                    "absent": build_consensus(manifest, nothing, config),
                }
                consensuses["unconfirmed"] = dict(
                    consensuses["absent"], resolution_eligible_reviewers=[]
                )
                for name, steps in JOURNEYS.items():
                    with self.subTest(name, mode=mode):
                        fake = FakeGitHubClient if mode == "github_reviews" else FakeGitLabClient
                        client = fake(head_sha="", diff_text=diff_text)
                        for number, step in enumerate(steps, 1):
                            if step.event in consensuses:
                                client.head_sha = f"{number:040x}"
                                self._check_post(
                                    client,
                                    config,
                                    dict(manifest, head_sha=client.head_sha),
                                    consensuses[step.event],
                                    step,
                                    f"step {number}: {step}",
                                )
                            else:
                                thread = _finding_thread(client)
                                assert thread is not None
                                thread_id = str(thread["id"])
                                if step.event == "delete":
                                    _delete_thread(client, thread_id)
                                else:
                                    client.resolve_thread(
                                        "octo/repo", "7", thread_id, step.event == "resolve"
                                    )
                            thread = _finding_thread(client)
                            self.assertEqual(
                                None if thread is None else thread["resolved"],
                                step.thread,
                                f"step {number}: {step}",
                            )

    def _check_post(
        self,
        client: Any,
        config: ReviewConfig,
        manifest: dict[str, Any],
        consensus: Any,
        step: Step,
        message: str,
    ) -> None:
        calls = []
        real_resolve, real_list = client.resolve_thread, client.list_threads

        def resolve(project: str, change: str, thread_id: str, resolved: bool) -> Any:
            calls.append(resolved)
            if "resolution refused" in step.fault:
                raise ReviewPlatformError(step.fault)
            response = real_resolve(project, change, thread_id, resolved)
            if step.fault == "response lost":
                raise ReviewPlatformError(step.fault)
            return response

        def list_threads(*args: Any) -> Any:
            threads = real_list(*args)
            if "listing truncated" in step.fault:
                return [thread for thread in threads if not _is_finding(thread)]
            if step.fault == "deleted after listing":
                for thread in filter(_is_finding, threads):
                    _delete_thread(client, str(thread["id"]))
            return threads

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(client, "resolve_thread", resolve))
            stack.enter_context(mock.patch.object(client, "list_threads", list_threads))
            for fault, method in (
                ("creation refused", "create_inline_comment"),
                ("summary refused", "update_state_note"),
            ):
                if step.fault == fault:
                    stack.enter_context(
                        mock.patch.object(client, method, side_effect=ReviewPlatformError(fault))
                    )
            result = post_consensus(client, config, manifest, consensus)

        self.assertEqual(result["status"], step.status, f"{message} {result['warnings']}")
        self.assertEqual(calls, list(step.calls), message)
        if step.warning:
            self.assertTrue(any(step.warning in item for item in result["warnings"]), message)
        if step.fault != "summary refused":
            self.assertEqual(result["summary_comment"]["surface_findings"], step.listed, message)

    @staticmethod
    def _inline_body(client: FakeGitHubClient) -> str:
        bodies = client.inline_comment_bodies()
        assert len(bodies) == 1, f"expected one inline comment, got {len(bodies)}"
        return bodies[0]

    @staticmethod
    def _sole_state_record(client: FakeGitHubClient) -> dict[str, Any]:
        notes = client.list_state_notes("octo/repo", "7")
        assert len(notes) == 1, f"expected one state note, got {len(notes)}"
        state = decode_state_note_body(notes[0]["body"])
        records = state["records"]
        assert len(records) == 1, f"expected one state record, got {len(records)}"
        return cast(dict[str, Any], records[0])


if __name__ == "__main__":
    unittest.main()
