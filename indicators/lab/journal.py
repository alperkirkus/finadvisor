"""The owner's own trades: a record that only grows, and what it adds up to.

    tracking/journal/trades.jsonl   one event a line: open, stop, close
    tracking/journal/limits.json    the limits the owner set for himself
    indicators/lab/instruments.json what a class of instrument costs and how it is sized

    journal.py list [mode]     # every trade as it stands
    journal.py stats [mode]    # the closed trades in R
    journal.py check           # the arithmetic against worked examples

R is the owner's: a fixed sum of money, the loss of a trade that stops out
at its first stop. Units are that sum over the stop's distance, whole units
only, and a trade that cannot be sized at one unit is said to be so rather
than rounded up. A trade's result is its net money over the money it risked;
the fees are subtracted and reported in R beside it.

Standard library only: the API imports this file and must not need numpy.
The lab's two thresholds are repeated here for that reason and `check`
compares them with the lab's.

Entry and exit times are the owner's clock as he typed them; an open event
carries the machine's offset from UTC (`tz`) so a study can place the trade
on an exchange's bars.
"""
import json
import math
import os
import re
import sys
import threading
import time
import uuid
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
# FINADVISOR_JOURNAL points the record elsewhere, for a trial that must not
# reach the owner's own book: nothing written to it can be taken back.
HOME = os.environ.get("FINADVISOR_JOURNAL") or os.path.join(ROOT, "tracking", "journal")
BOOK = os.path.join(HOME, "trades.jsonl")
LIMITS = os.path.join(HOME, "limits.json")
INSTRUMENTS = os.path.join(HERE, "instruments.json")
BUDGET = os.path.join(HERE, "crash_budget.json")     # written by crash.py budget

MODES = ("practice", "paper", "live")
SIDES = {"long": 1, "short": -1}
REASONS = ("stop", "target", "exit", "time", "manual")
MIN_RISK = 0.001                         # trades.MIN_RISK
WIDE_STOP = 0.15                         # breadth.WIDE_STOP
LEVERAGES = (1, 2, 5)                    # shown as a range; the owner's own is not assumed
# max_open_positions: the crash budget the owner chose on 2026-11-22: three
# positions held a -10R month in 94% of orderings (Phase 51, crash.py).
DEFAULT_LIMITS = {"max_open_positions": 3, "max_open_r": 3.0, "daily_stop_r": 2.0, "monthly_stop_r": 10.0,
                  "max_contracts": 1}
BAR = 1.0                                # the owner's bar: about +1R a trade
INSTRUMENT_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-=/]{0,15}$")
WHEN_FORMATS = ("%Y-%m-%d", "%Y-%m-%dT%H:%M")
_LOCK = threading.Lock()


class UnknownTrade(LookupError):
    """No trade in the record has this id."""


class LimitError(ValueError):
    """An open that breaks one of the owner's limits and carries no override."""

    def __init__(self, breaches):
        super().__init__("; ".join(breaches))
        self.breaches = breaches


def classes():
    with open(INSTRUMENTS, encoding="utf-8") as fh:
        found = json.load(fh)["classes"]
    if not found:
        raise ValueError("instruments.json holds no class")
    return found


def _number(value, name, positive=True):
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise ValueError("%s sayi degil" % name)
    if not math.isfinite(x) or (positive and x <= 0) or x < 0:
        raise ValueError("%s gecersiz: %r" % (name, value))
    return x


def _when(text, name):
    text = str(text or "").strip()
    for fmt in WHEN_FORMATS:
        try:
            time.strptime(text, fmt)
            return text
        except ValueError:
            pass
    raise ValueError("%s tarih degil (YYYY-AA-GG ya da YYYY-AA-GGTSS:DD): %r" % (name, text))


def _text(value, limit):
    return " ".join(str(value or "").split())[:limit]


def fee(c, units, price):
    """What one side of an order costs in the class's own model."""
    if units <= 0:
        return 0.0
    if "cost_per_contract" in c:
        return units * (c["cost_per_contract"] + c.get("slippage_ticks", 0.0) * c["tick"] * c["multiplier"])
    return max(c.get("min_ticket", 0.0), units * price * c["multiplier"] * c["cost_rate"])


