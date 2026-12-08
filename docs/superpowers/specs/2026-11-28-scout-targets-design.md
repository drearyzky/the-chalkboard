# Scout targets: replacements for weak starters

## Intent
The user manages a club in FM27. He wants the app to do a scout's first job for him: find the places in his
first XI where a signing would start straight away, and name who to sign. That means the best fit regardless of
cost (**ideal**) and the best fit he can actually afford (**realistic**). Each name comes with a short scout
report he can trust because every claim points at a number.

Earlier he said G−xG is "a parameter for scouts to give recommendation", not a column on its own, "but still
have other factor as well like competition level, games played etc". This page is where that judgement lives.

## Goals
- Spot weak starters from **role stars, CA and season stats**: anything below the others marks the spot, and
  the report says which.
- For each weak spot, list **3 ideal and 3 realistic targets** in the **same position and role**, better on
  stars, CA and stats.
- Discount stats from **weaker leagues** and **small samples** (few minutes).
- Keep realistic targets within the **transfer budget** and **wage room** read from the save.
- Give a **four-part scout report** per target: verdict and fit, what he does better, how much to trust it,
  risks and the deal. A part only appears when it has something to say.

## Non-goals
- Depth, backups and long-term planning (ageing starters, youth). The user wants these in the AI Bootroom as
  another topic.
- Prose written by the AI. A "send to Chief Scout" button may come later.
- Asking price, negotiation, or selling players to raise money.

## Anti-goals (failure even if it works)
- Recommending the user's own players, or players already on loan to him.
- A "realistic" list he can't afford.
- A report sentence with no number behind it.
- Ranking a league as strong on a handful of loaded players. His save loads Belgium with only 18 Brugge players.
- A page that takes more than a couple of seconds to open.

## Constraints
- The data comes only from what the app reads with fmsave. Candidates come from "Read all players" (the
  pool, about 12,300 players in his save), with stats from `league_season`.
- FM's own league reputation isn't readable. **League level = average CA of the league's regular players**
  (900+ league minutes). A league with fewer than 40 regulars in the pool is "level unknown". The user agreed
  to this, with the check below.
- **The budget comes from the `finances` table**, which the app doesn't read yet. Use the latest month for
  the managed club, read on every load:
  - `transfer_budget_remaining`: €91.3M in his save, April 2027;
  - wage room `wage_budget_weekly − wage_payroll_weekly`: €677k a week.
  If the table can't be read, there is no realistic list, and a note says why.
- **The role in each XI slot is the app's estimate** of the starter's best in-possession role at that slot,
  the one the Squad board shows. FM's chosen role isn't stored. "Same role" for a candidate means his stars in
  that role at that position.
- Hidden-value floors come from the user's settings (consistency, big matches, professionalism, pressure,
  injury proneness).
- Repo rules apply: no remote assets, no third-party data shipped, real FM data stays out of the repo.

## Approaches considered
- **A. A Targets page in Scouting, worked out by the app: chosen.**
  - It's fixed and free, works without the AI, and every claim can be checked.
  - Reports follow fixed sentence patterns filled with real numbers.
- **B. Hand it to the AI Chief Scout in the Bootroom.**
  - It reads like a real scout, but costs API use, changes wording run to run and needs the AI set up.
  - The Bootroom is also meant for depth and future planning, which is a different topic.
- **C. A "replace this starter" button that pre-fills the search.**
  - It's the cheapest, but leaves spotting the weak starters to the user, which is the part he wanted done.

## How it works (decided)
1. **Weak starters.** For each starter in the first-team XI (the `xi_slots` the Squad board shows), compare
   with the XI and with players at his position:
   - **stars:** his role stars against the XI average;
   - **CA:** his CA against the XI average;
   - **stats:** his per-90 ranks on his position group's stats (the Stats tab rows), against players at his
     position in his league.
   Any of these clearly below marks the spot as weak, and the reason names the ones that did.
2. **Candidates** for a weak spot:
   - pool players who aren't his, play that position at least competently, and beat the starter's stars in
     that role by at least ½★;
   - their hidden values are checked against the floors, and failing a floor is a **risk** in the report, not
     a reason to drop them;
   - free agents count, with no fee.
3. **Order.** A single score combines:
   - star gain, CA gain and stats quality;
   - stats quality is his per-90 percentiles in his own league, scaled by league level;
   - trust grows with league minutes and is full from about a season of regular play.
   All weights live in one place, so the formula can change later. The user expects to tune it.
4. **Ideal** is the top 3 by score. **Realistic** is the top 3 whose fee (transfer value, or the release clause
   when lower) fits the remaining transfer budget and whose wage fits the wage room.
5. **Report**, four parts:
   1. **Verdict and fit.** One of *Clear upgrade*, *Upgrade*, *Bargain* (strong for his price) or *Gamble*
      (great numbers on a small sample, or in a weak or unknown league). Then stars and CA against the starter in
      that role.
   2. **What he does better.** His two or three biggest gains, from attributes key to the role and from
      stats, each with both numbers, e.g. "Pace 16 vs 12" or "possession won 2.9 vs 1.8 per 90, 12th of 240 in
      the top 5".
   3. **How much to trust it.** League minutes and league level, e.g. "2,800 minutes in the Eredivisie,
      level 7 of 30" or "only 640 minutes".
   4. **Risks and the deal.** Floor failures, age, contract end ("may sell below value" when 18 months or less
      remain), fee and wage against the budget.
6. **Page.** Scouting gets a switch, "Search | Targets":
   - one card per weak starter, worst first: who, why weak, then the ideal and realistic lists with reports;
   - clicking a name opens his player page;
   - without "Read all players" yet, the page says so and offers the button;
   - if no starter is clearly weak, the page says so and shows the two starters closest to it.

## Checks the user will see
- **League level against FM.** Compare the app's league order with his FM ranking screen: Premier League,
  Serie A, La Liga, Bundesliga, Ligue 1, Liga Portugal, Eredivisie, Belgium…
  - report where they differ, before he relies on it;
  - expect Belgium to be "level unknown" in his save.
- **Spot check on real data:** the weak starters and targets for his save make football sense to him.

## Left to the builder
- The exact thresholds for "clearly below": the half-star, CA and percentile cut-offs.
- The score weights and the minutes-to-trust curve.
- The verdict rules.
- Card layout and wording, in the app's existing style.

Each of these should be a named constant or a small function, with tests that pin the behaviour, not the
numbers.

## Calls made without the user (check these)
- **Starter out of position** (no star estimate at his slot): the spot counts as weak, with the reason "playing
  out of position".
- **Candidate with no known value:** he can be an ideal target, shown as "value unknown", but is never
  realistic.
- **Candidate on loan at another club:** included, and the report says "on loan at X from Y" because the deal
  is with Y.
- **Wage room assumes no one leaves:** it isn't topped up with the replaced starter's wage, because selling is
  out of scope.
- **Computed when the page opens,** not stored at read time, so it always uses the current settings (floors).
  If that turns out slow, cache it per snapshot.
