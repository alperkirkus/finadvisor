"""The account and not the trade: studies judged in money.

plan.md, Phases 38 to 42 and "The money criterion". Each is read beside
the universe held and beside the universe held at the rule's own share
invested, with idle money at the 3-month bill rate.

    capital.py issuance            # Phase 38: the every-signal book split by net issuance
    capital.py calm seen | read    # Phase 39: calm members, fully invested under the gate
    capital.py dips seen | read    # Phase 40: SPY after days of many oversold members
    capital.py funded              # Phase 41: the every-signal rule as an account of a given size
    capital.py scaled              # Phase 42: SPY scaled by its own volatility
    capital.py algorithm           # Phase 43: the app's algorithm by year, long, as an account, and mirrored short
"""
import csv
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breadth as W           # noqa: E402
import consistent as K        # noqa: E402
import engine as E            # noqa: E402

OUT = os.path.join(E.P.OUT, "capital.json")
DATA = os.path.join(E.P.OUT, "..")
ROWS = {"sp500": "backtest_rows.json", "midsmall": "backtest_rows_midsmall.json"}
MAX_AGE, MIN_MONTH = 200, 6
SPREAD = 0.015
SEEN = ("2006-01-01", "2016-12-31")
DIP_SHARE, DIP_DAYS, SPY_COST = 80, 5, 0.0005


def bills(dates):
    """The 3-month Treasury bill rate as a daily return for each date."""
    rate = {}
    for row in csv.DictReader(open(os.path.join(DATA, "macro", "TB3MS.csv"))):
        rate[row["observation_date"][:7]] = float(row["TB3MS"]) / 100
    return np.array([rate.get(d[:7], 0.0) for d in dates]) / 252


def members_daily(m):
    """The equal-weight members' return of each day (0 on the first)."""
    close = m.bars["close"]
    with np.errstate(all="ignore"):
        daily = close[1:] / close[:-1] - 1
    ok = m.member[:-1] & np.isfinite(daily)
    return np.concatenate([[0.0], np.where(ok, daily, 0).sum(axis=1) / np.maximum(ok.sum(axis=1), 1)])


def curve(daily, bill):
    equity = np.cumprod(1 + daily)
    years = len(daily) / 252
    over = daily - bill
    return {"yearly": float(equity[-1] ** (1 / years) - 1), "volatility": float(daily.std() * np.sqrt(252)),
            "sharpe": float(over.mean() / over.std() * np.sqrt(252)) if over.std() > 0 else 0.0,
            "drawdown": float((equity / np.maximum.accumulate(np.maximum(equity, 1)) - 1).min())}


def money(made, held, universe, bill):
    """The money criterion for a fixed-risk book: the account on the most
    money it ever had in positions with idle money at bills, the universe
    held, and the universe held at the book's own daily share invested."""
    capital = held.max()
    share = held / capital
    return {"capital": float(capital), "invested": float(share.mean()),
            "account": curve((made + (capital - held) * bill) / capital, bill),
            "held": curve(universe, bill),
            "at_same_exposure": curve(share * universe + (1 - share) * bill, bill)}


def money_line(name, s):
    return ("  %-30s yilda %+5.1f%%  dusus %+4.0f%%  Sharpe %5.2f" %
            (name, 100 * s["yearly"], 100 * s["drawdown"], s["sharpe"]))


def company(universe):
    known = {}
    for row in json.load(open(os.path.join(DATA, ROWS[universe]))):
        if row.get("net_issuance") is not None:
            known.setdefault(row["ticker"], []).append((row["asof"], row["net_issuance"]))
    for rows in known.values():
        rows.sort()
    return known


def _age(a, b):
    return (np.datetime64(b) - np.datetime64(a)).astype(int)


def issuance(universe, span):
    m = K.market(universe)
    known = company(universe)
    rows, made, held, dates = W.ledger(m, W.RULE, span)
    tagged, by_month = [], {}
    for x in rows:
        seen = [(a, v) for a, v in known.get(x[7], []) if a < x[0]]
        if seen and _age(seen[-1][0], x[0]) <= MAX_AGE:
            tagged.append((x, seen[-1][1]))
            by_month.setdefault(x[0][:7], []).append(seen[-1][1])
    low, high = [], []
    for x, value in tagged:
        values = by_month[x[0][:7]]
        if len(values) < MIN_MONTH:
            continue
        a, b = np.quantile(values, [1 / 3, 2 / 3])
        if value <= a:
            low.append(x)
        elif value >= b:
            high.append(x)
    months = sorted({x[0][:7] for x in low} & {x[0][:7] for x in high})
    diff_r = np.array([np.mean([x[2] for x in low if x[0][:7] == u]) - np.mean([x[2] for x in high if x[0][:7] == u])
                       for u in months])
    diff_net = np.array([np.mean([x[3] for x in low if x[0][:7] == u])
                         - np.mean([x[3] for x in high if x[0][:7] == u]) for u in months])

    def side(group):
        r = np.array([x[2] for x in group])
        return {"trades": len(r), "avg_r": float(r.mean()), "win_rate": float((r > 0).mean()),
                "net": float(np.mean([x[3] for x in group])), "days": float(np.mean([x[4] for x in group])),
                "risk_of_price": float(np.mean([x[5] for x in group]))}

    def t(series):
        return float(series.mean() / series.std(ddof=1) * np.sqrt(len(series)))

    chosen = {(x[7], x[0]) for x in low}
    book = W.ledger(m, W.RULE, span, keep=lambda trade: (trade["instrument"], trade["entry"]) in chosen)
    first = [x[0] for x, _ in tagged]
    inside = np.array([d >= min(first)[:8] + "01" for d in dates])
    universe_daily, bill = members_daily(m), bills(m.dates)
    at = {d: i for i, d in enumerate(m.dates)}
    idx = np.array([at[d] for d in dates])[inside]
    out = {"span": [dates[int(np.argmax(inside))], span[1]], "trades": len(rows), "tagged": len(tagged),
           "low": side(low), "high": side(high), "months": len(months),
           "difference_r": float(diff_r.mean()), "t_r": t(diff_r),
           "difference_net": float(diff_net.mean()), "t_net": t(diff_net),
           "book": W.scorecard(book[0], book[1][inside], book[2][inside], list(np.array(dates)[inside])),
           "money": money(book[1][inside], book[2][inside], universe_daily[idx], bill[idx]),
           "money_all": money(made[inside], held[inside], universe_daily[idx], bill[idx])}
    for key in ("monthly", "by_year"):
        out["book"].pop(key)
    print("%s, %s .. %s: %d islemin %d'inde sirket satiri var" % (universe, out["span"][0], span[1], len(rows), len(tagged)))
    for name, s in (("en az hisse cikaran ucte bir", out["low"]), ("en cok cikaran ucte bir", out["high"])):
        print("  %-30s %5d islem  R %+5.2f  kazanan %%%2.0f  net %+5.1f%%  %3.0f gun  1R = fiyatin %%%.1f'i"
              % (name, s["trades"], s["avg_r"], 100 * s["win_rate"], 100 * s["net"], s["days"],
                 100 * s["risk_of_price"]))
    print("  fark (giris ayina gore, %d ay): %+.2fR (t %.1f), net %+.1f%% (t %.1f)"
          % (len(months), out["difference_r"], out["t_r"], 100 * out["difference_net"], out["t_net"]))
    b, mny = out["book"], out["money"]
    print("  alt ucte bir, kitap olarak: ayda %.1f islem, %+.2fR, ayda %+.1fR, en cok %.0fk$ (ortalama %%%.0f'i yatirimda)"
          % (b["trades_a_month"], b["avg_r"], b["r_a_month"], mny["capital"] / 1e3, 100 * mny["invested"]))
    print(money_line("  kitap (bos para bonoda)", mny["account"]))
    print(money_line("  ayni oranda yatirimla endeks", mny["at_same_exposure"]))
    print(money_line("  butun kitap (Phase 36)", out["money_all"]["account"]))
    print(money_line("  butun kitabin oraninda endeks", out["money_all"]["at_same_exposure"]))
    print(money_line("  uyeleri tutmak", mny["held"]))
    out["killed"] = bool(not (out["difference_r"] >= 0.2 and out["t_r"] >= 2
                              and mny["account"]["yearly"] > mny["at_same_exposure"]["yearly"]))
    return out


