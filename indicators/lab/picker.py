"""A model that chooses among the long-hold rule's candidates (plan.md, Phase 46).

Every member-day on which `breadth.RULE` would enter is traded on its own.
Each is described by 56 indicator values, ranked among the day's
candidates. A ridge and 200 small boosted trees are fitted, on purged
earlier years, to how much better a candidate's trade did than the day's
other candidates of the same range third; the top tenth by their combined
score is taken. The stop, the exit and the time limit are the rule's and
sit inside the label.

    picker.py           # the one read: models for 2017 to 2026, the placebos, the accounts
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import breadth as W           # noqa: E402
import capital as C           # noqa: E402
import combine as CB          # noqa: E402
import consistent as K        # noqa: E402
import engine as E            # noqa: E402
import shortside as SS        # noqa: E402
import trades as T            # noqa: E402

OUT = os.path.join(E.P.OUT, "picker.json")
FIRST_FIT, FIRST_READ = "2006-01-01", "2017-01-01"
YEARS = [str(y) for y in range(2017, 2027)]
EVERY, PURGE, MIN_DAY = 5, 501, 30
PENALTY, ROUNDS, DEPTH, LEAF, SHRINK = 1000.0, 200, 2, 0.02, 0.05
TOP, THIRD = 0.1, 1 / 3
START, RISK, SEEDS = 10000.0, 100.0, 200
NEW = ["fit_r2_250", "fit_slope_250", "fit_r2_60", "fit_resid_250", "since_high", "since_low", "since_cross",
       "beta_250", "resid_sd_250", "corr_60", "downside_60", "max_ret_20", "min_ret_20", "skew_60",
       "amihud_60", "volume_sd_60", "parkinson_20", "night_less_day_60", "pv_corr_20", "pv_corr_60"]


# ------------------------------------------------------------------ features

def roll(x, n):
    """The mean of the last n rows; missing where any of them is."""
    bad = ~np.isfinite(x)
    total = np.cumsum(np.where(bad, 0.0, x), axis=0, dtype=np.float64)
    holes = np.cumsum(bad, axis=0)
    zero = np.zeros((1,) + x.shape[1:])
    out = np.full(x.shape, np.nan)
    out[n - 1:] = (total[n - 1:] - np.concatenate([zero, total[:-n]])) / n
    out[n - 1:][(holes[n - 1:] - np.concatenate([zero, holes[:-n]])) > 0] = np.nan
    return out


def correlation(a, b, n):
    a = np.where(np.isfinite(b), a, np.nan)
    b = np.where(np.isfinite(a), b, np.nan)
    ma, mb = roll(a, n), roll(b, n)
    cov = roll(a * b, n) - ma * mb
    va, vb = roll(a * a, n) - ma * ma, roll(b * b, n) - mb * mb
    with np.errstate(all="ignore"):
        return cov / np.sqrt(va * vb), cov, va, vb


def fit(y, n):
    """Log close regressed on time over n sessions: R-squared, slope a
    session, and the last point's residual over the residuals' deviation."""
    when = np.arange(len(y), dtype=np.float64)[:, None]
    y = y - np.nanmean(y, axis=0)
    mean = roll(y, n)
    start = when - (n - 1)
    cov = (roll(when * y, n) - start * mean) - (n - 1) / 2 * mean
    var_x, var_y = (n * n - 1) / 12, roll(y * y, n) - mean * mean
    with np.errstate(all="ignore"):
        slope = cov / var_x
        r2 = cov * cov / (var_x * var_y)
        left = np.sqrt(np.maximum(var_y * (1 - r2), 1e-12))
        resid = (y - (mean + slope * (n - 1) / 2)) / left
    return r2, slope, resid


def since(x, n, high=True):
    """Sessions since the highest (lowest) value of the last n."""
    y = np.where(np.isfinite(x), x, -np.inf if high else np.inf)
    out = np.full(x.shape, np.nan, dtype=np.float32)
    window = np.lib.stride_tricks.sliding_window_view(y, n, axis=0)
    for a in range(0, x.shape[1], 64):
        block = window[:, a:a + 64, :]
        out[n - 1:, a:a + 64] = n - 1 - (block.argmax(-1) if high else block.argmin(-1))
    out[~np.isfinite(x)] = np.nan
    return out


def extreme(x, n, high=True):
    y = np.where(np.isfinite(x), x, -np.inf if high else np.inf)
    out = np.full(x.shape, np.nan)
    window = np.lib.stride_tricks.sliding_window_view(y, n, axis=0)
    out[n - 1:] = window.max(-1) if high else window.min(-1)
    out[~np.isfinite(roll(x, n))] = np.nan
    return out


def new_features(m):
    """The twenty components the lab did not have, each known at the close."""
    o, h, low, c = (m.bars[k].astype(np.float64) for k in ("open", "high", "low", "close"))
    v = E.P.load(E.UNIVERSES[m.universe][0])["volume"].astype(np.float64)
    if v.shape != c.shape:
        raise SystemExit("hacim paneli fiyat paneliyle ayni boyutta degil")
    with np.errstate(all="ignore"):
        ret = np.full(c.shape, np.nan)
        ret[1:] = c[1:] / c[:-1] - 1
        logc = np.log(c)
        logv = np.where(v > 0, np.log(v), np.nan)
        night, day = np.full(c.shape, np.nan), np.log(c / o)
        night[1:] = np.log(o[1:] / c[:-1])
        dv = np.full(c.shape, np.nan)
        dv[1:] = logv[1:] - logv[:-1]
        market = np.broadcast_to(C.members_daily(m)[:, None], c.shape)
        out = {}
        out["fit_r2_250"], out["fit_slope_250"], out["fit_resid_250"] = fit(logc, 250)
        out["fit_r2_60"] = fit(logc, 60)[0]
        out["since_high"], out["since_low"] = since(c, 250), since(c, 250, high=False)
        run = np.zeros(c.shape, dtype=np.float32)
        over = m.parts["ma_cross"] > 0
        for t in range(1, len(c)):
            run[t] = np.where(over[t], np.minimum(run[t - 1] + 1, 500), 0)
        out["since_cross"] = np.where(np.isfinite(m.parts["ma_cross"]), run, np.nan)
        _, cov, var_i, var_m = correlation(ret, market, 250)
        beta = cov / var_m
        out["beta_250"] = beta
        out["resid_sd_250"] = np.sqrt(np.maximum(var_i - beta * beta * var_m, 0))
        out["corr_60"] = correlation(ret, market, 60)[0]
        out["downside_60"] = np.sqrt(roll(np.minimum(ret, 0) ** 2, 60))
        out["max_ret_20"], out["min_ret_20"] = extreme(ret, 20), extreme(ret, 20, high=False)
        m1, m2, m3 = roll(ret, 60), roll(ret ** 2, 60), roll(ret ** 3, 60)
        out["skew_60"] = (m3 - 3 * m1 * m2 + 2 * m1 ** 3) / np.maximum(m2 - m1 * m1, 1e-12) ** 1.5
        out["amihud_60"] = roll(np.where(v > 0, np.abs(ret) / (c * v), np.nan), 60)
        out["volume_sd_60"] = np.sqrt(np.maximum(roll(logv ** 2, 60) - roll(logv, 60) ** 2, 0))
        out["parkinson_20"] = np.sqrt(roll(np.log(h / low) ** 2, 20) / (4 * np.log(2))) / m.parts["vol20"]
        out["night_less_day_60"] = roll(night - day, 60) * 60
        out["pv_corr_20"], out["pv_corr_60"] = correlation(ret, dv, 20)[0], correlation(ret, dv, 60)[0]
    for name, x in out.items():
        x[~np.isfinite(x)] = np.nan
    return out


# ----------------------------------------------------------------- candidates

def ranks(x):
    """Each value's place among the finite ones, -0.5 to 0.5; missing as 0."""
    out = np.zeros(len(x))
    ok = np.isfinite(x)
    n = int(ok.sum())
    if n > 1:
        out[ok] = (np.argsort(np.argsort(x[ok], kind="stable"), kind="stable") + 0.5) / n - 0.5
    return out


