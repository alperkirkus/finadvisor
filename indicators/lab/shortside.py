"""A short side chosen by company data, in a falling market (plan.md, Phase 44).

What to short is not the mirror of a long rule: on the day a FINRA short
interest settlement becomes public, the S&P 500 members with the most net
share issuance and the most days to cover inside their sector, shorted when
half or fewer of the members are over their 200-day average. The trades run
through `trades.simulate` on the inverted panel (`shorts.mirror`) and are
converted back by `shorts.as_short`; the account is kept on real prices.

    shortside.py           # the one read, 2018-02 to the panel's end
"""
import json
import os
import re
import sys
from datetime import date, timedelta

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breadth as W           # noqa: E402
import capital as C           # noqa: E402
import consistent as K        # noqa: E402
import engine as E            # noqa: E402
import shorts as S            # noqa: E402
import trades as T            # noqa: E402

DATA = os.path.join(E.P.OUT, "..")
OUT = os.path.join(E.P.OUT, "shortside.json")
FIRST = "2018-02-01"
LAG_DAYS, MAX_AGE, TOP, MIN_SECTOR = 14, 200, 0.8, 5
TEMPLATE = {"exit": None, "stop_atr": 2.5, "max_days": 15}
START, RISK, SLOTS, SEEDS, PLACEBOS = 10000.0, 100.0, 10, 200, 20
LEFT = re.compile(r"-\d{6}$")


def ticker(label):
    """A company that left is labelled TICKER-YYYYMM in the panel."""
    return LEFT.sub("", label)


def company_rows():
    known = {}
    for row in json.load(open(os.path.join(DATA, "backtest_rows.json"))):
        if row.get("net_issuance") is not None and np.isfinite(row["net_issuance"]):
            known.setdefault(row["ticker"], []).append((row["asof"], row["net_issuance"], row["sector"]))
    for rows in known.values():
        rows.sort()
    return known


def settlements():
    folder = os.path.join(DATA, "shorts")
    return {n[:10]: json.load(open(os.path.join(folder, n)))
            for n in sorted(os.listdir(folder)) if n.endswith(".json")}


def percentile(x):
    """Each value's place in the group, 0 to 1, ties sharing a place."""
    x = np.asarray(x, dtype=float)
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    upper = np.cumsum(counts)
    return ((upper - counts / 2.0) / len(x))[inverse]


def cohorts(m):
    """One per settlement file: the day it is public, the eligible members
    and what each line of the study selects among them."""
    known, files = company_rows(), settlements()
    if not known or not files:
        raise SystemExit("sirket satirlari ya da aciga satis dosyalari yok")
    close, quiet = m.bars["close"], m.parts["range14"]
    up = m.env["market_up"][:, 0] > 0
    out, seen, matched, members = [], set(), 0, 0
    for settled, lines in files.items():
        public = (date.fromisoformat(settled) + timedelta(days=LAG_DAYS)).isoformat()
        t = next((i for i, d in enumerate(m.dates) if d >= public), None)
        if t is None or t >= len(m.dates) - 1 or m.dates[t] < FIRST or t in seen:
            continue
        seen.add(t)
        day = np.datetime64(m.dates[t])
        cols, issue, cover, sector, calm = [], [], [], [], []
        for j in np.where(m.member[t] & np.isfinite(close[t]) & np.isfinite(quiet[t]))[0]:
            members += 1
            name = ticker(m.labels[j])
            rows = [r for r in known.get(m.labels[j], known.get(name, [])) if r[0] < m.dates[t]]
            line = lines.get(name)
            if not rows or (day - np.datetime64(rows[-1][0])).astype(int) > MAX_AGE:
                continue
            if not line or line[0] is None or not line[1] or line[1] <= 0:
                continue
            matched += 1
            cols.append(j)
            issue.append(rows[-1][1])
            cover.append(line[0] / line[1])
            sector.append(rows[-1][2])
            calm.append(quiet[t, j])
        if len(cols) < 2 * MIN_SECTOR:
            continue
        sector = np.array(sector)
        for name in set(sector):
            if (sector == name).sum() < MIN_SECTOR:
                sector[sector == name] = "pooled"
        p_issue, p_cover = np.zeros(len(cols)), np.zeros(len(cols))
        for name in set(sector):
            inside = sector == name
            p_issue[inside], p_cover[inside] = percentile(np.array(issue)[inside]), percentile(np.array(cover)[inside])
        score = (p_issue + p_cover) / 2
        out.append({"t": t, "date": m.dates[t], "down": not up[t], "cols": np.array(cols),
                    "fifth": np.minimum((percentile(calm) * 5).astype(int), 4),
                    "both": score >= np.quantile(score, TOP),
                    "issuance": p_issue >= np.quantile(p_issue, TOP),
                    "cover": p_cover >= np.quantile(p_cover, TOP)})
    return out, matched / max(members, 1)