def portfolio(m, span, select, leverage=1.0, gated=True, delay=1):
    """Monthly equal-weight holdings as daily returns over the span.

    At each month's last close `select(day)` names the holdings; under the
    gate the account holds them at `leverage` times its value, otherwise
    bills. The new holdings earn from `delay` days after the signal's
    close. Idle money earns the bill rate, borrowed money pays it plus
    SPREAD. Returns the daily returns and the share invested each day."""
    close = m.bars["close"].astype(float)
    with np.errstate(all="ignore"):
        r = np.zeros_like(close)
        r[1:] = close[1:] / close[:-1] - 1
    r[~np.isfinite(r)] = 0.0
    bill, up = bills(m.dates), m.env["market_up"][:, 0] > 0
    days = [i for i, d in enumerate(m.dates) if span[0] <= d <= span[1]]
    first, last = days[0], days[-1]
    w, pending, owed = np.zeros(close.shape[1]), None, 0.0
    daily, share = [], []
    for t in range(first - 1, last + 1):
        if t >= first:
            exposure = w.sum()
            carry = (1 - exposure) * bill[t] if exposure <= 1 else -(exposure - 1) * (bill[t] + SPREAD / 252)
            daily.append(r[t] @ w + carry - owed)
            share.append(exposure)
            owed = 0.0
        if t < last and m.dates[t][:7] != m.dates[t + 1][:7]:
            names = select(t)
            new = np.zeros(close.shape[1])
            if len(names) and (up[t] or not gated):
                new[names] = leverage / len(names)
            pending = (t + delay, new)
        if pending is not None and pending[0] == t:
            owed, w, pending = np.abs(pending[1] - w).sum() * m.cost, pending[1], None
    return np.array(daily), np.array(share)


def calm_names(m, share=0.4):
    quiet, close = m.parts["range14"], m.bars["close"]

    def select(t):
        known = m.member[t] & np.isfinite(quiet[t])
        if not known.any():
            return np.array([], dtype=int)
        return np.where(known & np.isfinite(close[t]) & (quiet[t] <= np.quantile(quiet[t][known], share)))[0]
    return select


def all_names(m):
    return lambda t: np.where(m.member[t] & np.isfinite(m.bars["close"][t]))[0]


def calm(universe, span, delays=(1,)):
    m = K.market(universe)
    days = [i for i, d in enumerate(m.dates) if span[0] <= d <= span[1]]
    bill = bills(m.dates)[days[0]:days[-1] + 1]
    year = np.array([m.dates[i][:4] for i in days])
    out = {"span": list(span), "cost": m.cost}
    print("%s, %s .. %s (aylik, esit agirlik, masraf %%%.2f, bos para bonoda, borc bono + %%%.1f)"
          % (universe, span[0], span[1], 100 * m.cost, 100 * SPREAD))
    for delay in delays:
        rows = {}
        for name, select, leverage, gated in (
                ("sakin 2/5, kapi, 1.5x", calm_names(m), 1.5, True), ("sakin 2/5, kapi, 1x", calm_names(m), 1.0, True),
                ("tum uyeler, kapi, 1.5x", all_names(m), 1.5, True), ("tum uyeler, kapi, 1x", all_names(m), 1.0, True),
                ("sakin 2/5, hep, 1.5x", calm_names(m), 1.5, False), ("sakin 2/5, hep, 1x", calm_names(m), 1.0, False),
                ("uyeleri tutmak", all_names(m), 1.0, False)):
            daily, share = portfolio(m, span, select, leverage, gated, delay)
            rows[name] = {**curve(daily, bill), "invested": float(share.mean()),
                          "by_year": {y: float(np.prod(1 + daily[year == y]) - 1) for y in sorted(set(year))}}
            print(money_line(("%s%s" % (name, "" if delay else " (sinyal gunu)")), rows[name])
                  + "  oynaklik %%%4.1f  ortalama yatirim %.2f" % (100 * rows[name]["volatility"], rows[name]["invested"]))
        out["delay_%d" % delay] = rows
    rule, hold = out["delay_%d" % delays[-1]]["sakin 2/5, kapi, 1.5x"], out["delay_%d" % delays[-1]]["uyeleri tutmak"]
    print("  yillara gore (1.5x / tutmak): " + "  ".join(
        "%s %+.0f/%+.0f" % (y[2:], 100 * v, 100 * hold["by_year"][y]) for y, v in rule["by_year"].items()))
    out["killed"] = bool(rule["yearly"] < hold["yearly"] - 0.01 or rule["drawdown"] < hold["drawdown"])
    return out


