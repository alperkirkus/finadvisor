"""Blind practice: the owner trades a stretch of history without knowing
what or when it is (roadmap T4; plan.md Phase 48 reads the result).

A session is a random instrument of the S&P 500 or ETF panel at a random
day. The owner sees the bars before it, rescaled so that the last one
closes at 100, with no name and no dates, and steps forward one bar at a
time. He may open one trade, long or short, with a stop and an optional
target in R; it is bought or sold at the next open and closed by its stop,
its target, his own close (at the next open) or the end of the stretch.

Every fill is `trades._trade`'s, the lab's one fill model: the browser
sends decisions, never prices. A short is the long of the inverted series,
as `shorts.mirror` builds it (open 100/open, high 100/low, low 100/high,
close 100/close), for the one column. A trade is written to the journal
(mode practice) when it fills and closed there when it ends, with the
session's record, so a trade cannot be left out by walking away from it:
an unfinished one is run to its end by the same fill model.

Standard library and numpy here; TA-Lib for the ATR, numba through trades.
"""
import os
import sys
import threading
import time
import uuid

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
# The lab's modules are imported with its directory on the path only for the
# import: the API that loads this file has its own `shorts` and `signals`.
# The lab's own modules add the directory themselves, so the whole path is
# put back as it was.
_saved = list(sys.path)
sys.path.insert(0, _HERE)
try:
    import panel as P             # noqa: E402
    import trades as T            # noqa: E402
    import talib                  # noqa: E402
finally:
    sys.path[:] = _saved

UNIVERSES = (("sp500", "panel.npz", 0.8), ("etf", "panel_etf.npz", 0.2))
BEFORE, AFTER, WARM = 150, 250, 30       # bars shown before the start, bars that may follow, ATR warm-up
HOLD = 10 ** 6                           # no time limit inside the stretch
MAX_STEP = 20
REASON = {1: "stop", 2: "target", 3: "exit", 6: "time"}
_PANELS, _SESSIONS, _LOCK = {}, {}, threading.RLock()


def _panel(universe):
    if universe not in _PANELS:
        name = dict((u, n) for u, n, _ in UNIVERSES)[universe]
        p = P.load(name)
        _PANELS[universe] = {"dates": [str(d) for d in p["dates"]], "labels": [str(x) for x in p["labels"]],
                             **{k: p[k] for k in ("open", "high", "low", "close")}}
    return _PANELS[universe]


def _series(universe, label, first, last):
    """One instrument's bars from `first` to `last` (indices), as the
    two-dimensional arrays `_trade` reads, long and inverted."""
    p = _panel(universe)
    j = p["labels"].index(label)
    o, h, low, c = (np.ascontiguousarray(p[k][first:last + 1, j], dtype=np.float64) for k in ("open", "high", "low", "close"))
    if not (np.isfinite(o).all() and np.isfinite(c).all() and (low > 0).all() and (h >= low).all()):
        raise ValueError("bad bars")
    inv = {"open": 100 / o, "high": 100 / low, "low": 100 / h, "close": 100 / c}

    def pack(oo, hh, ll, cc):
        atr = talib.ATR(hh, ll, cc, 14)
        return tuple(np.ascontiguousarray(x[:, None]) for x in (oo, hh, ll, cc, atr))
    return {"long": pack(o, h, low, c), "short": pack(inv["open"], inv["high"], inv["low"], inv["close"]),
            "dates": p["dates"][first:last + 1], "close": c}


