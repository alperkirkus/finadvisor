"""Clustered losses: what a cap on open positions costs, and whether a rule
that reads the market does better than the cap (plan.md, Phase 51).

    crash.py budget     # the plain caps; writes crash_budget.json for the Günlük tab
    crash.py forward    # what follows a detector's first day, 2006-2016 (the elimination read)
    crash.py study      # Phase 51: detectors x actions on the long-hold account

The account is `capital.funded`: 10,000 dollars, 1R = 100 dollars fixed, a
position at full size or skipped, the day's signals in a random order. A
figure is the median over the orderings. The worst month is the account's
own month, marked daily, in R.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breadth as W           # noqa: E402
import capital as M           # noqa: E402
import consistent as K        # noqa: E402

START, RISK, SPAN = 10000.0, 100.0, ("2017-01-01", "2025-12-31")
FIT = ("2006-01-01", "2016-12-31")
LIMIT_R = 10.0                           # the owner's worst acceptable month
ORDERINGS = 200
BUDGET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crash_budget.json")


def window(m, span=SPAN):
    days = [i for i, d in enumerate(m.dates) if span[0] <= d <= span[1]]
    return days[0], days[-1]


def figures(equity, made, dates):
    """An account's days as the owner's figures."""
    eq = np.maximum(equity, 1e-9)
    months = np.array([d[:7] for d in dates])
    by_month = np.array([made[months == u].sum() for u in sorted(set(months))]) / RISK
    return {"yearly": float((eq[-1] / START) ** (252 / len(eq)) - 1),
            "drawdown": float((eq / np.maximum.accumulate(np.maximum(eq, START)) - 1).min()),
            "worst_month_r": float(by_month.min()), "zero": bool((equity <= 0).any())}


def account(m, trades, orderings=ORDERINGS, span=SPAN, **how):
    """`capital.funded` over the orderings: medians, and each ordering's
    equity and share invested for the benchmarks that need them."""
    first, last = window(m, span)
    uni, bill = M.members_daily(m)[first:last + 1], M.bills(m.dates)[first:last + 1]
    cards, runs = [], []
    for seed in range(orderings):
        rows, _, made, worth, open_, equity, dates = M.funded(m, trades, span, START, seed=seed, **how)
        before = np.concatenate([[START], equity[:-1]])
        part = np.where(before > 0, worth / np.where(before > 0, before, 1.0), 0.0)
        own = START * np.cumprod(1 + part * uni + (1 - part) * bill)
        r = np.array([x[2] for x in rows]) if rows else np.zeros(1)
        stops = np.array([x[2] for x in rows if x[6] == "stop"]) if rows else np.zeros(0)
        cards.append({**figures(equity, made, dates), "trades_a_month": len(rows) / (len(dates) / 21),
                      "r_a_trade": float(r.mean()), "r_a_month": float(r.sum() / (len(dates) / 21)),
                      "open": float(np.median(open_)), "invested": float(part.mean()),
                      "stop_r": float(stops.mean()) if len(stops) else float("nan"),
                      "own_share": float((own[-1] / START) ** (252 / len(own)) - 1)})
        runs.append((equity, made, dates))
    out = {k: float(np.nanmedian([c[k] for c in cards])) for k in cards[0] if k != "zero"}
    out["zero"] = float(np.mean([c["zero"] for c in cards]))
    worst = np.array([c["worst_month_r"] for c in cards])
    out["worst_month_p10"] = float(np.percentile(worst, 10))
    out["worst_month_min"] = float(worst.min())
    out["over_limit"] = float(np.mean(worst < -LIMIT_R))
    out["yearly_low"], out["yearly_high"] = (float(f([c["yearly"] for c in cards])) for f in (min, max))
    return out, runs


def held(m, span=SPAN):
    first, last = window(m, span)
    uni = M.members_daily(m)[first:last + 1]
    eq = START * np.cumprod(1 + uni)
    dates = m.dates[first:last + 1]
    return figures(eq, np.diff(np.concatenate([[START], eq])), dates)


def passive(m, drawdown, span=SPAN):
    """SPY mixed with bills so that the mix's deepest drawdown is `drawdown`:
    what the same risk paid with no rule at all."""
    first, last = window(m, span)
    spy, bill = spy_returns(m.dates)[first:last + 1], M.bills(m.dates)[first:last + 1]

    def figures_of(w):
        eq = np.cumprod(1 + w * spy + (1 - w) * bill)
        return eq[-1] ** (252 / len(eq)) - 1, (eq / np.maximum.accumulate(np.maximum(eq, 1.0)) - 1).min()
    lo, hi = 0.0, 1.0
    if figures_of(1.0)[1] >= drawdown:
        lo = 1.0
    else:
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if figures_of(mid)[1] >= drawdown else (lo, mid)
    return {"spy_share": lo, "yearly": float(figures_of(lo)[0])}


def budget():
    """The plain caps on open positions: the price list of a crash budget."""
    m = K.market("sp500")
    trades = list(W.T.simulate(m, W.RULE, SPAN[0], SPAN[1], live=True))
    members = held(m)
    first, last = window(m)
    spy = spy_returns(m.dates)[first:last + 1]
    spy_eq = np.cumprod(1 + spy)
    index = {"yearly": float(spy_eq[-1] ** (252 / len(spy_eq)) - 1),
             "drawdown": float((spy_eq / np.maximum.accumulate(spy_eq) - 1).min())}
    rows = []
    print("uzun tutus, S&P 500 %s .. %s, 10.000 $, 1R = 100 $, %d siralama; uyeleri tutmak yilda %+.1f%%, dusus %.0f%%"
          % (*SPAN, ORDERINGS, 100 * members["yearly"], 100 * members["drawdown"]))
    print("  SPY yilda %+.1f%%, dusus %.0f%%" % (100 * index["yearly"], 100 * index["drawdown"]))
    print("  tavan  ayda islem  ayda R  islem R  yatirimda  yilda (en az..en cok)   dusus  en kotu ay (alt %10, en kotu; -10R'yi asan siralama)  stop ort.  kendi oraninda uyeler  ayni dususte SPY+bono")
    for cap in (3, 4, 5, 6, 7, 8, 9, 10, 15, 20):
        card, _ = account(m, trades, leverage=2.0, slots=cap)
        card["passive"] = passive(m, card["drawdown"])["yearly"]
        rows.append({"cap": cap, **card})
        print("  %4d    %5.1f     %+5.2f   %+.2f     %4.0f%%     %+5.1f%% (%+.1f..%+.1f)    %4.0f%%   %+6.1fR (%+.1f, %+.1f; %%%.0f)        %+.2fR      %+.1f%%              %+.1f%%"
              % (cap, card["trades_a_month"], card["r_a_month"], card["r_a_trade"], 100 * card["invested"],
                 100 * card["yearly"], 100 * card["yearly_low"], 100 * card["yearly_high"],
                 100 * card["drawdown"], card["worst_month_r"], card["worst_month_p10"], card["worst_month_min"],
                 100 * card["over_limit"], card["stop_r"], 100 * card["own_share"], 100 * card["passive"]))
    inside = [r["cap"] for r in rows if r["worst_month_r"] >= -LIMIT_R]
    largest = max(inside) if inside else None
    sure = [r["cap"] for r in rows if r["over_limit"] <= 0.1]
    safe = max(sure) if sure else None
    print("  en kotu ayi -%gR'yi gecmeyen en buyuk tavan: ortanca siralamada %s, siralamalarin %%90'inda %s"
          % (LIMIT_R, largest, safe))
    keep = ("cap", "trades_a_month", "r_a_month", "r_a_trade", "invested", "yearly", "drawdown",
            "worst_month_r", "worst_month_p10", "worst_month_min", "over_limit", "stop_r", "own_share", "passive")
    with open(BUDGET + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({"rule": "trend_hold_all", "universe": "sp500", "span": list(SPAN), "start": START,
                   "risk": RISK, "leverage": 2.0, "orderings": ORDERINGS, "limit_r": LIMIT_R,
                   "largest_cap_within_limit": largest, "largest_cap_within_limit_90": safe,
                   "members": {"yearly": members["yearly"], "drawdown": members["drawdown"]}, "index": index,
                   "note": "Medians of the orderings, on years the rule was read on (in-sample). passive: SPY mixed with bills to the cap's own drawdown.",
                   "rows": [{k: r[k] for k in keep} for r in rows]}, fh, indent=1)
        fh.write("\n")
    os.replace(BUDGET + ".tmp", BUDGET)
    return rows


# ------------------------------------------------------------- detectors

def spy_returns(dates):
    """SPY's close-to-close return on each date (0 where it has no bar)."""
    import panel as P
    p = P.load("panel_etf.npz")
    days = [str(d) for d in p["dates"]]
    c = p["close"][:, [str(x) for x in p["labels"]].index("SPY")].astype(float)
    ret = {days[i]: c[i] / c[i - 1] - 1 for i in range(1, len(days)) if np.isfinite(c[i]) and np.isfinite(c[i - 1])}
    return np.array([ret.get(d, 0.0) for d in dates])


