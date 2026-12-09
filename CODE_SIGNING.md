# Code signing policy

The installer is not code-signed yet. The project's application to the [SignPath Foundation](https://signpath.org)
was declined in December 2026. The rules below apply once the installer is signed.

## Team roles
- Committers and reviewers: [drearyzky](https://github.com/drearyzky)
- Approvers: [drearyzky](https://github.com/drearyzky)

Changes from anyone else come as pull requests and are reviewed before they are merged. Every signing request is
approved by hand.

## What gets signed
Only the installer and program files built by this repository's GitHub Actions workflow
(`.github/workflows/release.yml`) from this repository's source code.

## Privacy policy
This program will not transfer any information to other networked systems unless specifically requested by the user
or the person installing or operating it.

In practice: the app reads your Football Manager save on your PC. It sends data only when you use the Bootroom, and
then only to the AI provider you configured yourself (for example Groq), under that provider's own privacy policy.
Your API key is kept in Windows Credential Manager.