def _pick(rng):
    for _ in range(200):
        r = rng.random()
        universe = UNIVERSES[0][0] if r < UNIVERSES[0][2] else UNIVERSES[1][0]
        p = _panel(universe)
        j = int(rng.integers(len(p["labels"])))
        ok = np.isfinite(p["close"][:, j]) & np.isfinite(p["open"][:, j])
        need = WARM + BEFORE + AFTER
        runs = np.flatnonzero(ok)
        if len(runs) < need:
            continue
        first = int(rng.integers(runs[0], runs[-1] - need + 2))
        last = first + need - 1
        if not ok[first:last + 1].all():
            continue
        try:
            s = _series(universe, p["labels"][j], first, last)
        except ValueError:
            continue
        if not np.isfinite(s["long"][4][WARM:]).all():
            continue
        return universe, p["labels"][j], first, last, s
    raise RuntimeError("no usable stretch found")


def _trade_now(s, end, final):
    """The session's trade through bar `end`, by the lab's fill model."""
    t = s["trade"]
    o, h, low, c, atr = s["bars"][t["side"]]
    lows = np.zeros((len(T.LOWS),) + o.shape)
    dist = np.zeros(o.shape)
    dist[t["at"], 0] = t["dist"]
    leave = np.zeros(o.shape, dtype=np.int8)
    if t.get("exit_at") is not None:
        leave[t["exit_at"], 0] = 1
    cfg = T.policy({"stop": {"initial": ["expr", "owner"], **({"target_r": t["target_r"]} if t["target_r"] else {})}})
    day, price, reason, first, gross, stop, due, gapped, high, low_seen, sold = T._trade(
        o, h, low, c, atr, lows, leave, dist, 0, t["at"], end, HOLD, -1 if final else end, cfg)
    return int(day), float(price), int(reason), float(first), float(stop), bool(gapped)


def _actual(side, x):
    return x if side == "long" else 100.0 / x


def _view(s):
    """What the browser may know: rescaled bars up to the cursor, the trade
    in the same scale, and the name and dates only once the trade is over."""
    k = s["scale"]
    o, h, low, c, _ = s["bars"]["long"]
    lo = WARM
    bars = [[round(float(x) * k, 4) for x in (o[i, 0], h[i, 0], low[i, 0], c[i, 0])] for i in range(lo, s["cursor"] + 1)]
    atr = s["bars"]["long"][4][s["cursor"], 0] * k
    out = {"id": s["id"], "bars": bars, "start": WARM + BEFORE - lo, "cursor": s["cursor"] - lo,
           "left": s["last"] - s["cursor"], "atr": round(float(atr), 4), "trade": None, "reveal": None,
           "message": s.get("message")}
    t = s["trade"]
    if t is not None:
        view = {"side": t["side"], "at": t["at"] - lo, "target_r": t["target_r"], "state": t["state"],
                "typed_stop": round(t["typed_stop"] * k, 4), "closing": t.get("exit_at") is not None}
        if t["state"] in ("open", "closed"):
            entry, first = t["entry"], t["first"]
            risk = abs(entry - first)
            last = float(c[s["cursor"], 0]) if t["state"] == "open" else t["exit"]
            move = (last - entry) if t["side"] == "long" else (entry - last)
            view.update({"entry": round(entry * k, 4), "first": round(first * k, 4),
                         "stop": round(t["stop_now"] * k, 4), "entry_bar": t["at"] + 1 - lo,
                         "r_now": round(move / risk, 3) if risk > 0 else None,
                         "floor": bool(abs(first - t["typed_stop"]) > 1e-9 * entry)})
            if t["target_r"]:
                view["target"] = round((entry + (1 if t["side"] == "long" else -1) * t["target_r"] * risk) * k, 4)
        if t["state"] == "closed":
            view.update({"exit": round(t["exit"] * k, 4), "exit_bar": t["exit_bar"] - lo, "reason": t["reason"],
                         "r": t["r"], "journal": t["journal"]})
            out["reveal"] = {"instrument": s["label"], "universe": s["universe"],
                             "first_shown": s["dates"][lo], "decided": s["dates"][t["at"]],
                             "entry": s["dates"][t["at"] + 1], "exit": s["dates"][t["exit_bar"]],
                             "entry_price": round(t["entry"], 4), "exit_price": round(t["exit"], 4),
                             "stop": round(t["first"], 4)}
        out["trade"] = view
    return out