def readings(m):
    """Each detector's daily figure, oriented so that higher is riskier."""
    gap = m.parts["ma_gap50"]
    known = m.member & np.isfinite(gap)
    under = (known & (gap <= 0)).sum(axis=1) / np.maximum(known.sum(axis=1), 1)
    under = np.where(known.sum(axis=1) > 0, under, np.nan)
    ret = spy_returns(m.dates)
    vol = np.full(len(ret), np.nan)
    for d in range(10, len(ret)):
        vol[d] = ret[d - 9:d + 1].std()
    shock = np.full(len(ret), np.nan)
    for d in range(260, len(ret)):
        base = np.nanmedian(vol[d - 250:d])
        shock[d] = vol[d] / base if base > 0 else np.nan
    liquid = np.where(known & np.isfinite(m.parts["liquidity"]), m.parts["liquidity"], -np.inf)
    ten = np.full(len(ret), np.nan)
    for d in range(len(ret)):
        if np.isfinite(liquid[d]).sum() >= 10:
            top = np.argsort(liquid[d])[-10:]
            ten[d] = float((gap[d, top] < 0).sum())
    return {"D1": under, "D2": shock, "D3": ten}


def levels(m, values):
    """(on, off) of each detector from 2006-2016 only."""
    fit = np.array([FIT[0] <= d <= FIT[1] for d in m.dates])
    out = {}
    for name, x in values.items():
        seen = x[fit & np.isfinite(x)]
        if len(seen) < 1000:
            raise ValueError("%s has %d fitted days" % (name, len(seen)))
        out[name] = (8.0 if name == "D3" else float(np.percentile(seen, 90)), float(np.median(seen)))
    return out


