# The Chalkboard: FM Companion

A Windows desktop companion for Football Manager 27. It reads your save and shows your squad, scouting, office and
match data on a chalkboard, with an optional AI assistant (the Bootroom). It only reads saves: it never changes or
uploads them.

Copyright (C) 2026 drearyzky. This program is free software: you can redistribute it and/or modify it under the
terms of the GNU Affero General Public License as published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY; see [LICENSE](LICENSE).

## What it does
- **Squad:** your players on a tactics board, estimated role stars, condition, development, contracts and loans.
- **Scouting:** every player in the save, searchable, with league stats and comparisons.
- **Staff:** coaching stars per training category and the coach assignments grid.
- **Office:** promises, board requests and objectives, bids.
- **Matches:** results, team stats and player ratings.
- **Bootroom:** ask an AI about your club, using your own key from an AI provider.

Role stars and coaching stars are the app's own estimates, not numbers taken from the game.

## Install (Windows 10/11)
1. Download `The-Chalkboard-Setup-<version>.exe` from [Releases](https://github.com/drearyzky/the-chalkboard/releases).
2. Run it. It installs for your user only, no administrator rights needed.
   Until the installer is code-signed, Windows SmartScreen may warn about it: click **More info → Run anyway**.
   The project has applied to the [SignPath Foundation](https://signpath.org) for free code signing
   ([SignPath.io](https://about.signpath.io)); see the [code signing policy](CODE_SIGNING.md).
3. Start the app, pick your save (`.fm`) and wait for the first read.

Uninstall from Windows Settings → Apps. The app needs Microsoft Edge WebView2, which Windows 10/11 normally has.

### The Bootroom (optional)
The Bootroom uses your own API key from an AI provider; Groq has a free tier. Your key stays in Windows Credential
Manager and is only sent to the provider you choose.

### Competition names
Saves hold no competition names, only numbers. In Settings → Competition names you can paste your own list of
`database id,name` lines (the format fmsave's `--competition-names` reads), optionally with a third column for the
nation. Without it, leagues the app can't name show as "his league".

## Build from source
Needs Python 3.12+ and [Inno Setup](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`):

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

The installer appears in `dist\`. To run from source: `python -m pip install -e ".[dev]"`, then `python -m backroom`.
Tests: `python -m pytest -q`.

### Windows warning
The installer isn't code-signed yet, so Windows may show "Windows protected your PC".
Click **More info → Run anyway**. The app only reads your save files.
You can check the download yourself: the SHA-256 hash is listed in each release, and the
installer is built from this repo's source by GitHub Actions.

## Credits
Save reading by [fmsave](https://github.com/rhiever/fmsave) (by Randal, MIT licence).

## Not affiliated
Not affiliated with or endorsed by Sports Interactive or SEGA. Football Manager is a trademark of Sports Interactive.
This project ships no game data, logos or images from Football Manager.

## Name and logo
The name "The Chalkboard" and its logo belong to drearyzky; forks must use a different name and logo.

## Code signing policy
See [CODE_SIGNING.md](CODE_SIGNING.md).

## Contributing
See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/DATA-POLICY.md](docs/DATA-POLICY.md).

## Support
The Chalkboard is free, and every feature stays free. If it helps your save, you can buy me a coffee:

- 🇮🇩 [Saweria](https://saweria.co/drearyzky) · [Trakteer](https://trakteer.id/drearyzky)
- 🌍 [Ko-fi](https://ko-fi.com/drearyzky) 