def dips(span):
    m = K.market("sp500")
    p = E.P.load("panel_etf.npz")
    etf_dates, labels = [str(d) for d in p["dates"]], [str(x) for x in p["labels"]]
    o, c = (p[k][:, labels.index("SPY")].astype(float) for k in ("open", "close"))
    z = m.parts["z20"]
    known = m.member & np.isfinite(z)
    share = (known & (z < -2)).sum(axis=1) / np.maximum(known.sum(axis=1), 1)
    up = m.env["market_up"][:, 0] > 0
    at = {d: i for i, d in enumerate(etf_dates)}
    seen = [i for i, d in enumerate(m.dates) if SEEN[0] <= d <= SEEN[1] and d in at]
    threshold = float(np.percentile(share[seen], DIP_SHARE))
    days = [i for i, d in enumerate(m.dates) if span[0] <= d <= span[1] and d in at]
    last = at[m.dates[days[-1]]]
    forward, trigger, month = [], [], []
    for i in days:
        e = at[m.dates[i]]
        if e + DIP_DAYS > last:
            continue
        forward.append(c[e + DIP_DAYS] / o[e + 1] - 1 - 2 * SPY_COST)
        trigger.append(bool(share[i] >= threshold and up[i]))
        month.append(m.dates[i][:7])
    forward, trigger, month = np.array(forward), np.array(trigger), np.array(month)
    extra = forward[trigger] - forward.mean()
    monthly = np.array([extra[month[trigger] == u].mean() for u in sorted(set(month[trigger]))])
    sums = np.array([extra[month[trigger] == u].sum() for u in sorted(set(month[trigger]))])
    by_year = {}
    for u, v in zip(month[trigger], forward[trigger]):
        by_year.setdefault(u[:4], []).append(v)
    first, bill = at[m.dates[days[0]]], bills(etf_dates)
    inside, entered = np.zeros(len(etf_dates), dtype=bool), np.zeros(len(etf_dates), dtype=bool)
    for i, flag in zip([i for i in days if at[m.dates[i]] + DIP_DAYS <= last], trigger):
        if flag:
            e = at[m.dates[i]]
            inside[e + 1:e + DIP_DAYS + 1] = True
    daily, spy = [], []
    for t in range(first, last + 1):
        held = c[t] / c[t - 1] - 1
        spy.append(held)
        if not inside[t]:
            daily.append(bill[t])
            continue
        made = c[t] / o[t] - 1 - SPY_COST if not inside[t - 1] else held
        entered[t] = not inside[t - 1]
        daily.append(made - (SPY_COST if t == last or not inside[t + 1] else 0.0))
    daily, spy, bill = np.array(daily), np.array(spy), bill[first:last + 1]
    out = {"span": list(span), "threshold": threshold, "days": int(len(forward)), "triggers": int(trigger.sum()),
           "windows": int(entered.sum()), "all_days": float(forward.mean()),
           "trigger_days": float(forward[trigger].mean()), "win_rate": float((forward[trigger] > 0).mean()),
           "months": int(len(monthly)), "extra": float(monthly.mean()),
           "t": float(monthly.mean() / monthly.std(ddof=1) * np.sqrt(len(monthly))),
           "difference": float(extra.mean()),
           "t_difference": float(sums.mean() / sums.std(ddof=1) * np.sqrt(len(sums))),
           "by_year": {y: float(np.mean(v)) for y, v in sorted(by_year.items())},
           "in_spy": float(inside[first:last + 1].mean()),
           "account": curve(daily, bill), "bills": curve(bill, bill), "spy": curve(spy, bill)}
    out["at_same_exposure"] = curve(out["in_spy"] * spy + (1 - out["in_spy"]) * bill, bill)
    print("%s .. %s: esik %%%.1f (2006-2016'nin %d. yuzdeligi), kapi acik; SPY ertesi acilista alinir, %d gun sonra kapanista satilir"
          % (span[0], span[1], 100 * threshold, DIP_SHARE, DIP_DAYS))
    print("  tetik gunleri %d (%d ayri pencere, %d ay): %+.2f%%, kazanan %%%.0f | tum gunler %+.2f%% | "
          "fark gun agirlikli %+.2f%% (t %.1f), ay agirlikli %+.2f%% (t %.1f)"
          % (out["triggers"], out["windows"], out["months"], 100 * out["trigger_days"], 100 * out["win_rate"],
             100 * out["all_days"], 100 * out["difference"], out["t_difference"], 100 * out["extra"], out["t"]))
    print("  yillara gore: " + "  ".join("%s %+.1f%%" % (y[2:], 100 * v) for y, v in out["by_year"].items()))
    print(money_line("pencerede SPY, digerinde bono", out["account"]) + "  (gunlerin %%%.0f'i SPY'da)" % (100 * out["in_spy"]))
    print(money_line("ayni oranda surekli SPY + bono", out["at_same_exposure"]))
    print(money_line("yalniz bono", out["bills"]))
    print(money_line("SPY tutmak", out["spy"]))
    # The criterion as coded before the read: the month-weighted excess. The
    # account earns the day-weighted one, whose t is `t_difference`.
    out["killed"] = bool(not (out["extra"] >= 0.002 and out["t"] >= 2))
    return out


