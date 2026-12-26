# Getting started with Code Tribunal

Platform integration guides for deploying Code Tribunal in your CI/CD pipeline:

- [GitHub Actions integration guide](github.md) — Prerequisites, installation
  workflow, secrets, branch protection, and verification.
- [GitLab CI integration guide](gitlab.md) — Protected direct include,
  protected templates, pins, variables, and verification.
- [Example workflows](examples/) — A minimal GitLab direct include. GitHub uses
  the pinned reusable-workflow caller in the GitHub guide.

## Find and verify a release

Choose a release from the
[release list](https://github.com/seanleecoder/code-tribunal/releases). Its notes
end with a "Release identity" block that names the release commit and both images.

Replace `v5.0.0` with the release you chose:

```bash
git clone https://github.com/seanleecoder/code-tribunal.git
cd code-tribunal
TAG=v5.0.0
git -c gpg.ssh.allowedSignersFile=.github/allowed_signers verify-tag -v "$TAG"
git rev-parse "$TAG^{commit}"
```

Continue only if:

1. The first check prints `Good "git" signature for` a named signer, and its `tag`
   line names the release you chose, for example `tag v5.0.0`. "No principal
   matched" means that the key is not in the signer list.
2. The commit equals the "Release commit" in the release notes.
3. GitHub shows the tag as **Verified**.

The signer list comes from the same repository as the tag. The first check
therefore shows that the two agree, not who the signer is. The **Verified** label
adds that GitHub knows the key as belonging to the tagger's account. Neither
says that the code is free of defects. For later upgrades, keep your own copy of
the signer list and compare it.

To check how the images were built, run the `gh attestation verify` example from
the release notes once for each image in the "Release identity" block:

1. Run it as shown. It checks the reviewer image.
2. Run it again with only the `oci://` argument changed: put the full "Base image"
   reference, including its `@sha256:` digest, after `oci://`. Keep every other
   option.

Both runs must succeed. This check is separate from the tag check above.