def candidates(m):
    """Every candidate-day of the rule traded on its own: where, what its
    trade did, its features as ranks within the day, and its label."""
    dates = np.array(m.dates)
    step = np.zeros(len(dates), dtype=bool)
    step[::EVERY] = True
    cand = T.flags(m, W.RULE["entry"]) & m.member
    entry = cand & ((step & (dates >= FIRST_FIT)) | (dates >= FIRST_READ))[:, None]
    p = T.prepare(m, {**W.RULE, "entry": entry}, FIRST_FIT, m.dates[-1])
    o, h, low, c, atr, lows = p["bars"]
    each = T._each(o, h, low, c, atr, lows, p["leave"], p["dist"], p["sig_j"], p["sig_t"], p["ends"],
                   p["hold"], T.policy(W.RULE))
    tt, jj = p["sig_t"], p["sig_j"]
    price = o[tt + 1, jj]
    with np.errstate(all="ignore"):
        risk = (price - each[:, 1]) / price
        net = each[:, 0] - 2 * m.cost
        r = net / risk
    ok = np.isfinite(r) & (risk >= T.MIN_RISK)
    count = np.bincount(tt[ok], minlength=len(dates))
    ok &= count[tt] >= MIN_DAY
    tt, jj, each, price, risk, net, r = (x[ok] for x in (tt, jj, each, price, risk, net, r))
    out_day = each[:, 3].astype(int)
    index = T.members_index(m)
    over = net - (index[out_day] / index[tt] - 1)
    parts = {**{k: m.parts[k] for k in CB.COMPONENTS}, **new_features(m)}
    names = list(CB.COMPONENTS) + NEW
    raw = np.column_stack([parts[k][tt, jj] for k in names]).astype(np.float64)
    z, cell, label, label_r = np.zeros(raw.shape), np.zeros(len(tt), dtype=int), np.zeros(len(tt)), np.zeros(len(tt))
    calm = names.index("range14")
    order = np.argsort(tt, kind="stable")
    cuts = np.flatnonzero(np.diff(tt[order])) + 1
    for rows in np.split(order, cuts):
        for k in range(raw.shape[1]):
            z[rows, k] = ranks(raw[rows, k])
        cell[rows] = np.minimum(((z[rows, calm] + 0.5) * 3).astype(int), 2)
        for q in range(3):
            a = rows[cell[rows] == q]
            if len(a):
                label[a], label_r[a] = over[a] - over[a].mean(), r[a] - r[a].mean()
    return {"t": tt, "j": jj, "price": price, "risk": risk, "net": net, "r": r, "over": over,
            "gross": each[:, 0], "stop": each[:, 1], "days": each[:, 2], "exit": out_day,
            "stopped": each[:, 4] == 1, "raw": raw[:, :len(CB.COMPONENTS)], "z": z, "cell": cell,
            "label": label, "label_r": label_r, "step": step[tt], "names": names}