def state(x, on, off):
    """A detector as a state: on at `on` or more, until `off` or less."""
    if not on > off:
        raise ValueError("a detector's on level %r must be over its off level %r" % (on, off))
    out, live = np.zeros(len(x), dtype=bool), False
    for d, v in enumerate(x):
        if v == v:
            live = True if v >= on else False if v <= off else live
        out[d] = live
    return out


def detectors(m):
    """{name: on at the close of each day}, with the rule's own gate as GATE."""
    values = readings(m)
    cut = levels(m, values)
    out = {name: state(values[name], *cut[name]) for name in values}
    out["GATE"] = ~(m.env["market_up"][:, 0] > 0)
    return out, cut


def forward():
    """Part B: what follows a detector's first on-close, 2006-2016."""
    m = K.market("sp500")
    on, cut = detectors(m)
    first, last = window(m, FIT)
    daily = M.members_daily(m)
    level = np.cumprod(1 + daily)
    ahead = {n: np.array([level[min(d + n, len(level) - 1)] / level[d] - 1 for d in range(len(level))])
             for n in (20, 60)}
    days = np.arange(first, last + 1)
    # The falls: every peak-to-trough loss of 15% or more, walking the highs.
    falls, peak, low = [], first, first
    for d in range(first, last + 1):
        if level[d] > level[peak]:
            if level[low] / level[peak] - 1 <= -0.15:
                falls.append((peak, low))
            peak = low = d
        elif level[d] < level[low]:
            low = d
    if level[low] / level[peak] - 1 <= -0.15:
        falls.append((peak, low))
    print("2006-2016, esit agirlikli uyeler: sonraki 20 seans ortalama %+.2f%%, 60 seans %+.2f%%; %%15+ dusus: %d"
          % (100 * ahead[20][days].mean(), 100 * ahead[60][days].mean(), len(falls)))
    for a, b in falls:
        print("  dusus %s .. %s  %.0f%%" % (m.dates[a], m.dates[b], 100 * (level[b] / level[a] - 1)))
    print("  esikler (acik, kapali):", {k: (round(v[0], 3), round(v[1], 3)) for k, v in cut.items()})
    print("  dedektor  donem  acik gun   20 seans: ort. (SH)  kosulsuzdan fark   60 seans ort.   dususun onde kalan payi (ortanca; olay olay)")
    verdict = {}
    for name in ("D1", "D2", "D3", "GATE"):
        x = on[name]
        starts = [d for d in days if x[d] and not x[d - 1]]
        f20 = np.array([ahead[20][d] for d in starts])
        f60 = np.array([ahead[60][d] for d in starts])
        se = f20.std(ddof=1) / np.sqrt(len(f20)) if len(f20) > 1 else float("nan")
        share = []
        for a, b in falls:
            hit = next((d for d in range(a, b + 1) if x[d]), None)
            share.append(0.0 if hit is None else (level[hit] - level[b]) / (level[a] - level[b]))
        gap = f20.mean() - ahead[20][days].mean()
        lower, half = bool(gap <= -se), bool(np.median(share) >= 0.5)
        verdict[name] = lower or half
        print("  %-5s    %4d   %5.0f%%     %+6.2f%% (%.2f%%)      %+6.2f%%  %s      %+6.2f%%        %.0f%%  %s   [%s]"
              % (name, len(starts), 100 * x[days].mean(), 100 * f20.mean(), 100 * se, 100 * gap,
                 "1 SH alti" if lower else "degil    ", 100 * f60.mean(), 100 * np.median(share),
                 "yari+" if half else "yaridan az", " ".join("%.0f" % (100 * v) for v in share)))
    alive = [n for n in ("D1", "D2", "D3") if verdict[n]]
    print("  yazili olcut: D1-D3 %s" % ("elenmedi (%s)" % ", ".join(alive) if alive else "elendi"))
    return verdict