def funded(m, trades, span, start, share=0.01, leverage=1.0, ticket=1.0, compounding=False, seed=0,
           bill=None, clock=None, unique=False, idle=None, slots=None, breaker=None, hedge=None):
    """Phase 41: a rule's trades as an account of a given size.

    Day by day, the day's signals in random order. Each wants risk money /
    stop distance of stock; if the money already in positions (at cost)
    plus that exceeds the account's value at the previous close times
    `leverage` the signal is skipped, never shrunk, so a trade taken is a
    full R. Risk money is `share` of the starting account, or of the current
    one when `compounding`. A side costs the larger of `ticket` dollars and
    the market's rate. Idle money earns bills; borrowed money pays bills
    plus SPREAD, both reckoned on the positions at the previous close's
    prices and not at cost: open profits put back into positions are not
    cash. Returns the trades taken (as breadth.ledger's rows, R in money),
    the signals seen, and for the span's days the money made, the positions
    at the previous close's prices, their number and the account's value.
    A dict given as `clock` is filled with what came in at each day's open
    and what left at an open (every exit but a stop), for a benchmark that
    keeps the account's own hours. With `unique` a name already held is
    skipped, for trades that were each simulated on their own. `idle` is the
    daily return idle money earns when it is not the bill rate (an index
    fund); borrowed money always pays bills plus SPREAD. Moving idle money
    in and out of that fund is one order a day of the day's change, paid at
    the market's rate and the same minimum. With `slots` a signal is skipped
    while that many positions are open: a cap on the open risk, which
    `leverage` (a cap on the money) is not.

    `breaker` is (R, window, days): when the account's close is that many R
    or more under its highest close of the last `window` sessions, no trade
    is taken for `days` sessions, after which it is read again. `hedge` is
    {"on", "co", "oc", "cc", "cost"}: an index held short for the value of
    the open positions at the previous close, from the open after a close
    on which `on` is true (or, with "on" None, while the breaker is on) to
    the open after it is false. "co", "oc" and "cc" are the index's return
    from the previous close to the open, from the open to the close and
    from close to close; the hedge is resized when the positions' value is
    a tenth away from it, each order at "cost" with the same minimum. No
    borrow fee and no interest on the proceeds. `clock["guard"]` is the days
    the breaker or the hedge was on, `clock["hedged"]` the hedge's money."""
    index = {d: i for i, d in enumerate(m.dates)}
    days = [i for i, d in enumerate(m.dates) if span[0] <= d <= span[1]]
    first, last = days[0], days[-1]
    close, bill = m.bars["close"], bills(m.dates) if bill is None else bill
    earn = bill if idle is None else idle
    by_day = {}
    for t in trades:
        if t["entry"] is None or not t["risk"] or index[t["entry"]] > last:
            continue
        if not np.isfinite(t["risk"]) or t["risk"] <= 0:
            raise ValueError("stop distance %r on %s %s" % (t["risk"], t["instrument"], t["entry"]))
        by_day.setdefault(index[t["entry"]], []).append(t)
    rng = np.random.default_rng(seed)
    made, held, worth, open_, equity, new, gone = (np.zeros(len(m.dates)) for _ in range(7))
    freed = np.zeros(len(m.dates))       # positions sold at a day's open: their slot is free that day
    value, rows, seen, until, parked = float(start), [], 0, {}, 0.0
    guard, hedged = np.zeros(len(m.dates), dtype=bool), np.zeros(len(m.dates))
    tripped, short = 0, 0.0
    for d in range(first, last + 1):
        today = by_day.get(d, [])
        stopped = False
        if breaker is not None:
            drop, span_days, rest = breaker
            if tripped > 0:
                tripped -= 1
                stopped = True
            elif d > first and equity[max(first, d - span_days):d].max() - equity[d - 1] >= drop * share * start:
                tripped, stopped = rest - 1, True
        order = rng.permutation(len(today))
        if stopped:
            seen += len(today)
            order = order[:0]
        for k in order:
            t = today[k]
            seen += 1
            risk = share * (value if compounding else start)
            size = risk / t["risk"]
            if held[d] + size > value * leverage or (unique and until.get(t["column"], -1) >= d):
                continue
            if slots is not None and open_[d] - freed[d] >= slots:
                continue
            b, j = index[t["exit"]], t["column"]
            until[j] = b
            cut = b > last
            b = min(b, last)
            path = close[d:b + 1, j].astype(float)
            for k2 in np.where(~np.isfinite(path))[0]:
                path[k2] = path[k2 - 1] if k2 else t["entry_price"]
            if not cut:
                path[-1] = t["exit_price"]
            path = np.concatenate([[t["entry_price"]], path])
            fee = max(ticket, size * m.cost)
            made[d:b + 1] += size * np.diff(path) / t["entry_price"]
            made[d] -= fee
            made[b] -= fee
            held[d:b + 1] += size
            worth[d:b + 1] += size * path[:-1] / t["entry_price"]
            open_[d:b + 1] += 1
            new[d] += size
            if not cut and t["reason"] != "stop" and b > d:
                gone[b] += size * path[-2] / t["entry_price"]
                freed[b] += 1
            money = size * (path[-1] / t["entry_price"] - 1) - 2 * fee
            rows.append((t["entry"], m.dates[b], money / risk, money / size, b - d + 1, t["risk"],
                         "open" if cut else t["reason"], t["instrument"]))
        if hedge is not None:
            on = stopped if hedge["on"] is None else bool(d > 0 and hedge["on"][d - 1])
            if on:
                if short > 0:
                    made[d] -= short * hedge["cc"][d]
                    hedged[d] -= short * hedge["cc"][d]
                want = worth[d]
                if short == 0 or abs(want - short) > 0.1 * short:
                    moved = abs(want - short)
                    if moved > 0:
                        made[d] -= max(ticket, moved * hedge["cost"])
                    if short == 0:
                        made[d] -= want * hedge["oc"][d]
                        hedged[d] -= want * hedge["oc"][d]
                    short = want
            elif short > 0:
                made[d] -= short * hedge["co"][d] + max(ticket, short * hedge["cost"])
                hedged[d] -= short * hedge["co"][d]
                short = 0.0
            guard[d] = on
        elif breaker is not None:
            guard[d] = stopped
        spare = value - worth[d]
        if idle is not None:
            moved = abs(max(spare, 0.0) - parked)
            if moved > 1.0:
                made[d] -= max(ticket, moved * m.cost)
            parked = max(spare, 0.0) * (1 + earn[d])
        value += made[d] + spare * (earn[d] if spare >= 0 else bill[d] + SPREAD / 252)
        equity[d] = value
    if clock is not None:
        clock["new"], clock["gone"] = new[first:last + 1], gone[first:last + 1]
        clock["guard"], clock["hedged"] = guard[first:last + 1], hedged[first:last + 1]
    return (rows, seen, made[first:last + 1], worth[first:last + 1], open_[first:last + 1],
            equity[first:last + 1], [m.dates[i] for i in days])