# --------------------------------------------------------------------- models

def predict(node, x):
    out = np.empty(len(x))

    def walk(n, rows):
        if "feature" not in n:
            out[rows] = n["mean"]
            return
        left = x[rows, n["feature"]] <= n["cut"]
        walk(n["left"], rows[left])
        walk(n["right"], rows[~left])
    walk(node, np.arange(len(x)))
    return out


def one_year(job):
    """The models of one year: fitted on purged earlier rows, scored on the
    year's rows. Returns the scores of L, G, B and of the same L and G
    fitted to labels shuffled inside each signal day."""
    z_fit, y_fit, day_fit, raw_fit, z_read, raw_read = job
    lo, hi = np.percentile(y_fit, (1, 99))
    out = {}
    mixed = y_fit.copy()
    rng = np.random.default_rng(1)
    for d in np.unique(day_fit):
        a = np.flatnonzero(day_fit == d)
        mixed[a] = y_fit[a][rng.permutation(len(a))]
    for name, target in (("", np.clip(y_fit, lo, hi)), ("shuffled_", np.clip(mixed, lo, hi))):
        out[name + "L"] = z_read @ CB.ridge(z_fit, target, PENALTY)
        rng = np.random.default_rng(0)
        days = np.unique(day_fit)
        fitted, read = np.zeros(len(target)), np.zeros(len(z_read))
        left = target - target.mean()
        for _ in range(ROUNDS):
            rows = np.isin(day_fit, rng.choice(days, size=len(days) // 2, replace=False))
            tree = CB.grow(z_fit[rows], (left - fitted)[rows], DEPTH, max(int(LEAF * rows.sum()), 1))
            fitted += SHRINK * predict(tree, z_fit)
            read += SHRINK * predict(tree, z_read)
        out[name + "G"] = read
    median = np.nanmedian(raw_fit, axis=0)
    filled = np.where(np.isfinite(raw_fit), raw_fit, median)
    model = {"median": median, "mean": filled.mean(axis=0), "std": np.maximum(filled.std(axis=0), 1e-12)}
    out["B"] = CB.scale(raw_read, model) @ CB.ridge(CB.scale(raw_fit, model), np.clip(y_fit, lo, hi), PENALTY)
    return out


def scores(m, d):
    """Every candidate-day from 2017 scored by the models of its year."""
    dates = np.array(m.dates)
    year = np.array([x[:4] for x in dates])[d["t"]]
    jobs, rows_of = [], []
    for y in YEARS:
        first = int(np.flatnonzero(dates >= y + "-01-01")[0])
        fit_rows = np.flatnonzero(d["step"] & (d["t"] <= first - PURGE))
        if d["exit"][fit_rows].max() >= first:
            raise SystemExit("%s: bir egitim islemi yil baslamadan kapanmamis" % y)
        read_rows = np.flatnonzero(year == y)
        rows_of.append(read_rows)
        jobs.append((d["z"][fit_rows], d["label"][fit_rows], d["t"][fit_rows], d["raw"][fit_rows],
                     d["z"][read_rows], d["raw"][read_rows]))
    with ProcessPoolExecutor(max_workers=min(8, len(jobs))) as pool:
        done = list(pool.map(one_year, jobs))
    out = {k: np.full(len(d["t"]), np.nan) for k in done[0]}
    for rows, res in zip(rows_of, done):
        for k, v in res.items():
            out[k][rows] = v
    read = np.flatnonzero(np.isfinite(out["L"]))
    order = read[np.argsort(d["t"][read], kind="stable")]
    for name in ("", "shuffled_"):
        both = np.full(len(d["t"]), np.nan)
        for rows in np.split(order, np.flatnonzero(np.diff(d["t"][order])) + 1):
            both[rows] = (ranks(out[name + "L"][rows]) + ranks(out[name + "G"][rows])) / 2
        out[name + "model"] = both
    return out, year


# ----------------------------------------------------------------------- read

def picks(d, score, share=TOP, top=True):
    """The chosen rows of each day: the best (worst) `share` by score."""
    read = np.flatnonzero(np.isfinite(score))
    order = read[np.argsort(d["t"][read], kind="stable")]
    out = []
    for rows in np.split(order, np.flatnonzero(np.diff(d["t"][order])) + 1):
        k = int(np.ceil(len(rows) * share))
        ranked = rows[np.argsort(-score[rows] if top else score[rows], kind="stable")]
        out.append(ranked[:k])
    return out


def quarter(day):
    return "%sQ%d" % (day[:4], (int(day[5:7]) - 1) // 3 + 1)


def gap(m, d, chosen, last="2025"):
    """The picks less the matched pool, weighted by day: in result over
    the members, in R, with the t over entry quarters and the years."""
    days = [rows for rows in chosen if m.dates[d["t"][rows[0]] + 1][:4] <= last]
    when = np.array([m.dates[d["t"][rows[0]] + 1] for rows in days])
    over = np.array([d["label"][rows].mean() for rows in days])
    in_r = np.array([d["label_r"][rows].mean() for rows in days])
    plain = np.array([d["over"][rows].mean() for rows in days])
    quarters = np.array([quarter(x) for x in when])
    year = np.array([x[:4] for x in when])
    by_quarter = np.array([over[quarters == u].mean() for u in sorted(set(quarters))])
    by_year = {y: float(over[year == y].mean()) for y in sorted(set(year))}
    without = {y: float(over[year != y].mean()) for y in by_year}
    best = min(without, key=without.get)
    chosen_rows = np.concatenate(days)
    return {"over": float(over.mean()), "r": float(in_r.mean()), "days": len(days), "trades": len(chosen_rows),
            "plain_over": float(plain.mean()), "quarters": len(by_quarter),
            "t": E.newey_west(by_quarter, 2), "by_year": by_year,
            "years_positive": int(sum(v > 0 for v in by_year.values())),
            "best_year": best, "without_best_year": without[best],
            "picks": {"r": float(d["r"][chosen_rows].mean()), "win_rate": float((d["net"][chosen_rows] > 0).mean()),
                      "stopped": float(d["stopped"][chosen_rows].mean()),
                      "risk_of_price": float(d["risk"][chosen_rows].mean()),
                      "days": float(d["days"][chosen_rows].mean()), "net": float(d["net"][chosen_rows].mean())}}


def as_trades(m, d, rows):
    return [{"entry": m.dates[d["t"][i] + 1], "exit": m.dates[d["exit"][i]], "risk": float(d["risk"][i]),
             "column": int(d["j"][i]), "entry_price": float(d["price"][i]),
             "exit_price": float(d["price"][i] * (1 + d["gross"][i])),
             "reason": "stop" if d["stopped"][i] else "exit", "instrument": m.labels[d["j"][i]]} for i in rows]


def account(m, trades, seed):
    """One seed of an account of START, a name already held skipped, with
    the members at its own share invested on its own clock."""
    span, clock = (FIRST_READ, m.dates[-1]), {}
    rows, seen, made, worth, open_, equity, dates = C.funded(m, trades, span, START, seed=seed, clock=clock,
                                                              unique=True)
    first = next(i for i, x in enumerate(m.dates) if x >= FIRST_READ)
    bill, universe = C.bills(m.dates)[first:], C.members_daily(m)[first:]
    night, session = (x[first:] for x in SS.members_parts(m))
    card = C.funded_card(rows, seen, made, worth, open_, equity, dates, START, RISK, universe, bill)
    before = np.concatenate([[START], equity[:-1]])
    share = worth / before
    carry = np.where(share <= 1, (1 - share) * bill, -(share - 1) * (bill + C.SPREAD / 252))
    same = ((worth - clock["new"] - clock["gone"]) * universe + clock["new"] * session
            + clock["gone"] * night) / before + carry
    card["same"], card["held"] = C.curve(same, bill), C.curve(universe, bill)
    year = np.array([x[:4] for x in dates])
    daily = equity / before - 1
    card["years"] = {y: {"account": float(np.prod(1 + daily[year == y]) - 1),
                         "same": float(np.prod(1 + same[year == y]) - 1),
                         "held": float(np.prod(1 + universe[year == y]) - 1),
                         "dollars": float(equity[year == y][-1] - before[year == y][0])} for y in sorted(set(year))}
    return card


def summary(cards):
    med = lambda f: float(np.median([f(c) for c in cards]))
    return {"taken": med(lambda c: c["taken"]), "taken_a_month": med(lambda c: c["taken_a_month"]),
            "avg_r": med(lambda c: c["avg_r"]), "win_rate": med(lambda c: c["win_rate"]),
            "avg_win_r": med(lambda c: c["avg_win_r"]), "avg_loss_r": med(lambda c: c["avg_loss_r"]),
            "longest_losing_run": med(lambda c: c["longest_losing_run"]), "r_a_month": med(lambda c: c["r_a_month"]),
            "dollars_a_month": med(lambda c: c["dollars_a_month"]), "worst_month_r": med(lambda c: c["worst_month_r"]),
            "positions": med(lambda c: c["positions"]), "invested": med(lambda c: c["invested"]),
            "final": med(lambda c: c["final"]), "yearly": med(lambda c: c["account"]["yearly"]),
            "yearly_low": float(min(c["account"]["yearly"] for c in cards)),
            "yearly_high": float(max(c["account"]["yearly"] for c in cards)),
            "drawdown": med(lambda c: c["account"]["drawdown"]), "worst_year": med(lambda c: c["worst_year"]),
            "same": med(lambda c: c["same"]["yearly"]), "same_drawdown": med(lambda c: c["same"]["drawdown"]),
            "over_same": med(lambda c: c["account"]["yearly"] - c["same"]["yearly"]),
            "held": cards[0]["held"]["yearly"], "held_drawdown": cards[0]["held"]["drawdown"],
            "years": {y: {k: float(np.median([c["years"][y][k] for c in cards]))
                          for k in ("account", "same", "held", "dollars")} for y in cards[0]["years"]}}


def show(name, g):
    return ("  %-34s %+.2f%% (t %s, %d ceyrek), R olarak %+.3fR; %d yilin %d'i arti, en iyi yili (%s) cikinca %+.2f%% | "
            "secilenler: %+.2fR, kazanan %%%.0f, stop olan %%%.0f, stop fiyatin %%%.1f'i, %.0f gun"
            % (name, 100 * g["over"], "%.1f" % g["t"] if g["t"] is not None else "-", g["quarters"], g["r"],
               len(g["by_year"]), g["years_positive"], g["best_year"], 100 * g["without_best_year"],
               g["picks"]["r"], 100 * g["picks"]["win_rate"], 100 * g["picks"]["stopped"],
               100 * g["picks"]["risk_of_price"], g["picks"]["days"]))


def main():
    m = K.market("sp500")
    d = candidates(m)
    score, year = scores(m, d)
    read = np.isfinite(score["model"])
    in_span = read & (year <= "2025")
    out = {"through": m.dates[-1], "features": len(d["names"]),
           "fit_rows": int(d["step"].sum()), "read_rows": int(in_span.sum()),
           "pool": {"r": float(d["r"][in_span].mean()), "win_rate": float((d["net"][in_span] > 0).mean()),
                    "stopped": float(d["stopped"][in_span].mean()),
                    "risk_of_price": float(d["risk"][in_span].mean()), "days": float(d["days"][in_span].mean()),
                    "over": float(d["over"][in_span].mean()), "a_day": float(in_span.sum() / len(set(d["t"][in_span])))}}
    chosen = picks(d, score["model"])
    lines = {"shuffled": gap(m, d, picks(d, score["shuffled_model"])), "model": gap(m, d, chosen),
             "top_third": gap(m, d, picks(d, score["model"], THIRD)),
             "bottom_tenth": gap(m, d, picks(d, score["model"], TOP, top=False)),
             "L": gap(m, d, picks(d, score["L"])), "G": gap(m, d, picks(d, score["G"])),
             "B": gap(m, d, picks(d, score["B"])),
             "model_2026": gap(m, d, [r for r in chosen if m.dates[d["t"][r[0]] + 1][:4] == "2026"], last="2026")
             if any(m.dates[d["t"][r[0]] + 1][:4] == "2026" for r in chosen) else None}
    out["lines"] = lines
    s = lines["shuffled"]
    out["readable"] = bool(abs(s["over"]) <= 0.003 and (s["t"] is None or abs(s["t"]) < 2))
    p = out["pool"]
    print("S&P 500, %s'e kadar: %d ozellik; egitim satiri %d, okunan aday-gun %d (gunde %.0f)"
          % (m.dates[-1], out["features"], out["fit_rows"], out["read_rows"], p["a_day"]))
    print("  havuz (her aday, 2017-2025): %+.2fR, kazanan %%%.0f, stop olan %%%.0f, stop fiyatin %%%.1f'i, %.0f gun, "
          "uyelerin ustunde %+.2f%%" % (p["r"], 100 * p["win_rate"], 100 * p["stopped"], 100 * p["risk_of_price"],
                                       p["days"], 100 * p["over"]))
    print("  eslesmis havuza gore fark, gun agirlikli (islem basi, pozisyon degerinin yuzdesi):")
    print(show("karistirilmis etiket (kontrol)", s) + ("" if out["readable"] else "  <-- OKUNAMAZ"))
    for name, key in (("MODEL: ust onda bir", "model"), ("ust ucte bir", "top_third"),
                      ("alt onda bir (kacinma listesi)", "bottom_tenth"), ("yalniz dogrusal (L)", "L"),
                      ("yalniz agaclar (G)", "G"), ("mevcut tarz dogrusal, 36 olcu (B)", "B"),
                      ("model, 2026 (ayri)", "model_2026")):
        if lines[key]:
            print(show(name, lines[key]))
    g = lines["model"]
    print("  yila gore model: " + "  ".join("%s %+.2f%%" % (y[2:], 100 * v) for y, v in g["by_year"].items()))
    mine = as_trades(m, d, np.concatenate(chosen))
    cards = [account(m, mine, s) for s in range(SEEDS)]
    pool_by_day = {}
    for i in np.flatnonzero(read):
        pool_by_day.setdefault(int(d["t"][i]), []).append(i)
    others = []
    for s in range(SEEDS):
        rng = np.random.default_rng(1000 + s)
        rows = np.concatenate([rng.choice(pool_by_day[int(d["t"][r[0]])], size=len(r), replace=False) for r in chosen])
        others.append(account(m, as_trades(m, d, rows), s))
    acct, other = summary(cards), summary(others)
    paired = float(np.mean([a["account"]["yearly"] > b["account"]["yearly"] for a, b in zip(cards, others)]))
    out["account"], out["placebo_account"], out["seeds_over_placebo"] = acct, other, paired
    for name, a in (("HESAP, model", acct), ("HESAP, rastgele aday", other)):
        print("  %s: ayda %.1f islem, ayni anda %.1f pozisyon, hesabin %%%.0f'i yatirimda; islem basi %+.2fR, kazanan %%%.0f "
              "(%+.2f / %+.2f), ust uste kayip %.0f; ayda %+.2fR = %+.0f$"
              % (name, a["taken_a_month"], a["positions"], 100 * a["invested"], a["avg_r"], 100 * a["win_rate"],
                 a["avg_win_r"], a["avg_loss_r"], a["longest_losing_run"], a["r_a_month"], a["dollars_a_month"]))
        print("      yilda %+.1f%% (tohumlar %+.1f .. %+.1f), dusus %+.0f%%, en kotu yil %+.0f%%, son deger %.0f | "
              "ayni oranda uyeler %+.1f%%, dusus %+.0f%% (fark %+.2f puan) | uyeleri tutmak %+.1f%%, dusus %+.0f%%"
              % (100 * a["yearly"], 100 * a["yearly_low"], 100 * a["yearly_high"], 100 * a["drawdown"],
                 100 * a["worst_year"], a["final"], 100 * a["same"], 100 * a["same_drawdown"], 100 * a["over_same"],
                 100 * a["held"], 100 * a["held_drawdown"]))
    print("  model hesabi, ayni tohumlu rastgele hesabin ustunde: tohumlarin %%%.0f'i" % (100 * paired))
    print("  yil yil (hesap / ayni oranda / tutmak / dolar): " + "  ".join(
        "%s %+.1f/%+.1f/%+.1f/%+.0f" % (y[2:], 100 * v["account"], 100 * v["same"], 100 * v["held"], v["dollars"])
        for y, v in acct["years"].items()))
    out["killed"] = bool(not (out["readable"] and g["over"] >= 0.006 and g["t"] is not None and g["t"] >= 2.0
                              and g["years_positive"] >= 6 and g["without_best_year"] > 0 and g["r"] >= 0
                              and acct["over_same"] >= 0.01 and paired >= 0.8))
    out["replaces_holding"] = bool(not out["killed"] and acct["yearly"] >= 0.11 and acct["drawdown"] > -0.40)
    out["nonlinear_adds"] = float(g["over"] - lines["B"]["over"])
    print("  model eksi B: %+.2f%% (%s)" % (100 * out["nonlinear_adds"],
                                          "dogrusal olmayan kisim bir sey katmiyor" if out["nonlinear_adds"] < 0.002 else "katiyor"))
    print("  sonuc: %s" % ("elendi" if out["killed"] else "yazili olcutu gecti"))
    with open(OUT + ".tmp", "w") as fh:
        json.dump(out, fh, indent=1)
        fh.write("\n")
    os.replace(OUT + ".tmp", OUT)


if __name__ == "__main__":
    main()
