# Release process

A release is the signed tag `vX.Y.Z` on a release commit `P`
([ADR-0004](../decisions/0004-simplified-release-process.md)). Two commits make it:

- **`R`** is the source commit on `main` from which both images are built.
- **`P`** pins those images in the templates and adds the changelog section, nothing else.

The image digests in `P` identify the release. A green [canary](../evidence/RUNBOOK.md#candidate-canary)
on exactly those digests is its proof. The tag cites that run, and the release notes record both,
because the canary's own files expire.

## Release version contract

- Versions are `MAJOR.MINOR.PATCH`, optionally with a prerelease suffix such as `2.1.0-rc.1`. Numeric
  parts of a suffix have no leading zeros. Build metadata such as `+build.1` is rejected.
- A version with a suffix becomes a GitHub prerelease, never the latest release.
- Only `v3.0.0` and later can be published. Older tags are never published again.
- Image tags are `<series>-<R>`. The series is `IMAGE_VERSION` in
  `.github/workflows/publish-ai-review-images.yml`. Raise it before `R` for a new minor version, not
  for a patch.

## Release sequence

First, act on every due row of the [compatibility register](temporary-compatibility.md), and delete
finished specs from [`docs/improvement-specs/`](../improvement-specs/README.md).

1. **Land `R`.** Merge all changes to `main` with `make quality` green, and leave the changelog
   entries under `[Unreleased]`. The push builds, tests, publishes and attests both images. Any change
   to `ai-review/src` needs both images rebuilt.

   All [image gates](testing.md#image-gates) must pass. If a new CLI or package layout affects
   something a reviewer needs, try exactly that in the built image. A version or feature list proves
   only that the program is there.

2. **Run the canary.** Run `make demo-preflight` first; it finds problems on the demos before you
   spend tokens. Then start the canary with the references from the image workflow:

   ```bash
   gh workflow run candidate-canary.yml --ref main \
     -f runtime_source="$R" \
     -f base_image="ghcr.io/seanleecoder/code-tribunal/ai-review-base:<series>-$R@sha256:<digest>" \
     -f reviewer_image="ghcr.io/seanleecoder/code-tribunal/ai-review-reviewer:<series>-$R@sha256:<digest>" \
     -f campaigns=panel,lifecycle,hostile
   ```

   `panel` and `lifecycle` are always required, `hostile` when the
   [checklist](#release-pull-request-checklist) says so. A failed run blocks the release. Fix the
   cause and start a **new** run; a rerun of failed jobs is not accepted.

3. **Open the release pull request.** It may change only the GitHub reusable workflow, the GitLab
   template, `CHANGELOG.md` and `docs/`:
   - Set the canary's exact references: the `container:` images in
     `.github/workflows/ai-review-reusable.yml`, and `AI_REVIEW_BASE_IMAGE`,
     `AI_REVIEW_REVIEWER_IMAGE` and `AI_REVIEW_TRUSTED_IMAGE_SHA` in
     `ai-review/ci/review.gitlab-ci.yml`.
   - Move the `[Unreleased]` entries under `## [X.Y.Z] - YYYY-MM-DD`. That section becomes the release
     notes, so describe known limitations there.
   - Copy the [checklist](#release-pull-request-checklist) into the description, with the canary's URL.

   Run `make quality` and `make release-check P=HEAD`. The release check compares the pins on both
   platforms with `R`, and the changed paths with the list above. It does not read the changes: the
   review must confirm that they only pin and document. Changes to the caller belong in `R`, so that
   the canary tests them.

   **Merge nothing else between `R` and `P`.** If something lands, start again with a new `R` and
   canary.

4. **Merge and tag.** Use a **merge commit**; that commit is `P`. Then sign it:

   ```bash
   git fetch origin
   P=$(git rev-parse origin/main)
   make release-check P="$P"
   git tag -s "v$V" "$P" -m "Code Tribunal $V" -m "Canary-run: $RUN_ID"
   git verify-tag "v$V"
   git push origin "v$V"
   ```

   The message must have exactly one `Canary-run: <run id>` line.

5. **Publication** starts when you push the tag. `publish-release.yml` runs
   `scripts/check_release.py publish` from `main` and never runs code from the tag. It requires:
   - an annotated tag on `main`, under its own signed name, by a signer listed on `main`;
   - a `P` that passes the release check and has its changelog section;
   - a successful first attempt of the canary on `main`, for exactly these images, with `panel`,
     `lifecycle` and `repository_read: true` for Claude, Codex and OpenCode on both platforms.

   It then checks that the tag has not moved, and creates the release from the changelog section and
   an identity block: commits, images, canary verdicts and the `gh attestation verify` command.

   **If publication fails,** start it again from `main`:

   ```bash
   gh workflow run publish-release.yml --ref main -f tag="v$V"
   ```

   **For a backport** to an older series, start it this way with `-f latest=false`. If the tag push
   published it first, run `gh release edit v<newest> --latest`.

   **Before you make the evidence rules stricter,** publish all signed tags that still wait. If a
   waiting tag cannot meet the new rules, keep it and make a new version with a new canary.

Never move a release tag to another commit or recreate a release. Publish a new patch version.

## Release pull-request checklist

Copy this into the description. Say for each item whether it applied; the review checks the evidence.

- [ ] **Compatibility targets:** for each row in the [compatibility register](temporary-compatibility.md),
  why it stays, or that it was removed before `R`.
- [ ] **Image tool gates:** link the green image workflow for `R`, with the Claude, Codex and OpenCode
  gates.
- [ ] **Canary:** link the green run with `panel` and `lifecycle` on the exact pinned references. Both
  panel summaries record `repository_read: true` for Claude, Codex and OpenCode, and name each model.
- [ ] **Hostile campaign:** required when `git diff --name-only v<previous> R` lists
  `ai-review/ci/review.gitlab-ci.yml` or `scripts/pipeline_trust.py`, or when the way prepare gets
  credentials changed (`ai-review/src/ai_review/input_bundle.py`,
  `ai-review/src/ai_review/platform/runtime.py`). Confirm that the run includes `hostile`, or say why it
  does not apply. Publication does not check this.
- [ ] **Body-format refresh:** if the text or marker of an unchanged finding changed (the
  `render_body_hostile.json` golden file changes), do one
  [refresh run](../evidence/RUNBOOK.md#body-format-refresh) on a thread from a released image. Update the
  [example](../reading-a-review.md#example) if readers see a difference.
- [ ] **Effort routes:** if effort profiles changed, do the
  [effort-route check](../evidence/RUNBOOK.md#effort-routes-and-the-three-seat-default-smoke).
- [ ] **Three-seat default smoke:** if the default roster or a default model changed, do one run with the
  exact defaults, unless the canary's panel already used them.
- [ ] **Known limitations:** update the [coverage gaps](../evidence/RUNBOOK.md#carried-coverage-gaps), and
  describe any gap that limits a release claim in the changelog. There are no waivers.
- [ ] **`R..P` review:** the changes only pin and document; `make release-check P=<head>` passes.

## Tag signing

Tags are signed with SSH. In a fresh clone, run:

```bash
git config gpg.format ssh
git config user.signingkey ~/.ssh/<your-key>.pub
git config tag.gpgsign true
git config gpg.ssh.allowedSignersFile .github/allowed_signers
```

- If `git tag -s` says `unable to sign the tag`, load the key with `ssh-add`.
- `git verify-tag v2.1.0` must print `Good "git" signature for <signer>`. `No principal matched` means
  that the key is not in [`.github/allowed_signers`](../../.github/allowed_signers).
- Add a releaser to that file when they join, and remove them when they leave. The tagger's email must
  be one of their entries. The GitHub noreply address is listed for releasers whose other address is
  private.
- Publication uses only the list on `main`. A removed key can no longer publish, even a tag it signed
  earlier. A local check does not prove that publication will accept the tag.
- `v1.0.0` and `v1.0.1` are unsigned. Do not tag them again.

GitHub shows **Verified** only if the key is also registered as a *signing* key on the releaser's
account:

```bash
gh auth refresh -h github.com -s admin:ssh_signing_key
gh api --method POST user/ssh_signing_keys -f title=<name> -f key="$(cat ~/.ssh/<your-key>.pub)"
```

## Releases before 2.1.0

Releases up to 2.0.3 have a manifest with a checksum instead, and notes in `release/<version>.md` at
their tags. Check a manifest with the tools of its own tag:

```bash
git worktree add /tmp/code-tribunal-v2.0.3 v2.0.3
(cd /tmp/code-tribunal-v2.0.3 && \
  PYTHONPATH=ai-review/src:scripts python scripts/check_release_manifest.py /path/to/release-manifest.json)
```