def size(cls, side, entry, stop, account=None, risk_share=None, margin=None):
    """Units for a fixed sum at risk, and what the position asks of an account."""
    known = classes()
    if cls not in known:
        raise ValueError("bilinmeyen enstruman sinifi: %s" % cls)
    if side not in SIDES:
        raise ValueError("yon long ya da short olmali")
    c = known[cls]
    entry, stop = _number(entry, "giris"), _number(stop, "stop")
    if SIDES[side] * (entry - stop) <= 0:
        raise ValueError("stop girisin yanlis tarafinda: %s icin stop %s olmali"
                         % (side, "giristen dusuk" if side == "long" else "giristen yuksek"))
    distance = abs(entry - stop)
    per_unit = distance * c["multiplier"]
    out = {"cls": cls, "label": c["label"], "currency": c["currency"], "side": side,
           "entry": entry, "stop": stop, "multiplier": c["multiplier"],
           "stop_share": distance / entry, "risk_per_unit": per_unit,
           "too_tight": distance / entry < MIN_RISK, "wide_stop": distance / entry > WIDE_STOP,
           "future": bool(c.get("future")), "assumed": c.get("assumed", [])}
    if account is None or risk_share is None:
        return out
    account, risk_share = _number(account, "hesap"), _number(risk_share, "risk")
    if risk_share > 1:
        raise ValueError("risk hesabin payi olarak yazilir (0.01 = %1)")
    budget = account * risk_share
    units = budget / per_unit
    if c.get("whole_units", True):
        units = float(math.floor(units + 1e-9))
    side_fee = fee(c, units, entry)
    risk = units * per_unit
    notional = units * entry * c["multiplier"]
    per_margin = margin if margin is not None else c.get("day_margin")
    if per_margin is not None:
        per_margin = _number(per_margin, "teminat")
    out.update({
        "account": account, "risk_share": risk_share, "budget": budget, "units": units,
        "risk": risk, "fee_side": side_fee, "loss_at_stop": risk + 2 * side_fee,
        "cost_r": 2 * side_fee / risk if risk > 0 else None,
        "notional": notional, "leverage": notional / account,
        "fits": [{"leverage": k, "ok": notional <= account * k} for k in LEVERAGES],
        "margin": None if per_margin is None or not c.get("future") else units * per_margin,
        "one_unit_r": per_unit / budget, "one_unit_notional": entry * c["multiplier"]})
    return out


def events(path=None):
    path = path or BOOK
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                raise ValueError("%s satir %d okunamiyor" % (os.path.basename(path), n))
    return out


def _append(event, path=None):
    path = path or BOOK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _settle(t):
    """The figures that follow from a trade's events."""
    sign, mult = SIDES[t["side"]], t["multiplier"]
    t["risk"] = abs(t["entry_price"] - t["stop"]) * t["units"] * mult
    t["stop_share"] = abs(t["entry_price"] - t["stop"]) / t["entry_price"]
    at_stop_now = max(0.0, sign * (t["entry_price"] - t["stop_now"])) * t["units"] * mult
    t["open_r"] = at_stop_now / t["risk"] if t["open"] and t["risk"] > 0 else 0.0
    if t["open"]:
        t["net"], t["r"], t["cost_r"] = None, None, None
        return t
    fees = t["fee_in"] + t["fee_out"]
    t["gross"] = sign * (t["exit_price"] - t["entry_price"]) * t["units"] * mult
    t["net"] = t["gross"] - fees
    t["r"] = t["net"] / t["risk"] if t["risk"] > 0 else None
    t["cost_r"] = fees / t["risk"] if t["risk"] > 0 else None
    return t


def trades(mode=None, path=None):
    """Every trade as its events leave it, in the order they were opened."""
    book = {}
    for e in events(path):
        kind = e.get("event")
        if kind == "open":
            book[e["id"]] = {**{k: v for k, v in e.items() if k != "event"},
                             "opened_at": e["at"], "stop_now": e["stop"], "stops": [], "open": True}
            continue
        t = book.get(e.get("id"))
        if t is None:
            raise ValueError("gunlukte acilisi olmayan olay: %r" % e.get("id"))
        if kind == "stop":
            t["stop_now"] = e["stop"]
            t["stops"].append({"at": e["at"], "stop": e["stop"]})
        elif kind == "close":
            t.update({"open": False, "exit_at": e["exit_at"], "exit_price": e["exit_price"],
                      "reason": e["reason"], "fee_out": e["fee"], "fee_out_model": e["fee_model"],
                      "closed_at": e["at"]})
        else:
            raise ValueError("bilinmeyen olay: %r" % kind)
    return [_settle(t) for t in book.values() if mode is None or t["mode"] == mode]