def funded_card(rows, seen, made, worth, open_, equity, dates, start, risk, universe, bill):
    """One seed of `funded` as the owner's figures."""
    before = np.concatenate([[start], equity[:-1]])
    daily, share = equity / before - 1, worth / before
    r = np.array([x[2] for x in rows])
    won = r > 0
    streak = longest = 0
    for x in sorted(rows, key=lambda x: (x[1], x[0])):
        streak = streak + 1 if x[2] <= 0 else 0
        longest = max(longest, streak)
    months = np.array([d[:7] for d in dates])
    year = np.array([d[:4] for d in dates])
    monthly = np.array([made[months == u].sum() for u in sorted(set(months))])
    carry = np.where(share <= 1, (1 - share) * bill, -(share - 1) * (bill + SPREAD / 252))
    same = share * universe + carry
    return {"seen": seen, "taken": len(rows), "taken_a_month": len(rows) / len(monthly),
            "avg_r": float(r.mean()), "win_rate": float(won.mean()),
            "avg_win_r": float(r[won].mean()), "avg_loss_r": float(r[~won].mean()),
            "worst_r": float(r.min()), "longest_losing_run": longest,
            "days": float(np.mean([x[4] for x in rows])),
            "risk_of_price": float(np.mean([x[5] for x in rows])),
            "dollars_a_month": float(monthly.mean()), "r_a_month": float(monthly.mean() / risk),
            "worst_month_r": float(monthly.min() / risk),
            "months_positive": float((monthly > 0).mean()),
            "invested": float(share.mean()), "invested_max": float(share.max()),
            "positions": float(open_.mean()), "positions_max": float(open_.max()),
            "by_year": {y: float(np.prod(1 + daily[year == y]) - np.prod(1 + same[year == y]))
                        for y in sorted(set(year))},
            "years": {y: {"account": float(np.prod(1 + daily[year == y]) - 1),
                          "same": float(np.prod(1 + same[year == y]) - 1),
                          "held": float(np.prod(1 + universe[year == y]) - 1),
                          "dollars": float(equity[year == y][-1] - before[year == y][0]),
                          "invested": float(share[year == y].mean())}
                      for y in sorted(set(year))},
            "final": float(equity[-1]),
            "worst_year": float(min(np.prod(1 + daily[year == y]) - 1 for y in set(year))),
            "account": curve(daily, bill),
            "at_same_exposure": curve(same, bill)}


def fund(universe, span, accounts=(3000.0, 5000.0, 10000.0), leverages=(1.0, 2.0), seeds=20):
    m = K.market(universe)
    trades = list(W.T.simulate(m, W.RULE, span[0], span[1], live=True))
    at = {d: i for i, d in enumerate(m.dates)}
    # The check written in plan.md: no limit on money, no order minimum,
    # and Phase 36 must come back before anything else is read.
    rows, seen, made, _, _, _, dates = funded(m, trades, span, 10000.0, leverage=np.inf, ticket=0.0)
    ref_rows, ref_made, ref_held, _ = W.ledger(m, W.RULE, span)
    check = W.scorecard(rows, made, ref_held, dates)
    if not (len(rows) == len(ref_rows) and np.allclose(made, ref_made)
            and np.allclose(sorted(x[2] for x in rows), sorted(x[2] for x in ref_rows))):
        raise SystemExit("%s: sinirsiz hesap Phase 36'yi vermiyor" % universe)
    idx = np.array([at[d] for d in dates])
    universe_daily, bill = members_daily(m)[idx], bills(m.dates)[idx]
    out = {"span": list(span), "cost": m.cost, "signals": seen,
           "check": {k: check[k] for k in ("trades", "avg_r", "r_a_month", "invested_max")},
           "held": curve(universe_daily, bill), "accounts": []}
    print("%s, %s .. %s: Phase 36 kurali, 1R = hesabin %%1'i (baslangic, sabit dolar), emir basi en az 1$"
          % (universe, span[0], span[1]))
    print("  kontrol (sinirsiz para, komisyon tabani yok): %d islem, %+.3fR, ayda %+.2fR, en cok %.0f$"
          % (check["trades"], check["avg_r"], check["r_a_month"], check["invested_max"]))
    print(money_line("uyeleri tutmak", out["held"]))
    keys = ("taken", "taken_a_month", "avg_r", "win_rate", "avg_win_r", "avg_loss_r", "worst_r",
            "longest_losing_run", "days", "risk_of_price", "dollars_a_month", "r_a_month",
            "worst_month_r", "months_positive", "invested", "invested_max", "positions",
            "positions_max", "final", "worst_year")
    for start in accounts:
        for leverage in leverages:
            cards = [funded_card(*funded(m, trades, span, start, leverage=leverage, seed=s),
                                 start, 0.01 * start, universe_daily, bill) for s in range(seeds)]
            growing = [funded(m, trades, span, start, leverage=leverage, compounding=True, seed=s)[5]
                       for s in range(seeds)]
            gap = np.array([np.mean([c["by_year"][y] for c in cards]) for y in sorted(cards[0]["by_year"])])
            ahead = np.array([c["account"]["yearly"] - c["at_same_exposure"]["yearly"] for c in cards])
            years = len(dates) / 252
            row = {"start": start, "leverage": leverage, "seeds": seeds,
                   **{k: float(np.median([c[k] for c in cards])) for k in keys},
                   "account": {k: float(np.median([c["account"][k] for c in cards]))
                               for k in ("yearly", "drawdown", "sharpe", "volatility")},
                   "yearly_low": float(min(c["account"]["yearly"] for c in cards)),
                   "yearly_high": float(max(c["account"]["yearly"] for c in cards)),
                   "at_same_exposure": {k: float(np.median([c["at_same_exposure"][k] for c in cards]))
                                        for k in ("yearly", "drawdown", "sharpe")},
                   "beats_same_exposure": float((ahead > 0).mean()),
                   "over_same_exposure": float(np.median(ahead)),
                   "over_same_exposure_mean": float(ahead.mean()),
                   "yearly_gap": float(gap.mean()),
                   "yearly_gap_t": float(gap.mean() / gap.std(ddof=1) * np.sqrt(len(gap))),
                   "compounding_yearly": float(np.median([(e[-1] / start) ** (1 / years) - 1 for e in growing]))}
            row["killed"] = bool(row["over_same_exposure"] <= 0)
            out["accounts"].append(row)
            print("  %6.0f$ %.0fx: %d sinyalin %4.0f'i alindi (ayda %.1f), ayni anda ortalama %.1f pozisyon "
                  "(en cok %.0f), piyasa degeriyle hesabin %%%.0f'i yatirimda (en cok %%%.0f)"
                  % (start, leverage, seen, row["taken"], row["taken_a_month"], row["positions"],
                     row["positions_max"], 100 * row["invested"], 100 * row["invested_max"]))
            print("      islem basi %+.2fR  kazanan %%%.0f (%+.2f / %+.2f)  en kotu %+.1fR  ust uste kayip %.0f | "
                  "ayda %+.2fR = %+.0f$ (en kotu ay %+.1fR, arti ay %%%.0f)"
                  % (row["avg_r"], 100 * row["win_rate"], row["avg_win_r"], row["avg_loss_r"], row["worst_r"],
                     row["longest_losing_run"], row["r_a_month"], row["dollars_a_month"], row["worst_month_r"],
                     100 * row["months_positive"]))
            print("      hesap yilda %+.1f%% (tohumlar %+.1f .. %+.1f), dusus %+.0f%%, en kotu yil %+.0f%% | "
                  "ayni oranda uyeler %+.1f%%, dusus %+.0f%% | fark medyan %+.2f, ortalama %+.2f puan, "
                  "tohumlarin %%%.0f'inde ustunde; yil yil fark %+.2f puan (t %.1f) | "
                  "1R guncel hesabin %%1'i olsa yilda %+.1f%%"
                  % (100 * row["account"]["yearly"], 100 * row["yearly_low"], 100 * row["yearly_high"],
                     100 * row["account"]["drawdown"], 100 * row["worst_year"],
                     100 * row["at_same_exposure"]["yearly"], 100 * row["at_same_exposure"]["drawdown"],
                     100 * row["over_same_exposure"], 100 * row["over_same_exposure_mean"],
                     100 * row["beats_same_exposure"], 100 * row["yearly_gap"], row["yearly_gap_t"],
                     100 * row["compounding_yearly"]))
    return out