def _record(s, journal):
    """The trade into the journal: opened when it fills, closed when it ends.
    The units are those of a 100-dollar R; R itself does not depend on them."""
    t = s["trade"]
    risk = abs(t["entry"] - t["first"])
    units = max(1.0, float(np.floor(100.0 / risk)))
    state = {"session": s["id"], "universe": s["universe"], "first": s["first"], "last": s["last"],
             "at": t["at"], "dist": t["dist"], "target_r": t["target_r"], "side": t["side"],
             "typed_stop": t["typed_stop"], "first_shown": s["dates"][WARM], "decided": s["dates"][t["at"]],
             "blind": True, "fill": "trades._trade"}
    t["journal"] = journal.open_trade({
        "mode": "practice", "cls": s["universe"], "instrument": s["label"], "side": t["side"],
        "entry_price": t["entry"], "stop": t["first"], "units": units, "entry_at": s["dates"][t["at"] + 1],
        "setup": t.get("setup") or "", "note": "kor alistirma", "override": True, "practice": state})


def _finish(s, journal):
    t = s["trade"]
    journal.close_trade(t["journal"], {"exit_price": t["exit"], "exit_at": s["dates"][t["exit_bar"]],
                                       "reason": "manual" if t["reason"] == "exit" else t["reason"]})
    rows = [x for x in journal.trades("practice") if x["id"] == t["journal"]]
    t["r"] = rows[0]["r"] if rows else None


def _advance(s, journal):
    """Moves the trade to what the fill model says at the cursor."""
    t = s["trade"]
    if t is None or t["state"] == "closed" or s["cursor"] <= t["at"]:
        return
    final = s["cursor"] >= s["last"]
    day, price, reason, first, stop, gapped = _trade_now(s, s["cursor"], final)
    side = t["side"]
    if reason == 0:
        s["trade"] = None
        s["message"] = "Giriş olmadı: açılış stopun ötesindeydi ya da stop fiyata %0,1'den yakındı."
        return
    if t["state"] == "pending":
        t.update({"state": "open", "entry": _actual(side, float(s["bars"][side][0][t["at"] + 1, 0])),
                  "first": _actual(side, first)})
        _record(s, journal)
    t["stop_now"] = _actual(side, stop)
    if reason in REASON:
        t.update({"state": "closed", "exit": _actual(side, price), "exit_bar": day, "reason": REASON[reason],
                  "gapped": gapped})
        _finish(s, journal)


def new(journal, seed=None):
    """A fresh session; any session left with a trade in it is run to its end."""
    with _LOCK:
        for old in list(_SESSIONS.values()):
            abandon(old, journal)
        rng = np.random.default_rng(seed)
        universe, label, first, last, bars = _pick(rng)
        s = {"id": uuid.uuid4().hex[:10], "universe": universe, "label": label, "first": first, "last": AFTER + BEFORE + WARM - 1,
             "bars": {"long": bars["long"], "short": bars["short"]}, "dates": bars["dates"],
             "cursor": WARM + BEFORE - 1, "trade": None, "created": time.time()}
        s["scale"] = 100.0 / float(bars["close"][s["cursor"]])
        _SESSIONS[s["id"]] = s
        return _view(s)


def _session(sid):
    s = _SESSIONS.get(sid)
    if s is None:
        raise KeyError(sid)
    return s


def step(sid, journal, n=1):
    with _LOCK:
        s = _session(sid)
        s["message"] = None
        n = max(1, min(int(n), MAX_STEP))
        for _ in range(n):
            if s["cursor"] >= s["last"]:
                break
            s["cursor"] += 1
            _advance(s, journal)
            t = s["trade"]
            if t is not None and t["state"] == "closed":
                break
        if s["cursor"] >= s["last"] and s["trade"] is None:
            s["message"] = "Bu bölüm bitti."
        return _view(s)


