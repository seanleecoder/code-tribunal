from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PUBLISH_WORKFLOW = _REPO_ROOT / ".github" / "workflows" / "publish-ai-review-images.yml"
_AI_REVIEW_ROOT = Path(__file__).resolve().parents[2]
_BASE_DOCKERFILE = _AI_REVIEW_ROOT / "images" / "base.Dockerfile"
_LICENSES = _AI_REVIEW_ROOT / "images" / "licenses"


class RuntimeDistributionContractTests(unittest.TestCase):
    """Layout assertions about the shipped package that need no repository files."""

    def test_internal_python_tree_does_not_claim_typed_distribution(self) -> None:
        package_root = _AI_REVIEW_ROOT / "src" / "ai_review"
        init_text = (package_root / "__init__.py").read_text(encoding="utf-8")

        self.assertFalse((package_root / "py.typed").exists())
        self.assertNotIn("__version__", init_text)


class RepositoryDistributionContractTests(unittest.TestCase):
    """Source-layout assertions; repository-only files are omitted from images."""

    @classmethod
    def setUpClass(cls) -> None:
        if not (_REPO_ROOT / "pyproject.toml").exists():
            raise unittest.SkipTest(
                "repository distribution metadata is intentionally absent from runtime images"
            )

    def test_a_real_clone_carries_the_workflows_these_contracts_assert(self) -> None:
        """A clone must not silently skip the workflow contracts.

        The `.github` presence guards let a sparse checkout or archive export skip
        gracefully, but that also means CI could stop exercising these contracts
        without anyone noticing. A tree with `.git` is a real clone, so the workflow
        must be there; absence is a broken checkout, not a supported context.
        """
        if not (_REPO_ROOT / ".git").exists():
            self.skipTest("not a git clone; sparse or exported tree")

        self.assertTrue(
            _PUBLISH_WORKFLOW.is_file(),
            "a git clone must contain the publish workflow these contracts assert",
        )

    def _publish_workflow(self) -> str:
        """Read the publish workflow, skipping where `.github` is absent.

        The image build deliberately omits `.github`, and a sparse checkout or
        archive export can have `pyproject.toml` without it, so the class-level skip
        is not sufficient. Matches the convention in `test_ci_template.py`.
        """
        if not _PUBLISH_WORKFLOW.is_file():
            self.skipTest("publish workflow is not present in this checkout")
        return _PUBLISH_WORKFLOW.read_text(encoding="utf-8")

    def test_pyproject_contains_tool_configuration_only(self) -> None:
        config = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

        self.assertNotIn("build-system", config)
        self.assertNotIn("project", config)
        self.assertNotIn("setuptools", config.get("tool", {}))

    def test_container_copies_only_the_internal_package_from_src(self) -> None:
        dockerfile = _BASE_DOCKERFILE.read_text(encoding="utf-8")

        self.assertIn("COPY ai-review/src/ai_review /opt/ai-review/src/ai_review", dockerfile)
        self.assertNotIn("COPY ai-review/src /opt/ai-review/src", dockerfile)

    def test_container_copies_only_the_runtime_tree(self) -> None:
        """Every COPY source is allowlisted, so test code and tooling stay out (N20).

        Build-only inputs such as the pin files are bind-mounted into the RUN that
        reads them, and the preflight drivers are mounted by their wrappers.
        """
        dockerfile = _BASE_DOCKERFILE.read_text(encoding="utf-8")

        self.assertEqual(
            re.findall(r"(?m)^COPY\s+(\S+)\s", dockerfile),
            [
                "LICENSE",
                "ai-review/adapters",
                "ai-review/config",
                "ai-review/prompts",
                "ai-review/rules",
                "ai-review/schemas",
                "ai-review/src/ai_review",
            ],
        )

    def test_notices_name_every_shipped_licence_text(self) -> None:
        notices = _LICENSES / "THIRD_PARTY_NOTICES.md"
        named = set(re.findall(r"\]\((?!https?:)([^)]+)\)", notices.read_text(encoding="utf-8")))
        texts = {path for path in _LICENSES.rglob("*") if path.is_file() and path != notices}
        # Spelled out, so that removing a text together with its link still fails.
        expected = {
            "codex/LICENSE",
            "codex/LICENSE-ratatui",
            "codex/LICENSE-rusty_v8",
            "codex/LICENSE-v8",
            "codex/LICENSE-wezterm",
            "codex/NOTICE",
            "opencode/LGPL-2.0",
            "opencode/LGPL-2.1",
            "opencode/LICENSE",
            "opencode/LICENSE-bun",
            "opencode/MIT-template",
            "ripgrep/COPYING-jemalloc",
            "ripgrep/LICENCE-pcre2",
            "ripgrep/LICENSE-MIT",
            "ripgrep/LICENSE-sljit",
        }

        self.assertEqual(named, expected)
        self.assertEqual({path.relative_to(_LICENSES).as_posix() for path in texts}, expected)
        for path in texts:
            self.assertTrue(path.read_text(encoding="utf-8").strip(), f"{path} is empty")

    def test_generated_artifacts_are_excluded_from_git_and_container_contexts(self) -> None:
        root_only = {"build/", "dist/", ".coverage"}
        any_depth = {"*.egg-info/", "__pycache__/", "*.py[cod]"}
        gitignore = (_REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        dockerignore = (_REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

        self.assertLessEqual(root_only | any_depth, set(gitignore))
        # .dockerignore patterns anchor at the context root, unlike .gitignore, so
        # artifacts that appear beside nested sources need an explicit **/ prefix.
        self.assertLessEqual(root_only | {f"**/{p}" for p in any_depth}, set(dockerignore))

    def test_no_merge_gate_remains_in_the_runtime_or_its_schemas(self) -> None:
        """The gate is deleted, not disabled. Nothing may still name it.

        Code Tribunal publishes review output and never decides whether a change
        may merge, so a reintroduced module, schema, or type must fail the build
        rather than reappear quietly.
        """
        package_root = _AI_REVIEW_ROOT / "src" / "ai_review"
        schemas_root = _AI_REVIEW_ROOT / "schemas"

        self.assertFalse((package_root / "gate.py").exists())
        self.assertFalse((schemas_root / "gate_result.schema.json").exists())

        for source in sorted(package_root.rglob("*.py")):
            text = source.read_text(encoding="utf-8")
            tokens = ("GateResult", "GateStatus", "gate_result", "merge_gate")
            with self.subTest(source=source.name):
                for token in tokens:
                    self.assertNotIn(token, text, f"{source.name} still names {token}")

        from ai_review import config as config_module

        self.assertNotIn("merge_gate", config_module.TOP_LEVEL_KEYS)
        self.assertFalse(hasattr(config_module, "MERGE_GATE_KEYS"))

        for schema in sorted(schemas_root.glob("*.json")):
            with self.subTest(schema=schema.name):
                self.assertNotIn("block_merge", schema.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