# ------------------------------------------------------------- Phase 51

CAPS, LEVERAGE, FLOOR_YEARLY_OVER, HEDGE_COST = (10, 20), 2.0, 0.01, 0.0005
BREAKER = (10.0, 60, 20)                 # R under the high, sessions looked back, sessions off
EPISODES = {"2018 son ceyrek": ("2018-10-01", "2018-12-31"), "2020": ("2020-02-01", "2020-06-30"),
            "2022": ("2022-01-01", "2022-12-31")}
WHEN = "(risk_on > 0)"


def spy_legs(dates):
    """SPY's return from the previous close to the open, from the open to
    the close and from close to close on each date (0 where a bar is missing)."""
    import panel as P
    p = P.load("panel_etf.npz")
    j = [str(x) for x in p["labels"]].index("SPY")
    days = {str(d): i for i, d in enumerate(p["dates"])}
    o, c = p["open"][:, j].astype(float), p["close"][:, j].astype(float)
    co, oc, cc = (np.zeros(len(dates)) for _ in range(3))
    for k, d in enumerate(dates):
        i = days.get(d)
        if i is None or i == 0 or not all(np.isfinite(x) and x > 0 for x in (o[i], c[i], c[i - 1])):
            continue
        co[k], oc[k], cc[k] = o[i] / c[i - 1] - 1, c[i] / o[i] - 1, c[i] / c[i - 1] - 1
    return co, oc, cc


def variants(base, stop):
    """A system under each action that changes its trades. Every one takes
    no new trade at a close where the detector is on."""
    entry = base["entry"]
    blocked = dict(base)
    blocked.pop("stop_atr", None)
    if isinstance(entry, np.ndarray):
        blocked["entry"] = None                     # filled per detector, from the state itself
    else:
        blocked["entry"] = "(%s) & (risk_on <= 0)" % entry
    first = {"initial": ["atr", stop]}
    return {"block": {**blocked, "stop": dict(first)},
            "close": {**blocked, "stop": {**first, "bail": WHEN}},
            "tighten": {**blocked, "stop": {**first, "tighten": [WHEN, 2]}}}


