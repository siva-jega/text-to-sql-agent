# Text-to-SQL agent (Hex take-home, practice solution)

An agent that answers natural-language questions about a DuckDB database by writing SQL,
scored against an easy and a hard question set.

**Status:** starter code only. No improvements yet, and no baseline scores recorded.

## Credit

The assignment, starter code, evaluation data and business-rule guides are by
[Hex](https://hex.tech), from
[hex-inc/ai-eng-takehome](https://github.com/hex-inc/ai-eng-takehome) at commit `a008277`.
They are used under the [MIT License](LICENSE). The first commit in this repo is an import
of Hex's code; the upstream repo has the original history and authors.

This is self-directed practice. It is not affiliated with or endorsed by Hex.

- [ASSIGNMENT.md](ASSIGNMENT.md): Hex's original README, unchanged
- [SETUP.md](SETUP.md): Hex's setup guide

## Changes from upstream

- Hex's README moved to `ASSIGNMENT.md`, and this README added
- `.gitattributes` and `hecks.duckdb.zip` (about 270 MB, stored in Git LFS) removed; get it from Hex's repo as shown below

## Setup

Needs macOS or Linux (on Windows, use WSL), [Git LFS](https://git-lfs.com),
[uv](https://docs.astral.sh/uv/getting-started/installation/) and `unzip`.

Run these from the root of this repo:

```bash
git lfs install
git clone --depth 1 https://github.com/hex-inc/ai-eng-takehome.git ../hex-upstream
unzip ../hex-upstream/hecks.duckdb.zip -d .
uv sync
cp .env.example .env    # then add your OpenRouter key; never commit .env
uv run check-setup
```

## Evaluate

```bash
uv run evaluate --split both
```

## Results

| Date | Change | Easy | Hard |
| --- | --- | --- | --- |
| | Baseline (starter agent) | not run yet | not run yet |
