"""Which method on four-hour bars (plan.md, Phase 47).

Four-hour bars are built from complete one-hour rows, two a day. Seven
entry methods are read inside a grid of 840 combinations a market
(context x method x stop x exit). Every signal is traded on its own, once,
into a table of results by bar and instrument; a method's result and the
results of its placebos (the same number of entries at each bar, given to
random instruments that pass the same context) are then lookups in it.

    fourhour.py build              # the four-hour panels from the one-hour ones
    fourhour.py                    # the read: period A, and B for what the gate carries
"""
import datetime as dt
import itertools
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from zoneinfo import ZoneInfo

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E            # noqa: E402
import hourly as H            # noqa: E402
import panel as P             # noqa: E402
import trades as T            # noqa: E402

OUT = os.path.join(P.OUT, "fourhour.json")
MARKETS = {"sp100": ("live_sp500", 0.001), "etf": ("live_etf", 0.0005), "bist": ("live_bist", 0.002)}
LEFT_OUT = {"bist": ("CCOLA", "HEKTS")}
A_LAST, B_FIRST, WARM = "2026-03-31 99", "2026-04-01", 56
TRIGGER = {"break_yesterday": "cross_up(d_prev_high_gap, 0)", "high20": "cross_up(brk20, 0)",
           "high55": "cross_up(brk55, 0)", "rsi30": "cross_up(rsi, 30)",
           "mean_reclaim": "cross_up(z20, 0) & (ts_min(z20, 10) < -1.5)",
           "band_reentry": "cross_up(z20, -2)", "thrust": "(rvol_slot > 2) & (ret1 > range14)"}
NAMES = {"break_yesterday": "dunku zirveyi kirma", "high20": "20 barlik zirve", "high55": "55 barlik zirve",
         "rsi30": "RSI 30 ustune donus", "mean_reclaim": "ortalamaya geri donus",
         "band_reentry": "alt banda geri giris", "thrust": "hacimli yukselis"}
STOPS, TARGETS, TRAILS, HOLDS = (1.5, 2.5, 4.0), (None, 2), (("none", 0), ("chandelier", 3)), (10, 30)
POLICIES = list(itertools.product(STOPS, TARGETS, TRAILS, HOLDS))
PRIMARY = POLICIES.index((2.5, None, ("none", 0), 10))
DRAWS_GRID, DRAWS_PRIMARY, MIN_A, MIN_B = 200, 1000, 150, 50
NY, UTC = ZoneInfo("America/New_York"), dt.timezone.utc


# ----------------------------------------------------------------------- bars

def _minutes(text):
    return int(text[:2]) * 60 + int(text[3:5])


def _session_open(day, us):
    if not us:
        return 390
    y, mo, d = map(int, day.split("-"))
    return _minutes(dt.datetime(y, mo, d, 9, 30, tzinfo=NY).astimezone(UTC).strftime("%H:%M"))