def books(m, base, stop, on):
    """The trades of a system under block, close and tighten for one detector."""
    shape = m.member.shape
    m.env["risk_on"] = np.broadcast_to(on.astype(np.float32)[:, None], shape).copy()
    out = {}
    for action, system in variants(base, stop).items():
        if system["entry"] is None:
            system = {**system, "entry": base["entry"] & ~on[:, None]}
        out[action] = list(W.T.simulate(m, system, SPAN[0], SPAN[1], live=True))
    return out


def blend(runs, bill, target):
    """The unprotected account mixed with bills so that its deepest drawdown
    is `target`: per ordering, the mix's daily returns."""
    out = []
    for equity, _, _ in runs:
        own = equity / np.concatenate([[START], equity[:-1]]) - 1

        def fall(w):
            eq = START * np.cumprod(1 + w * own + (1 - w) * bill)
            return (eq / np.maximum.accumulate(np.maximum(eq, START)) - 1).min()
        lo, hi = 0.0, 1.0
        if fall(1.0) >= target:
            lo = 1.0
        else:
            for _ in range(30):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if fall(mid) >= target else (lo, mid)
        out.append(lo * own + (1 - lo) * bill)
    return out


def judge(cell, base_runs, runs, bill, dates, floor):
    """A cell against the plain cap, the equal-drawdown mix and the members."""
    mix = blend(base_runs, bill, cell["drawdown"])
    mine = [eq / np.concatenate([[START], eq[:-1]]) - 1 for eq, _, _ in runs]
    yearly = lambda r: float(np.prod(1 + r) ** (252 / len(r)) - 1)
    cell["mix"] = float(np.median([yearly(r) for r in mix]))
    cell["over_mix"] = cell["yearly"] - cell["mix"]
    day = np.array(dates)
    calm = ~((day >= EPISODES["2020"][0]) & (day <= EPISODES["2020"][1]))
    cell["over_mix_without_2020"] = float(np.median([yearly(a[calm]) - yearly(b[calm]) for a, b in zip(mine, mix)]))
    cell["episodes"] = {}
    for name, (a, b) in EPISODES.items():
        on = (day >= a) & (day <= b)
        cell["episodes"][name] = float(np.median([np.prod(1 + x[on]) - np.prod(1 + y[on])
                                                  for x, y in zip(mine, mix)]))
    cell["tests"] = {
        "1 month": cell["worst_month_r"] >= -LIMIT_R,
        "2 cap": cell["yearly"] >= floor + FLOOR_YEARLY_OVER,
        "3 mix": cell["over_mix"] >= 0.01,
        "4 members": cell["yearly"] > cell["own_share"],
        "6 episodes": cell["over_mix_without_2020"] > 0 and sum(v > 0 for v in cell["episodes"].values()) >= 2}
    cell["passes"] = all(cell["tests"].values())
    return cell


def show(label, cell, plain):
    marks = "".join("+" if v else "-" for v in cell.get("tests", {}).values())
    print("  %-22s %5.1f  %+5.2f  %+6.1f%% (%+5.1f..%+5.1f)  %4.0f%%  %+6.1fR   %3.0f%%    %s   %s  %s   %s  %s"
          % (label, cell["trades_a_month"], cell["r_a_month"], 100 * cell["yearly"], 100 * cell["yearly_low"],
             100 * cell["yearly_high"], 100 * cell["drawdown"], cell["worst_month_r"], 100 * (cell.get("guarded") or 0),
             "%+5.1f%%" % (100 * cell["mix"]) if "mix" in cell else "     -",
             "%+5.1f" % (100 * cell["over_mix"]) if "mix" in cell else "    -",
             "%+5.1f%%" % (100 * cell["own_share"]),
             "%+5.1f" % (100 * (cell["yearly"] - plain["yearly"])), marks + (" GECTI" if cell.get("passes") else "")))


def guarded(m, trades, **how):
    """The share of days a breaker or a hedge was on, first ordering."""
    clock = {}
    M.funded(m, trades, SPAN, START, seed=0, clock=clock, **how)
    return float(clock["guard"].mean())