PERIODS = (("2006", "2016", "uyduruldu"), ("2017", "2021", "secildi"), ("2022", "2025", "bir kez okundu"),
           ("2026", "2099", "sonrasi"))


def _period(year):
    return next(name for a, b, name in PERIODS if a <= year <= b)


def _by_year(rows):
    """rows of (entry year, R, net): the year's count, winners, R a trade, sum of R, net."""
    out = {}
    for y in sorted({x[0] for x in rows}):
        r = np.array([x[1] for x in rows if x[0] == y])
        net = np.array([x[2] for x in rows if x[0] == y])
        out[y] = {"period": _period(y), "trades": len(r), "win_rate": float((net > 0).mean()),
                  "avg_r": float(r.mean()), "sum_r": float(r.sum()), "net": float(net.mean())}
    return out


def _whole(rows, first="2006", last="2099"):
    r = np.array([x[1] for x in rows if first <= x[0] <= last])
    if not len(r):
        return None
    months = len({x[3] for x in rows if first <= x[0] <= last})
    return {"trades": len(r), "win_rate": float((r > 0).mean()), "avg_r": float(r.mean()),
            "sum_r": float(r.sum()), "entry_months": months}


def algorithm(universe, seeds=200, start=10000.0):
    """Phase 43: the app's combined algorithm of a market, year by year, as
    every signal at one R, as an account of `start`, and as its mirror short."""
    import combine as CB
    import shorts as S
    combo = CB.load_result(universe)
    m = E.Market(universe)
    span = ("2017-01-01", m.dates[-1])
    days = [i for i, d in enumerate(m.dates) if span[0] <= d <= span[1]]
    # A lira account does not earn the US bill rate and there is no lira
    # rate on disk: idle lira earns nothing here, for account and benchmark.
    rate = np.zeros(len(m.dates)) if universe == "bist" else bills(m.dates)
    universe_daily, bill = members_daily(m)[days[0]:days[-1] + 1], rate[days[0]:days[-1] + 1]
    ticket = 0.0 if universe == "bist" else 1.0
    mirror, out = None, {"through": m.dates[-1], "cost": m.cost, "start": start, "seeds": seeds, "families": {}}
    for family, pick in (combo.get("choice") or {}).items():
        if pick is None or family not in combo.get("sealed", {}):
            continue
        model = combo["models"][family]
        variant = model["variants"][pick]
        entry, _ = CB.take(m, model, variant)
        system = {"id": "combined_" + family, "entry": entry, **CB.TEMPLATES[family]}
        trades = list(W.T.simulate(m, system, "2006-01-01", m.dates[-1], live=True))
        closed = [t for t in trades if t["reason"] not in ("open", "pending") and t["r"] is not None]
        if not closed:
            raise SystemExit("%s %s: islem yok" % (universe, family))
        long_rows = [(t["entry"][:4], t["r"], t["net"], t["entry"][:7]) for t in closed]
        cards = [funded_card(*funded(m, trades, span, start, ticket=ticket, seed=s, bill=rate),
                             start, 0.01 * start, universe_daily, bill) for s in range(seeds)]
        med = lambda f: float(np.median([f(c) for c in cards]))
        account = {"taken": med(lambda c: c["taken"]), "seen": cards[0]["seen"],
                   "taken_a_month": med(lambda c: c["taken_a_month"]), "avg_r": med(lambda c: c["avg_r"]),
                   "win_rate": med(lambda c: c["win_rate"]), "avg_win_r": med(lambda c: c["avg_win_r"]),
                   "avg_loss_r": med(lambda c: c["avg_loss_r"]), "worst_r": med(lambda c: c["worst_r"]),
                   "longest_losing_run": med(lambda c: c["longest_losing_run"]),
                   "r_a_month": med(lambda c: c["r_a_month"]), "dollars_a_month": med(lambda c: c["dollars_a_month"]),
                   "worst_month_r": med(lambda c: c["worst_month_r"]),
                   "positions": med(lambda c: c["positions"]), "invested": med(lambda c: c["invested"]),
                   "risk_of_price": med(lambda c: c["risk_of_price"]), "final": med(lambda c: c["final"]),
                   "yearly": med(lambda c: c["account"]["yearly"]),
                   "yearly_low": float(min(c["account"]["yearly"] for c in cards)),
                   "yearly_high": float(max(c["account"]["yearly"] for c in cards)),
                   "drawdown": med(lambda c: c["account"]["drawdown"]),
                   "same_yearly": med(lambda c: c["at_same_exposure"]["yearly"]),
                   "same_drawdown": med(lambda c: c["at_same_exposure"]["drawdown"]),
                   "over_same": med(lambda c: c["account"]["yearly"] - c["at_same_exposure"]["yearly"]),
                   "seeds_over": float(np.mean([c["account"]["yearly"] > c["at_same_exposure"]["yearly"]
                                                for c in cards])),
                   "held": curve(universe_daily, bill),
                   "years": {y: {k: float(np.median([c["years"][y][k] for c in cards]))
                                 for k in ("account", "same", "held", "dollars", "invested")}
                             for y in cards[0]["years"]}}
        if mirror is None:
            mirror = S.mirror(universe)
            # Turnover in money is the same whichever way the price is read;
            # computed on inverted prices it is not (the auditor, Phase 43).
            mirror.parts["liquidity"] = m.parts["liquidity"]
        short_entry, _ = CB.take(mirror, model, variant)
        short_trades = [t for t in W.T.simulate(mirror, {**system, "entry": short_entry}, "2006-01-01",
                                                mirror.dates[-1], live=True)
                        if t["reason"] not in ("open", "pending") and t["r"] is not None]
        short_rows = [(t["entry"][:4], x[0], x[1], t["entry"][:7])
                      for t, x in zip(short_trades, S.as_short(mirror, short_trades))]
        res = {"variant": variant.get("kind"), "long": {"by_year": _by_year(long_rows), "whole": _whole(long_rows),
                                                         "fitted": _whole(long_rows, "2006", "2016"),
                                                         "chosen": _whole(long_rows, "2017", "2021"),
                                                         "sealed": _whole(long_rows, "2022", "2025"),
                                                         "since_2017": _whole(long_rows, "2017")},
               "account": account,
               "short": {"by_year": _by_year(short_rows), "whole": _whole(short_rows),
                         "since_2017": _whole(short_rows, "2017")}}
        res["killed"] = bool(not (account["over_same"] > 0
                                  and account["yearly"] >= account["held"]["yearly"] - 0.01))
        out["families"][family] = res
        print("%s, combined_%s (%s), %s'e kadar; tarafi %%%.2f" % (universe, family, res["variant"], m.dates[-1],
                                                                 100 * m.cost))
        print("  yil   donem            ALIS islem  kzn%%   R/islem  toplam R   net%%  | ACIGA islem  kzn%%  R/islem  toplam R"
              "  | HESAP %.0f: getiri   para   yatirim%%  ayni oranda uyeler  uyeleri tutmak" % start)
        for y in sorted(set(res["long"]["by_year"]) | set(res["short"]["by_year"])):
            a, b, c = res["long"]["by_year"].get(y), res["short"]["by_year"].get(y), account["years"].get(y)
            print("  %s  %-15s %9s %5s %9s %9s %6s  | %10s %5s %8s %9s  | %s"
                  % (y, _period(y),
                     *(("%d" % a["trades"], "%.0f" % (100 * a["win_rate"]), "%+.2f" % a["avg_r"],
                        "%+.0f" % a["sum_r"], "%+.1f" % (100 * a["net"])) if a else ("-",) * 5),
                     *(("%d" % b["trades"], "%.0f" % (100 * b["win_rate"]), "%+.2f" % b["avg_r"],
                        "%+.0f" % b["sum_r"]) if b else ("-",) * 4),
                     ("%+6.1f%%  %+7.0f  %5.0f  %+14.1f%%  %+12.1f%%"
                      % (100 * c["account"], c["dollars"], 100 * c["invested"], 100 * c["same"], 100 * c["held"]))
                     if c else ""))
        for name, key in (("2006-2016 uyduruldu", "fitted"), ("2017-2021 secildi", "chosen"),
                          ("2022-2025 bir kez okundu", "sealed"), ("2017'den beri", "since_2017")):
            w = res["long"][key]
            if w:
                print("  ALIS %-26s %6d islem (%d giris ayi), kazanan %%%.0f, %+.3fR/islem, toplam %+.0fR"
                      % (name, w["trades"], w["entry_months"], 100 * w["win_rate"], w["avg_r"], w["sum_r"]))
        for name, key in (("2006'dan beri", "whole"), ("2017'den beri", "since_2017")):
            w = res["short"][key]
            if w:
                print("  ACIGA %-25s %6d islem, kazanan %%%.0f, %+.3fR/islem, toplam %+.0fR"
                      % (name, w["trades"], 100 * w["win_rate"], w["avg_r"], w["sum_r"]))
        print("  HESAP %.0f, 1R=%%1 sabit, kaldiracsiz, %d tohum medyani, %s .. %s: %d sinyalin %.0f'i alindi (ayda %.1f), "
              "ayni anda %.1f pozisyon, hesabin %%%.0f'i yatirimda, 1R = fiyatin %%%.1f'i"
              % (start, seeds, span[0], span[1], account["seen"], account["taken"], account["taken_a_month"],
                 account["positions"], 100 * account["invested"], 100 * account["risk_of_price"]))
        print("      islem basi %+.2fR, kazanan %%%.0f (%+.2f / %+.2f), en kotu %+.1fR, ust uste kayip %.0f; ayda %+.2fR = %+.0f; "
              "en kotu ay %+.1fR; son deger %.0f"
              % (account["avg_r"], 100 * account["win_rate"], account["avg_win_r"], account["avg_loss_r"],
                 account["worst_r"], account["longest_losing_run"], account["r_a_month"], account["dollars_a_month"],
                 account["worst_month_r"], account["final"]))
        print("      yilda %+.1f%% (tohumlar %+.1f .. %+.1f), dusus %+.0f%% | ayni oranda uyeler %+.1f%%, dusus %+.0f%% "
              "(fark %+.2f puan, tohumlarin %%%.0f'inde ustunde) | uyeleri tutmak %+.1f%%, dusus %+.0f%% | %s"
              % (100 * account["yearly"], 100 * account["yearly_low"], 100 * account["yearly_high"],
                 100 * account["drawdown"], 100 * account["same_yearly"], 100 * account["same_drawdown"],
                 100 * account["over_same"], 100 * account["seeds_over"], 100 * account["held"]["yearly"],
                 100 * account["held"]["drawdown"], "islem yapmaya degmez" if res["killed"] else "olcutu gecti"))
    return out


