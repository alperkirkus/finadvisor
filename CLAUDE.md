# FinAdvisor

A personal project of one owner. Two sides: the company side (US filings to
a verdict, `src/`, tab "Şirketler") and the trading lab (price rules judged
trade by trade, `indicators/lab/`, tab "Sinyaller"), and the owner's own
trades in R (tab "Günlük"). Reply to the owner in
Turkish; code, comments, docs and `plan.md` are in English.

## Layout

- `src/`: stdlib-only engine and FastAPI (`api.py`, port 8000).
- `web/`: Next.js app (port 3000, proxies `/api/*`). `./run.sh` starts both.
- `indicators/lab/`: the lab. `panel.py` (price panels), `components.py`
  (39 indicator components), `engine.py` (formulas, `Market`), `trades.py`
  (the one trade simulator), `stops.py`, `combine.py`, `position.py`,
  `hourly.py`, `consistent.py`, `shorts.py`, `book.py`, `breadth.py` (the
  owner's scorecard: every signal at a fixed risk), `trend.py`,
  `capital.py` (studies judged in money), `shortside.py` (shorts chosen
  by company data), `announce.py` (the earnings-announcement hold),
  `picker.py` (a model choosing among the long-hold candidates),
  `fourhour.py` (four-hour bars),
  `signals.py` (what the app reads), `journal.py` (the owner's own trades,
  sizing and limits; standard library only, the API loads it by path) with
  `instruments.json` (what a class of instrument costs), `crash.py`
  (clustered losses: caps on open positions, market detectors; writes
  `crash_budget.json`, which the Günlük tab reads), `practice.py` (the
  blind practice of the Alıştırma tab: fills through `trades._trade`,
  every trade into the journal as mode practice, an abandoned one run to
  its end).
  `indicators/lab/README.md` holds every result table.
- `plan.md`: the research log. Every study is a "Phase" there: the rule
  written before the run, then the outcome. Untracked scratch; never commit.
- `data/`: ignored cache (panels, results, `data/signals/`). `tracking/`:
  tracked frozen records (weekly screen snapshots; `tracking/signals/`, one
  record of the live signals per build, read with `signals.py diff`;
  `tracking/journal/trades.jsonl`, the owner's trades, append-only: test
  against another directory with `FINADVISOR_JOURNAL`, never the real
  one; `tracking/looks.json`, every look at a forward record).
- `scripts/`: launchd jobs (weekly snapshot, weekly five-minute bars,
  daily `signals.py refresh`), each run through `retry.py`.
- `.claude/agents/finadvisor-*.md`: the council. `.claude/skills/finadvisor-study/`:
  the order a study follows.

## Commands

    ./run.sh                                                   # API + web
    .venv/bin/python indicators/lab/signals.py build [market]  # rebuild what the app shows
    .venv/bin/python indicators/lab/<study>.py ...             # numpy + TA-Lib; numba optional, much faster with it
    .venv/bin/python indicators/lab/journal.py check           # the journal's arithmetic against worked examples

The project venv is uv-managed: `uv pip install --python .venv/bin/python <pkg>`.

## How results are measured

- In R with a fixed sum at risk: R = entry minus the stop of the entry day;
  a trade's result is its net result over that. Say it in money too: "at
  100 dollars a trade". The owner's bar is about +1R a trade on average;
  report the distance to it, never round it up.
- Always after costs (per side: S&P 500 0.10%, mid/small and BIST 0.20%,
  ETFs 0.05%) and say what the cost is in R when stops are tight.
- A trade statistic is not an account. Beside any per-trade figure give an
  account that holds a stated number of positions, marked daily, and what
  holding the same universe paid over the same days.
- Win rate, average win and loss in R, longest losing run, worst year.
- R is a unit, not money. Beside R a trade or R a month always say what
  share of the account 1R is and the money the positions tie up. Taking
  more signals raises R a month in proportion to the capital it needs.
- The money criterion (binding, plan.md): the account's yearly return on
  the money it ties up with idle money at the bill rate
  (`data/macro/TB3MS.csv`), beside (a) the universe held and (b) the
  universe held at the rule's own daily share invested. A rule adds money
  only if it beats (b); it replaces an index fund only if it is within a
  point a year of (a) with a shallower drawdown. Return and drawdown in
  one line use the same denominator. Never kill or keep on win rate alone.

## Research protocol (binding)

1. Write the rule in `plan.md` before the run: what is tested, on what
   data, the criterion that kills it. Then run. Then write the outcome
   under it, including when it fails. Never edit a rule after its result.
2. Placebo must be fair: same days, same universe filter, same exit and
   stop, random instrument. A placebo that drops a filter the rule uses
   credits the filter to the entry. (Phase 30 made this mistake.)
3. Score continuously or say what is left out. Block scoring in
   `trades.simulate` drops entries in the last `max_days` of a window.
4. Cluster before believing a t: trades opened in the same month are one
   bet. Report by entry year as well.
5. Count the search: how many variants, how many looks at each period.
   The best of thousands on the data it was chosen on is not a result.
   All of 2006-2025 has been used for S&P 500 long rules; only another
   universe or time after 2026-11 is unseen for them.
6. Before a rule is shown to the owner as something to trade, the auditor
   and the judge of the council read it, without being told the conclusion.
7. Report failures as plainly as successes. Do not present a result as
   confirmed when it failed its own written criterion.

## What is established (do not re-test without a new reason)

- Days-to-weeks rules on daily bars: +0.05 to +0.15R a trade at best
  (57 systems, 22,902 exit variants, combined score). Hourly bars: nothing
  survives (16,800 combinations). Shorts built from the same parts: all
  negative. Candlestick patterns and Hilbert-cycle entries: within 0.05R
  of a random purchase on the same days. The dip model as many small
  positions: no more than SPY bought on the same days.
- Entry timing adds about 0 to +0.1R over a random entry on the same days
  in the same kind of stock. What moves R per trade is selection (calm,
  trending stocks), the market gate, holding for months, and stop width.
- Long holds of calm trending stocks in an up market: about +0.4R a trade
  expected on unseen data, 42-45% winners, less return than the index with
  a much smaller drawdown.
- That rule on every signal (Phase 36): +0.59R a trade, 29 trades and
  +17R a month on 2017-2025 (+0.46R when the simulation does not restart
  in 2017), with 1R at 0.023% of the account: about 4%
  to 5.6% a year against 12% for holding the members, and half a point
  over the members held at the same exposure. No system's account grows
  by more than 4% a year on the money it ties up (48 systems).
- Calm stocks give more R because their stop is nearer, not more money.
  The market gate lowers drawdown and costs three to five points a year
  after 2016 (Phases 26, 39). Pyramiding doubles R per campaign and
  lowers the return on the money.
- A long/short trend portfolio of the 36 ETFs: Sharpe 0.63 over cash on
  2006-2016, 0.00 on 2017-2025 (Phase 37). Net issuance splits the trend
  book by +0.12R, t 1.0 (Phase 38). The company verdict and scores add
  nothing to long-hold trades.
- SPY bought after days of many oversold members (Phase 40): +0.21% over
  an average five days, t 1.4 by day; one point a year over the same
  share of SPY held always, all of it from 2024. Not confirmed.
- The Phase 36 rule on an account of 3,000 to 10,000 dollars at 1% risk,
  each trade at full size or skipped (Phase 41): about two trades and
  +0.7R a month, 6% a year, at or under the members held at the same
  share invested; at 2x 7 to 9% with a -55% drawdown and no yearly excess
  (t 0.0).
- SPY scaled by its 20-day volatility (Phase 42): half the drawdown, the
  return of the same mix of SPY and bills on 2006-2025, two points a year
  under it on 2017-2025. Killed.
- The app's algorithm (Phase 43): `combined_dip` +0.09R a trade on every
  S&P 500 signal since 2017 and +0.06R on those a 10,000 account can take,
  8.6% a year against 12.5% for the members held; its mirror short -0.08R,
  no better than a random short. A price trigger adds +0.06R to a random
  purchase and nothing to a random short.
- The same algorithm's account with cheaper orders and its idle half in
  SPY, the SPY orders paid: 14.8% a year and -40% against 15.0% and -34%
  for SPY, ahead only through 2020. Half of the gap between 8.6% and SPY
  is idle money and a quarter is order costs; neither is an edge.
- Shorts chosen by net issuance and days to cover in a falling market
  (Phase 44): -0.05R a trade, +0.02R over a random member (t 1.6); the
  account under bills. Killed.
- Held through the expected earnings announcement (Phase 45): +0.044R a
  trade, the same as another member over the same eleven sessions (+0.011R,
  t 0.45); the account 4.8 points a year under the members at its own
  share. Killed.
- A ridge and boosted trees on 56 ranked features choosing among the
  long-hold candidates (Phase 46): the top tenth 0.95% a trade under the
  matched pool, no different from a model fitted to shuffled labels; its
  account 6.9% a year against 7.2% for random candidates. Killed. A model
  that learned nothing is not a random tenth: its control needs many
  shuffles (standard deviation 0.5% a trade here).
- Four-hour bars (Phase 47): seven entry methods in a grid of 840 a
  market, each against random instruments entered at the same bars. No
  method is over its placebo beyond chance (family p 0.89 US stocks, 0.07
  ETFs, 0.86 BIST; 0.02 required); the best of 840 cells is what 840
  uninformed cells give. The part after 2026-03-31 is unread. A placebo
  that draws instruments independently is too generous to a method whose
  picks fire together: check a family p against time-shifted signals.
- The dip score cut finer than its top tenth (Phase 50, not audited): R a
  signal rises with each cut (top 1%: +0.27R and +0.19R on the two later
  periods against +0.17R and +0.08R) and the trades fall as fast: an
  account takes 3.5 a month at +0.14R instead of 15 at +0.06R, 6.9% to
  10.1% a year against 8.6%, all under the members held. Over the same
  day's top-tenth signals the top 1% is +0.04 to +0.06R; 39% of its
  stops are wider than 15% of the price. Taking only the best trades
  raises R a trade, not the money.
- Clustered losses (Phase 51, audited): a leveraged account is wiped by
  the number of long positions open at once, not by one trade's risk. A
  cap on open positions holds a -10R month at 3 positions in 90% of
  orderings (+4.2% a year) and at 5 in the median one (+5.0%), each 2 to
  3 points under SPY mixed with bills to the same drawdown. No market
  detector (fast breadth, SPY volatility shock, the ten largest names, an
  account breaker) with block, close, tighten or an index hedge passed;
  the volatility shock, best on 2017-2025, lost to the index on 1951-2005
  and missed 1987. Smaller mass losses are bought with return.
- R a trade is not a measure of a rule: SPY bought blindly each month
  with a 5% stop and held a year is +1.28R a trade (2006-2025).
- One R a trade at twenty trades a month with 1% of the account at risk
  is about 240% a year; nothing here or in the published record does it.

## Data limits

- `data/indicators/panel.npz` (S&P 500) includes delisted members from
  2017 only; earlier, names with no OHLC are missing. Mid/small, ETF and
  BIST panels are today's instruments (survivors). BIST is nominal lira
  and has a few unadjusted corporate-action bars.
- Intraday: one-hour bars reach back about three years; 5- and 15-minute
  bars 60 days. Crypto exchanges are blocked on the owner's work network;
  do not work around that.
- The outside dataset used to build `panel.npz` is unlicensed and partly
  CRSP-derived: read locally, never copied into the repository.

## Working rules

- Never send the owner's email or other personal data to an outside
  service; use a generic identity for data requests. Do not read `.env`.
- Nothing is committed or pushed unless the owner asks.
- The owner prefers decisions made and work carried through; ask only
  when the choice is his (what to build, which profile, a one-time read
  of a period kept aside).