def entries(m, groups, line, down=True):
    out = np.zeros(m.member.shape, dtype=bool)
    for g in groups:
        if g["down"] == down:
            out[g["t"], g["cols"][g[line]]] = True
    return out


def placebo(m, groups, seed, matched=True):
    """The rule's entries given to other eligible members of the same day:
    matched by fifth of the 14-day range and never a selected name, or any
    eligible member when not matched."""
    rng = np.random.default_rng(seed)
    out = np.zeros(m.member.shape, dtype=bool)
    for g in groups:
        if not g["down"]:
            continue
        chosen = np.where(g["both"])[0]
        if not matched:
            out[g["t"], g["cols"][rng.choice(len(g["cols"]), size=len(chosen), replace=False)]] = True
            continue
        free = set(np.where(~g["both"])[0].tolist())
        for k in rng.permutation(chosen):
            same = [i for i in free if g["fifth"][i] == g["fifth"][k]] or sorted(free)
            if not same:
                break
            pick = same[rng.integers(len(same))]
            free.discard(pick)
            out[g["t"], g["cols"][pick]] = True
    return out


def short_trades(mirror, entry):
    """Closed trades of the inverted panel as the shorts they are, on real prices."""
    done = [t for t in T.simulate(mirror, {"id": "phase44", "entry": entry, **TEMPLATE}, FIRST,
                                  mirror.dates[-1], live=True)
            if t["reason"] not in ("open", "pending") and t["r"] is not None]
    out = []
    for t, (r, net, days) in zip(done, S.as_short(mirror, done)):
        if not np.isfinite(r):
            raise ValueError("R of %s %s is %r" % (t["instrument"], t["entry"], r))
        out.append({"cohort": t["signal"], "entry": t["entry"], "exit": t["exit"], "column": t["column"],
                    "instrument": t["instrument"], "r": r, "net": net, "days": days,
                    "risk": t["risk"] / (1 - t["risk"]), "reason": t["reason"], "gapped": t["gapped"],
                    "entry_price": 100 / t["entry_price"], "exit_price": 100 / t["exit_price"]})
    return out


def figures(rows):
    if not rows:
        return None
    r = np.array([x["r"] for x in rows])
    won = r > 0
    by_year = {}
    for x in rows:
        by_year.setdefault(x["entry"][:4], []).append(x["r"])
    return {"trades": len(r), "cohorts": len({x["cohort"] for x in rows}), "avg_r": float(r.mean()),
            "win_rate": float(won.mean()), "avg_win_r": float(r[won].mean()) if won.any() else 0.0,
            "avg_loss_r": float(r[~won].mean()) if (~won).any() else 0.0, "worst_r": float(r.min()),
            "net": float(np.mean([x["net"] for x in rows])), "days": float(np.mean([x["days"] for x in rows])),
            "risk_of_price": float(np.mean([x["risk"] for x in rows])),
            "wide_stops": float(np.mean([x["risk"] > W.WIDE_STOP for x in rows])),
            "stopped": float(np.mean([x["reason"] == "stop" for x in rows])),
            "gapped": float(np.mean([x["gapped"] for x in rows])),
            "by_year": {y: {"trades": len(v), "avg_r": float(np.mean(v)), "sum_r": float(np.sum(v))}
                        for y, v in sorted(by_year.items())}}


