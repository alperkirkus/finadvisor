"use client";
import { useCallback, useEffect, useState } from "react";
import { Segments, amount, inR, price } from "./Signals";

const SIDES = [{ key: "long", label: "▲ Alış" }, { key: "short", label: "▼ Açığa satış" }];
const REASON = { stop: "Stop", target: "Hedef", exit: "Elle kapattın", time: "Bölüm bitti" };
const W = 720, H = 300, PAD = 8, SHOWN = 120;

async function post(path, payload) {
  const r = await fetch(path, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(payload || {}) });
  const body = await r.json();
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "olmadı");
  return body;
}

// Candles with no dates: the x axis is bar numbers only, so nothing on the
// chart says what or when it is.
function Chart({ d }) {
  const from = Math.max(0, d.bars.length - SHOWN);
  const bars = d.bars.slice(from);
  const t = d.trade;
  const levels = t ? [t.entry, t.stop, t.target, t.state === "pending" ? t.typed_stop : null].filter((x) => x != null) : [];
  const lo = Math.min(...bars.map((b) => b[2]), ...levels);
  const hi = Math.max(...bars.map((b) => b[1]), ...levels);
  const y = (v) => PAD + (H - 2 * PAD) * (1 - (v - lo) / Math.max(hi - lo, 1e-9));
  const step = (W - 2 * PAD) / SHOWN;
  const x = (i) => PAD + (i - from + 0.5) * step;
  const line = (v, cls, label) => v == null ? null : (
    <g key={label}>
      <line x1={PAD} x2={W - PAD} y1={y(v)} y2={y(v)} className={cls} />
      <text x={W - PAD - 2} y={y(v) - 3} textAnchor="end" className={`plabel ${cls}`}>{label} {price(v)}</text>
    </g>
  );
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="pchart" role="img" aria-label="Fiyat grafiği, tarih ve isim gizli">
      {t && t.at >= from && <line x1={x(t.at)} x2={x(t.at)} y1={PAD} y2={H - PAD} className="pmark" />}
      {t && t.exit_bar != null && t.exit_bar >= from && (
        <line x1={x(t.exit_bar)} x2={x(t.exit_bar)} y1={PAD} y2={H - PAD} className="pmark" />
      )}
      {bars.map((b, k) => {
        const i = from + k;
        const up = b[3] >= b[0];
        return (
          <g key={i} className={up ? "pup" : "pdown"}>
            <line x1={x(i)} x2={x(i)} y1={y(b[1])} y2={y(b[2])} />
            <rect x={x(i) - step * 0.35} width={step * 0.7} y={y(Math.max(b[0], b[3]))}
                  height={Math.max(1, Math.abs(y(b[0]) - y(b[3])))} />
          </g>
        );
      })}
      {t && t.state === "pending" && line(t.typed_stop, "pstop", "stop")}
      {t && t.entry != null && line(t.entry, "pentry", "giriş")}
      {t && t.stop != null && t.state !== "closed" && line(t.stop, "pstop", "stop")}
      {t && t.target != null && t.state !== "closed" && line(t.target, "ptarget", "hedef")}
    </svg>
  );
}

