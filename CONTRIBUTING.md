# Contributing

Thanks for helping. A few rules keep the project safe to publish and sign.

## Sign your commits (DCO)
Every commit needs a `Signed-off-by:` line, which says you agree to the
[Developer Certificate of Origin 1.1](https://developercertificate.org/): you wrote the change, or have the right to
submit it under this project's licence (AGPL-3.0-or-later). Add it with:

```powershell
git commit -s -m "your message"
```

There is no CLA.

## No real data
Never put saves (`.fm`), the app's databases, exports, real player data or screenshots with personal details in an
issue, a pull request or a commit. Test data is fictional; keep it that way. See [docs/DATA-POLICY.md](docs/DATA-POLICY.md).

Before you push, run:

```powershell
python tools\scrub_check.py
```

## Tests and lint
- `python -m pytest -q` must pass (the UI tests need Node.js).
- `ruff check src tests` must not report more errors than `tools/ruff_baseline.txt`.
- New behaviour comes with a test.

## Football Manager facts
Don't guess how the game works. Say where a fact comes from (an in-game screen, a test you ran). Don't copy text
or data from the game, its editor, other tools (FMRTE and others) or mods.