VOL_DAYS, VOL_TARGET, VOL_CAP = 20, 0.12, 1.5


def mix(r, bill, dates, span, weight, delay=1, cost=SPY_COST):
    """One instrument and bills: at each month's last close `weight(t)` is the
    share wanted, traded `delay` days later at the close and left to drift
    until the next month. Returns the daily returns and the share held."""
    days = [i for i, d in enumerate(dates) if span[0] <= d <= span[1]]
    first, last = days[0], days[-1]
    w, pending, owed, daily, share = 0.0, None, 0.0, [], []
    for t in range(first - 1, last + 1):
        if t >= first:
            carry = (1 - w) * bill[t] if w <= 1 else -(w - 1) * (bill[t] + SPREAD / 252)
            p = w * r[t] + carry - owed
            daily.append(p)
            share.append(w)
            w, owed = w * (1 + r[t]) / (1 + p), 0.0
        if t < last and dates[t][:7] != dates[t + 1][:7]:
            pending = (t + delay, weight(t))
        if pending is not None and pending[0] == t:
            owed, w, pending = abs(pending[1] - w) * cost, pending[1], None
    return np.array(daily), np.array(share)


def scaled(spans=(("2006-01-01", "2025-12-31"), ("2006-01-01", "2016-12-31"), ("2017-01-01", "2025-12-31"))):
    """Phase 42: SPY at min(1.5, 12% / its 20-day volatility), monthly."""
    p = E.P.load("panel_etf.npz")
    dates, labels = [str(d) for d in p["dates"]], [str(x) for x in p["labels"]]
    c = p["close"][:, labels.index("SPY")].astype(float)
    if not np.isfinite(c).all():
        raise SystemExit("SPY kapanislarinda bosluk var")
    r = np.concatenate([[0.0], c[1:] / c[:-1] - 1])
    bill = bills(dates)

    def wanted(t):
        return min(VOL_CAP, VOL_TARGET / max(r[t - VOL_DAYS + 1:t + 1].std() * np.sqrt(252), 1e-6))

    out = {}
    for span in spans:
        days = [i for i, d in enumerate(dates) if span[0] <= d <= span[1]]
        b = bill[days[0]:days[-1] + 1]
        year = np.array([dates[i][:4] for i in days])
        rows = {}
        for delay in (1, 2):
            daily, share = mix(r, bill, dates, span, wanted, delay)
            mean = float(share.mean())
            same, _ = mix(r, bill, dates, span, lambda t: mean, delay)
            rows["delay_%d" % delay] = {
                "rule": {**curve(daily, b), "invested": mean, "invested_min": float(share.min()),
                         "invested_max": float(share.max()),
                         "by_year": {y: float(np.prod(1 + daily[year == y]) - 1) for y in sorted(set(year))}},
                "mix": {**curve(same, b), "weight": mean,
                        "by_year": {y: float(np.prod(1 + same[year == y]) - 1) for y in sorted(set(year))}}}
        spy, _ = mix(r, bill, dates, span, lambda t: 1.0, 1)
        rows["spy"] = {**curve(spy, b), "bought_and_left": float((c[days[-1]] / c[days[0]]) ** (252 / len(days)) - 1)}
        out["%s_%s" % (span[0][:4], span[1][:4])] = rows
        print("%s .. %s (SPY, ay sonu, ertesi kapanista; hedef %%%.0f / %d gunluk oynaklik, en cok %.1fx)"
              % (span[0], span[1], 100 * VOL_TARGET, VOL_DAYS, VOL_CAP))
        for delay in (1, 2):
            x = rows["delay_%d" % delay]
            print(money_line("kural%s" % ("" if delay == 1 else " (bir gun daha gec)"), x["rule"])
                  + "  oynaklik %%%4.1f  ortalama pay %.2f (%.2f .. %.2f)"
                  % (100 * x["rule"]["volatility"], x["rule"]["invested"], x["rule"]["invested_min"],
                     x["rule"]["invested_max"]))
            print(money_line("sabit karisim, pay %.2f" % x["mix"]["weight"], x["mix"])
                  + "  oynaklik %%%4.1f" % (100 * x["mix"]["volatility"]))
        print(money_line("SPY tutmak (pay 1.00)", rows["spy"])
              + "  (alip birakmak: yilda %+.1f%%)" % (100 * rows["spy"]["bought_and_left"]))
        x = rows["delay_1"]
        print("  yillara gore (kural / karisim): " + "  ".join(
            "%s %+.0f/%+.0f" % (y[2:], 100 * v, 100 * x["mix"]["by_year"][y]) for y, v in x["rule"]["by_year"].items()))
    full, late = out["2006_2025"]["delay_1"], out["2017_2025"]["delay_1"]
    out["killed"] = bool(not (full["rule"]["yearly"] >= full["mix"]["yearly"] + 0.01
                              and full["rule"]["drawdown"] > full["mix"]["drawdown"]
                              and late["rule"]["yearly"] >= late["mix"]["yearly"]))
    print("  sonuc: %s" % ("elendi" if out["killed"] else "yazili olcutu gecti"))
    return out