export default function Practice() {
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [side, setSide] = useState("long");
  const [stopText, setStopText] = useState("");
  const [targetText, setTargetText] = useState("");
  const [setup, setSetup] = useState("");

  const act = useCallback(async (path, payload) => {
    setBusy(true); setError(null);
    try { setD(await post(path, payload)); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }, []);
  const fresh = useCallback(() => { setStopText(""); setTargetText(""); act("/api/practice/new"); }, [act]);
  const step = useCallback((n) => d && act(`/api/practice/${d.id}/step`, { n }), [act, d]);

  useEffect(() => {
    function key(e) {
      if (e.key !== "ArrowRight" || busy || !d || e.target.tagName === "INPUT") return;
      e.preventDefault();
      step(1);
    }
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [busy, d, step]);

  const t = d?.trade;
  const last = d ? d.bars[d.bars.length - 1][3] : null;
  const over = !d || d.left <= 0 || t?.state === "closed";
  const suggestion = d ? (side === "long" ? last - 2 * d.atr : last + 2 * d.atr) : null;

  return (
    <div className="fade">
      <div style={{ margin: "0 0 22px" }}>
        <div className="display" style={{ marginBottom: 10 }}>Kör alıştırma.</div>
        <div className="lead" style={{ maxWidth: "56ch" }}>
          Rastgele bir hisse ya da ETF, rastgele bir gün. İsim ve tarih gizli, fiyat son mum 100 olacak şekilde
          ölçeklenmiş. Mumları tek tek ilerlet, istersen bir işlem aç. Dolum laboratuvarın dolum modelinden gelir;
          her işlem Günlük'e "Alıştırma" olarak yazılır ve yarıda bırakılsa da sonuna kadar işletilir.
        </div>
      </div>

      {!d && (
        <button className="seg on" disabled={busy} onClick={fresh}>{busy ? "Hazırlanıyor…" : "Alıştırmaya başla"}</button>
      )}
      {error && <div className="small s-critical" style={{ marginTop: 12 }}>{error}</div>}

      {d && (
        <>
          <div className="group group-pad">
            <Chart d={d} />
            <div className="replay-controls">
              <button className="seg" disabled={busy || over} onClick={() => step(1)}>Bir mum ileri ›</button>
              <button className="seg" disabled={busy || over} onClick={() => step(5)}>5 mum ›</button>
              <button className="seg" disabled={busy} onClick={fresh}>Yeni alıştırma</button>
              <span className="micro">
                Son kapanış <span className="num">{price(last)}</span> · ATR <span className="num">{price(d.atr)}</span>
                {" "}· kalan mum <span className="num">{d.left}</span> · klavyede → ile ilerlet
              </span>
            </div>
            {d.message && <div className="small" style={{ marginTop: 10 }}>{d.message}</div>}
          </div>

          {!t && d.left > 0 && (
            <div className="group group-pad" style={{ marginTop: 16 }}>
              <div className="jbar">
                <Segments label="Yön" value={side} onChange={setSide} options={SIDES} className="filters tight" />
              </div>
              <div className="jform">
                <label className="micro">Stop
                  <input inputMode="decimal" value={stopText} placeholder={suggestion ? price(suggestion) : ""}
                         onChange={(e) => setStopText(e.target.value)} />
                </label>
                <label className="micro">Hedef (R, boşsa yok)
                  <input inputMode="decimal" value={targetText} placeholder="örn. 2"
                         onChange={(e) => setTargetText(e.target.value)} />
                </label>
                <label className="micro wide">Kurulum etiketi
                  <input value={setup} placeholder="örn. dipten dönüş" onChange={(e) => setSetup(e.target.value)} />
                </label>
              </div>
              <button className="seg on" style={{ marginTop: 14 }} disabled={busy || !amount(stopText)}
                      onClick={() => act(`/api/practice/${d.id}/order`, {
                        side, stop: amount(stopText), target_r: amount(targetText), setup: setup.trim() })}>
                Emri ver (sonraki açılışta)
              </button>
              <div className="micro" style={{ marginTop: 8 }}>
                Stop son kapanışa göre konur; giriş ertesi açılışta olur. Stop girişe 0,5 ATR'den yakınsa dolum
                modeli onu 0,5 ATR'ye çeker. Bölümde tek işlem açılır. Açığa satışta hedef yaklaşıktır.
              </div>
            </div>
          )}

          {t && (
            <div className="group group-pad" style={{ marginTop: 16 }}>
              {t.state === "pending" && (
                <div className="small">
                  {t.side === "long" ? "Alış" : "Açığa satış"} emri verildi, stop {price(t.typed_stop)}. Bir sonraki mumun
                  açılışında dolacak.{" "}
                  <button className="link" disabled={busy} onClick={() => act(`/api/practice/${d.id}/close`)}>Emri iptal et</button>
                </div>
              )}
              {t.state !== "pending" && (
                <div className="fields two">
                  <div className="field"><div className="micro">Yön</div><div className="num">{t.side === "long" ? "▲ Alış" : "▼ Açığa satış"}</div></div>
                  <div className="field"><div className="micro">Giriş</div><div className="num">{price(t.entry)}</div></div>
                  <div className="field"><div className="micro">İlk stop (1R)</div><div className="num">{price(t.first)}{t.floor && <span className="dim"> · 0,5 ATR tabanı</span>}</div></div>
                  <div className="field"><div className="micro">Hedef</div><div className="num">{t.target != null ? price(t.target) : "–"}</div></div>
                  <div className="field">
                    <div className="micro">{t.state === "closed" ? "Sonuç (ücret dahil)" : "Şu an (ücretsiz)"}</div>
                    <div className={`num s-${(t.state === "closed" ? t.r : t.r_now) > 0 ? "good" : "critical"}`}>
                      {inR(t.state === "closed" ? t.r : t.r_now)}
                    </div>
                  </div>
                  <div className="field"><div className="micro">Durum</div><div className="num">
                    {t.state === "closed" ? REASON[t.reason] : t.closing ? "Sonraki açılışta kapanacak" : "Açık"}</div></div>
                </div>
              )}
              {t.state === "open" && !t.closing && (
                <button className="seg" style={{ marginTop: 12 }} disabled={busy}
                        onClick={() => act(`/api/practice/${d.id}/close`)}>Kapat (sonraki açılışta)</button>
              )}
              {d.reveal && (
                <div className="note small" style={{ marginTop: 14 }}>
                  Bu <b>{d.reveal.instrument}</b> idi ({d.reveal.universe === "etf" ? "ETF" : "S&P 500"}). Grafik{" "}
                  {d.reveal.first_shown} tarihinde başlıyordu; emri {d.reveal.decided} kapanışında verdin, giriş{" "}
                  {d.reveal.entry}, çıkış {d.reveal.exit}. Gerçek fiyatlar: giriş {price(d.reveal.entry_price)}, stop{" "}
                  {price(d.reveal.stop)}, çıkış {price(d.reveal.exit_price)}. Günlük'e yazıldı.
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
