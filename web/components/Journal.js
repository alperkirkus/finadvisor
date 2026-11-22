"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Sizing from "./Sizing";
import { Segments, amount, inR, money, price, tone } from "./Signals";

const MODES = [
  { key: "all", label: "Tümü" }, { key: "paper", label: "Kâğıt" },
  { key: "live", label: "Gerçek" }, { key: "practice", label: "Alıştırma" },
];
const MODE = { paper: "Kâğıt", live: "Gerçek", practice: "Alıştırma" };
const REASON = { stop: "Stop", target: "Hedef", exit: "Çıkış kuralı", time: "Süre", manual: "Elle" };
const when = (text) => (text ? text.replace("T", " ") : "–");
const rate = (v) => (v == null ? "–" : `%${Math.round(v * 100)}`);
const sideOf = (t) => (t.side === "long" ? "▲ Alış" : "▼ Satış");

function today() {
  const d = new Date();
  const two = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

async function post(path, payload) {
  const r = await fetch(path, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(payload) });
  const body = await r.json();
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "kaydedilemedi");
  return body;
}

function Figure({ label, children, hint }) {
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className="num" style={{ fontSize: 24, fontWeight: 600 }}>{children}</div>
      {hint && <div className="micro" style={{ marginTop: 4 }}>{hint}</div>}
    </div>
  );
}

