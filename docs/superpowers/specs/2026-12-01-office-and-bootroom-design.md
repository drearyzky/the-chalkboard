# Office (offers advisor, promises tracker) and Bootroom catch-up

## Intent
fmsave 0.16 can read the club's transfer bids, loan bids, player promises and board requests. Today the user tracks
these himself inside FM. He asked for three things at once, then a tidy-up pass:
1. **An offers advisor.** For each bid or loan offer for one of his players: should he sell, consider it, or keep
   him? The advice draws on the player's value, his place in the squad plan, and who would replace him.
2. **A promises tracker.** Promises made to players and requests made to the board, with deadlines, and a warning
   before one is due.
3. **A Bootroom catch-up.** The AI gets what the screens already know: tactic roles, stalled youngsters,
   mentoring groups, and offers and promises.

## Goals
- **A new top-level Office tab** with three panels: *Offers*, *Promises*, *Board requests*.
- **Offers,** one card per live bid:
  - **Bids for our players:** fee (plus instalments and add-ons) against his value and release clause.
  - **His place in the squad:** starter, backup or youth; his stars now and next season.
  - **Who replaces him:** the planning chart's backup or next in line, and the drop in stars.
  - **Contract and age:** contract ending within 12 months; 30+ and declining.
  - **A verdict** of *Sell*, *Consider* or *Keep*, with the reasons as plain lines.
  - **Loan offers for our players:**
    - a youngster short of minutes or stalled → *Good for his development*;
    - a starter or first backup → *Keep*.
  - **Our own bids for other players:** fee against his value and our transfer budget, and the bid's stage.
- **Promises,** one row per promise:
  - player, kind (Playing time, Preferred position and role, or "Other promise (code N)"), date made, deadline,
    days left;
  - for *Playing time*, his share of first-team minutes this season;
  - for *Preferred position and role*, whether he's in the XI;
  - a warning when the deadline is within 30 days, or has passed.
- **Board requests:** kind, status, and dates (requested, started, expected to finish).
- **A badge on the Office tab** counting the bids waiting for an answer and the promises due within 30 days.
- **Bootroom:**
  - the XI slice includes each slot's tactic role;
  - the squad slice gains a stall flag and mentoring group for players 23 and under;
  - a new `office` slice (offers with verdicts, promises with days left, board requests);
  - a new quick question, "Offers and promises";
  - the plan slice drops whole later seasons before cutting positions, so every position keeps at least its current
    season.

## Non-goals
- Negotiating or replying to offers: the app can't change the game.
- Predicting bids that haven't been made yet.
- Reading promise kinds fmsave hasn't named yet: they show their raw code.

## Constraints
- fmsave marks all four tables *unconfirmed*. Missing tables or fields must never stop a save loading, and the
  screens show "not read" rather than "none".
- No real FM data in the repo: test fixtures are invented.
- Amounts use the app's existing `money` formatting, in the save's base currency.

## Approaches
- **A. One Office tab, built on the existing planning, targets and stall code. Chosen.** The verdicts reuse numbers
  the user has already checked: planning cells, value, contract and stall checks.
- **B. Put offers in Squad and promises on the player popup.** Spread across screens, so nothing shows "what needs
  my answer this week".
- **C. Bootroom only.** No at-a-glance view, and every look uses API calls.

## Verdict rules (my calls: please check)
For a bid on one of our players, a few lines add or remove weight. *Sell* needs a weight of 2 or more; *Keep* is −2
or less; anything in between is *Consider*.

**Fee against his value** (instalments count in full; add-ons are shown but not counted):
| Fee | Weight |
|---|---|
| ≥ 1.5× his value | +2 |
| ≥ 1.1× | +1 |
| < 0.8× | −1 |
| at or above his release clause | +1, and a note that FM may let him talk to them |

**His place in the squad:**
| Situation | Weight |
|---|---|
| XI starter, and the planning chart shows a gap behind him | −2 |
| XI starter, with a backup within 1★ | −1 |
| youth (23 or under) projected to beat the starter within two seasons | −1 |
| not in the XI and not next in line anywhere | +1 |

**Contract and age:**
| Situation | Weight |
|---|---|
| contract ends within 12 months | +1 ("sell now or risk losing him free") |
| 30+ and declining | +1 |

**Loan offers:**
- B/U19, 23 or under, stalled or under 25% of minutes → *Good for his development*;
- XI starter or a planning backup → *Keep*;
- otherwise *Consider*.

## Left to the builder
- Layout in the app's existing style.
- Wording of each reason.
- Placement of the badge.

## Calls made without the user (check these)
- The verdict weights and thresholds above.
- Instalments count in full; appearance add-ons don't count.
- A promise warning starts 30 days before the deadline.
- The Office tab sits between Scouting and Bootroom.
