# Currency setting (2026-12-05, branch office-and-bootroom)

## Problem
The app printed money with a hard-coded €, and the AI got bare numbers and guessed €. The user's FM27 career shows
£, and the save's numbers match it one to one (bid £30M stored as 30,000,000; value inside FM's £38M–£48M range).
fmsave: the save keeps money in a base currency; a game shown in pounds displays it unchanged, a game shown in
euros displayed it about 1.157 times bigger (one FM26 save).

## Design
- Settings → "Currency": the symbol the game shows (£, € or $, default £) and a rate (default 1). Every amount the
  app shows is the save's amount × the rate. Help text: if the app's transfer budget differs from FM's, rate = FM's
  figure ÷ the app's figure.
- One shared formatter, `backroom/money.py` (`use`, `shown`, `short`). It's set from Settings each time the API
  loads them, because there is one user and one setting. Used by the scouting deal lines (`targets.money`), the
  AI context (`_money`, now also for the shortlist's value and release clause) and, mirrored, by `money()` in app.js.
- The AI's club data starts with "Money: £, as the user's game shows it", so it stops guessing the currency.
- Saved through the existing `save_preferences` (two new optional arguments), checked there: the symbol must be one
  of the three, and the rate a number from 0.01 to 1000.

## Not doing
- Automatic rates per currency. Measured on FM27 later the same day: € ≈ 1.166 (wage budget £676K = €788K), so
  it's given in the help text; $ is not measured.
- Converting the money filters in Scouting ("value up to"): they stay in the save's amounts. With rate 1 that's the same.

## Tests (red first)
money.py formats and scales; settings defaults and round-trip; save_preferences validation; get_state gives the
currency; AI context header and scaled figures; scouting deal line uses the symbol; app.js money() uses the symbol
and rate; the Scouting budget line has no hard-coded €.