function OpenRow({ t, onDone }) {
  const [act, setAct] = useState(null);
  const [stopText, setStopText] = useState("");
  const [exitText, setExitText] = useState("");
  const [feeText, setFeeText] = useState("");
  const [at, setAt] = useState("");
  const [reason, setReason] = useState("manual");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function send(path, payload) {
    setBusy(true); setError(null);
    try { await post(path, payload); setAct(null); onDone(); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  return (
    <div className="jrow-wrap">
      <div className="jopen small">
        <span><b>{t.instrument}</b> <span className="dim">· {sideOf(t)} · {MODE[t.mode]}</span></span>
        <span className="num">{when(t.entry_at)} <span className="dim">· {price(t.entry_price)}</span></span>
        <span className="num">{price(t.stop_now)}
          {t.stop_now !== t.stop && <span className="dim"> (ilk {price(t.stop)})</span>}</span>
        <span className="num">{t.units.toLocaleString("tr-TR")}</span>
        <span className="num">{inR(t.open_r, 1).replace("+", "")} <span className="dim">· {money(t.open_r * t.risk, t.currency)}</span></span>
        <span>
          <button className="link" onClick={() => { setAct(act === "stop" ? null : "stop"); setError(null); }}>
            Stopu taşı
          </button>{" "}
          <button className="link" onClick={() => { setAct(act === "close" ? null : "close"); setAt(today()); setError(null); }}>
            Kapat
          </button>
        </span>
      </div>
      {t.setup && <div className="micro" style={{ padding: "0 22px 8px" }}>{t.setup}{t.note ? ` · ${t.note}` : ""}</div>}
      {act === "stop" && (
        <div className="jact">
          <label className="micro">Yeni stop
            <input inputMode="decimal" value={stopText} onChange={(e) => setStopText(e.target.value)} />
          </label>
          <button className="seg on" disabled={busy || !amount(stopText)}
                  onClick={() => send(`/api/journal/${t.id}/stop`, { stop: amount(stopText) })}>Kaydet</button>
        </div>
      )}
      {act === "close" && (
        <div className="jact">
          <label className="micro">Çıkış fiyatı
            <input inputMode="decimal" value={exitText} onChange={(e) => setExitText(e.target.value)} />
          </label>
          <label className="micro">Çıkış zamanı
            <input type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} />
          </label>
          <label className="micro">Nasıl kapandı
            <select className="jselect" value={reason} onChange={(e) => setReason(e.target.value)}>
              {Object.entries(REASON).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <label className="micro">Ödenen ücret (boşsa model)
            <input inputMode="decimal" value={feeText} onChange={(e) => setFeeText(e.target.value)} />
          </label>
          <button className="seg on" disabled={busy || !amount(exitText) || !at}
                  onClick={() => send(`/api/journal/${t.id}/close`, {
                    exit_price: amount(exitText), exit_at: at, reason,
                    fee: amount(feeText) ?? (feeText.trim() === "0" ? 0 : null) })}>Kapat</button>
        </div>
      )}
      {error && <div className="small s-critical" style={{ padding: "0 22px 10px" }}>{error}</div>}
    </div>
  );
}

function Breakdown({ title, rows, name }) {
  if (!rows.length) return null;
  return (
    <>
      <div className="section-title" style={{ marginTop: 28 }}>{title}</div>
      <div className="group">
        <div className="jsplit sighead micro">
          <span /><span>İşlem</span><span>Kazanan</span><span>Ortalama</span><span>Toplam</span>
        </div>
        {rows.map((r) => (
          <div className="jsplit small" key={r[name]}>
            <span>{r[name]}</span>
            <span className="num">{r.trades}</span>
            <span className="num">{rate(r.win_rate)}</span>
            <span className={`num s-${tone(r.avg_r)}`}>{inR(r.avg_r)}</span>
            <span className={`num s-${tone(r.sum_r)}`}>{inR(r.sum_r, 1)}</span>
          </div>
        ))}
      </div>
    </>
  );
}

function Limits({ limits, onDone }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState({});
  const [error, setError] = useState(null);
  const fields = [["max_open_positions", "En çok açık pozisyon"], ["max_open_r", "En çok açık risk (R)"], ["daily_stop_r", "Günlük durdurma (R kayıp)"],
                  ["monthly_stop_r", "Aylık durdurma (R kayıp)"], ["max_contracts", "Vadelide sözleşme tavanı"]];
  const shown = (key) => text[key] ?? (limits[key] == null ? "" : String(limits[key]));
  // Blank means no limit; zero is a limit (no futures at all), so it is not
  // read through `amount`, which takes zero for nothing typed.
  const typed = (key) => {
    const raw = shown(key).trim().replace(",", ".");
    return raw === "" ? null : Number(raw);
  };

  async function save() {
    setError(null);
    try {
      const next = Object.fromEntries(fields.map(([key]) => [key, typed(key)]));
      if (Object.values(next).some((v) => v != null && !(Number.isFinite(v) && v >= 0))) {
        setError("Limit sayı olmalı; boş bırakılırsa uygulanmaz.");
        return;
      }
      await post("/api/journal/limits", next);
      setText({}); setOpen(false); onDone();
    } catch (e) { setError(e.message); }
  }

  return (
    <div style={{ margin: "18px 22px 0" }}>
      <button className="link" onClick={() => setOpen(!open)}>
        {open ? "Limitleri gizle" : "Kendi limitlerim ›"}
      </button>
      {open && (
        <>
          <div className="jact" style={{ padding: "8px 0 0" }}>
            {fields.map(([key, label]) => (
              <label className="micro" key={key}>{label}
                <input inputMode="decimal" value={shown(key)} placeholder="yok"
                       onChange={(e) => setText({ ...text, [key]: e.target.value })} />
              </label>
            ))}
            <button className="seg on" onClick={save}>Kaydet</button>
          </div>
          <div className="micro" style={{ marginTop: 8 }}>
            Limiti aşan bir kayıt reddedilir; "yine de yaz" dersen aşım işlemin kaydına düşer. Boş bırakılan
            limit uygulanmaz. Kâğıt ve gerçek kayıtlar ayrı sayılır.
          </div>
          {error && <div className="small s-critical">{error}</div>}
        </>
      )}
    </div>
  );
}

export default function TradeJournal() {
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const [mode, setMode] = useState("all");
  const [all, setAll] = useState(false);

  const turn = useRef(0);
  const load = useCallback(async () => {
    const mine = ++turn.current;
    try {
      const r = await fetch(`/api/journal${mode === "all" ? "" : `?mode=${mode}`}`);
      const body = await r.json();
      if (mine !== turn.current) return;
      if (!r.ok) { setError(typeof body.detail === "string" ? body.detail : "yüklenemedi"); setD(null); }
      else { setD(body); setError(null); }
    } catch (e) { if (mine === turn.current) setError(String(e)); }
  }, [mode]);
  useEffect(() => { load(); }, [load]);

  if (error) return <div className="group group-pad small">{error}</div>;
  if (!d) return <div className="small dim" style={{ marginTop: 24 }}>Yükleniyor…</div>;

  const s = d.stats;
  const open = d.trades.filter((t) => t.open);
  const closed = d.trades.filter((t) => !t.open)
    .sort((a, b) => (a.exit_at < b.exit_at ? 1 : a.exit_at > b.exit_at ? -1 : 0));
  const setups = [...new Set(d.trades.map((t) => t.setup).filter(Boolean))].sort();
  const net = Object.entries(s.net || {});
  const rows = all ? closed : closed.slice(0, 15);

  return (
    <div className="fade">
      <div style={{ margin: "0 0 22px" }}>
        <div className="display" style={{ marginBottom: 10 }}>Kendi işlemlerin, R ile.</div>
        <div className="lead" style={{ maxWidth: "52ch" }}>
          Aldığın her işlemi buraya yaz: giriş, stop, çıkış. Adet sabit riske göre çıkar, sonuç ücret
          düşülmüş olarak R cinsinden sayılır. Kayıt yalnızca büyür; silinmez, düzeltilmez.
        </div>
      </div>

      <Segments label="Kayıt türü" value={mode} onChange={setMode} options={MODES} />

      <div className="group">
        <div className="tiles four">
          <Figure label="Kapanmış işlem" hint={`${s.open} açık · ${s.entry_months} giriş ayı`}>{s.trades}</Figure>
          <Figure label="İşlem başı ortalama"
                  hint={s.trades
                    ? `+1R hedefinin ${inR(Math.abs(s.to_bar)).replace("+", "")} ${s.to_bar >= 0 ? "üstünde" : "altında"}`
                    : "henüz kapanmış işlem yok"}>
            <span className={`s-${tone(s.avg_r)}`}>{inR(s.avg_r)}</span>
          </Figure>
          <Figure label="Kazanan oranı"
                  hint={s.trades ? `kazanç ${inR(s.avg_win)} · kayıp ${inR(s.avg_loss)}` : null}>
            {rate(s.win_rate)}
          </Figure>
          <Figure label="Toplam"
                  hint={s.trades ? `en uzun kayıp serisi ${s.losing_run} · ücret işlem başı ${inR(s.cost_r).replace("+", "")}` : null}>
            <span className={`s-${tone(s.sum_r)}`}>{inR(s.sum_r, 1)}</span>
          </Figure>
        </div>
      </div>
      <div className="section-foot">
        {net.length > 0 && <>Para olarak: {net.map(([cur, v]) => money(v, cur)).join(", ")}. </>}
        İşlem istatistiği hesap değildir: aynı ayda açılan işlemler tek bir bahis gibi davranır ve 100
        işlemden azı bir şey söylemez. Ücret, yazmadığın yerde modelin ücretidir.
      </div>

      <div className="section-title" style={{ marginTop: 28 }}>Yeni işlem ve pozisyon hesabı</div>
      <Sizing classes={d.classes} limits={d.limits} exposure={d.exposure} setups={setups} onSaved={load}
              budget={d.budget} />
      <Limits limits={d.limits} onDone={load} />

      <div className="section-title" style={{ marginTop: 28 }}>
        Açık işlemler <span className="dim">· {open.length}</span>
      </div>
      <div className="group">
        {open.length === 0 && <div className="group-pad small dim">Açık işlem yok.</div>}
        {open.length > 0 && (
          <div className="jopen sighead micro">
            <span>Enstrüman</span><span>Giriş</span><span>Stop</span><span>Adet</span><span>Açık risk</span><span />
          </div>
        )}
        {open.map((t) => <OpenRow key={t.id} t={t} onDone={load} />)}
      </div>

      <div className="section-title" style={{ marginTop: 28 }}>
        Kapanmış işlemler <span className="dim">· {closed.length}</span>
      </div>
      <div className="group">
        {closed.length === 0 && <div className="group-pad small dim">Henüz kapanmış işlem yok.</div>}
        {closed.length > 0 && (
          <div className="jclosed sighead micro">
            <span>Enstrüman</span><span>Giriş</span><span>Çıkış</span><span>Nasıl</span>
            <span>Etiket</span><span>Net</span><span>R</span>
          </div>
        )}
        {rows.map((t, i) => (
          <div className="jclosed small rise" style={{ "--i": i }} key={t.id}>
            <span><b>{t.instrument}</b> <span className="dim">· {sideOf(t)} · {MODE[t.mode]}</span></span>
            <span className="num">{when(t.entry_at)} <span className="dim">· {price(t.entry_price)}</span></span>
            <span className="num">{when(t.exit_at)} <span className="dim">· {price(t.exit_price)}</span></span>
            <span>{REASON[t.reason]}{t.override ? " · limit aşıldı" : ""}</span>
            <span className="dim">{t.setup || "–"}</span>
            <span className={`num s-${tone(t.net)}`}>{money(t.net, t.currency)}</span>
            <span className={`num s-${tone(t.r)}`}>{inR(t.r)}</span>
          </div>
        ))}
        {closed.length > 15 && (
          <button className="listbtn more" onClick={() => setAll(!all)}>
            {all ? "Daha az göster" : `Tümünü göster (${closed.length})`}
          </button>
        )}
      </div>

      <Breakdown title="Kurulum etiketine göre" rows={s.by_setup} name="setup" />
      <Breakdown title="Giriş ayına göre" rows={s.by_month} name="month" />
    </div>
  );
}
