"""Held through the expected earnings announcement (plan.md, Phase 45).

A member is bought five sessions before the day its announcement is
expected (last year's reaction day plus 364 days) and sold at the open six
sessions after it, with a 2.5 ATR stop. The placebo is every other member
on the same days that has no announcement of its own near: the same stop,
the same holding time, each traded on its own.

    announce.py           # the one read, signals from 2017 to the panel's end
"""
import bisect
import json
import os
import sys
from datetime import date, timedelta

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capital as C           # noqa: E402
import consistent as K        # noqa: E402
import engine as E            # noqa: E402
import shortside as SS        # noqa: E402
import trades as T            # noqa: E402

DATA = os.path.join(E.P.OUT, "..")
OUT = os.path.join(E.P.OUT, "announce.json")
FIRST = "2017-01-01"
BEFORE, AFTER, CLEAR, COVERED = 5, 5, 10, 290
HOLD = BEFORE + AFTER + 1
SYSTEM = {"id": "phase45", "exit": None, "stop_atr": 2.5, "max_days": HOLD}
START, RISK, SEEDS = 10000.0, 100.0, 200


def events():
    rows = json.load(open(os.path.join(DATA, "earnings_events.json")))
    if not rows:
        raise SystemExit("data/earnings_events.json bos")
    return rows


def signals(m):
    """The rule's signals, the pool the placebo draws from, and each
    ticker's realised reaction days."""
    dates, shape = m.dates, m.member.shape
    cols = {}
    for j, label in enumerate(m.labels):
        cols.setdefault(SS.ticker(label), []).append(j)
    entry, near, covered = (np.zeros(shape, dtype=bool) for _ in range(3))
    realised = {}
    for e in events():
        realised.setdefault(e["ticker"], []).append(e["start"])
        predicted = (date.fromisoformat(e["start"]) + timedelta(days=364)).isoformat()
        p, s = bisect.bisect_left(dates, predicted), bisect.bisect_left(dates, e["start"])
        for j in cols.get(e["ticker"], []):
            covered[s:s + COVERED, j] = True
            if p >= shape[0]:
                continue
            near[max(p - CLEAR, 0):p + CLEAR + 1, j] = True
            t = p - BEFORE - 1
            if t >= 0 and dates[t] >= FIRST and m.member[t, j]:
                entry[t, j] = True
    days = np.nonzero(entry.any(axis=1))[0]
    days = days[days + BEFORE + 1 < shape[0]]
    pool = np.zeros(shape, dtype=bool)
    pool[days] = m.member[days] & covered[days] & ~near[days + BEFORE + 1] & ~entry[days]
    return entry, pool, realised


def closed(m, entry):
    return [t for t in T.simulate(m, {**SYSTEM, "entry": entry}, FIRST, m.dates[-1], live=True)
            if t["reason"] not in ("open", "pending") and t["r"] is not None]


def expected(m, pool):
    """Every pool name of every signal day traded on its own: the day's mean
    R and net result, and how many names it is the mean of."""
    p = T.prepare(m, {**SYSTEM, "entry": pool}, FIRST, m.dates[-1])
    o, h, low, c, atr, lows = p["bars"]
    each = T._each(o, h, low, c, atr, lows, p["leave"], p["dist"], p["sig_j"], p["sig_t"], p["ends"],
                   p["hold"], T.policy(SYSTEM))
    price = o[p["sig_t"] + 1, p["sig_j"]]
    with np.errstate(all="ignore"):
        risk = (price - each[:, 1]) / price
        r = (each[:, 0] - 2 * m.cost) / risk
    ok = np.isfinite(r) & (risk >= T.MIN_RISK)
    out = {}
    for t in np.unique(p["sig_t"][ok]):
        at = ok & (p["sig_t"] == t)
        out[int(t)] = (float(r[at].mean()), float((each[at, 0] - 2 * m.cost).mean()), int(at.sum()))
    return out