def limits():
    if not os.path.exists(LIMITS):
        return dict(DEFAULT_LIMITS)
    with open(LIMITS, encoding="utf-8") as fh:
        return {**DEFAULT_LIMITS, **json.load(fh)}


def set_limits(payload):
    new = {}
    for key in DEFAULT_LIMITS:
        value = (payload or {}).get(key)
        new[key] = None if value in (None, "") else _number(value, key, positive=False)
    os.makedirs(os.path.dirname(LIMITS), exist_ok=True)
    with open(LIMITS + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(new, fh)
        fh.write("\n")
    os.replace(LIMITS + ".tmp", LIMITS)
    return new


def exposure(mode, day, path=None):
    """Open risk and the day's closed result, in R, for the modes that share
    limits: practice on its own, paper and live each on their own."""
    mine = trades(mode, path)
    return {"open_r": sum(t["open_r"] for t in mine if t["open"]),
            "open": sum(t["open"] for t in mine),
            "day": day,
            "day_r": sum(t["r"] or 0.0 for t in mine if not t["open"] and t["exit_at"][:10] == day),
            "month_r": sum(t["r"] or 0.0 for t in mine if not t["open"] and t["exit_at"][:7] == day[:7])}


def breaches(t, now, lim):
    """What opening `t` would break, as sentences for the owner."""
    out = []
    if lim.get("max_open_positions") is not None and now["open"] + 1 > lim["max_open_positions"] + 1e-9:
        out.append("%d acik pozisyon + bu islem, tavan %g" % (now["open"], lim["max_open_positions"]))
    if lim.get("max_open_r") is not None and now["open_r"] + 1.0 > lim["max_open_r"] + 1e-9:
        out.append("acik risk %.1fR + bu islem 1R, limit %.1fR" % (now["open_r"], lim["max_open_r"]))
    if lim.get("daily_stop_r") is not None and now["day_r"] <= -lim["daily_stop_r"] + 1e-9:
        out.append("bugun %.1fR, gunluk durdurma -%.1fR" % (now["day_r"], lim["daily_stop_r"]))
    if lim.get("monthly_stop_r") is not None and now["month_r"] <= -lim["monthly_stop_r"] + 1e-9:
        out.append("bu ay %.1fR, aylik durdurma -%.1fR" % (now["month_r"], lim["monthly_stop_r"]))
    if t["future"] and lim.get("max_contracts") is not None and t["units"] > lim["max_contracts"]:
        out.append("%g sozlesme, tavan %g" % (t["units"], lim["max_contracts"]))
    return out


def open_trade(payload, path=None):
    p = payload or {}
    mode = p.get("mode")
    if mode not in MODES:
        raise ValueError("mod practice, paper ya da live olmali")
    instrument = _text(p.get("instrument"), 16).upper()
    if not INSTRUMENT_RE.match(instrument):
        raise ValueError("gecersiz enstruman: %r" % p.get("instrument"))
    plan = size(p.get("cls"), p.get("side"), p.get("entry_price"), p.get("stop"))
    if plan["too_tight"]:
        raise ValueError("stop fiyatin %%%.1f'inden yakin: islem sayilmaz" % (MIN_RISK * 100))
    c = classes()[plan["cls"]]
    units = _number(p.get("units"), "adet")
    if c.get("whole_units", True) and abs(units - round(units)) > 1e-9:
        raise ValueError("adet tam sayi olmali")
    entry_at = _when(p.get("entry_at"), "giris zamani")
    model = fee(c, units, plan["entry"])
    paid = model if p.get("fee") in (None, "") else _number(p.get("fee"), "ucret", positive=False)
    event = {"event": "open", "id": uuid.uuid4().hex[:8],
             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tz": time.strftime("%z"),
             "mode": mode,
             "cls": plan["cls"], "instrument": instrument, "side": plan["side"],
             "entry_at": entry_at, "entry_price": plan["entry"], "stop": plan["stop"],
             "units": units, "multiplier": plan["multiplier"], "currency": plan["currency"],
             "fee_in": paid, "fee_in_model": model,
             "setup": _text(p.get("setup"), 40), "note": _text(p.get("note"), 500)}
    if p.get("practice") is not None:
        if mode != "practice" or not isinstance(p["practice"], dict):
            raise ValueError("alistirma bilgisi yalniz alistirma kaydinda ve sozluk olarak yazilir")
        packed = json.dumps(p["practice"], ensure_ascii=False)
        if len(packed) > 2000:
            raise ValueError("alistirma bilgisi cok uzun")
        event["practice"] = json.loads(packed)
    if p.get("model_price") not in (None, ""):
        event["model_price"] = _number(p.get("model_price"), "model fiyati")
    with _LOCK:
        if any(t["id"] == event["id"] for t in trades(path=path)):
            raise ValueError("kimlik cakisti, yeniden dene")
        broken = breaches({"future": plan["future"], "units": units},
                          exposure(mode, entry_at[:10], path), limits())
        if broken and not p.get("override"):
            raise LimitError(broken)
        if broken:
            event["override"] = broken
        _append(event, path)
    return event["id"]


def _open(trade_id, path):
    for t in trades(path=path):
        if t["id"] == trade_id:
            if not t["open"]:
                raise ValueError("islem zaten kapali")
            return t
    raise UnknownTrade(trade_id)


def move_stop(trade_id, payload, path=None):
    stop = _number((payload or {}).get("stop"), "stop")
    with _LOCK:
        _open(trade_id, path)
        _append({"event": "stop", "id": trade_id, "stop": stop,
                 "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, path)


def close_trade(trade_id, payload, path=None):
    p = payload or {}
    price = _number(p.get("exit_price"), "cikis fiyati")
    exit_at = _when(p.get("exit_at"), "cikis zamani")
    reason = p.get("reason")
    if reason not in REASONS:
        raise ValueError("kapanis nedeni %s olmali" % ", ".join(REASONS))
    with _LOCK:
        t = _open(trade_id, path)
        if exit_at[:10] < t["entry_at"][:10] or (len(exit_at) == len(t["entry_at"]) and exit_at < t["entry_at"]):
            raise ValueError("cikis giristen once olamaz")
        model = fee(classes()[t["cls"]], t["units"], price)
        paid = model if p.get("fee") in (None, "") else _number(p.get("fee"), "ucret", positive=False)
        _append({"event": "close", "id": trade_id, "exit_at": exit_at, "exit_price": price,
                 "reason": reason, "fee": paid, "fee_model": model,
                 "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, path)


def _streak(flags):
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def _card(done):
    """Closed trades in R. `done` is in the order the trades were closed."""
    r = [t["r"] for t in done if t["r"] is not None]
    if not r:
        return {"trades": 0}
    wins, losses = [x for x in r if x > 0], [x for x in r if x <= 0]
    costs = [t["cost_r"] for t in done if t["cost_r"] is not None]
    return {"trades": len(r), "wins": len(wins), "win_rate": len(wins) / len(r),
            "avg_r": sum(r) / len(r), "sum_r": sum(r),
            "avg_win": sum(wins) / len(wins) if wins else None,
            "avg_loss": sum(losses) / len(losses) if losses else None,
            "losing_run": _streak(x <= 0 for x in r),
            "cost_r": sum(costs) / len(costs) if costs else None,
            "to_bar": sum(r) / len(r) - BAR}


def stats(mode=None, path=None):
    mine = trades(mode, path)
    done = sorted((t for t in mine if not t["open"]), key=lambda t: (t["exit_at"], t["closed_at"]))
    by_setup, by_month, money = defaultdict(list), defaultdict(list), defaultdict(float)
    for t in done:
        by_setup[t["setup"] or "(etiketsiz)"].append(t)
        by_month[t["entry_at"][:7]].append(t)
        money[t["currency"]] += t["net"]
    return {**_card(done), "open": sum(t["open"] for t in mine), "bar": BAR,
            "entry_months": len(by_month), "net": dict(money),
            "by_setup": [{"setup": k, **_card(v)} for k, v in sorted(by_setup.items())],
            "by_month": [{"month": k, **_card(v)} for k, v in sorted(by_month.items())]}


def crash_budget():
    """What a cap on open positions cost and lost in its worst month, as
    measured by crash.py; None until that has been run."""
    if not os.path.exists(BUDGET):
        return None
    with open(BUDGET, encoding="utf-8") as fh:
        found = json.load(fh)
    if not found.get("rows"):
        raise ValueError("crash_budget.json holds no row")
    return found


def view(mode=None, path=None):
    """What the journal tab reads in one call."""
    today = time.strftime("%Y-%m-%d")
    return {"budget": crash_budget(), "trades": trades(mode, path), "stats": stats(mode, path), "limits": limits(),
            "exposure": {m: exposure(m, today, path) for m in MODES},
            "classes": classes(), "modes": list(MODES), "reasons": list(REASONS)}


def check():
    """The arithmetic on a book that is thrown away, against figures worked by hand."""
    import tempfile
    sys.path.insert(0, HERE)
    import breadth
    import trades as lab
    assert (MIN_RISK, WIDE_STOP) == (lab.MIN_RISK, breadth.WIDE_STOP), "thresholds drifted from the lab"
    near = lambda a, b: abs(a - b) < 1e-9
    s = size("sp500", "long", 100, 95, 10000, 0.01)
    assert near(s["units"], 20) and near(s["risk"], 100) and near(s["notional"], 2000)
    assert near(s["fee_side"], 2.0) and near(s["loss_at_stop"], 104) and near(s["cost_r"], 0.04)
    s = size("etf", "long", 100, 95, 10000, 0.01)
    assert near(s["fee_side"], 1.0), "the one-dollar ticket is the floor"
    s = size("MES", "short", 7400, 7410, 10000, 0.01)
    assert near(s["risk_per_unit"], 50) and near(s["units"], 2) and near(s["notional"], 74000)
    assert near(s["fee_side"], 2 * (0.65 + 0.625)) and [f["ok"] for f in s["fits"]] == [False, False, False]
    s = size("MES", "long", 7400, 7350, 10000, 0.01)
    assert near(s["units"], 0) and near(s["one_unit_r"], 2.5), "one contract is 2.5R: not sized"
    for bad in (("sp500", "long", 100, 105), ("sp500", "short", 100, 95), ("sp500", "long", "nan", 95)):
        try:
            size(*bad)
        except ValueError:
            continue
        raise AssertionError("accepted %r" % (bad,))
    global LIMITS
    kept = LIMITS
    with tempfile.TemporaryDirectory() as tmp:
        book = os.path.join(tmp, "trades.jsonl")
        LIMITS = os.path.join(tmp, "limits.json")       # the defaults, not the owner's file
        base = {"mode": "paper", "cls": "sp500", "instrument": "aapl", "entry_at": "2026-11-02",
                "setup": "  dip  alis ", "override": True}
        a = open_trade({**base, "side": "long", "entry_price": 100, "stop": 95, "units": 20}, book)
        b = open_trade({**base, "side": "short", "entry_price": 50, "stop": 52, "units": 50,
                        "entry_at": "2026-11-03T16:30"}, book)
        assert near(exposure("paper", "2026-11-03", book)["open_r"], 2.0)
        move_stop(a, {"stop": 100}, book)
        assert near(exposure("paper", "2026-11-03", book)["open_r"], 1.0), "a stop at the entry risks nothing"
        assert near(exposure("paper", "2026-11-03", book)["month_r"], 0.0)
        close_trade(a, {"exit_price": 110, "exit_at": "2026-11-10", "reason": "target"}, book)
        close_trade(b, {"exit_price": 52, "exit_at": "2026-11-03T18:00", "reason": "stop"}, book)
        got = {t["id"]: t for t in trades(path=book)}
        assert near(got[a]["net"], 200 - 2.0 - 2.2) and near(got[a]["r"], 1.958)
        assert near(got[b]["net"], -100 - 2.5 - 2.6) and near(got[b]["r"], -1.051)
        assert got[a]["instrument"] == "AAPL" and got[a]["setup"] == "dip alis"
        assert near(exposure("paper", "2026-11-30", book)["month_r"], 1.958 - 1.051), "the month's closed trades"
        assert near(exposure("paper", "2026-12-01", book)["month_r"], 0.0), "a new month starts at zero"
        quiet = {"open_r": 0.0, "day_r": 0.0, "open": 0}
        assert breaches({"future": False, "units": 1}, {**quiet, "open": 3, "month_r": 0.0}, DEFAULT_LIMITS) == \
            ["3 acik pozisyon + bu islem, tavan 3"], "the fourth position breaks a cap of three"
        assert breaches({"future": False, "units": 1}, {**quiet, "open": 2, "month_r": 0.0}, DEFAULT_LIMITS) == []
        assert breaches({"future": False, "units": 1}, {**quiet, "month_r": -10.0}, DEFAULT_LIMITS) == \
            ["bu ay -10.0R, aylik durdurma -10.0R"]
        assert breaches({"future": False, "units": 1}, {**quiet, "month_r": -9.9}, DEFAULT_LIMITS) == []
        st = stats("paper", book)
        assert st["trades"] == 2 and near(st["avg_r"], (1.958 - 1.051) / 2) and st["losing_run"] == 1
        assert near(st["win_rate"], 0.5) and st["entry_months"] == 1 and near(st["net"]["USD"], 90.7)
        assert len(events(book)) == 5 and stats("live", book)["trades"] == 0
        for wrong in (lambda: close_trade(a, {"exit_price": 1, "exit_at": "2026-11-11", "reason": "stop"}, book),
                      lambda: open_trade({**base, "side": "long", "entry_price": 100, "stop": 99.95,
                                          "units": 1}, book),
                      lambda: open_trade({**base, "side": "long", "entry_price": 100, "stop": 95,
                                          "units": 1.5}, book)):
            try:
                wrong()
            except ValueError:
                continue
            raise AssertionError("an invalid event was accepted")
        try:
            move_stop("nobody", {"stop": 1}, book)
            raise AssertionError("an unknown trade was accepted")
        except UnknownTrade:
            pass
        c = open_trade({**base, "side": "long", "entry_price": 100, "stop": 95, "units": 20,
                        "entry_at": "2026-11-12"}, book)
        try:
            for _ in range(5):
                open_trade({**base, "override": False, "side": "long", "entry_price": 100, "stop": 95,
                            "units": 20, "entry_at": "2026-11-12"}, book)
            raise AssertionError("the open-risk limit did not hold")
        except LimitError as exc:
            assert exc.breaches and c
        finally:
            LIMITS = kept
    kept, LIMITS = LIMITS, os.path.join(tempfile.gettempdir(), "finadvisor-limits-check.json")
    try:
        assert set_limits({"max_contracts": 0, "max_open_r": ""}) == \
            {"max_open_positions": None, "max_open_r": None, "daily_stop_r": None, "monthly_stop_r": None,
             "max_contracts": 0.0}, \
            "zero is a limit, blank is none"
        assert breaches({"future": True, "units": 1}, {"open_r": 9, "day_r": -9, "month_r": -99, "open": 99},
                        limits()) == \
            ["1 sozlesme, tavan 0"]
    finally:
        os.remove(LIMITS)
        LIMITS = kept
    print("journal: arithmetic, validation and limits agree with the worked examples")


def _print(mode):
    s = stats(mode)
    if not s["trades"]:
        print("kapanmis islem yok (%d acik)" % s["open"])
        return
    print("%d kapanmis islem (%d giris ayi), %d acik" % (s["trades"], s["entry_months"], s["open"]))
    print("  ortalama %+.2fR (hedefe uzaklik %+.2fR), toplam %+.1fR, kazanan %%%d"
          % (s["avg_r"], s["to_bar"], s["sum_r"], round(s["win_rate"] * 100)))
    print("  ortalama kazanc %s, ortalama kayip %s, en uzun kayip serisi %d, ucret %sR"
          % (*("%+.2fR" % x if x is not None else "-" for x in (s["avg_win"], s["avg_loss"])),
             s["losing_run"], "%.2f" % s["cost_r"] if s["cost_r"] is not None else "-"))
    for row in s["by_setup"]:
        print("  %-24s %3d islem  %+.2fR" % (row["setup"], row["trades"], row.get("avg_r", 0.0)))


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "stats"
    which = sys.argv[2] if len(sys.argv) > 2 else None
    if which is not None and which not in MODES:
        raise SystemExit("bilinmeyen mod: %s" % which)
    if command == "check":
        check()
    elif command == "stats":
        _print(which)
    elif command == "list":
        for row in trades(which):
            print(json.dumps(row, ensure_ascii=False))
    else:
        raise SystemExit("bilinmeyen komut: %s" % command)