def _by(rows, key):
    out = {}
    for x in rows:
        out.setdefault(key(x), []).append(x["r"])
    return out


def against(rule, others):
    """The rule minus a placebo (a list of seeds): by trade, by cohort with
    its t, and by trade without the entry year that helps the rule most."""
    pooled = [x for rows in others for x in rows]
    mine = _by(rule, lambda x: x["cohort"])
    theirs = [_by(rows, lambda x: x["cohort"]) for rows in others]
    days = sorted(d for d in mine if any(d in o for o in theirs))
    gap = np.array([np.mean(mine[d]) - np.mean([np.mean(o[d]) for o in theirs if d in o]) for d in days])
    r, p = _by(rule, lambda x: x["entry"][:4]), _by(pooled, lambda x: x["entry"][:4])
    whole = np.mean([x["r"] for x in rule]) - np.mean([x["r"] for x in pooled])
    without = {}
    for y in r:
        a = [x["r"] for x in rule if x["entry"][:4] != y]
        b = [x["r"] for x in pooled if x["entry"][:4] != y]
        if a and b:
            without[y] = float(np.mean(a) - np.mean(b))
    best = min(without, key=without.get) if without else None
    return {"placebo_r": float(np.mean([x["r"] for x in pooled])), "by_trade": float(whole),
            "by_cohort": float(gap.mean()), "cohorts": len(gap),
            "t": float(gap.mean() / gap.std(ddof=1) * np.sqrt(len(gap))) if len(gap) > 2 else 0.0,
            "best_year": best, "without_best_year": without.get(best),
            "by_year": {y: float(np.mean(r[y]) - np.mean(p[y])) for y in sorted(r) if y in p}}


def account(m, rows, seed, limited=True, ticket=1.0):
    """The shorts as an account on real prices: 1R a fixed sum, a short the
    account cannot hold in full is skipped. Returns the trades taken with
    their money, and for the days from FIRST the money made, the short
    value at the previous close and the account's value."""
    index = {d: i for i, d in enumerate(m.dates)}
    first, last = next(i for i, d in enumerate(m.dates) if d >= FIRST), len(m.dates) - 1
    close, bill = m.bars["close"], C.bills(m.dates)
    by_day = {}
    for x in rows:
        by_day.setdefault(index[x["entry"]], []).append(x)
    rng = np.random.default_rng(seed)
    made, held, worth, open_, equity, new, gone, fees = (np.zeros(len(m.dates)) for _ in range(8))
    value, taken = START, []
    for d in range(first, last + 1):
        today = by_day.get(d, [])
        for k in rng.permutation(len(today)):
            x = today[k]
            size = RISK / max(x["risk"], T.MIN_RISK)
            if limited and (open_[d] >= SLOTS or held[d] + size > value):
                continue
            b = index[x["exit"]]
            path = close[d:b + 1, x["column"]].astype(float)
            for i in np.where(~np.isfinite(path))[0]:
                path[i] = path[i - 1] if i else x["entry_price"]
            path[-1] = x["exit_price"]
            path = np.concatenate([[x["entry_price"]], path])
            fee = max(ticket, size * m.cost)
            borrow = size * S.BORROW / 252
            made[d:b + 1] -= size * np.diff(path) / x["entry_price"]
            made[d] -= fee
            made[b] -= fee
            made[d + 1:b + 1] -= borrow
            if b == d:
                made[d] -= borrow
            held[d:b + 1] += size
            worth[d:b + 1] += size * path[:-1] / x["entry_price"]
            open_[d:b + 1] += 1
            # For the benchmark's clock: what came in at this open, and what
            # leaves at an open (every exit but a stop is filled at the open).
            new[d] += size
            if x["reason"] != "stop" and b > d:
                gone[b] += size * path[-2] / x["entry_price"]
            fees[d] += fee
            fees[b] += fee
            money = size * (x["entry_price"] - x["exit_price"]) / x["entry_price"] - 2 * fee - borrow * max(b - d, 1)
            taken.append({**x, "money": money})
        value += made[d] + max(value - worth[d], 0.0) * bill[d]
        equity[d] = value
    return (taken, made[first:], worth[first:], open_[first:], equity[first:], new[first:], gone[first:],
            fees[first:])