def figures(rows):
    r = np.array([x["r"] for x in rows])
    won = r > 0
    stopped = [x["r"] for x in rows if x["reason"] == "stop"]
    gapped = [x["r"] for x in rows if x["gapped"]]
    return {"trades": len(r), "avg_r": float(r.mean()), "win_rate": float(won.mean()),
            "avg_win_r": float(r[won].mean()), "avg_loss_r": float(r[~won].mean()), "worst_r": float(r.min()),
            "net": float(np.mean([x["net"] for x in rows])), "days": float(np.mean([x["days"] for x in rows])),
            "risk_of_price": float(np.mean([x["risk"] for x in rows])),
            "stopped": len(stopped) / len(r), "stopped_r": float(np.mean(stopped)) if stopped else None,
            "gapped": len(gapped) / len(r), "gapped_r": float(np.mean(gapped)) if gapped else None}


def season(day):
    return "%sQ%d" % (day[:4], (int(day[5:7]) - 1) // 3 + 1)


def excess(m, rule, pool_day):
    """The rule minus the exact placebo: by trade, by day, by season with
    its t, by year, and by day without the year that helps most."""
    index = {d: i for i, d in enumerate(m.dates)}
    by_day = {}
    for x in rule:
        by_day.setdefault(index[x["signal"]], []).append(x["r"])
    days = sorted(t for t in by_day if t in pool_day)
    gap = np.array([np.mean(by_day[t]) - pool_day[t][0] for t in days])
    count = np.array([len(by_day[t]) for t in days])
    when = np.array([m.dates[t + 1] for t in days])
    seasons = np.array([season(d) for d in when])
    year = np.array([d[:4] for d in when])
    by_season = np.array([gap[seasons == u].mean() for u in sorted(set(seasons))])
    without = {y: float(gap[year != y].mean()) for y in sorted(set(year))}
    best = min(without, key=without.get)
    return {"by_trade": float((gap * count).sum() / count.sum()), "by_day": float(gap.mean()), "days": len(gap),
            "placebo_r": float(np.mean([pool_day[t][0] for t in days])),
            "placebo_r_by_trade": float(sum(pool_day[t][0] * n for t, n in zip(days, count)) / count.sum()),
            "pool": float(np.mean([pool_day[t][2] for t in days])),
            "pool_min": int(min(pool_day[t][2] for t in days)),
            "by_season": float(by_season.mean()), "seasons": len(by_season),
            "seasons_positive": int((by_season > 0).sum()),
            "t": float(by_season.mean() / by_season.std(ddof=1) * np.sqrt(len(by_season))),
            "best_year": best, "without_best_year": without[best],
            "by_year": {y: float(gap[year == y].mean()) for y in sorted(set(year))},
            "few": {"days": int((count <= 2).sum()), "trades": int(count[count <= 2].sum()),
                    "gap": float(gap[count <= 2].mean())},
            "many": {"days": int((count > 2).sum()), "trades": int(count[count > 2].sum()),
                     "gap": float(gap[count > 2].mean())}}


def account(m, trades, seed):
    """One seed of the account, with the members at its own share invested
    kept on its own hours: what comes in at an open earns the session, what
    leaves at an open the night. The benchmark pays no order costs."""
    span, clock = (FIRST, m.dates[-1]), {}
    rows, seen, made, worth, open_, equity, dates = C.funded(m, trades, span, START, seed=seed, clock=clock)
    first = next(i for i, d in enumerate(m.dates) if d >= FIRST)
    bill, universe = C.bills(m.dates)[first:], C.members_daily(m)[first:]
    night, session = (x[first:] for x in SS.members_parts(m))
    card = C.funded_card(rows, seen, made, worth, open_, equity, dates, START, RISK, universe, bill)
    before = np.concatenate([[START], equity[:-1]])
    share = worth / before
    carry = np.where(share <= 1, (1 - share) * bill, -(share - 1) * (bill + C.SPREAD / 252))
    same = ((worth - clock["new"] - clock["gone"]) * universe + clock["new"] * session
            + clock["gone"] * night) / before + carry
    year = np.array([d[:4] for d in dates])
    daily = equity / before - 1
    card["same"] = C.curve(same, bill)
    card["held"] = C.curve(universe, bill)
    card["years"] = {y: {"account": float(np.prod(1 + daily[year == y]) - 1),
                         "same": float(np.prod(1 + same[year == y]) - 1),
                         "held": float(np.prod(1 + universe[year == y]) - 1),
                         "dollars": float(equity[year == y][-1] - before[year == y][0])}
                     for y in sorted(set(year))}
    return card


def placebo_trades(m, entry, pool, seed):
    """As many pool names as the rule enters each day, without replacement."""
    rng = np.random.default_rng(seed)
    out = np.zeros(entry.shape, dtype=bool)
    for t in np.nonzero(entry.any(axis=1))[0]:
        names = np.nonzero(pool[t])[0]
        k = min(int(entry[t].sum()), len(names))
        if k:
            out[t, rng.choice(names, size=k, replace=False)] = True
    return closed(m, out)


def summary(cards):
    med = lambda f: float(np.median([f(c) for c in cards]))
    return {"taken": med(lambda c: c["taken"]), "seen": cards[0]["seen"],
            "taken_a_month": med(lambda c: c["taken_a_month"]), "avg_r": med(lambda c: c["avg_r"]),
            "win_rate": med(lambda c: c["win_rate"]), "avg_win_r": med(lambda c: c["avg_win_r"]),
            "avg_loss_r": med(lambda c: c["avg_loss_r"]), "worst_r": med(lambda c: c["worst_r"]),
            "longest_losing_run": med(lambda c: c["longest_losing_run"]),
            "r_a_month": med(lambda c: c["r_a_month"]), "dollars_a_month": med(lambda c: c["dollars_a_month"]),
            "worst_month_r": med(lambda c: c["worst_month_r"]), "positions": med(lambda c: c["positions"]),
            "invested": med(lambda c: c["invested"]), "final": med(lambda c: c["final"]),
            "yearly": med(lambda c: c["account"]["yearly"]),
            "yearly_low": float(min(c["account"]["yearly"] for c in cards)),
            "yearly_high": float(max(c["account"]["yearly"] for c in cards)),
            "drawdown": med(lambda c: c["account"]["drawdown"]), "worst_year": med(lambda c: c["worst_year"]),
            "same": med(lambda c: c["same"]["yearly"]), "same_drawdown": med(lambda c: c["same"]["drawdown"]),
            "over_same": med(lambda c: c["account"]["yearly"] - c["same"]["yearly"]),
            "seeds_over_same": float(np.mean([c["account"]["yearly"] > c["same"]["yearly"] for c in cards])),
            "held": cards[0]["held"]["yearly"], "held_drawdown": cards[0]["held"]["drawdown"],
            "years": {y: {k: float(np.median([c["years"][y][k] for c in cards]))
                          for k in ("account", "same", "held", "dollars")} for y in cards[0]["years"]}}


def line(name, s):
    return ("  %-30s %6d islem  %+.3fR  kazanan %%%2.0f (%+.2f / %+.2f)  en kotu %+.1fR  net %+.2f%%  %4.1f gun  "
            "stop fiyatin %%%.1f'i  stop olan %%%2.0f (%+.2fR), bosluklu %%%2.0f (%+.2fR)"
            % (name, s["trades"], s["avg_r"], 100 * s["win_rate"], s["avg_win_r"], s["avg_loss_r"], s["worst_r"],
               100 * s["net"], s["days"], 100 * s["risk_of_price"], 100 * s["stopped"], s["stopped_r"] or 0,
               100 * s["gapped"], s["gapped_r"] or 0))


def main():
    m = K.market("sp500")
    entry, pool, realised = signals(m)
    rule = closed(m, entry)
    index = {d: i for i, d in enumerate(m.dates)}
    inside = []
    for x in rule:
        a = index[x["entry"]]
        inside.append(any(a + 1 <= index.get(s, -1) <= a + HOLD - 1
                          for s in realised.get(SS.ticker(x["instrument"]), [])))
    inside = np.array(inside)
    gap = excess(m, rule, expected(m, pool))
    if gap["seasons"] < 30:
        raise SystemExit("yalniz %d sezon var; 30'un alti okunmaz" % gap["seasons"])
    out = {"first": FIRST, "through": m.dates[-1], "signals": int(entry.sum()), "rule": figures(rule),
           "hit": float(inside.mean()), "inside": figures([x for x, k in zip(rule, inside) if k]),
           "outside": figures([x for x, k in zip(rule, inside) if not k]) if (~inside).sum() > 30 else None,
           "excess": gap}
    print("S&P 500, sinyaller %s .. %s: %d sinyal, %d islem; aciklamanin tutus icinde kaldigi islemler %%%.1f"
          % (FIRST, m.dates[-1], out["signals"], len(rule), 100 * out["hit"]))
    print(line("kural (tum beklenen aciklamalar)", out["rule"]))
    print(line("  aciklama iceride", out["inside"]))
    if out["outside"]:
        print(line("  aciklama disarida", out["outside"]))
    print("  ayni gunlerde aciklamasi olmayan uyeler (gun basina ortalama %.0f, en az %d uye): %+.3fR"
          % (gap["pool"], gap["pool_min"], gap["placebo_r"]))
    print("  kural eksi bu: islem agirlikli %+.3fR, gun agirlikli %+.3fR (%d gun); sezona gore %+.3fR, t %.2f "
          "(%d sezonun %d'i arti); en iyi yili (%s) cikinca %+.3fR"
          % (gap["by_trade"], gap["by_day"], gap["days"], gap["by_season"], gap["t"], gap["seasons"],
             gap["seasons_positive"], gap["best_year"], gap["without_best_year"]))
    print("  yila gore fark (gun agirlikli): " + "  ".join("%s %+.3f" % (y[2:], v) for y, v in gap["by_year"].items()))
    print("  bir-iki aciklamali gunler: %d gun, %d islem, %+.3fR | daha kalabalik gunler: %d gun, %d islem, %+.3fR"
          % (gap["few"]["days"], gap["few"]["trades"], gap["few"]["gap"], gap["many"]["days"],
             gap["many"]["trades"], gap["many"]["gap"]))
    acct = summary([account(m, rule, s) for s in range(SEEDS)])
    other = summary([account(m, placebo_trades(m, entry, pool, s), s) for s in range(SEEDS)])
    out["account"], out["placebo_account"] = acct, other
    for name, a in (("HESAP, kural", acct), ("HESAP, plasebo (ayni gun, baska uye)", other)):
        print("  %s: %d sinyalin %.0f'i alindi (ayda %.1f), ayni anda %.1f pozisyon, hesabin %%%.0f'i yatirimda; "
              "islem basi %+.3fR, kazanan %%%.0f (%+.2f / %+.2f), ust uste kayip %.0f; ayda %+.2fR = %+.0f$"
              % (name, a["seen"], a["taken"], a["taken_a_month"], a["positions"], 100 * a["invested"], a["avg_r"],
                 100 * a["win_rate"], a["avg_win_r"], a["avg_loss_r"], a["longest_losing_run"], a["r_a_month"],
                 a["dollars_a_month"]))
        print("      yilda %+.1f%% (tohumlar %+.1f .. %+.1f), dusus %+.0f%%, en kotu yil %+.0f%%, son deger %.0f | "
              "ayni oranda uyeler %+.1f%%, dusus %+.0f%% (fark %+.2f puan, tohumlarin %%%.0f'inde ustunde) | "
              "uyeleri tutmak %+.1f%%, dusus %+.0f%%"
              % (100 * a["yearly"], 100 * a["yearly_low"], 100 * a["yearly_high"], 100 * a["drawdown"],
                 100 * a["worst_year"], a["final"], 100 * a["same"], 100 * a["same_drawdown"],
                 100 * a["over_same"], 100 * a["seeds_over_same"], 100 * a["held"], 100 * a["held_drawdown"]))
    print("  yil yil (hesap / ayni oranda / tutmak / dolar): " + "  ".join(
        "%s %+.1f/%+.1f/%+.1f/%+.0f" % (y[2:], 100 * v["account"], 100 * v["same"], 100 * v["held"], v["dollars"])
        for y, v in acct["years"].items()))
    out["killed"] = bool(not (gap["by_day"] >= 0.04 and gap["t"] >= 2.0 and gap["without_best_year"] > 0
                              and acct["over_same"] > 0 and acct["yearly"] > other["yearly"]))
    out["replaces_holding"] = bool(acct["yearly"] >= acct["held"] - 0.01 and acct["drawdown"] > acct["held_drawdown"])
    print("  sonuc: %s" % ("elendi" if out["killed"] else "yazili olcutu gecti"))
    with open(OUT + ".tmp", "w") as fh:
        json.dump(out, fh, indent=1)
        fh.write("\n")
    os.replace(OUT + ".tmp", OUT)


if __name__ == "__main__":
    main()
