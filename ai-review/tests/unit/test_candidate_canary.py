from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import re
import ssl
import subprocess
import tempfile
import time
import unittest
import urllib.error
import zipfile
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import yaml
from ai_review.canary_repo_read import WITNESS_DIR, WITNESSED_REVIEWERS, witness_path
from ai_review.reviewers import REVIEWERS

from tests.support.canary_fixture import DEMO_ACCESS_SOURCE
from tests.support.repository_script import load_repository_script

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "candidate-canary.yml"
PANEL = ROOT / "scripts" / "canary_panel.py"
IDENTITY_VALIDATOR = ROOT / "scripts" / "validate_candidate_identity.py"
GITHUB_ORCHESTRATOR = ROOT / "scripts" / "canary_github.py"
GITLAB_ORCHESTRATOR = ROOT / "scripts" / "canary_gitlab.py"
CANARY_CLI = ROOT / "scripts" / "canary.py"
pipeline_trust = load_repository_script("pipeline_trust", ROOT / "scripts" / "pipeline_trust.py")


class CandidateCanaryWorkflowTests(unittest.TestCase):
    def test_state_uses_canonical_json_bytes_and_round_trips(self) -> None:
        common = load_repository_script(
            "candidate_canary_common", ROOT / "scripts" / "candidate_canary_common.py"
        )
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            self.assertIsNone(common.read_state(workdir))
            state = {"z": 2, "a": 1}
            common.write_state(workdir, state)
            self.assertEqual((workdir / "state.json").read_bytes(), b'{\n  "a": 1,\n  "z": 2\n}\n')
            self.assertEqual(common.read_state(workdir), state)

    def test_manual_inputs_and_protected_orchestration_are_fixed(self) -> None:
        workflow = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        inputs = workflow["on"]["workflow_dispatch"]["inputs"]
        required = {"runtime_source", "base_image", "reviewer_image"}
        self.assertEqual(set(inputs), required | {"campaigns"})
        self.assertTrue(all(inputs[name]["required"] == "true" for name in required))
        self.assertEqual(inputs["campaigns"]["required"], "false")
        self.assertEqual(inputs["campaigns"]["default"], "panel,lifecycle,hostile")
        self.assertEqual(set(workflow["jobs"]), {"verify-candidate", "campaign"})
        self.assertEqual(
            workflow["jobs"]["verify-candidate"]["if"],
            "github.ref == 'refs/heads/main'",
        )
        for job in workflow["jobs"].values():
            self.assertEqual(job["environment"], "candidate-canary")
            checkout = job["steps"][0]
            self.assertEqual(checkout["with"]["ref"], "main")
            self.assertEqual(checkout["with"]["persist-credentials"], "false")

    def test_one_job_runs_every_selected_campaign_and_always_cleans_up(self) -> None:
        workflow = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        campaign = workflow["jobs"]["campaign"]
        self.assertEqual(
            campaign["strategy"],
            {
                "fail-fast": "false",
                "matrix": {"include": "${{ fromJSON(needs.verify-candidate.outputs.matrix) }}"},
            },
        )
        self.assertEqual(
            workflow["jobs"]["verify-candidate"]["outputs"]["matrix"],
            "${{ steps.identity.outputs.matrix }}",
        )
        steps = {step["name"]: step for step in campaign["steps"]}
        install = steps["Install validation dependency"]["run"]
        self.assertIn("jsonschema pyyaml", install)
        self.assertNotIn("requirements-dev", install)
        actions = [
            re.findall(r'python scripts/canary\.py "\$PLATFORM" "\$CAMPAIGN" (\S+)', step["run"])
            for step in campaign["steps"]
            if "canary.py" in step.get("run", "")
        ]
        self.assertEqual(actions, [["create"], ["run"], ["cleanup"]])
        for name in ("Clean up demo", "Upload redacted summary"):
            self.assertEqual(steps[name]["if"], "always()")
        self.assertNotIn("if", steps["Run the campaign steps"])
        self.assertEqual(steps["Upload redacted summary"]["with"]["if-no-files-found"], "error")

    def test_only_canary_steps_get_a_token_and_only_for_their_own_platform(self) -> None:
        workflow = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        # The fallback is empty: one platform's token must never reach the other.
        tokens = {
            f"{variable}": f"${{{{ matrix.platform == '{platform}' && secrets.{secret} || '' }}}}"
            for variable, platform, secret in (
                ("GH_TOKEN", "github", "CANDIDATE_CANARY_GITHUB_TOKEN"),
                ("GITLAB_CANARY_TOKEN", "gitlab", "CANDIDATE_CANARY_GITLAB_TOKEN"),
            )
        }
        campaign = workflow["jobs"]["campaign"]
        self.assertNotIn("secrets.", json.dumps(campaign["env"]))
        for step in campaign["steps"]:
            with self.subTest(step=step["name"]):
                env = step.get("env") or {}
                if "canary.py" in step.get("run", ""):
                    self.assertEqual({name: env.get(name) for name in tokens}, tokens)
                else:
                    self.assertNotIn("secrets.", json.dumps(step))

    def test_campaign_requires_full_image_verification_after_pulls(self) -> None:
        workflow = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        verification = workflow["jobs"]["verify-candidate"]
        steps = verification["steps"]
        validators = [
            (index, step)
            for index, step in enumerate(steps)
            if "python scripts/validate_candidate_identity.py" in step.get("run", "")
        ]
        self.assertEqual(len(validators), 2)
        (input_index, inputs), (verify_index, verify) = validators
        self.assertNotIn("--verify-images", inputs["run"])
        self.assertIn("--verify-images", verify["run"])
        for step in (inputs, verify):
            self.assertIn('--campaigns "$CAMPAIGNS"', step["run"])
            self.assertEqual(step["env"]["CAMPAIGNS"], "${{ inputs.campaigns }}")
        # The release check finds the run by its trailer and binds it through this file.
        self.assertIn('--candidate-out "$RUNNER_TEMP/identity/candidate.json"', verify["run"])
        upload = steps[verify_index + 1]
        self.assertTrue(upload["uses"].startswith("actions/upload-artifact@"))
        self.assertEqual(upload["with"]["name"], "candidate-canary-identity")
        self.assertEqual(upload["with"]["path"], "${{ runner.temp }}/identity/candidate.json")
        self.assertEqual(upload["with"]["if-no-files-found"], "error")
        self.assertEqual(
            workflow["run-name"],
            "Candidate Canary ${{ inputs.runtime_source }} [${{ inputs.campaigns }}]",
        )
        self.assertIn('--runtime-source "$RUNTIME_SOURCE"', verify["run"])
        self.assertIn('--base-image "$BASE_IMAGE"', verify["run"])
        self.assertIn('--reviewer-image "$REVIEWER_IMAGE"', verify["run"])
        self.assertEqual(verify["env"]["RUNTIME_SOURCE"], "${{ inputs.runtime_source }}")
        self.assertEqual(verify["env"]["BASE_IMAGE"], "${{ inputs.base_image }}")
        self.assertEqual(verify["env"]["REVIEWER_IMAGE"], "${{ inputs.reviewer_image }}")
        self.assertEqual(verify["env"]["GH_TOKEN"], "${{ github.token }}")
        pulls = "\n".join(step.get("run", "") for step in steps[input_index + 1 : verify_index])
        self.assertIn('docker pull "$BASE_IMAGE"', pulls)
        self.assertIn('docker pull "$REVIEWER_IMAGE"', pulls)
        self.assertNotIn("continue-on-error", verify)
        self.assertNotIn("if", verify)
        self.assertNotIn("continue-on-error", verification)
        # With no `if`, a failed identity check skips every campaign.
        self.assertEqual(workflow["jobs"]["campaign"]["needs"], "verify-candidate")
        self.assertNotIn("if", workflow["jobs"]["campaign"])

    def test_demo_coordinates_and_gitlab_artifact_authority_are_fixed(self) -> None:
        github = load_repository_script("canary_github", GITHUB_ORCHESTRATOR)
        gitlab = load_repository_script("canary_gitlab", GITLAB_ORCHESTRATOR)
        self.assertEqual(github.DEMO_REPOSITORY, "seanleecoder/code-tribunal-demo")
        self.assertEqual(gitlab.DEMO_PROJECT, "84667714")
        self.assertEqual(gitlab.TEMPLATE_PROJECT, "84667707")
        common = load_repository_script(
            "candidate_canary_common", ROOT / "scripts" / "candidate_canary_common.py"
        )
        environment = common.canary_stage_environment()
        self.assertIn("AI_REVIEW_LOCAL_MOCK=0", environment)
        self.assertEqual(common.reviewer_ids(), tuple(REVIEWERS))
        for reviewer in REVIEWERS:
            effort = f"AI_REVIEW_{reviewer.upper()}_EFFORT"
            self.assertIn(f"-u {effort}", environment)


class CanaryCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cli = load_repository_script("canary", CANARY_CLI)
        self.workdir = Path(self.enterContext(tempfile.TemporaryDirectory())) / "work"
        self.campaign = mock.Mock()
        self.enterContext(
            mock.patch.dict(self.cli.CAMPAIGNS, {("gitlab", "hostile"): self.campaign})
        )

    def _cli(self, action: str, *options: str) -> int:
        return self.cli.cli(["gitlab", "hostile", action, "--workdir", str(self.workdir), *options])

    def test_the_cli_implements_exactly_the_campaigns_the_workflow_can_select(self) -> None:
        identity = load_repository_script("validate_candidate_identity", IDENTITY_VALIDATOR)
        jobs = identity.job_matrix(list(identity.CAMPAIGNS))
        self.assertEqual({(j["platform"], j["campaign"]) for j in jobs}, set(self.cli.CAMPAIGNS))

    def test_each_action_reaches_its_campaign_and_run_reports_the_step_result(self) -> None:
        options = ("branch", "runtime-source", "base-image", "reviewer-image")
        self.assertEqual(self._cli("create", *(f"--{name}={name}" for name in options)), 0)
        (args,) = self.campaign.create.call_args.args
        self.assertEqual((args.branch, args.workdir), ("branch", self.workdir))
        self.assertTrue(self.workdir.is_dir())

        state = {"branch": "b", "candidate": {"runtime_source": "r"}, "change_url": "u"}
        (self.workdir / "state.json").write_text(json.dumps(state), encoding="utf-8")
        summary = self.workdir / "summary.json"
        for error in (None, self.cli.canary_gitlab.GitLabCanaryError("HTTP 500")):
            with self.subTest(error=error):
                step = mock.Mock(return_value={"seen": 1}, side_effect=error)
                never = mock.Mock(return_value={})
                self.campaign.steps.return_value = [("first", step), ("second", never)]
                self.assertEqual(self._cli("run", f"--summary-out={summary}"), 1 if error else 0)
                self.assertEqual(never.called, error is None)
                written = json.loads(summary.read_text(encoding="utf-8"))
                first = (
                    {"name": "first", "passed": False, "error": "HTTP 500"}
                    if error
                    else {"name": "first", "passed": True, "observed": {"seen": 1}}
                )
                self.assertEqual(written["steps"][0], first)
                del written["steps"]
                self.assertEqual(
                    written,
                    {
                        "schema_version": "candidate_canary_summary.v2",
                        "platform": "gitlab",
                        "campaign": "hostile",
                        "candidate": {"runtime_source": "r"},
                        "change_url": "u",
                        "passed": error is None,
                    },
                )

        self.assertEqual(self._cli("cleanup"), 0)
        self.campaign.cleanup.assert_called_once_with(state)

    def test_cleanup_without_state_does_nothing(self) -> None:
        self.assertEqual(self._cli("cleanup"), 0)
        self.campaign.cleanup.assert_not_called()

    def test_unknown_campaigns_and_missing_options_are_rejected(self) -> None:
        for argv in (
            ["github", "hostile", "cleanup", "--workdir", "w"],
            ["gitlab", "panel", "collect", "--workdir", "w"],
            ["gitlab", "panel", "create", "--workdir", "w", "--branch", "b"],
            ["gitlab", "panel", "run", "--workdir", "w"],
            ["gitlab", "panel", "run", "--workdir", "missing", "--summary-out", "o"],
        ):
            with (
                self.subTest(argv=argv),
                mock.patch("sys.stderr", new_callable=io.StringIO),
                self.assertRaises(SystemExit),
            ):
                self.cli.cli(argv)


