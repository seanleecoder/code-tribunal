# Image supply chain

## What is pinned

| Input | Pinned in |
|---|---|
| Reviewer CLIs | `package.json` and `package-lock.json`, with npm integrity hashes |
| Python packages in the base image | `python-constraints.txt`, including indirect ones |
| Python and Node base images | `base.Dockerfile` and `reviewer.Dockerfile`, by digest |
| GitHub actions and job containers | The workflows, by commit SHA or digest |
| `ca-certificates` and `git` | **Not pinned.** They come from Debian when the base image is rebuilt. A repository snapshot would fix this, but would delay security updates |

`make supply-chain` and `make workflow-pins` check these pins.

- `rg` comes from the Codex package, and OpenCode uses the same file.
- The reviewer image has no Node runtime. The build fails if a CLI is no longer a native program.
- `reviewer.Dockerfile` explains which files are removed from the CLI packages. Nothing is removed
  from Claude Code, which is proprietary.
- `licenses/` ships as `/opt/ai-review/licenses`. The images have no licence label, because one
  licence cannot describe their contents.

## Updates

[Renovate](../../renovate.json) opens one grouped pull request a week, separate ones for major
versions, and one at once for a known vulnerability in a direct npm or Python dependency. It never
changes the `ai-review-base` and `ai-review-reviewer` pins.

For each update:

1. Read the upstream release notes.
2. **Python:** if a package's requirements changed, refresh `python-constraints.txt` from a clean
   resolver in the same pull request. Renovate does not do this.
3. **Any CLI:** [check the licences](#licence-review).
4. **Codex:** check the `rg` version in the build log, because OpenCode uses it too. If `rg` or
   `codex-package.json` is gone, study the new package layout before you upgrade.
5. **Node:** stay on the stable Current line, not LTS.
6. Run `make supply-chain workflow-pins` and the tests, build the images, and run the
   [image gates](../../docs/development/testing.md#image-gates). CI does all of this too. On an
   arm64 host, build with `--platform linux/amd64`.

To update by hand:

- **npm:** run `npm install --package-lock-only` in `ai-review/images` with the pinned Node image.
- **Python base image:** find the digest with
  `docker buildx imagetools inspect python:<version>-slim-trixie`. Change `base.Dockerfile` and the
  default in `reviewer.Dockerfile` together.

### Licence review

No check detects an upstream licence change. For every CLI update:

1. Compare the upstream licence files at the new tag with `licenses/`. Include the ripgrep version
   that Codex bundles and the Bun version that OpenCode embeds.
2. **Codex:** take Ratatui's licence from the release that `codex-rs/Cargo.lock` pins.
3. **OpenCode:** take Bun's licence from the version in the `packageManager` field. Recheck the
   recorded tags and the list of components without their own notice.
4. Update `THIRD_PARTY_NOTICES.md` if a text, a component or the files we remove changed.
5. If you add or remove a text, update the expected paths in `test_distribution_contract.py`.

## Pin new images

After the images are published from `main`, copy the source commit and both digests from the
workflow summary. Change `.github/workflows/ai-review-reusable.yml` and
`ai-review/ci/review.gitlab-ci.yml` together, and set `AI_REVIEW_TRUSTED_IMAGE_SHA` to that commit.
Only a release commit does this; see the
[release process](../../docs/development/release-process.md).
