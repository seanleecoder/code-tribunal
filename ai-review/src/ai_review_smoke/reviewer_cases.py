"""Reviewer-tag packaged-runtime cases.

These need the pinned CLIs, which only ``AI_REVIEW_REVIEWER_TAG`` has, so they are
a separate scope from :mod:`ai_review_smoke.base_cases` rather than skipped cases
in one suite -- a skip is indistinguishable from a check that quietly stopped
running.

The pipeline runs once in :meth:`PackagedReviewerImageTests.setUpClass` and each
case asserts one property of its artifacts. Two of the properties are additions
rather than reorganizations of the previous inline shell: the critique stage,
which no preflight exercised, and a panel taken from the registry's active seats
rather than a hard-coded list.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from ai_review.reviewers import trusted_runtime_root

from .manifest import PACKAGED_FIXTURES, PINNED_CLIS

# Generous relative to a mock run, which does no network I/O, but bounded so a
# hung CLI fails the preflight instead of the job's own wall clock.
_STEP_TIMEOUT_SECONDS = 300
_NODE_MODULES = Path("/usr/local/lib/node_modules")


def _fixture(kind: str) -> str:
    """The single declared packaged fixture of ``kind``, relative to the root."""
    paths = [relative for relative, entry_kind in PACKAGED_FIXTURES if entry_kind == kind]
    if len(paths) != 1:
        raise AssertionError(f"expected exactly one packaged {kind} fixture, got {paths}")
    return paths[0]


class PackagedReviewerImageTests(unittest.TestCase):
    seats: tuple[str, ...] = ()
    review_runs: dict[str, subprocess.CompletedProcess[str]] = {}
    critique_runs: dict[str, subprocess.CompletedProcess[str]] = {}
    consensus_run: subprocess.CompletedProcess[str] | None = None
    output_dir: Path
    _workspace: Path
    _env: dict[str, str]

    @classmethod
    def setUpClass(cls) -> None:
        from ai_review.reviewers import ACTIVE_REVIEWERS

        root = trusted_runtime_root()
        cls.seats = tuple(sorted(ACTIVE_REVIEWERS))
        cls._workspace = Path(tempfile.mkdtemp(prefix="ai-review-packaged-smoke."))
        input_dir = cls._workspace / "inputs"
        cls.output_dir = cls._workspace / "out"
        # Name every active seat explicitly: the preflight must prove the runner
        # handles all of them, whatever the shipped roster enables.
        # The one blind critique round is unconditional. Everything else uses
        # the shipped configuration an install receives.
        cls._env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", tempfile.gettempdir()),
            "TMPDIR": tempfile.gettempdir(),
            # run_reviewer.sh honors PYTHON; pin it to the interpreter running this
            # suite so a seat cannot land on a different one than the runner used.
            "PYTHON": sys.executable,
            "PYTHONPATH": str(root / "src"),
            "AI_REVIEW_CONFIG": str(root / "config" / "review.yaml"),
            "AI_REVIEW_INPUT_DIR": str(input_dir),
            "AI_REVIEW_OUTPUT_DIR": str(cls.output_dir),
            "AI_REVIEW_REVIEWERS": ",".join(cls.seats),
            "AI_REVIEW_LOCAL_MOCK": "1",
            "AI_REVIEW_ALLOW_LOCAL_MOCK": "true",
        }

        prepare = cls._run(
            [
                sys.executable,
                "-m",
                "ai_review.input_bundle",
                "local",
                "--config",
                cls._env["AI_REVIEW_CONFIG"],
                # Resolved from the same declaration the base scope asserts the
                # presence of, so the manifest and the run cannot disagree about
                # which fixtures the preflight actually reads.
                "--diff",
                str(root / _fixture("file")),
                "--repo",
                str(root / _fixture("directory")),
                "--out",
                str(input_dir),
            ]
        )
        if prepare.returncode != 0:
            # Every case below reads this bundle, so a failed prepare is an error
            # for the whole class rather than a misleading per-case failure.
            raise RuntimeError(f"packaged smoke prepare failed:\n{prepare.stdout}")

        runner = str(root / "adapters" / "run_reviewer.sh")
        cls.review_runs = {seat: cls._run([runner, seat, "review"]) for seat in cls.seats}
        cls.critique_runs = {seat: cls._run([runner, seat, "critique"]) for seat in cls.seats}
        cls.consensus_run = cls._run(
            [
                sys.executable,
                "-m",
                "ai_review.consensus",
                "--inputs",
                str(input_dir),
                "--findings-dir",
                str(cls.output_dir / "findings"),
                "--critiques-dir",
                str(cls.output_dir / "critiques"),
                "--out",
                str(cls.output_dir / "consensus" / "consensus.json"),
            ]
        )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls._workspace, ignore_errors=True)

    @classmethod
    def _run(cls, argv: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            argv,
            env=cls._env,
            cwd=tempfile.gettempdir(),
            capture_output=True,
            text=True,
            timeout=_STEP_TIMEOUT_SECONDS,
            check=False,
        )

    def _validate(self, path: Path, schema_name: str) -> dict[str, Any]:
        from ai_review.schema import load_json_file, validate_artifact

        self.assertTrue(path.is_file(), f"{path} was not written")
        instance = load_json_file(path)
        validate_artifact(instance, schema_name)
        self.assertIsInstance(instance, dict)
        return dict(instance)

    def test_every_adapter_script_is_executable(self) -> None:
        """A lost execute bit is invisible until a review job tries to spawn one."""
        from ai_review.reviewers import REVIEWERS, resolve_adapter_path

        scripts = [trusted_runtime_root() / "adapters" / "run_reviewer.sh"]
        scripts.extend(
            resolve_adapter_path(definition)
            for definition in REVIEWERS.values()
            if definition.adapter_path is not None
        )
        for script in scripts:
            with self.subTest(script=script.name):
                self.assertTrue(script.is_file(), f"{script} is missing from the image")
                self.assertTrue(os.access(script, os.X_OK), f"{script} is not executable")

    def test_pinned_clis_report_a_version(self) -> None:
        for cli in PINNED_CLIS:
            with self.subTest(cli=cli):
                self.assertIsNotNone(shutil.which(cli), f"{cli} does not resolve on the image PATH")
                completed = self._run([cli, "--version"])
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{cli} --version failed:\n{completed.stdout}\n{completed.stderr}",
                )

    def test_third_party_licence_texts_ship(self) -> None:
        licenses = trusted_runtime_root() / "licenses"
        self.assertTrue((licenses / "THIRD_PARTY_NOTICES.md").is_file())
        for component in ("codex", "ripgrep", "opencode"):
            with self.subTest(component=component):
                texts = list((licenses / component).glob("LICENSE*"))
                self.assertTrue(texts, f"no licence text for {component}")

    def test_claude_code_ships_as_npm_installs_it(self) -> None:
        """Both packages with their licences, and one copy of the linked binary."""
        packages = _NODE_MODULES / "@anthropic-ai"
        self.assertEqual(
            sorted(path.name for path in packages.iterdir()),
            ["claude-code", "claude-code-linux-x64"],
        )
        for package in packages.iterdir():
            self.assertTrue((package / "LICENSE.md").read_text(encoding="utf-8").strip())
        self.assertTrue(
            os.path.samefile(
                packages / "claude-code" / "bin" / "claude.exe",
                packages / "claude-code-linux-x64" / "claude",
            ),
            "the image stores the Claude Code binary twice",
        )

    def test_the_bundled_bubblewrap_does_not_ship(self) -> None:
        self.assertEqual(list((_NODE_MODULES / "@openai").rglob("bwrap")), [])

    def test_local_mock_review_validates_every_seats_batch(self) -> None:
        for seat in self.seats:
            with self.subTest(reviewer=seat):
                completed = self.review_runs[seat]
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{seat} review failed:\n{completed.stdout}\n{completed.stderr}",
                )
                batch = self._validate(
                    self.output_dir / "findings" / f"{seat}.json",
                    "finding_batch.schema.json",
                )
                self.assertEqual(batch["reviewer"], seat)
                self.assertEqual(batch["adapter_status"], "success")

    def test_local_mock_critique_completes_for_every_seat(self) -> None:
        """The critique stage, which no image preflight exercised before SPEC-58."""
        for seat in self.seats:
            with self.subTest(reviewer=seat):
                completed = self.critique_runs[seat]
                self.assertEqual(
                    completed.returncode,
                    0,
                    f"{seat} critique failed:\n{completed.stdout}\n{completed.stderr}",
                )
                batch = self._validate(
                    self.output_dir / "critiques" / f"{seat}.json",
                    "critique_batch.schema.json",
                )
                # A critique batch names its author `critic`, not `reviewer`.
                self.assertEqual(batch["critic"], seat)
                self.assertEqual(batch["adapter_status"], "success")

    def test_outcomes_are_complete_without_status_json_mirrors(self) -> None:
        from ai_review.schema import load_json_file

        self.assertFalse(list((self.output_dir / "status").glob("*.json")))
        for directory in ("findings", "critiques"):
            for seat in self.seats:
                outcome = load_json_file(self.output_dir / directory / f"{seat}.json")
                self.assertGreaterEqual(outcome["duration_ms"], 0)
                self.assertIsNone(outcome["error_message_redacted"])
                self.assertNotIn("accepted_finding_count", outcome)
                self.assertNotIn("usable_for_resolution", outcome)

    def test_local_consensus_validates_against_its_schema(self) -> None:
        assert self.consensus_run is not None
        self.assertEqual(
            self.consensus_run.returncode,
            0,
            f"consensus failed:\n{self.consensus_run.stdout}\n{self.consensus_run.stderr}",
        )
        consensus = self._validate(
            self.output_dir / "consensus" / "consensus.json", "consensus.schema.json"
        )
        self.assertEqual(
            sorted(consensus["successful_reviewers"]),
            list(self.seats),
            f"every seat must be usable in the packaged run: {json.dumps(consensus)[:400]}",
        )