class PanelValidationTests(unittest.TestCase):
    IMAGE = "reviewer@sha256:" + "c" * 64

    def setUp(self) -> None:
        self.panel = load_repository_script("canary_panel", PANEL)
        identity = {"run_id": "run-1", "effective_config_sha256": "a" * 64}
        self.artifacts: dict[str, dict[str, object]] = {
            "manifest.json": dict(identity),
            "consensus.json": {
                "panel_status": "full",
                "successful_reviewers": list(REVIEWERS),
                "resolution_eligible_reviewers": list(REVIEWERS),
            },
            "post_result.json": {
                "status": "success",
                "posted_discussions": [{"issue_id": "redacted-by-summary"}],
            },
        }
        for reviewer in REVIEWERS:
            findings = [{"title": "model finding"}] if reviewer == "codex" else []
            self.artifacts[f"findings/{reviewer}"] = {
                **identity,
                "reviewer": reviewer,
                "model": f"model-for-{reviewer}",
                "adapter_status": "success",
                "findings": findings,
                "raw_finding_count": len(findings),
                "dropped_finding_count": 0,
            }
            self.artifacts[f"critiques/{reviewer}"] = {
                **identity,
                "critic": reviewer,
                "adapter_status": "success",
            }
        for reviewer in WITNESSED_REVIEWERS:
            self.artifacts[witness_path(reviewer).name] = {
                **identity,
                "platform": "github",
                "reviewer": reviewer,
                "reviewer_image": self.IMAGE,
                "fixture": "demo-access-policy",
                "observed": True,
            }

    def _validate(self) -> dict[str, object]:
        def load(path: Path, _schema: str | None = None) -> dict[str, object]:
            key = f"{path.parent.name}/{path.stem}"
            return self.artifacts[key if key in self.artifacts else path.name]

        with mock.patch.object(self.panel, "_load", side_effect=load):
            return self.panel.validate_panel("github", Path("collected"), self.IMAGE)

    def test_success_summarizes_every_stage_without_model_bodies(self) -> None:
        observed = self._validate()
        self.assertEqual(set(observed["seats"]), set(REVIEWERS))
        self.assertEqual(observed["panel_status"], "full")
        self.assertEqual(observed["posted_thread_count"], 1)
        for reviewer in WITNESSED_REVIEWERS:
            review = observed["seats"][reviewer]["review"]
            self.assertIs(review["repository_read"], True)
            self.assertEqual(review["model"], f"model-for-{reviewer}")
        self.assertNotIn("redacted-by-summary", repr(observed))
        self.assertNotIn("model finding", repr(observed))

    def test_every_broken_stage_fails(self) -> None:
        witnesses = [
            (witness_path(reviewer).name, field, value, "repository read was not verified")
            for reviewer in WITNESSED_REVIEWERS
            for field, value in (
                *((field, "wrong") for field in self.artifacts[witness_path(reviewer).name]),
                ("observed", 1),  # 1 == True, but is not a verified boolean
                ("observed", False),
            )
        ]
        for name, field, value, message in (
            ("findings/opencode", "dropped_finding_count", 1, "not resolution-eligible"),
            ("findings/codex", "reviewer", "claude", "identity mismatch"),
            ("critiques/codex", "critic", "claude", "identity mismatch"),
            ("critiques/claude", "adapter_status", "model_error", "did not record success"),
            ("findings/claude", "run_id", "other", "run identity does not match"),
            ("critiques/claude", "effective_config_sha256", "b" * 64, "run identity"),
            ("consensus.json", "panel_status", "degraded", "panel_status is not full"),
            ("consensus.json", "successful_reviewers", ["claude"], "successful_reviewers"),
            ("consensus.json", "resolution_eligible_reviewers", [], "resolution_eligible"),
            ("post_result.json", "status", "stale_head", "posting did not succeed"),
            ("post_result.json", "posted_discussions", [], "posted no finding thread"),
            *witnesses,
        ):
            changes = {field: value}
            if field == "dropped_finding_count":
                changes["raw_finding_count"] = 1
            with (
                self.subTest(name=name, field=field, value=value),
                mock.patch.dict(self.artifacts[name], changes),
                self.assertRaisesRegex(self.panel.StepFailure, message),
            ):
                self._validate()

    def test_an_unverified_read_names_only_a_known_reason(self) -> None:
        reason = self.panel.UNREAD_REASONS[0]
        name = witness_path("claude").name
        for value, expected in (
            (reason, f": {reason}"),
            ("model text", ""),
            (["x"], ""),
            (None, ""),
        ):
            with (
                self.subTest(value=value),
                mock.patch.dict(self.artifacts[name], {"observed": False, "reason": value}),
                self.assertRaises(self.panel.StepFailure) as failure,
            ):
                self._validate()
            self.assertEqual(
                str(failure.exception), f"claude repository read was not verified{expected}"
            )

    def test_missing_or_invalid_artifacts_fail_without_quoting_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "post" / "post_result.json"
            path.parent.mkdir()
            for content in (None, '{"secret":', '["secret"]', '{"secret": "model output"}'):
                if content is not None:
                    path.write_text(content, encoding="utf-8")
                with (
                    self.subTest(content=content),
                    self.assertRaises(self.panel.StepFailure) as failure,
                ):
                    self.panel._load(path, "post_result.schema.json")
                self.assertEqual(
                    str(failure.exception), "post/post_result.json is missing or invalid"
                )


class CandidateIdentityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.identity = load_repository_script("validate_candidate_identity", IDENTITY_VALIDATOR)
        self.source = "a" * 40
        series = load_repository_script(
            "release_common", ROOT / "scripts" / "release_common.py"
        ).image_tag_series()
        self.base = (
            f"ghcr.io/seanleecoder/code-tribunal/ai-review-base:{series}-{self.source}"
            f"@sha256:{'b' * 64}"
        )
        self.reviewer = (
            f"ghcr.io/seanleecoder/code-tribunal/ai-review-reviewer:{series}-"
            f"{self.source}@sha256:{'c' * 64}"
        )

    def test_inputs_use_release_identity_authorities(self) -> None:
        with mock.patch.object(self.identity, "git_is_ancestor", return_value=True) as ancestor:
            coordinates = self.identity.validate_inputs(self.source, self.base, self.reviewer)
        ancestor.assert_called_once_with(self.source, "origin/main")
        self.assertEqual(coordinates["base"]["digest"], "sha256:" + "b" * 64)

    def _cli_args(self) -> list[str]:
        return [
            "--runtime-source",
            self.source,
            "--base-image",
            self.base,
            "--reviewer-image",
            self.reviewer,
            "--campaigns",
            "panel,lifecycle",
        ]

    def _verify_outputs(
        self, rejected_role: str | None = None
    ) -> list[subprocess.CompletedProcess[str]]:
        """Revision label, RepoDigests, and gh result per image, in call order."""
        outputs = []
        for role, digest in (("base", "b" * 64), ("reviewer", "c" * 64)):
            rejected = role == rejected_role
            outputs += [
                subprocess.CompletedProcess([], 0, stdout=self.source, stderr=""),
                subprocess.CompletedProcess(
                    [],
                    0,
                    stdout=f"ghcr.io/seanleecoder/code-tribunal/ai-review-{role}@sha256:{digest}",
                    stderr="",
                ),
                # Success needs no source in stdout; a rejection carries R in unrelated output.
                subprocess.CompletedProcess(
                    [],
                    1 if rejected else 0,
                    stdout=json.dumps({"unrelated": self.source}) if rejected else "Verified",
                    stderr="signer identity mismatch" if rejected else "",
                ),
            ]
        return outputs

    def test_cli_verifies_both_images_with_source_and_signer_constraints(self) -> None:
        with (
            mock.patch.object(self.identity, "git_is_ancestor", return_value=True),
            mock.patch.object(
                self.identity.subprocess, "run", side_effect=self._verify_outputs()
            ) as run,
        ):
            self.assertEqual(self.identity.cli([*self._cli_args(), "--verify-images"]), 0)
        self.assertEqual(run.call_count, 6)
        verifications = [call for call in run.call_args_list if call.args[0][0] == "gh"]
        self.assertEqual(
            verifications,
            [
                mock.call(
                    [
                        "gh",
                        "attestation",
                        "verify",
                        f"oci://{image}",
                        "--repo",
                        "seanleecoder/code-tribunal",
                        "--predicate-type",
                        "https://slsa.dev/provenance/v1",
                        "--source-ref",
                        "refs/heads/main",
                        "--source-digest",
                        self.source,
                        "--cert-identity",
                        "https://github.com/seanleecoder/code-tribunal/"
                        ".github/workflows/publish-ai-review-images.yml@refs/heads/main",
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                for image in (self.base, self.reviewer)
            ],
        )

    def test_candidate_file_is_written_only_after_both_images_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "identity" / "candidate.json"
            with (
                mock.patch.object(self.identity, "git_is_ancestor", return_value=True),
                mock.patch.object(
                    self.identity.subprocess, "run", side_effect=self._verify_outputs("reviewer")
                ),
                self.assertRaises(self.identity.CandidateIdentityError),
            ):
                self.identity.cli(
                    [*self._cli_args(), "--verify-images", "--candidate-out", str(out)]
                )
            self.assertFalse(out.exists())
            with (
                mock.patch.object(self.identity, "git_is_ancestor", return_value=True),
                mock.patch.object(
                    self.identity.subprocess, "run", side_effect=self._verify_outputs()
                ),
            ):
                self.identity.cli(
                    [*self._cli_args(), "--verify-images", "--candidate-out", str(out)]
                )
            self.assertEqual(
                json.loads(out.read_text(encoding="utf-8")),
                {
                    "schema_version": "candidate_canary_identity.v1",
                    "runtime_source": self.source,
                    "base_image": self.base,
                    "reviewer_image": self.reviewer,
                    "campaigns": ["panel", "lifecycle"],
                },
            )

    def test_campaign_selection_rejects_unknown_empty_and_repeated_campaigns(self) -> None:
        self.assertEqual(self.identity.campaign_selection("hostile"), ["hostile"])
        for value in ("", "panel,", "panel,unknown", "panel,panel"):
            with (
                self.subTest(value=value),
                self.assertRaises(self.identity.CandidateIdentityError),
            ):
                self.identity.campaign_selection(value)

    def test_input_only_cli_writes_the_job_matrix_without_verifying_images(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "1"}),
            mock.patch.object(self.identity, "git_is_ancestor", return_value=True),
            mock.patch.object(self.identity.subprocess, "run") as run,
        ):
            output = Path(tmp) / "output"
            args = [*self._cli_args(), "--github-output", str(output)]
            self.assertEqual(self.identity.cli(args), 0)
            branch, matrix = output.read_text(encoding="utf-8").splitlines()
        run.assert_not_called()
        self.assertEqual(branch, "branch=candidate-canary-7-1")
        self.assertEqual(
            json.loads(matrix.removeprefix("matrix=")),
            [
                {"campaign": campaign, "platform": platform}
                for campaign in ("panel", "lifecycle")
                for platform in ("github", "gitlab")
            ],
        )
        self.assertEqual(
            self.identity.job_matrix(["hostile"]), [{"campaign": "hostile", "platform": "gitlab"}]
        )

    def test_attestation_failures_cannot_pass_with_source_in_unrelated_output(self) -> None:
        for role in ("base", "reviewer"):
            with (
                self.subTest(role=role),
                mock.patch.object(self.identity, "git_is_ancestor", return_value=True),
                mock.patch.object(
                    self.identity.subprocess, "run", side_effect=self._verify_outputs(role)
                ),
                self.assertRaisesRegex(
                    self.identity.CandidateIdentityError, "signer identity mismatch"
                ),
            ):
                self.identity.cli([*self._cli_args(), "--verify-images"])

    def test_wrong_revision_label_fails(self) -> None:
        with (
            mock.patch.object(self.identity, "_run", return_value="d" * 40) as run,
            self.assertRaisesRegex(self.identity.CandidateIdentityError, "revision label"),
        ):
            self.identity.verify_pulled_image(
                role="base", image=self.base, runtime_source=self.source
            )
        self.assertEqual(run.call_count, 1)

    def test_wrong_registry_digest_fails(self) -> None:
        with (
            mock.patch.object(
                self.identity, "_run", side_effect=[self.source, "different@sha256:value"]
            ) as run,
            self.assertRaisesRegex(self.identity.CandidateIdentityError, "RepoDigests"),
        ):
            self.identity.verify_pulled_image(
                role="base", image=self.base, runtime_source=self.source
            )
        self.assertEqual(run.call_count, 2)


class CandidateCollectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.github = load_repository_script("canary_github_collection", GITHUB_ORCHESTRATOR)
        self.gitlab = load_repository_script("canary_gitlab_collection", GITLAB_ORCHESTRATOR)

    def test_github_polls_the_run_that_the_pull_request_started(self) -> None:
        commands: list[tuple[str, ...]] = []

        def run(*command: str, **_kwargs: object) -> str:
            commands.append(command)
            if command[:3] == ("gh", "run", "list"):
                return json.dumps([{"databaseId": 9}])
            if command[:3] == ("gh", "run", "view"):
                return json.dumps({"url": "run", "status": "completed", "conclusion": "success"})
            return ""

        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(self.github, "_run", side_effect=run),
            mock.patch.object(self.github.shutil, "copytree"),
        ):
            result = self.github.collect_panel("candidate", Path(tmp), time.monotonic() + 60)
        self.assertEqual(result, {"run_id": 9, "url": "run"})
        # Opening the PR already started the one review run; dispatching bills a second.
        self.assertFalse(any(command[:3] == ("gh", "workflow", "run") for command in commands))

    def test_gitlab_discovers_mr_pipeline_once_then_polls_only_that_pipeline(self) -> None:
        pipeline = {"id": 11, "web_url": "pipeline"}
        responses = [
            [{"id": 11}],
            {**pipeline, "status": "running"},
            {**pipeline, "status": "success"},
            [],
        ]
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(self.gitlab, "_request", side_effect=responses) as request,
            mock.patch.object(self.gitlab.time, "sleep"),
        ):
            result = self.gitlab.collect_panel("7", Path(tmp), time.monotonic() + 60)
        self.assertEqual(
            [
                call.args[1].partition(f"{self.gitlab.DEMO_PROJECT}/")[2]
                for call in request.mock_calls
            ],
            [
                "merge_requests/7/pipelines",
                "pipelines/11",
                "pipelines/11",
                "pipelines/11/jobs?per_page=100",
            ],
        )
        self.assertEqual(result, {"pipeline": 11, "url": "pipeline"})

    def test_github_takes_each_witness_only_from_its_own_review_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            artifacts = root / "artifacts"
            for name in (
                "ai-review-inputs",
                "ai-review-consensus",
                "ai-review-post",
                *(
                    f"ai-review-{stage}-{seat}"
                    for seat in REVIEWERS
                    for stage in ("review", "critique")
                ),
            ):
                (artifacts / name).mkdir(parents=True)
            # Every job tries to supply every seat's witness.
            for seat in REVIEWERS:
                for stage in ("review", "critique"):
                    for claimed in WITNESSED_REVIEWERS:
                        witness = artifacts / f"ai-review-{stage}-{seat}" / witness_path(claimed)
                        witness.parent.mkdir(exist_ok=True)
                        witness.write_text(f"{stage}-{seat}", encoding="utf-8")
            with (
                mock.patch.object(self.github, "await_new_run", return_value=12),
                mock.patch.object(self.github, "await_success", return_value={"url": "run"}),
                mock.patch.object(self.github, "download_run", return_value=artifacts),
            ):
                self.github.collect_panel("candidate", root / "collected", 10)
            collected = root / "collected/out" / WITNESS_DIR
            self.assertEqual(
                {path.name: path.read_text() for path in collected.iterdir()},
                {witness_path(seat).name: f"review-{seat}" for seat in WITNESSED_REVIEWERS},
            )

    def test_github_names_the_run_and_the_artifact_a_job_never_uploaded(self) -> None:
        # Both jobs are continue-on-error, so the run still ends with success.
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = Path(tmp) / "artifacts"
            (artifacts / "ai-review-inputs").mkdir(parents=True)
            with (
                mock.patch.object(self.github, "await_new_run", return_value=12),
                mock.patch.object(self.github, "await_success", return_value={"url": "run"}),
                mock.patch.object(self.github, "download_run", return_value=artifacts),
                self.assertRaisesRegex(
                    self.github.StepFailure, "run 12 uploaded no ai-review-review-claude artifact"
                ),
            ):
                self.github.collect_panel("candidate", Path(tmp) / "collected", 10)

    def test_gitlab_takes_each_witness_only_from_its_own_review_job(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = [
                {
                    "id": job_id,
                    "name": name,
                    "status": "success",
                    "artifacts_file": {"filename": "artifacts.zip"},
                }
                for job_id, name in enumerate(
                    (
                        *(f"AI review: [{seat}]" for seat in REVIEWERS),
                        *(f"AI critique: [{seat}]" for seat in REVIEWERS),
                        "AI consensus",
                    ),
                    1,
                )
            ]

            def artifact(job):
                content = io.BytesIO()
                with zipfile.ZipFile(content, "w") as archive:
                    for claimed in WITNESSED_REVIEWERS:
                        archive.writestr(f"out/{witness_path(claimed)}", job["name"])
                return content.getvalue()

            with (
                mock.patch.object(self.gitlab, "_first_pipeline", return_value=12),
                mock.patch.object(
                    self.gitlab, "_succeeded", return_value={"id": 12, "web_url": "run"}
                ),
                mock.patch.object(self.gitlab, "_jobs", return_value=jobs),
                mock.patch.object(self.gitlab, "_artifacts", side_effect=artifact),
            ):
                self.gitlab.collect_panel("7", root / "collected", 10)
            collected = root / "collected/out" / WITNESS_DIR
            self.assertEqual(
                {path.name: path.read_text() for path in collected.iterdir()},
                {witness_path(seat).name: f"AI review: [{seat}]" for seat in WITNESSED_REVIEWERS},
            )


class CandidateCanaryCleanupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.github = load_repository_script("canary_github_cleanup", GITHUB_ORCHESTRATOR)
        self.gitlab = load_repository_script("canary_gitlab_cleanup", GITLAB_ORCHESTRATOR)

    @staticmethod
    def _args(workdir: Path) -> argparse.Namespace:
        return argparse.Namespace(
            branch="candidate-test",
            base_image="ghcr.io/example/ai-review-base:1.0-test@sha256:" + "a" * 64,
            reviewer_image="ghcr.io/example/ai-review-reviewer:1.0-test@sha256:" + "b" * 64,
            runtime_source="c" * 40,
            workdir=workdir,
        )

    def _github_run(
        self,
        commands: list[tuple[str, ...]],
        *,
        demo_files: dict[str, str] | None = None,
        pr_error: Exception | None = None,
    ) -> Callable[..., str]:
        def run(*command: str, cwd: Path | None = None, capture: bool = True) -> str:
            del cwd, capture
            commands.append(command)
            if command[:3] == ("gh", "repo", "clone"):
                demo = Path(command[4])
                (demo / ".github/workflows").mkdir(parents=True)
                (demo / "src").mkdir()
                files = {"src/access.py": DEMO_ACCESS_SOURCE, **(demo_files or {})}
                for path, content in files.items():
                    (demo / path).write_text(content, encoding="utf-8")
            if command[:3] == ("gh", "pr", "create") and pr_error is not None:
                raise pr_error
            return ""

        return run

    def test_github_branch_only_state_deletes_the_remote_branch(self) -> None:
        with mock.patch.object(self.github, "_run") as run:
            self.github.cleanup({"branch": "candidate/test"})
        run.assert_called_once_with(
            "gh",
            "api",
            "--method",
            "DELETE",
            "repos/seanleecoder/code-tribunal-demo/git/refs/heads/candidate/test",
        )

    def test_github_records_branch_before_pull_request_creation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state.json"
            commands: list[tuple[str, ...]] = []
            run = self._github_run(
                commands, pr_error=self.github.GitHubCanaryError("creation failed")
            )
            args = self._args(root)
            with (
                mock.patch.object(self.github, "_run", side_effect=run),
                self.assertRaisesRegex(self.github.GitHubCanaryError, "creation failed"),
            ):
                self.github.create_panel(args)
            self.assertEqual(
                json.loads(state.read_text(encoding="utf-8")),
                {"branch": "candidate-test", "candidate": self.github.candidate_identity(args)},
            )
            workflow = (root / "demo" / self.github.GITHUB_WORKFLOW).read_text(encoding="utf-8")
            self.assertNotIn("AI_REVIEW_MANUAL", workflow)
            caller = self.github.GITHUB_CALLER
            self.assertEqual(
                (root / "demo" / caller).read_bytes(),
                (self.github.ROOT / caller).read_bytes(),
            )
            self.assertIn(
                (
                    "git",
                    "add",
                    self.github.GITHUB_CALLER,
                    self.github.GITHUB_WORKFLOW,
                    "src/gateway_access.py",
                ),
                commands,
            )
            # The runner has no git credentials; only gh's helper can authenticate the push.
            self.assertIn(
                (
                    "git",
                    "-c",
                    "credential.helper=",
                    "-c",
                    "credential.helper=!gh auth git-credential",
                    "push",
                    "origin",
                    "HEAD:candidate-test",
                ),
                commands,
            )

    def test_preexisting_panel_caller_is_reported_as_demo_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            commands: list[tuple[str, ...]] = []
            run = self._github_run(commands, demo_files={"src/gateway_access.py": "merged\n"})
            args = self._args(root)
            with (
                mock.patch.object(self.github, "_run", side_effect=run),
                self.assertRaisesRegex(
                    self.github.GitHubCanaryError, "demo repository already contains"
                ),
            ):
                self.github.create_panel(args)
            self.assertFalse(any("push" in command for command in commands))

            with (
                mock.patch.object(self.gitlab, "_raw_file", return_value=DEMO_ACCESS_SOURCE),
                mock.patch.object(self.gitlab, "_request", return_value={"file_name": "x"}),
                mock.patch.object(self.gitlab, "_commit") as commit,
                self.assertRaisesRegex(
                    self.gitlab.GitLabCanaryError, "demo repository already contains"
                ),
            ):
                self.gitlab.create_panel(args)
            commit.assert_not_called()

    def test_panel_requires_the_demo_helper_exports_on_both_platforms(self) -> None:
        drifted = DEMO_ACCESS_SOURCE.replace("def is_allowed(", "def renamed(")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            commands: list[tuple[str, ...]] = []
            run = self._github_run(commands, demo_files={"src/access.py": drifted})
            with (
                mock.patch.object(self.github, "_run", side_effect=run),
                self.assertRaisesRegex(self.github.GitHubCanaryError, "access helper contract"),
            ):
                self.github.create_panel(self._args(root))
            self.assertFalse(any("push" in command for command in commands))

            with (
                mock.patch.object(self.gitlab, "_raw_file", return_value=drifted),
                mock.patch.object(self.gitlab, "push_candidate_change") as push,
                self.assertRaisesRegex(self.gitlab.GitLabCanaryError, "access helper contract"),
            ):
                self.gitlab.create_panel(self._args(root))
            push.assert_not_called()

    def test_gitlab_records_template_branch_before_demo_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            commits = iter(
                [
                    {"id": "d" * 40},
                    self.gitlab.GitLabCanaryError("demo commit failed"),
                ]
            )

            def commit(*_args: object, **_kwargs: object) -> dict[str, object]:
                result = next(commits)
                if isinstance(result, Exception):
                    raise result
                return result

            args = self._args(Path(tmp))
            with (
                mock.patch.object(self.gitlab, "_commit", side_effect=commit),
                mock.patch.object(self.gitlab, "_raw_file", return_value=DEMO_ACCESS_SOURCE),
                mock.patch.object(self.gitlab, "_file_exists", return_value=False),
                mock.patch.object(self.gitlab, "_request", return_value={}),
                self.assertRaisesRegex(self.gitlab.GitLabCanaryError, "demo commit failed"),
            ):
                self.gitlab.create_panel(args)
            self.assertEqual(
                json.loads(state.read_text(encoding="utf-8")),
                {
                    "branch": "candidate-test",
                    "candidate": self.gitlab.candidate_identity(args),
                    "template_sha": "d" * 40,
                },
            )

    def test_gitlab_protects_the_branch_before_it_exists_and_waits_before_the_mr(self) -> None:
        events: list[str] = []
        committed: dict[str, list[dict[str, str]]] = {}
        protected_reports = iter([False, False, True])

        def request(method: str, path: str, **_kwargs: object) -> object:
            if path.endswith("/protected_branches"):
                events.append("protect")
                return {}
            if "/repository/branches/" in path:
                events.append("check")
                return {"protected": next(protected_reports)}
            if path.endswith("/merge_requests"):
                events.append("open_mr")
                return {"iid": 9, "web_url": "https://gitlab.example/mr/9"}
            raise AssertionError(f"unexpected {method} {path}")

        def commit(
            project: str, branch: str, message: str, actions: list[dict[str, str]]
        ) -> dict[str, object]:
            events.append(f"commit:{project}")
            committed[project] = actions
            return {"id": "d" * 40}

        with tempfile.TemporaryDirectory() as tmp:
            args = self._args(Path(tmp))
            with (
                mock.patch.object(self.gitlab, "_commit", side_effect=commit),
                mock.patch.object(self.gitlab, "_raw_file", return_value=DEMO_ACCESS_SOURCE),
                mock.patch.object(self.gitlab, "_file_exists", return_value=False),
                mock.patch.object(self.gitlab, "_request", side_effect=request),
                mock.patch.object(self.gitlab.time, "sleep"),
            ):
                self.gitlab.create_panel(args)
        demo = f"commit:{self.gitlab.DEMO_PROJECT}"
        self.assertLess(events.index("protect"), events.index(demo))
        self.assertEqual(events[events.index(demo) + 1 :], ["check", "check", "check", "open_mr"])
        self.assertEqual(
            [action["file_path"] for action in committed[self.gitlab.TEMPLATE_PROJECT]],
            ["ai-review/ci/review.gitlab-ci.yml"],
        )
        config = yaml.safe_load(committed[self.gitlab.DEMO_PROJECT][0]["content"])
        example = yaml.safe_load(self.gitlab.CONSUMER_EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(
            {key: value for key, value in config.items() if key != "include"},
            {key: value for key, value in example.items() if key != "include"},
        )
        self.assertEqual(
            pipeline_trust.find_trust_issues(
                config,
                expected_template_project=self.gitlab.TEMPLATE_PROJECT_PATH,
                expected_template_sha="d" * 40,
            ),
            [],
        )

    def test_gitlab_cleanup_attempts_every_resource_and_aggregates_failures(self) -> None:
        state = {"branch": "candidate/test", "mr_iid": "7"}
        for cleanup, methods in (
            (self.gitlab.cleanup, ["PUT", "DELETE", "DELETE", "DELETE"]),
            (self.gitlab.cleanup_lifecycle, ["DELETE", "PUT", "DELETE", "DELETE", "DELETE"]),
        ):
            errors = [self.gitlab.GitLabCanaryError(f"failure {n}") for n in range(len(methods))]
            with (
                self.subTest(cleanup=cleanup.__name__),
                mock.patch.object(self.gitlab, "_request", side_effect=errors) as request,
                self.assertRaisesRegex(
                    self.gitlab.GitLabCanaryError, f"failure 0; .*failure {len(methods) - 1}"
                ),
            ):
                cleanup(state)
            self.assertEqual([call.args[0] for call in request.mock_calls], methods)
            self.assertTrue(all(call.kwargs["allow_missing"] for call in request.mock_calls))
            self.assertIn("candidate%2Ftest", request.call_args.args[1])


class GitLabCanaryTransportTests(unittest.TestCase):
    PATH = "projects/1?private-query"

    def setUp(self) -> None:
        self.gitlab = load_repository_script("canary_gitlab", GITLAB_ORCHESTRATOR)
        self.enterContext(
            mock.patch.dict(os.environ, {"GITLAB_CANARY_TOKEN": "fixture-only-token"})
        )
        self.sleep = self.enterContext(mock.patch.object(self.gitlab.time, "sleep"))
        self.urlopen = self.enterContext(mock.patch.object(self.gitlab.urllib.request, "urlopen"))

    @staticmethod
    def _http_error(status: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError(
            "https://fixture?private-query", status, "fixture-only-token", {}, None
        )

    def test_only_replayable_calls_retry_and_errors_are_redacted(self) -> None:
        transient = (
            *(self._http_error(status) for status in (429, 502, 503, 504)),
            TimeoutError("fixture-only-token"),
            ConnectionResetError("fixture-only-token"),
            urllib.error.URLError("fixture-only-token"),
            http.client.IncompleteRead(b"fixture-only-token", 40),
            ssl.SSLError("fixture-only-token"),
        )
        permanent = tuple(self._http_error(status) for status in (400, 401, 403, 404, 409, 500))
        for error in (*transient, *permanent):
            for method, allow_missing, replayable in (
                ("GET", False, True),
                ("DELETE", True, True),
                ("DELETE", False, False),
                ("POST", False, False),
                ("PUT", True, False),
            ):
                if allow_missing and getattr(error, "code", None) == 404:
                    continue
                retried = replayable and error in transient
                self.urlopen.reset_mock()
                self.sleep.reset_mock()
                self.urlopen.side_effect = error
                with (
                    self.subTest(error=error, method=method, allow_missing=allow_missing),
                    self.assertRaises(self.gitlab.GitLabCanaryError) as failure,
                ):
                    self.gitlab._request(method, self.PATH, allow_missing=allow_missing)
                self.assertEqual(
                    self.sleep.call_args_list, [mock.call(5), mock.call(10)] if retried else []
                )
                self.assertEqual(self.urlopen.call_count, 3 if retried else 1)
                self.assertEqual(failure.exception.transient, retried)
                self.assertNotIn("private-query", str(failure.exception))
                self.assertNotIn("fixture-only-token", str(failure.exception))

    def test_a_retry_recovers_from_open_and_read_failures(self) -> None:
        broken = mock.MagicMock()
        broken.__enter__.return_value.read.side_effect = TimeoutError("read timed out")
        for first in (self._http_error(503), broken):
            self.urlopen.side_effect = [first, io.BytesIO(b'{"status":"running"}')]
            self.assertEqual(self.gitlab._request("GET", self.PATH), {"status": "running"})

    def test_an_already_deleted_resource_is_accepted_after_a_lost_response(self) -> None:
        self.urlopen.side_effect = [ssl.SSLError("lost response"), self._http_error(404)]
        self.assertIsNone(self.gitlab._request("DELETE", self.PATH, allow_missing=True))


class GitLabCanaryPollingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gitlab = load_repository_script("canary_gitlab", GITLAB_ORCHESTRATOR)
        self.now = 0.0
        self.sleeps: list[float] = []
        self.enterContext(
            mock.patch.object(self.gitlab.time, "monotonic", side_effect=lambda: self.now)
        )
        self.enterContext(mock.patch.object(self.gitlab.time, "sleep", side_effect=self._sleep))

    def _sleep(self, delay: float) -> None:
        self.sleeps.append(delay)
        self.now += delay

    def test_deadlines_name_the_last_transient_error_and_cap_the_sleep(self) -> None:
        outage = self.gitlab.GitLabCanaryError("sanitized outage", transient=True)
        for wait, sleeps in (
            (lambda: self.gitlab._await_protection("candidate", timeout_seconds=3), [2, 1]),
            (lambda: self.gitlab._first_pipeline("7", 3), [3]),
        ):
            self.now = 0
            self.sleeps.clear()
            with (
                self.subTest(sleeps=sleeps),
                mock.patch.object(self.gitlab, "_request", side_effect=outage),
                self.assertRaisesRegex(
                    self.gitlab.GitLabCanaryError, "last transient error: sanitized outage"
                ),
            ):
                wait()
            self.assertEqual(self.sleeps, sleeps)

    def test_an_outage_is_ridden_out_but_a_permanent_error_or_failure_is_immediate(self) -> None:
        outage = self.gitlab.GitLabCanaryError("outage", transient=True)
        for responses, message in (
            ([outage, {"status": "failed"}], "pipeline 11 ended failed"),
            ([self.gitlab.GitLabCanaryError("forbidden")], "forbidden"),
        ):
            self.sleeps.clear()
            with (
                self.subTest(message=message),
                mock.patch.object(self.gitlab, "_request", side_effect=responses) as request,
                self.assertRaisesRegex(self.gitlab.GitLabCanaryError, message),
            ):
                self.gitlab._succeeded(11, 60)
            self.assertEqual(request.call_count, len(responses))
            self.assertEqual(self.sleeps, [15] * (len(responses) - 1))


if __name__ == "__main__":
    unittest.main()