def main(argv):
    what, stage = (argv + ["", ""])[1:3]
    saved = json.load(open(OUT)) if os.path.exists(OUT) else {}
    if what == "issuance":
        saved["issuance_sp500"] = issuance("sp500", ("2017-01-01", "2025-12-31"))
        saved["issuance_midsmall"] = issuance("midsmall", ("2011-01-01", "2025-12-31"))
    elif what == "calm" and stage == "seen":
        saved["calm_seen"] = calm("sp500", SEEN, delays=(0, 1))
    elif what == "calm" and stage == "read":
        saved["calm_sp500"] = calm("sp500", ("2017-01-01", "2025-12-31"))
        saved["calm_midsmall"] = calm("midsmall", ("2011-01-01", "2025-12-31"))
    elif what == "dips" and stage == "seen":
        saved["dips_seen"] = dips(SEEN)
    elif what == "dips" and stage == "read":
        saved["dips"] = dips(("2017-01-01", "2025-12-31"))
    elif what == "funded":
        # 20 seeds is what Phase 41 registered; the auditor showed that is too
        # few to carry the kill line, so a wider reading is kept beside it.
        seeds = int(stage or 20)
        tag = "" if seeds == 20 else "_%d" % seeds
        saved["funded_sp500" + tag] = fund("sp500", ("2017-01-01", "2025-12-31"), seeds=seeds)
        saved["funded_midsmall" + tag] = fund("midsmall", ("2011-01-01", "2025-12-31"), seeds=seeds)
    elif what == "scaled":
        saved["scaled"] = scaled()
    elif what == "algorithm":
        for universe in ("sp500", "etf", "bist"):
            saved["algorithm_" + universe] = algorithm(universe)
    else:
        raise SystemExit(__doc__)
    with open(OUT, "w") as f:
        json.dump(saved, f, indent=1)


if __name__ == "__main__":
    main(sys.argv)