def members_parts(m):
    """The equal-weight members' return of each day, split at the open:
    the night before it and the session after it."""
    o, c = m.bars["open"].astype(float), m.bars["close"].astype(float)
    with np.errstate(all="ignore"):
        night, session = o[1:] / c[:-1] - 1, c[1:] / o[1:] - 1
    ok = m.member[:-1] & np.isfinite(night) & np.isfinite(session)
    mean = lambda x: np.concatenate([[0.0], np.where(ok, x, 0).sum(axis=1) / np.maximum(ok.sum(axis=1), 1)])
    return mean(night), mean(session)


def card(m, taken, made, worth, open_, equity, new, gone, fees):
    first = next(i for i, d in enumerate(m.dates) if d >= FIRST)
    dates = m.dates[first:]
    bill, universe = C.bills(m.dates)[first:], C.members_daily(m)[first:]
    night, session = (x[first:] for x in members_parts(m))
    before = np.concatenate([[START], equity[:-1]])
    daily, share = equity / before - 1, worth / before
    # The members shorted at the account's own share, on the account's own
    # clock and paying its order costs: what came in at the open earns the
    # session only, what leaves at the open the night only (the auditor).
    same = (-((worth - new - gone) * universe + new * session + gone * night) / before
            - share * S.BORROW / 252 - fees / before + np.maximum(1 - share, 0) * bill)
    year = np.array([d[:4] for d in dates])
    money = np.array([x["money"] for x in taken])
    months = len({d[:7] for d in dates})
    return {"taken": len(taken), "taken_a_month": len(taken) / months, "avg_r": float(money.mean() / RISK),
            "win_rate": float((money > 0).mean()), "dollars_a_month": float(made.sum() / months),
            "open": float(open_.mean()), "invested": float(share.mean()), "invested_max": float(share.max()),
            "final": float(equity[-1]), "account": C.curve(daily, bill), "same": C.curve(same, bill),
            "bills": C.curve(bill, bill),
            "years": {y: {"account": float(np.prod(1 + daily[year == y]) - 1),
                          "same": float(np.prod(1 + same[year == y]) - 1),
                          "dollars": float(equity[year == y][-1] - before[year == y][0])}
                      for y in sorted(set(year))}}


def hedge(m, shorts_by_seed, seeds=50):
    """The Sharpe over bills of the Phase 41 long account with the shorts'
    daily money added, less that of the long account alone; median of seeds."""
    first = next(i for i, d in enumerate(m.dates) if d >= FIRST)
    span, bill = (FIRST, m.dates[-1]), C.bills(m.dates)[first:]
    longs = list(T.simulate(m, W.RULE, span[0], span[1], live=True))
    out = []
    for s in range(seeds):
        equity = C.funded(m, longs, span, START, seed=s)[5]
        alone = np.diff(np.concatenate([[START], equity]))
        both = alone + shorts_by_seed(s)
        value = START + np.cumsum(both)
        with_shorts = both / np.concatenate([[START], value[:-1]])
        out.append(C.curve(with_shorts, bill)["sharpe"]
                   - C.curve(alone / np.concatenate([[START], equity[:-1]]), bill)["sharpe"])
    return float(np.median(out))


