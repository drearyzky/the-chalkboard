# Data policy

This repository is public. Football Manager's data belongs to Sports Interactive / SEGA, and players' careers are
their own, so:

- Test data (`tests/fixtures/`) is fictional: made-up names, clubs, ids and dates. Keep it that way.
- Never commit `.fm` saves, the app's databases, exports from a save, real player data or screenshots with personal
  details (real name, Windows username, folder paths, API keys).
- Run `python tools\scrub_check.py` before every push. CI runs it too.
- Reports to fmsave follow its CONTRIBUTING.md: no saves in public, `validate --json` output, cropped screenshots,
  a few example values only.
