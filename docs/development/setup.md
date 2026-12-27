# Contributor setup

Use Python 3.15, as CI and the containers do. From the repository root:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
export PYTHONPATH="$PWD/ai-review/src"
.venv/bin/python scripts/check_markdown_links.py install \
  --cache-dir .venv/lychee-cache --bin-dir .venv/bin
export PATH="$PWD/.venv/bin:$PATH"
make quality
```

`make quality` is the gate that CI runs. You can run its parts alone:

| Command | Checks |
|---|---|
| `make docs-check` | Markdown links and anchors, with Lychee |
| `make lint` | Ruff lint and format |
| `make test` | pytest with coverage. `unittest` cannot run the whole suite |
| `make typecheck` | mypy on the whole package |
| `make supply-chain` | Image and package pins |
| `make workflow-pins` | Pins in GitHub workflows, with zizmor |

- `make` uses `.venv/bin/python` if it exists. To use another interpreter, set `PYTHON` to an
  **absolute** path.
- Ruff and mypy must have the versions in `requirements-dev.txt`.
- The Lychee installer supports Linux x86-64 and macOS, and verifies a pinned SHA-256.
- Without `GH_TOKEN`, zizmor runs offline and skips `ref-version-mismatch`. CI runs it.

`make review-local REVIEWER=claude` and `make consensus-local` run the pipeline with a mock
reviewer and no credentials. They write to `.ai-review-local/`, or to `LOCAL_OUT`.

## Termux development profile

Try installs in a disposable virtual environment first. Some tools have no Android build:

- **Ruff:** run `.venv/bin/python scripts/install_termux_ruff.py`. It downloads the pinned static
  Linux build from PyPI and compares it with the SHA-256 that PyPI publishes. That proves an
  intact download, not a reviewed pin.
- **mypy:** it needs `ast-serialize>=0.13.1,<1`, which needs Rust and maturin to build. If mypy
  itself is installed, use its Python parser (COMPAT-011):

  ```bash
  make quality MYPY_FLAGS=--no-native-parser
  ```

- **Lychee:** install the version in `ai-review/images/lychee.pin` yourself.
- **zizmor:** put the program from its `musllinux` wheel, at the version in
  `requirements-dev.txt`, in `.venv/bin` or `~/.local/bin`.

Put both folders on `PATH`, also in noninteractive shells:

```bash
export PATH="$PWD/.venv/bin:$HOME/.local/bin:$PATH"
```

This profile does not equal CI. Report the missing parser together with your results. Do not hide
missing dependencies with `--no-deps`, or call an environment of copied packages a clean install.
