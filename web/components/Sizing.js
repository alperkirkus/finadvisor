"use client";
import { useEffect, useRef, useState } from "react";
import { Segments, amount, inR, money, price, useStored } from "./Signals";

const MODES = [{ key: "paper", label: "Kâğıt" }, { key: "live", label: "Gerçek" }];
const SIDES = [{ key: "long", label: "▲ Alış" }, { key: "short", label: "▼ Açığa satış" }];
const times = (v) => `${v.toFixed(1).replace(".", ",")} katı`;
const qty = (v) => v.toLocaleString("tr-TR", { maximumFractionDigits: 4 });

function now() {
  const d = new Date();
  const two = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

// The arithmetic lives in the API (indicators/lab/journal.py `size`); this
// asks for it as the owner types and drops an answer a later keystroke has
// already overtaken.
function useSize(query) {
  const [state, setState] = useState({ size: null, error: null });
  const turn = useRef(0);
  useEffect(() => {
    const mine = ++turn.current;
    if (!query) { setState({ size: null, error: null }); return undefined; }
    const timer = setTimeout(async () => {
      try {
        const r = await fetch(`/api/journal/size?${query}`);
        const body = await r.json();
        if (mine !== turn.current) return;
        if (r.ok) setState({ size: body, error: null });
        else setState({ size: null, error: typeof body.detail === "string" ? body.detail : "hesaplanamadı" });
      } catch (e) {
        if (mine === turn.current) setState({ size: null, error: String(e) });
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [query]);
  return state;
}

const rate = (v) => `${v < 0 ? "−" : ""}%${Math.abs(v * 100).toFixed(1).replace(".", ",")}`;

// What a number of positions open together has cost in its worst month: the
// long-hold rule's account under a plain cap, measured by crash.py on the
// years the rule was read on. A stop bounds one trade; the number of
// positions open bounds the month, and the month is worse than the open
// positions times 1R, because stopped positions are replaced within the
// month and open profit is given back.
function CrashBudget({ budget, open, limit }) {
  if (!budget?.rows?.length) return null;
  const rows = [...budget.rows].sort((a, b) => a.cap - b.cap);
  const at = rows.find((r) => r.cap >= Math.max(open, 1));
  const shown = rows.filter((r) => [3, 5, 10].includes(r.cap));
  const line = (r) => `en çok ${r.cap} açık: en kötü ay ${inR(r.worst_month_r, 0)} (sıralamaların %${Math.round(r.over_limit * 100)}'inde −${budget.limit_r}R'den kötü), yılda ${rate(r.yearly)}, en derin düşüş ${rate(r.drawdown)}; aynı düşüşte SPY ve bono ${rate(r.passive)}`;
  const warn = open > 0 && (!at || at.over_limit > 0.1 || (limit != null && at.worst_month_r < -limit));
  return (
    <div className="micro" style={{ marginTop: 10 }}>
      {open > 0 && (
        <div className={warn ? "note s-warning" : ""}>
          Kriz bütçesi: {open} açık pozisyonla ölçülen en kötü ay{" "}
          {at ? <><span className="num">{inR(at.worst_month_r, 0)}</span> (kötü sıralamalarda{" "}
            <span className="num">{inR(at.worst_month_p10, 0)}</span>)</> : "ölçülenden kötü"}
          {limit != null && <>; aylık sınırın <span className="num">−{limit}R</span></>}.
        </div>
      )}
      <div style={{ marginTop: 4 }}>
        Stop tek işlemi sınırlar, ayı açık pozisyon sayısı sınırlar. Ölçülen ({budget.span[0].slice(0, 4)}–
        {budget.span[1].slice(0, 4)}, uzun tutuş, {budget.leverage}x, {budget.orderings} sıralamanın ortancası, kuralın
        okunduğu yıllar): {shown.map(line).join(" · ")}.
      </div>
      <div style={{ marginTop: 4 }}>
        −{budget.limit_r}R'yi ortanca sıralamada tutan en büyük tavan {budget.largest_cap_within_limit}, sıralamaların
        %90'ında tutan {budget.largest_cap_within_limit_90}. Kıyas: üyeleri tutmak yılda {rate(budget.members.yearly)}{" "}
        ({rate(budget.members.drawdown)}), SPY {rate(budget.index.yearly)} ({rate(budget.index.drawdown)}). Tavan
        toplu kaybı sınırlar ama aynı riski taşıyan SPY ve bono karışımından az kazandırdı; bir üstünlük değil, bedeli olan
        bir limittir.
      </div>
    </div>
  );
}

export default function Sizing({ classes, limits, exposure, setups, onSaved, budget }) {
  const [mode, setMode] = useState("paper");
  const [cls, setCls] = useStored("journal-class");
  const [side, setSide] = useState("long");
  const [instrument, setInstrument] = useState("");
  const [entryText, setEntryText] = useState("");
  const [stopText, setStopText] = useState("");
  const [unitsText, setUnitsText] = useState("");
  const [feeText, setFeeText] = useState("");
  const [when, setWhen] = useState("");
  const [setup, setSetup] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [broken, setBroken] = useState(null);

  const kind = classes[cls] ? cls : Object.keys(classes)[0];
  const c = classes[kind];
  const [accountText, setAccountText] = useStored(c.currency === "TRY" ? "account-try" : "account-usd");
  const [riskText, setRiskText] = useStored("risk-percent");
  const [marginText, setMarginText] = useStored(`margin-${kind}`);
  useEffect(() => { setWhen(now()); }, []);

  const entry = amount(entryText), stop = amount(stopText);
  const account = amount(accountText);
  const risk = (amount(riskText) ?? 1) / 100;
  const margin = c.future ? amount(marginText) : null;
  const q = new URLSearchParams();
  if (entry && stop) {
    q.set("cls", kind); q.set("side", side); q.set("entry", entry); q.set("stop", stop);
    if (account) { q.set("account", account); q.set("risk", risk); }
    if (margin) q.set("margin", margin);
  }
  const { size, error: sizeError } = useSize(entry && stop ? q.toString() : null);

  const typedUnits = amount(unitsText);
  const units = typedUnits ?? size?.units ?? null;
  const unit = c.future ? "sözleşme" : "adet";
  const now_ = exposure?.[mode];
  const ready = instrument.trim() && entry && stop && units > 0 && when && !sizeError && !busy;

  async function save(override) {
    setBusy(true); setError(null);
    try {
      const r = await fetch("/api/journal", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({
          mode, cls: kind, side, instrument: instrument.trim(), entry_price: entry, stop, units,
          entry_at: when, setup: setup.trim(), note: note.trim(),
          fee: amount(feeText) ?? (feeText.trim() === "0" ? 0 : null), override: Boolean(override) }),
      });
      const body = await r.json();
      if (r.status === 409 && Array.isArray(body.detail?.limits)) { setBroken(body.detail.limits); return; }
      if (!r.ok) { setError(typeof body.detail === "string" ? body.detail : "kaydedilemedi"); return; }
      setBroken(null); setInstrument(""); setEntryText(""); setStopText(""); setUnitsText("");
      setFeeText(""); setNote(""); setWhen(now());
      onSaved();
    } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }

  return (
    <div className="group group-pad">
      <div className="jbar">
        <Segments label="Kayıt türü" value={mode} onChange={(m) => { setMode(m); setBroken(null); }}
                  options={MODES} className="filters tight" />
        <Segments label="Yön" value={side} onChange={setSide} options={SIDES} className="filters tight" />
      </div>

      <div className="jform">
        <label className="micro">Hesap ({c.currency === "TRY" ? "₺" : "$"})
          <input inputMode="decimal" value={accountText} placeholder="örn. 10000"
                 onChange={(e) => setAccountText(e.target.value)} />
        </label>
        <label className="micro">İşlem başı risk (%)
          <input inputMode="decimal" value={riskText} placeholder="1"
                 onChange={(e) => setRiskText(e.target.value)} />
        </label>
        <label className="micro">Enstrüman sınıfı
          <select className="jselect" value={kind} onChange={(e) => setCls(e.target.value)}>
            {Object.entries(classes).map(([key, v]) => <option key={key} value={key}>{v.label}</option>)}
          </select>
        </label>
        <label className="micro">Sembol
          <input value={instrument} placeholder={c.future ? kind : "örn. AAPL"} autoCapitalize="characters"
                 onChange={(e) => setInstrument(e.target.value.toUpperCase())} />
        </label>
        <label className="micro">Giriş fiyatı
          <input inputMode="decimal" value={entryText} onChange={(e) => setEntryText(e.target.value)} />
        </label>
        <label className="micro">Stop
          <input inputMode="decimal" value={stopText} onChange={(e) => setStopText(e.target.value)} />
        </label>
        {c.future && (
          <label className="micro">Sözleşme başı teminat ($)
            <input inputMode="decimal" value={marginText} placeholder="aracının rakamı"
                   onChange={(e) => setMarginText(e.target.value)} />
          </label>
        )}
        <label className="micro">Giriş zamanı
          <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
        </label>
        <label className="micro">{unit[0].toUpperCase() + unit.slice(1)} (boşsa hesaplanan)
          <input inputMode="decimal" value={unitsText} placeholder={size?.units != null ? qty(size.units) : ""}
                 onChange={(e) => setUnitsText(e.target.value)} />
        </label>
        <label className="micro">Ödenen ücret (boşsa model)
          <input inputMode="decimal" value={feeText}
                 placeholder={size?.fee_side != null ? price(size.fee_side) : ""}
                 onChange={(e) => setFeeText(e.target.value)} />
        </label>
        <label className="micro">Kurulum etiketi
          <input value={setup} list="journal-setups" placeholder="örn. cvd divergence"
                 onChange={(e) => setSetup(e.target.value)} />
          <datalist id="journal-setups">{setups.map((s) => <option key={s} value={s} />)}</datalist>
        </label>
        <label className="micro wide">Not
          <input value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
      </div>

      {sizeError && <div className="small s-critical" style={{ marginTop: 12 }}>{sizeError}</div>}

      {size && (
        <div className="jsize small">
          <div>
            Stop mesafesi <b className="num">%{(size.stop_share * 100).toFixed(2).replace(".", ",")}</b>
            {size.budget != null && <> · 1R = <b className="num">{money(size.budget, size.currency)}</b></>}
          </div>
          {size.budget == null && <div className="dim">Hesabını yazarsan adet, tutar ve gereken kaldıraç çıkar.</div>}
          {size.budget != null && size.units > 0 && (
            <>
              <div>
                <b className="num">{qty(size.units)} {unit}</b> · pozisyon{" "}
                <b className="num">{money(size.notional, size.currency)}</b>, hesabın {times(size.leverage)}
              </div>
              <div>
                Kaldıraca göre:{" "}
                {size.fits.map((f) => (
                  <span key={f.leverage} className={`chip ${f.ok ? "s-good" : "s-critical"}`}
                        style={{ marginRight: 6 }}>
                    {f.leverage}x {f.ok ? "sığar" : "sığmaz"}
                  </span>
                ))}
              </div>
              <div>
                Stopta kayıp <b className="num">{price(size.loss_at_stop)}</b> (iki yön ücret dahil); ücret{" "}
                <b className="num">{inR(size.cost_r).replace("+", "")}</b>
                {size.assumed.length > 0 && <span className="dim"> · ücret varsayım, ölçülmedi</span>}
              </div>
              {size.future && (
                <div>
                  Teminat{" "}
                  {size.margin != null ? <b className="num">{money(size.margin, size.currency)}</b>
                    : <span className="dim">aracının sözleşme başı teminatını yaz</span>}
                </div>
              )}
            </>
          )}
          {size.budget != null && size.units === 0 && (
            <div className="note s-warning">
              Bu stopla bir {unit} {inR(size.one_unit_r, 1).replace("+", "")} eder
              ({money(size.risk_per_unit, size.currency)}); 1R'ye sığmıyor. Stopu yaklaştır ya da işlemi atla:
              {" "}{unit} küçülmez.
            </div>
          )}
          {size.wide_stop && (
            <div className="note s-warning">Stop fiyatın %15'inden uzak: R burada alışık olduğun anlamı taşımaz.</div>
          )}
          {size.too_tight && (
            <div className="note s-critical">Stop fiyatın %0,1'inden yakın: işlem sayılmaz.</div>
          )}
        </div>
      )}

      {now_ && (
        <div className="micro" style={{ marginTop: 12 }}>
          {mode === "live" ? "Gerçek" : "Kâğıt"} kayıtlarda açık pozisyon <span className="num">{now_.open}</span>
          {limits.max_open_positions != null && <> / tavan <span className="num">{limits.max_open_positions}</span></>}
          {" "}· açık risk{" "}
          <span className="num">{inR(now_.open_r, 1).replace("+", "")}</span>
          {limits.max_open_r != null && <> / limit <span className="num">{limits.max_open_r}R</span></>}
          {" "}· bugün <span className="num">{inR(now_.day_r, 1)}</span>
          {limits.daily_stop_r != null && <> / günlük durdurma <span className="num">−{limits.daily_stop_r}R</span></>}
          {" "}· bu ay <span className="num">{inR(now_.month_r, 1)}</span>
          {limits.monthly_stop_r != null && <> / aylık durdurma <span className="num">−{limits.monthly_stop_r}R</span></>}
        </div>
      )}
      {now_ && <CrashBudget budget={budget} open={now_.open} limit={limits.monthly_stop_r} />}

      {broken && (
        <div className="note s-critical small" style={{ marginTop: 12 }}>
          Kendi limitini aşıyor: {broken.join("; ")}.{" "}
          <button className="link" disabled={busy} onClick={() => save(true)}>Yine de yaz (aşım kayda geçer)</button>
        </div>
      )}
      {error && <div className="small s-critical" style={{ marginTop: 12 }}>{error}</div>}

      <button className="seg on" style={{ marginTop: 14 }} disabled={!ready} onClick={() => save(false)}>
        {busy ? "Yazılıyor…" : "Günlüğe yaz"}
      </button>
    </div>
  );
}