def order(sid, journal, payload):
    """Opens a trade at the cursor's close: filled at the next open."""
    with _LOCK:
        s = _session(sid)
        s["message"] = None
        if s["trade"] is not None:
            raise ValueError("bu bolumde zaten bir islem var")
        if s["cursor"] >= s["last"]:
            raise ValueError("bolum bitti")
        side = (payload or {}).get("side")
        if side not in ("long", "short"):
            raise ValueError("yon long ya da short olmali")
        try:
            typed = float((payload or {}).get("stop")) / s["scale"]
        except (TypeError, ValueError):
            raise ValueError("stop sayi degil")
        target = (payload or {}).get("target_r")
        target = None if target in (None, "", 0) else float(target)
        if target is not None and not (np.isfinite(target) and 0 < target <= 20):
            raise ValueError("hedef 0 ile 20R arasinda olmali")
        if not (np.isfinite(typed) and typed > 0):
            raise ValueError("stop gecersiz")
        close = float(s["bars"]["long"][3][s["cursor"], 0])
        if (side == "long" and not typed < close) or (side == "short" and not typed > close):
            raise ValueError("stop son kapanisin %s olmali" % ("altinda" if side == "long" else "ustunde"))
        mirrored_close, mirrored_stop = _actual(side, close), _actual(side, typed)
        s["trade"] = {"side": side, "at": s["cursor"], "dist": (mirrored_close - mirrored_stop) / mirrored_close,
                      "target_r": target, "typed_stop": typed, "state": "pending",
                      "setup": str((payload or {}).get("setup") or "")[:40]}
        return _view(s)


def close(sid, journal):
    """The owner's own exit: sold or bought back at the next open."""
    with _LOCK:
        s = _session(sid)
        t = s["trade"]
        if t is None or t["state"] == "closed":
            raise ValueError("kapatilacak islem yok")
        if t["state"] == "pending":
            s["trade"] = None
            s["message"] = "Emir iptal edildi; işlem açılmadan."
            return _view(s)
        t["exit_at"] = s["cursor"]
        return _view(s)


def abandon(s, journal):
    """A session left behind: a filled or pending trade is run to its end
    by the same fill model, with no exit of the owner's after he left."""
    t = s["trade"]
    if t is not None and t["state"] != "closed":
        s["cursor"] = max(s["cursor"], t["at"] + 1)
        while t is s["trade"] and t["state"] != "closed" and s["cursor"] < s["last"]:
            s["cursor"] += 1
            _advance(s, journal)
        if s["trade"] is t and t["state"] != "closed":
            _advance(s, journal)
    _SESSIONS.pop(s["id"], None)


def orphans(journal):
    """Practice trades left open in the journal by a session the API no
    longer holds (a restart): run to their end and closed."""
    with _LOCK:
        live = {s["id"] for s in _SESSIONS.values()}
        done = 0
        for row in journal.trades("practice"):
            info = row.get("practice") or {}
            if not row["open"] or info.get("session") in live:
                continue
            bars = _series(info["universe"], row["instrument"], info["first"], info["first"] + info["last"])
            s = {"id": info["session"], "universe": info["universe"], "label": row["instrument"],
                 "first": info["first"], "last": info["last"], "dates": bars["dates"],
                 "bars": {"long": bars["long"], "short": bars["short"]}, "cursor": info["last"],
                 "trade": {"side": info["side"], "at": info["at"], "dist": info["dist"], "target_r": info["target_r"],
                           "typed_stop": info["typed_stop"], "state": "open", "journal": row["id"],
                           "entry": row["entry_price"], "first": row["stop"]}}
            day, price, reason, first, stop, gapped = _trade_now(s, info["last"], True)
            s["trade"].update({"exit": _actual(info["side"], price), "exit_bar": day,
                               "reason": REASON.get(reason, "time")})
            _finish(s, journal)
            done += 1
        return done
