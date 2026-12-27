# Getting started with Code Tribunal

1. [Find and verify a release](#find-and-verify-a-release).
2. Install it on [GitHub](github.md) or [GitLab](gitlab.md).

## Find and verify a release

Choose a release from the
[release list](https://github.com/seanleecoder/code-tribunal/releases). Its notes end with a
"Release identity" block that names the release commit and both images.

Replace `v5.0.0` with the release you chose:

```bash
git clone https://github.com/seanleecoder/code-tribunal.git
cd code-tribunal
TAG=v5.0.0
git -c gpg.ssh.allowedSignersFile=.github/allowed_signers verify-tag -v "$TAG"
git rev-parse "$TAG^{commit}"
```

Continue only if:

1. The first check prints `Good "git" signature for` a named signer, and its `tag` line names
   your release, for example `tag v5.0.0`. "No principal matched" means that the key is not in
   the signer list.
2. The commit equals the "Release commit" in the release notes.
3. GitHub shows the tag as **Verified**.

The signer list comes from the same repository as the tag, so the first check shows only that
the two agree. **Verified** adds that the key belongs to the tagger's GitHub account. Neither
says that the code has no defects. For later upgrades, keep your own copy of the signer list
and compare it.

**To check how the images were built,** run the `gh attestation verify` example from the release
notes twice:

1. As shown, for the reviewer image.
2. With the full "Base image" reference, including its `@sha256:` digest, after `oci://`. Keep
   every other option.

Both runs must succeed.