def build(market):
    """The four-hour panel of a market from its one-hour panel: two bars a
    day from the session's hourly rows, the unfinished last day left out, a
    bar missing an hour marked incomplete, highs and lows held inside the
    day's daily range."""
    z = P.load("panel_h_%s.npz" % market)
    dates, member = [str(d) for d in z["dates"]], z["member"]
    labels = [str(x) for x in z["labels"]]
    us = market != "bist"
    day = np.array([s[:10] for s in dates])
    start = np.array([_session_open(d, us) for d in day])
    off = np.array([_minutes(s[11:]) for s in dates]) - start
    slots = 7 if us else 9
    on_grid = (off % 60 == 0) & (off >= 0) & (off < slots * 60)
    slot = np.where(on_grid, off // 60, -1)
    keep = on_grid & member.any(axis=1)
    last = day == day[-1]
    if (member[last & (slot == slots - 1)].mean() if (last & (slot == slots - 1)).any() else 0.0) < 0.9:
        keep &= ~last
    if len({(d, s) for d, s in zip(day[keep], slot[keep])}) != keep.sum():
        raise SystemExit("%s: bir gunde ayni saat iki kez" % market)
    want = {0: (0, 1, 2, 3), 1: (4, 5, 6) if us else (4, 5, 6, 7, 8)}
    voiced = None if us else (1, 2, 3, 4, 5, 6, 7)          # BIST hours that carry volume
    out, stamps = {k: [] for k in ("open", "high", "low", "close", "volume", "member", "complete")}, []
    for d in sorted(set(day[keep])):
        rows = np.flatnonzero(keep & (day == d))
        for b in (0, 1):
            r = rows[(slot[rows] < 4) == (b == 0)]
            if not len(r):
                continue
            m = member[r]
            o, c = np.full(m.shape[1], np.nan), np.full(m.shape[1], np.nan)
            for i, row in zip(r, m):
                first = row & np.isnan(o)
                o[first] = z["open"][i, first]
                c[row] = z["close"][i, row]
            with np.errstate(all="ignore"):
                hi = np.nanmax(np.where(m, z["high"][r], np.nan), axis=0)
                lo = np.nanmin(np.where(m, z["low"][r], np.nan), axis=0)
            heard = m if voiced is None else m & np.isin(slot[r], voiced)[:, None]
            have = {int(s): m[k] for k, s in enumerate(slot[r])}
            complete = np.all([have.get(s, np.zeros(m.shape[1], dtype=bool)) for s in want[b]], axis=0)
            stamp = start[r[0]] + 240 * b
            stamps.append("%s %02d:%02d" % (d, stamp // 60, stamp % 60))
            for k, x in (("open", o), ("high", hi), ("low", lo), ("close", c),
                         ("volume", np.where(m.any(axis=0), np.where(heard, z["volume"][r], 0).sum(axis=0), np.nan)),
                         ("member", m.any(axis=0)), ("complete", complete & m.any(axis=0))):
                out[k].append(x)
    bars = {k: np.array(v) for k, v in out.items()}
    for name in LEFT_OUT.get(market, ()):
        if name in labels:
            for k in ("member", "complete"):
                bars[k][:, labels.index(name)] = False
    # Bad ticks: a bar's extreme more than 1% outside that day's daily range,
    # scaled to the bar's price level (the hourly bars are not dividend-adjusted),
    # is brought back to it. Smaller differences between the two feeds are left.
    daily = P.load("panel_%s.npz" % MARKETS[market][0])
    at = {str(x): i for i, x in enumerate(daily["dates"])}
    col = {str(x): j for j, x in enumerate(daily["labels"])}
    days = np.array([s[:10] for s in stamps])
    clipped = 0
    for d in sorted(set(days)):
        if d not in at:
            continue
        r = np.flatnonzero(days == d)
        for j, label in enumerate(labels):
            if label not in col or not bars["member"][r[0], j]:
                continue
            do, dh, dl = (float(daily[k][at[d], col[label]]) for k in ("open", "high", "low"))
            if not (np.isfinite(do) and do > 0 and np.isfinite(dh) and np.isfinite(dl)):
                continue
            scale = bars["open"][r[0], j] / do
            if not (0.05 < scale < 20):
                continue
            for i in r:
                if not bars["member"][i, j]:
                    continue
                top = max(dh * scale, bars["open"][i, j], bars["close"][i, j])
                floor = min(dl * scale, bars["open"][i, j], bars["close"][i, j])
                if bars["high"][i, j] > top * 1.01 or bars["low"][i, j] < floor * 0.99:
                    clipped += 1
                    bars["high"][i, j], bars["low"][i, j] = min(bars["high"][i, j], top), max(bars["low"][i, j], floor)
    on = bars["member"]
    if not all(a < b for a, b in zip(stamps, stamps[1:])):
        raise SystemExit("%s: damgalar sirali degil" % market)
    with np.errstate(all="ignore"):
        wrong = on & ((bars["high"] < bars["low"]) | (bars["open"] > bars["high"]) | (bars["open"] < bars["low"])
                      | (bars["close"] > bars["high"]) | (bars["close"] < bars["low"]) | ~(bars["low"] > 0))
    if wrong.any():
        raise SystemExit("%s: %d bar tutarsiz" % (market, wrong.sum()))
    per_day = np.unique(days, return_counts=True)[1]
    if not set(per_day.tolist()) <= {1, 2}:
        raise SystemExit("%s: gunde %s bar" % (market, sorted(set(per_day.tolist()))))
    path = os.path.join(P.OUT, "panel_4h_%s.npz" % market)
    np.savez(path, dates=np.array(stamps), labels=np.array(labels), member=on,
             complete=bars["complete"], **{k: bars[k].astype(np.float32) for k in ("open", "high", "low", "close")},
             volume=bars["volume"].astype(np.float64))
    print("%s: %d dort saatlik bar (%s .. %s), %d enstruman; eksik saatli hucre %%%.2f; gunluk araliga cekilen %d"
          % (market, len(stamps), stamps[0], stamps[-1], on.any(axis=0).sum(),
             100 * (on & ~bars["complete"]).sum() / on.sum(), clipped))


def load(market):
    """The four-hour market with the previous day's daily context, the bar's
    close against yesterday's high, volume against the same half of earlier
    days, and which bars are complete."""
    daily_name, cost = MARKETS[market]
    E.UNIVERSES["4h_" + market] = ("panel_4h_%s.npz" % market, cost)
    E.UNIVERSES[daily_name] = ("panel_%s.npz" % daily_name, cost)
    m, d = E.Market("4h_" + market), E.Market(daily_name)
    p = P.load("panel_4h_%s.npz" % market)
    column = {label: j for j, label in enumerate(d.labels)}
    days = np.array([s[:10] for s in m.dates])
    before = np.searchsorted(np.array(d.dates), days) - 1
    if (np.array(d.dates)[before[before >= 0]] >= days[before >= 0]).any():
        raise SystemExit("%s: gunluk baglam ayni gunden" % market)
    ok, shape = before >= 0, m.member.shape
    extra = {k: np.full(shape, np.nan, dtype=np.float32)
             for k in ("d_ma_gap200", "d_z20", "d_rsi", "d_high_gap250", "d_prev_high_gap", "rvol_slot")}
    for j, label in enumerate(m.labels):
        if label in column:
            for k, src in (("d_ma_gap200", "ma_gap200"), ("d_z20", "z20"), ("d_rsi", "rsi"),
                           ("d_high_gap250", "high_gap250")):
                extra[k][ok, j] = d.parts[src][before[ok], column[label]]
    starts = np.concatenate([[0], np.flatnonzero(days[1:] != days[:-1]) + 1])
    day_of = np.repeat(np.arange(len(starts)), np.diff(np.concatenate([starts, [len(days)]])))
    highest = np.fmax.reduceat(m.bars["high"], starts, axis=0)
    with np.errstate(all="ignore"):
        extra["d_prev_high_gap"][day_of > 0] = m.bars["close"][day_of > 0] / highest[day_of[day_of > 0] - 1] - 1
    volume = p["volume"].astype(np.float64)
    half = np.arange(len(days)) - starts[day_of]
    for s in (0, 1):
        rows = np.flatnonzero(half == s)
        v = np.where(volume[rows] > 0, volume[rows], np.nan)
        total = np.cumsum(np.where(np.isfinite(v), v, 0.0), axis=0)
        holes = np.cumsum(~np.isfinite(v), axis=0)
        mean = np.full(v.shape, np.nan)
        mean[10:] = (total[9:-1] - np.concatenate([np.zeros((1, v.shape[1])), total[:-11]])) / 10
        gaps = holes[9:-1] - np.concatenate([np.zeros((1, v.shape[1])), holes[:-11]])
        mean[10:][gaps > 0] = np.nan
        with np.errstate(all="ignore"):
            extra["rvol_slot"][rows] = v / mean
    extra["sample"] = np.ones(shape, dtype=np.float32)      # hourly.CONTEXT's "none" names it
    m.env.update(extra)
    m.complete = p["complete"] & m.member
    return m


# ---------------------------------------------------------------------- table

def table(m, first, last):
    """Every tradable instrument-bar of a period traded on its own under each
    of the 24 exits: R (dense, missing where there is no trade) and the
    stop's distance as a share of price by stop width."""
    h, low = m.bars["high"], m.bars["low"]
    flat = np.zeros(m.member.shape, dtype=bool)
    flat[:-1] = h[1:] == low[1:]
    base = m.complete & ~flat
    r_of, risk_of = [None] * len(POLICIES), {}
    for hold in HOLDS:
        p = T.prepare(m, {"entry": base, "exit": None, "max_days": hold}, first, last)
        o, hh, ll, c, atr, lows = p["bars"]
        tt, jj = p["sig_t"], p["sig_j"]
        price = o[tt + 1, jj]
        for q, (stop, target, trail, held) in enumerate(POLICIES):
            if held != hold:
                continue
            cfg = T.policy({"stop": {"initial": ["atr", stop], "trail": list(trail), "target_r": target,
                                     "rule_exit": False}})
            each = T._each(o, hh, ll, c, atr, lows, p["leave"], p["dist"], jj, tt, p["ends"], p["hold"], cfg)
            with np.errstate(all="ignore"):
                risk = (price - each[:, 1]) / price
                r = (each[:, 0] - 2 * m.cost) / risk
            ok = np.isfinite(r) & (risk >= T.MIN_RISK)
            dense = np.full(m.member.shape, np.nan, dtype=np.float32)
            dense[tt[ok], jj[ok]] = r[ok]
            r_of[q] = dense
            if stop not in risk_of:
                wide = np.full(m.member.shape, np.nan, dtype=np.float32)
                wide[tt[ok], jj[ok]] = risk[ok]
                risk_of[stop] = wide
    return r_of, risk_of


def signals(m):
    out = {}
    for name, formula in TRIGGER.items():
        f = T.flags(m, formula) & m.complete
        first = f.copy()
        first[1:] &= ~f[:-1]
        out[name] = first
    return out, {name: T.flags(m, formula) & m.complete for name, formula in H.CONTEXT.items()}


def _mean(x):
    x = x[np.isfinite(x)]
    return (float(x.mean()), len(x)) if len(x) else (np.nan, 0)


def read(m, r_of, risk_of, sig, ctx, minimum, draws_grid, draws_primary, only=None, seed=0):
    """Every cell's R, and the same for `draws` placebos. `only` limits the
    work to some (context, method, policy) cells."""
    cells = [(c, g, q) for c in ctx for g in sig for q in range(len(POLICIES))
             if only is None or (c, g, q) in only]
    where = {cell: i for i, cell in enumerate(cells)}
    rule = np.full(len(cells), np.nan)
    count = np.zeros(len(cells), dtype=int)
    exact = {}
    for c, g in itertools.product(ctx, sig):
        mine = sig[g] & ctx[c]
        tt, jj = np.nonzero(mine)
        for q in range(len(POLICIES)):
            if (c, g, q) in where:
                rule[where[(c, g, q)]], count[where[(c, g, q)]] = _mean(r_of[q][tt, jj])
        if (c, g, PRIMARY) in where:
            # By entry bar, against the exact mean of the bar's context-passers.
            x, pool = np.where(mine, r_of[PRIMARY], np.nan), np.where(ctx[c], r_of[PRIMARY], np.nan)
            with np.errstate(all="ignore"):
                gap = np.nanmean(x, axis=1) - np.nanmean(pool, axis=1)
            exact[(c, g)] = float(np.nanmean(gap)) if np.isfinite(gap).any() else np.nan
    rng = np.random.default_rng(seed)
    null = np.full((draws_primary, len(cells)), np.nan)
    for d in range(draws_primary):
        for g in sig:
            u = rng.random(m.member.shape)
            for c in ctx:
                if d >= draws_grid and (c, g, PRIMARY) not in where:
                    continue
                todo = [q for q in range(len(POLICIES)) if (c, g, q) in where and (d < draws_grid or q == PRIMARY)]
                if not todo:
                    continue
                n = (sig[g] & ctx[c]).sum(axis=1)
                key = np.where(ctx[c], u, 2.0)
                rank = key.argsort(axis=1, kind="stable").argsort(axis=1, kind="stable")
                tt, jj = np.nonzero((rank < n[:, None]) & (key < 2.0))
                for q in todo:
                    null[d, where[(c, g, q)]] = _mean(r_of[q][tt, jj])[0]
    out = {}
    for cell, i in where.items():
        c, g, q = cell
        draws = null[:, i][np.isfinite(null[:, i])]
        if count[i] < minimum or len(draws) < 20:
            continue
        stop = POLICIES[q][0]
        tt, jj = np.nonzero(sig[g] & ctx[c])
        with np.errstate(all="ignore"):
            cost = float(np.nanmean(2 * m.cost / risk_of[stop][tt, jj]))
            width = float(np.nanmean(risk_of[stop][tt, jj]))
        r = r_of[q][tt, jj]
        r = r[np.isfinite(r)]
        out[cell] = {"trades": int(count[i]), "r": float(rule[i]), "placebo": float(draws.mean()),
                     "d": float(rule[i] - draws.mean()), "spread": float(draws.std(ddof=1)),
                     "z": float((rule[i] - draws.mean()) / draws.std(ddof=1)),
                     "p": float((np.sum(draws >= rule[i]) + 1) / (len(draws) + 1)),
                     "cost_r": cost, "risk": width, "win_rate": float((r > 0).mean()),
                     "d_by_bar": exact.get((c, g)) if q == PRIMARY else None, "draws": len(draws)}
    return out, null, where


def family(cells, null, where, keys, draws):
    """The best z among `keys` and the share of draws whose own best z, each
    scored against the other draws, reaches it."""
    keys = [k for k in keys if k in cells]
    if not keys:
        return None
    cols = np.array([where[k] for k in keys])
    x = null[:draws][:, cols]
    n = np.isfinite(x).sum(axis=0)
    total, squares = np.nansum(x, axis=0), np.nansum(x * x, axis=0)
    with np.errstate(all="ignore"):
        mean = (total - x) / (n - 1)
        var = (squares - x * x - (n - 1) * mean * mean) / (n - 2)
        z = (x - mean) / np.sqrt(var)
    best_of_draw = np.nanmax(z, axis=1)
    by_chance = np.nanmax(x - np.nanmean(x, axis=0), axis=1)
    best = max(keys, key=lambda k: cells[k]["z"])
    return {"best": best, "z": cells[best]["z"],
            "p": float((np.sum(best_of_draw >= cells[best]["z"]) + 1) / (len(best_of_draw) + 1)),
            "best_d_by_chance": float(np.nanmedian(by_chance)),
            "best_d_by_chance_95": float(np.nanpercentile(by_chance, 95))}


def label(cell):
    c, g, q = cell
    stop, target, trail, hold = POLICIES[q]
    return "%s | %s | stop %.1f ATR | %s | %s | %d bar" % (
        c, NAMES[g], stop, "hedef %dR" % target if target else "hedef yok",
        "iz suren 3 ATR" if trail[0] != "none" else "iz suren yok", hold)


def study(market):
    m = load(market)
    sig, ctx = signals(m)
    lines = []
    r_a, risk_a = table(m, m.dates[WARM], A_LAST)
    cells, null, where = read(m, r_a, risk_a, sig, ctx, MIN_A, DRAWS_GRID, DRAWS_PRIMARY)
    primaries = [("none", g, PRIMARY) for g in sig]
    fam7 = family(cells, null, where, primaries, DRAWS_PRIMARY)
    fam840 = family(cells, null, where, list(cells), DRAWS_GRID)
    all_d = np.array([v["d"] for v in cells.values()])
    all_r = np.array([v["r"] for v in cells.values()])
    out = {"bars": len(m.dates), "instruments": int(m.member.any(axis=0).sum()), "cost": m.cost,
           "cells": len(cells), "median_r": float(np.median(all_r)), "median_d": float(np.median(all_d)),
           "primaries": {g: cells.get(("none", g, PRIMARY)) for g in sig},
           "family7": {**fam7, "best": list(fam7["best"])} if fam7 else None,
           "family840": {**fam840, "best": list(fam840["best"]), "label": label(fam840["best"])} if fam840 else None}
    lines.append("%s: %d dort saatlik bar, %d enstruman, tarafi %%%.2f; A donemi %s .. 2026-03-31"
                 % (market, out["bars"], out["instruments"], 100 * m.cost, m.dates[WARM][:10]))
    lines.append("  yedi ana yontem (baglam yok, stop 2,5 ATR, hedef yok, 10 bar):")
    lines.append("    %-24s %6s %8s %9s %9s %10s %6s %6s %8s %9s %9s"
                 % ("yontem", "islem", "R/islem", "rastgele", "fark D", "D (bar ag.)", "z", "p", "kazanan", "stop %", "masraf R"))
    for g in sig:
        v = out["primaries"][g]
        if v is None:
            lines.append("    %-24s  A doneminde %d islemden az" % (NAMES[g], MIN_A))
            continue
        lines.append("    %-24s %6d %+8.3f %+9.3f %+9.3f %+10.3f %+6.1f %6.3f %7.0f%% %8.1f%% %9.3f"
                     % (NAMES[g], v["trades"], v["r"], v["placebo"], v["d"], v["d_by_bar"], v["z"], v["p"],
                        100 * v["win_rate"], 100 * v["risk"], v["cost_r"]))
    if fam7:
        lines.append("    yedisinin en iyisi: %s, z %+.1f, aile p %.3f" % (NAMES[fam7["best"][1]], fam7["z"], fam7["p"]))
    lines.append("  840'lik izgara: okunabilen %d hucre; medyan R %+.3f, medyan D %+.3f"
                 % (len(cells), out["median_r"], out["median_d"]))
    top = sorted(cells, key=lambda k: -cells[k]["z"])[:5]
    out["top"] = [{"label": label(k), **cells[k]} for k in top]
    for k in top:
        v = cells[k]
        lines.append("    %-92s %5d islem  R %+.3f  D %+.3f  z %+.1f  masraf %.3fR"
                     % (label(k), v["trades"], v["r"], v["d"], v["z"], v["cost_r"]))
    if fam840:
        lines.append("    en iyi hucrenin aile p'si %.3f; sansla 840'in en iyisi D medyan %+.3f, %%95 %+.3f; "
                     "gercek en iyi D %+.3f"
                     % (fam840["p"], fam840["best_d_by_chance"], fam840["best_d_by_chance_95"], float(all_d.max())))
    carried = []
    if fam7:
        best = max(primaries, key=lambda k: cells[k]["d_by_bar"] if k in cells and cells[k]["d_by_bar"] is not None else -9)
        if best in cells and cells[best]["d_by_bar"] >= 0.10 and fam7["p"] <= 0.02:
            carried.append(("ana yontem", best, cells[best]["d_by_bar"]))
    if fam840 and fam840["p"] <= 0.02 and cells[fam840["best"]]["d"] >= cells[fam840["best"]]["cost_r"] + 0.05:
        carried.append(("izgara hucresi", fam840["best"], cells[fam840["best"]]["d"]))
    out["gate"] = [{"kind": kind, "label": label(k), "d_a": d} for kind, k, d in carried]
    if not carried:
        lines.append("  kapi: acilmadi; 2026-03-31 sonrasi okunmadi. Bu piyasada dort saatlik sistem yok.")
        out["killed"] = True
        return out, lines
    r_b, risk_b = table(m, B_FIRST, m.dates[-1])
    want = {k for _, k, _ in carried}
    cells_b, _, _ = read(m, r_b, risk_b, sig, ctx, MIN_B, DRAWS_PRIMARY, DRAWS_PRIMARY,
                         only={k for k in want} | {(k[0], k[1], PRIMARY) for k in want}, seed=1)
    out["b"], passed = [], False
    for kind, k, d_a in carried:
        v = cells_b.get(k)
        if v is None:
            lines.append("  B (%s): %s: %d islemden az, okunamaz" % (kind, label(k), MIN_B))
            continue
        d_b = v["d_by_bar"] if kind == "ana yontem" else v["d"]
        ok = d_b >= 0.10 and d_b >= 0.5 * d_a and v["p"] <= 0.05
        passed |= ok
        out["b"].append({"kind": kind, "label": label(k), "d_b": d_b, **v, "passed": bool(ok)})
        lines.append("  B (%s): %s: %d islem, R %+.3f, D %+.3f (A'da %+.3f), p %.3f: %s"
                     % (kind, label(k), v["trades"], v["r"], d_b, d_a, v["p"], "gecti" if ok else "kaldi"))
    out["killed"] = not passed
    lines.append("  sonuc: %s" % ("B'yi gecti; para olcutu icin hesap kurulmali" if passed
                                 else "elendi; bu piyasada dort saatlik sistem yok"))
    return out, lines


def main(argv):
    if len(argv) > 1 and argv[1] == "build":
        for market in MARKETS:
            build(market)
        return
    with ProcessPoolExecutor(max_workers=3) as pool:
        done = list(pool.map(study, MARKETS))
    saved = {}
    for market, (out, lines) in zip(MARKETS, done):
        saved[market] = out
        print("\n".join(lines))
    with open(OUT + ".tmp", "w") as fh:
        json.dump(saved, fh, indent=1)
        fh.write("\n")
    os.replace(OUT + ".tmp", OUT)


if __name__ == "__main__":
    main(sys.argv)