def study(orderings=ORDERINGS):
    m = K.market("sp500")
    on, _ = detectors(m)
    first, last = window(m)
    dates = m.dates[first:last + 1]
    bill = M.bills(m.dates)[first:last + 1]
    co, oc, cc = spy_legs(m.dates)
    legs = {"co": co, "oc": oc, "cc": cc, "cost": HEDGE_COST}
    plain = list(W.T.simulate(m, W.RULE, SPAN[0], SPAN[1], live=True))
    stop = W.RULE["stop_atr"]

    # With no day on, the rewritten systems must be the rule itself.
    never = books(m, W.RULE, stop, np.zeros(len(m.dates), dtype=bool))
    key = lambda t: (t["instrument"], t["entry"], t["exit"], round(float(t["net"]), 9), t["reason"])
    for action, book in never.items():
        if sorted(map(key, book)) != sorted(map(key, plain)):
            raise SystemExit("%s with no day on is not the rule: %d against %d trades" % (action, len(book), len(plain)))
    print("kontrol: hic acik gun yokken block, close ve tighten kuralin %d islemini aynen veriyor" % len(plain))

    level = np.cumprod(1 + M.members_daily(m))
    ahead = np.array([level[min(d + 20, len(level) - 1)] / level[d] - 1 for d in range(len(level))])
    oracle = np.zeros(len(level), dtype=bool)
    oracle[5:] = ahead[:-5] <= np.percentile(ahead[:-20], 10)
    for name in ("D1", "D2", "D3", "GATE"):
        print("  %s: 2017-2025 gunlerinin %%%.0f'inde acik, %d donem" % (
            name, 100 * on[name][first:last + 1].mean(),
            sum(on[name][d] and not on[name][d - 1] for d in range(first, last + 1))))

    floor = account(m, plain, orderings, leverage=LEVERAGE, slots=5)[0]["yearly"]
    members = held(m)
    print("uyeleri tutmak yilda %+.1f%%, dusus %.0f%%; duz tavan 5 yilda %+.1f%%" % (
        100 * members["yearly"], 100 * members["drawdown"], 100 * floor))
    results = {}
    for cap in CAPS:
        how = {"leverage": LEVERAGE, "slots": cap}
        base, base_runs = account(m, plain, orderings, **how)
        base["own_share"] = base["own_share"]
        print("\ntavan %d   hucre                 ayda islem  ayda R   yilda (en az..en cok)   dusus  en kotu ay  korumada  karisim  farki   kendi oraninda uyeler  korumasizdan  testler 1,2,3,4,6" % cap)
        show("korumasiz", base, base)

        def run(label, trades, count=True, share=None, **extra):
            cell, runs = account(m, trades, orderings, **how, **extra)
            cell["guarded"] = guarded(m, trades, **how, **extra) if extra else share
            judge(cell, base_runs, runs, bill, dates, floor)
            cell["counted"] = count
            show(label, cell, base)
            results[(cap, label)] = cell
            return cell

        for name in ("ORACLE", "D1", "D2", "D3", "GATE"):
            state_ = oracle if name == "ORACLE" else on[name]
            book = books(m, W.RULE, stop, state_)
            counted = name in ("D1", "D2", "D3")
            for action in ("block", "close", "tighten"):
                if name in ("ORACLE", "GATE") and action != "close":
                    continue
                run("%s %s" % (name, action), book[action], counted, share=float(state_[first:last + 1].mean()))
            run("%s hedge" % name, book["block"], counted, hedge={"on": state_, **legs})
        run("D4 block", plain, breaker=BREAKER)
        run("D4 hedge", plain, breaker=BREAKER, hedge={"on": None, **legs})
        for action in ("close", "hedge"):
            if not results[(cap, "ORACLE %s" % action)]["passes"]:
                print("  UYARI: kehanet dedektoru %s ile gecmedi" % action)
    passed = [k for k, v in results.items() if v["counted"] and v["passes"]]
    print("\ngecen sayilan hucre: %s" % (passed or "yok"))
    return results


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "budget":
        budget()
    elif command == "forward":
        forward()
    elif command == "study":
        study(int(sys.argv[2]) if len(sys.argv) > 2 else ORDERINGS)
    else:
        raise SystemExit("kullanim: crash.py budget | forward | study [siralama]")