def line(name, s):
    return ("  %-34s %5d islem (%2d grup)  %+.3fR  kazanan %%%2.0f (%+.2f / %+.2f)  en kotu %+.1fR  net %+.2f%%  "
            "%4.1f gun  stop fiyatin %%%4.1f'i  stop olan %%%2.0f, bosluklu %%%2.0f"
            % (name, s["trades"], s["cohorts"], s["avg_r"], 100 * s["win_rate"], s["avg_win_r"], s["avg_loss_r"],
               s["worst_r"], 100 * s["net"], s["days"], 100 * s["risk_of_price"], 100 * s["stopped"],
               100 * s["gapped"]))


def main():
    m = K.market("sp500")
    mirror = S.mirror("sp500")
    groups, matched = cohorts(m)
    down = [g for g in groups if g["down"]]
    if len(down) < 15:
        raise SystemExit("yalniz %d dusus grubu var; 15'in alti okunmaz" % len(down))
    rule = short_trades(mirror, entries(m, groups, "both"))
    lines = {"both": rule, "issuance": short_trades(mirror, entries(m, groups, "issuance")),
             "cover": short_trades(mirror, entries(m, groups, "cover")),
             "both_gate_up": short_trades(mirror, entries(m, groups, "both", down=False))}
    like = [short_trades(mirror, placebo(m, groups, s)) for s in range(PLACEBOS)]
    blind = [short_trades(mirror, placebo(m, groups, s, matched=False)) for s in range(PLACEBOS)]
    out = {"first": FIRST, "through": m.dates[-1], "cohorts": len(groups), "cohorts_down": len(down),
           "matched_members": matched,
           "eligible": float(np.mean([len(g["cols"]) for g in down])),
           "selected": float(np.mean([g["both"].sum() for g in down])),
           "lines": {k: figures(v) for k, v in lines.items()},
           "placebo_matched": against(rule, like), "placebo_random": against(rule, blind)}
    print("S&P 500, %s .. %s: %d yayin gunu, %d'i dusen piyasada; uyelerin %%%.0f'i eslesti; grup basina %.0f uygun, %.0f secilen"
          % (FIRST, m.dates[-1], len(groups), len(down), 100 * matched, out["eligible"], out["selected"]))
    for name, key in (("kural: ihrac + kapama gunu, kapi kapali", "both"), ("yalniz net ihrac", "issuance"),
                      ("yalniz kapama gunu", "cover"), ("kural, kapi acikken", "both_gate_up")):
        if out["lines"][key]:
            print(line(name, out["lines"][key]))
    for name, key in (("eslesmis rastgele (ayni oynaklik dilimi)", "placebo_matched"),
                      ("rastgele uygun uye", "placebo_random")):
        a = out[key]
        print("  %-40s %+.3fR | kural eksi bu: islem bazinda %+.3fR, grup bazinda %+.3fR (t %.1f, %d grup); "
              "en iyi yili (%s) cikinca %+.3fR"
              % (name, a["placebo_r"], a["by_trade"], a["by_cohort"], a["t"], a["cohorts"], a["best_year"],
                 a["without_best_year"]))
    s = out["lines"]["both"]
    print("  giris yilina gore, kural (eslesmis rastgeleye gore fark): " + "  ".join(
        "%s %+.2fR/%d (%+.2f)" % (y[2:], v["avg_r"], v["trades"], out["placebo_matched"]["by_year"].get(y, float("nan")))
        for y, v in s["by_year"].items()))

    taken, made, *_ = account(m, rule, 0, limited=False, ticket=0.0)
    if not np.allclose([x["money"] / RISK for x in taken], [x["r"] for x in taken], atol=1e-6):
        raise SystemExit("sinirsiz hesapta para / 100, R'ye esit degil")
    cards = [card(m, *account(m, rule, seed)) for seed in range(SEEDS)]
    med = lambda f: float(np.median([f(c) for c in cards]))
    acct = {"taken": med(lambda c: c["taken"]), "taken_a_month": med(lambda c: c["taken_a_month"]),
            "avg_r": med(lambda c: c["avg_r"]), "win_rate": med(lambda c: c["win_rate"]),
            "dollars_a_month": med(lambda c: c["dollars_a_month"]), "open": med(lambda c: c["open"]),
            "invested": med(lambda c: c["invested"]), "invested_max": med(lambda c: c["invested_max"]),
            "final": med(lambda c: c["final"]), "yearly": med(lambda c: c["account"]["yearly"]),
            "yearly_low": float(min(c["account"]["yearly"] for c in cards)),
            "yearly_high": float(max(c["account"]["yearly"] for c in cards)),
            "drawdown": med(lambda c: c["account"]["drawdown"]), "same": med(lambda c: c["same"]["yearly"]),
            "same_drawdown": med(lambda c: c["same"]["drawdown"]), "bills": cards[0]["bills"]["yearly"],
            "seeds_over_same": float(np.mean([c["account"]["yearly"] > c["same"]["yearly"] for c in cards])),
            "years": {y: {k: float(np.median([c["years"][y][k] for c in cards])) for k in ("account", "same", "dollars")}
                      for y in cards[0]["years"]}}
    out["account"] = acct
    print("  HESAP %.0f$, 1R = %.0f$ sabit, en cok %d aciga satis, %d tohum medyani: %d islemin %.0f'i alindi (ayda %.1f), "
          "ayni anda %.1f pozisyon, hesabin %%%.0f'i aciga satista (en cok %%%.0f)"
          % (START, RISK, SLOTS, SEEDS, s["trades"], acct["taken"], acct["taken_a_month"], acct["open"],
             100 * acct["invested"], 100 * acct["invested_max"]))
    print("      islem basi %+.2fR, kazanan %%%.0f, ayda %+.0f$; yilda %+.1f%% (tohumlar %+.1f .. %+.1f), dusus %+.0f%%, "
          "son deger %.0f | bono %+.1f%% | uyeleri ayni oranda aciga satmak %+.1f%%, dusus %+.0f%% (tohumlarin %%%.0f'inde ustunde)"
          % (acct["avg_r"], 100 * acct["win_rate"], acct["dollars_a_month"], 100 * acct["yearly"],
             100 * acct["yearly_low"], 100 * acct["yearly_high"], 100 * acct["drawdown"], acct["final"],
             100 * acct["bills"], 100 * acct["same"], 100 * acct["same_drawdown"], 100 * acct["seeds_over_same"]))
    print("      yil yil (hesap / ayni oranda aciga satis / dolar): " + "  ".join(
        "%s %+.1f%%/%+.1f%%/%+.0f" % (y[2:], 100 * v["account"], 100 * v["same"], v["dollars"])
        for y, v in acct["years"].items()))

    out["hedge"] = hedge(m, lambda seed: account(m, rule, seed)[1])
    out["hedge_placebo"] = hedge(m, lambda seed: account(m, like[seed % PLACEBOS], seed)[1])
    print("  koruma olarak: Phase 41 alis hesabinin bono ustu Sharpe'ina katkisi %+.2f; eslesmis rastgele aciga satislarla %+.2f"
          % (out["hedge"], out["hedge_placebo"]))
    a = out["placebo_matched"]
    out["killed"] = bool(not (a["by_trade"] >= 0.10 and a["t"] >= 2.0 and a["without_best_year"] > 0
                              and s["avg_r"] > 0 and acct["yearly"] >= acct["bills"] + 0.01
                              and acct["yearly"] > acct["same"]))
    print("  sonuc: %s" % ("elendi" if out["killed"] else "yazili olcutu gecti"))
    with open(OUT + ".tmp", "w") as fh:
        json.dump(out, fh, indent=1)
        fh.write("\n")
    os.replace(OUT + ".tmp", OUT)


if __name__ == "__main__":
    main()
