"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

function pct(v, d = 1) {
  if (v == null) return "–";
  const text = (v * 100).toFixed(d).replace(".", ",");
  const zero = Number((v * 100).toFixed(d)) === 0;
  return `${v > 0 && !zero ? "+" : ""}${zero ? text.replace("-", "") : text}%`;
}
const share = (v) => (v == null ? "–" : `%${Math.round(v * 100)}`);
const price = (v) =>
  v == null ? "–" : v.toLocaleString("tr-TR", {
    minimumFractionDigits: 2, maximumFractionDigits: v < 10 ? 3 : 2 });
const count = (v) => (v == null ? "–" : Math.round(v).toLocaleString("tr-TR"));
const day = (iso) =>
  iso ? new Date(iso).toLocaleDateString("tr-TR", { day: "numeric", month: "short", year: "numeric" }) : "–";
const shortDay = (iso) =>
  iso ? new Date(iso).toLocaleDateString("tr-TR", { day: "numeric", month: "short" }) : "–";
const tone = (v) => (v == null ? "neutral" : v > 0 ? "good" : "critical");
function inR(v, d = 2) {
  if (v == null) return "–";
  const text = v.toFixed(d).replace(".", ",");
  const zero = Number(v.toFixed(d)) === 0;
  return `${v > 0 && !zero ? "+" : ""}${zero ? text.replace("-", "") : text}R`;
}
const riskOf = (v) => (v == null ? "–" : `%${(v * 100).toFixed(1).replace(".", ",")}`);
const money = (v, currency) =>
  v == null ? "–" : `${Math.round(v).toLocaleString("tr-TR")} ${currency === "TRY" ? "₺" : "$"}`;
// A typed number, or null when the box is empty or holds no positive number.
function amount(text) {
  if (text == null || text === "") return null;
  const v = Number(String(text).replace(",", "."));
  return Number.isFinite(v) && v > 0 ? v : null;
}
// R is a fixed sum of money: the position is that sum over the stop's
// distance, with no cap. `want` is its share of the account; with an account
// it becomes whole units, the money they cost and what a stop loses with the
// commission. A US order costs at least a dollar a side.
const MIN_STOP = 0.001;
function sizing(s, account, budget, d) {
  if (!s.risk || !(budget > 0)) return null;
  const want = budget / Math.max(s.risk, MIN_STOP);
  const ref = s.state === "pending" ? s.exit_price : s.entry_price;
  if (!account || !(ref > 0)) return { want };
  const units = Math.floor((account * want) / ref);
  const cost = units * ref;
  const fee = d.currency === "USD" ? Math.max(1, cost * d.cost_per_side) : cost * d.cost_per_side;
  return { want, units, cost, loss: cost * s.risk + (units > 0 ? 2 * fee : 0) };
}
function useStored(key) {
  const [v, setV] = useState("");
  useEffect(() => { setV(localStorage.getItem(key) ?? ""); }, [key]);
  return [v, (next) => { setV(next); localStorage.setItem(key, next); }];
}

// Weekdays after the last bar and before today: sessions the file on disk
// does not have. A market holiday counts as one, so the page says "unless a
// holiday" beside it.
function missedSessions(through) {
  const d = new Date(`${through}T00:00:00`);
  if (!through || Number.isNaN(d.getTime())) return 0;
  const end = new Date();
  end.setHours(0, 0, 0, 0);
  let n = 0;
  for (d.setDate(d.getDate() + 1); d < end && n < 30; d.setDate(d.getDate() + 1)) {
    if (d.getDay() !== 0 && d.getDay() !== 6) n += 1;
  }
  return n;
}

const PERIODS = [
  ["discover", "2006–2016"],
  ["validate", "2017–2021"],
  ["sealed", "2022–2025"],
];
const REASON = { exit: "Çıkış kuralı", stop: "Stop", target: "Hedef", stall: "İlerlemedi",
                 time: "Süre doldu", end: "İşlem durdu", open: "Açık", pending: "Giriş bekliyor" };
// A stop the price opened under is filled at the open, further than 1R.
const reasonOf = (t) => (t.reason === "stop" && t.gapped ? "Stop (açılış boşluğu)" : REASON[t.reason]);
const VERDICT = {
  "yatirim yapilabilir": ["good", "Yatırım yapılabilir"], "ucuz ama sorunlu": ["warning", "Ucuz ama sorunlu"],
  "kosullu": ["warning", "Koşullu"], "iyi sirket, pahali fiyat": ["warning", "İyi şirket, pahalı fiyat"],
  "fiyatlanamaz": ["neutral", "Fiyatlanamaz"], "fiyat verisi yok": ["neutral", "Fiyat verisi yok"],
  "degerlendirilemez": ["neutral", "Değerlendirilemez"], "yatirim yapilamaz": ["critical", "Yatırım yapılamaz"],
};
const REGIME = {
  up: ["Yükseliş piyasası", "enstrümanların %60'ından fazlası 200 günlük ortalamasının üstünde"],
  mixed: ["Kararsız piyasa", "%40 ile %60 arası"],
  down: ["Düşüş piyasası", "%40'ından azı 200 günlük ortalamasının üstünde"],
};

function Segments({ options, value, onChange, label, className = "filters" }) {
  return (
    <div className={className} role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.key} className={`seg ${value === o.key ? "on" : ""}`}
                aria-pressed={value === o.key} onClick={() => onChange(o.key)}>
          {o.label}{o.count != null && <> <span className="num dim">{o.count}</span></>}
        </button>
      ))}
    </div>
  );
}

// Every position here is a purchase; the badge says so, so that buying a
// dip is never read as a bet on a fall.
const Side = () => (
  <span className="chip side" title="Alış yönlü işlem: önce alınır, sonra satılır">▲ Alış</span>
);

function Status({ state, closing, days }) {
  if (state === "pending") return <span className="chip s-good">Yeni sinyal · yarın açılışta alınır</span>;
  if (closing) return <span className="chip s-warning">Yarın açılışta satılır · {days}. gün</span>;
  return <span className="chip s-accent">Pozisyonda · {days}. gün</span>;
}

function Field({ label, children }) {
  return (
    <div className="field">
      <div className="micro">{label}</div>
      <div className="num">{children}</div>
    </div>
  );
}

/* One position or one fresh signal, as labelled figures rather than a
   sentence: what was paid, where it stands, where it is cut. */
function SignalCard({ s, d, index, onOpen, account, budget }) {
  const pending = s.state === "pending";
  const z = sizing(s, account, budget, d);
  return (
    <button className="sigcard rise" style={{ "--i": index }} onClick={() => onOpen(s.instrument)}>
      <div className="sigcard-top">
        <span className="title">{s.instrument}</span>
        {s.name !== s.instrument && <span className="dim small">{s.name}</span>}
        <Side />
        <span style={{ marginLeft: "auto" }}>
          <Status state={s.state} closing={s.closing} days={s.days} />
        </span>
      </div>
      <div className="fields">
        <Field label={pending ? "Alış" : `Alış · ${shortDay(s.entry)}`}>
          {pending ? "yarın açılışta" : price(s.entry_price)}
        </Field>
        <Field label="Son fiyat">{price(s.exit_price)}</Field>
        <Field label="Kâr / zarar">
          {pending ? "–" : (
            <span className={`s-${tone(s.net)}`}>
              {pct(s.net)} <span className="dim">({inR(s.r, 1)})</span>
            </span>
          )}
        </Field>
        <Field label="Zarar kes (stop)">{price(s.stop_now ?? s.stop)}</Field>
        <Field label="Risk (1R)">fiyatın {riskOf(s.risk)}'i</Field>
        <Field label="Tam 1R için pozisyon">
          {z ? <span className={z.want > 1 ? "s-warning" : ""}>hesabın {share(z.want)}'i</span> : "–"}
        </Field>
      </div>
      {z && (
        <div className="micro sigcard-foot">
          {z.units != null && (z.units > 0 ? (
            <span className="num">
              {count(z.units)} adet = {money(z.cost, d.currency)}; stop olursa komisyonla{" "}
              −{money(z.loss, d.currency)} ({inR(-z.loss / (account * budget), 2)}).{" "}
            </span>
          ) : <span className="s-warning">Bu riskle bir adet bile alınamıyor. </span>)}
          {z.want > 1 && (
            <span className="s-warning">
              Kaldıraçsız tam 1R alınamaz: pozisyon hesaptan büyük; küçültülürse risk 1R'nin altına iner.{" "}
            </span>
          )}
          {s.wide_stop && <span className="s-warning">Stop geniş (fiyatın %15'inden uzak). </span>}
          {!pending && s.exit_price > 0 && (s.stop_now ?? s.stop) > 0
            && 1 - (s.stop_now ?? s.stop) / s.exit_price > Math.max(1.5 * s.risk, 0.02) && (
            <span className="s-warning">
              Bu, alış günündeki büyüklüktür. Bugünkü fiyattan alınırsa stop fiyatın{" "}
              {riskOf(1 - (s.stop_now ?? s.stop) / s.exit_price)} altında kalır; aynı adetle stop olmak{" "}
              {inR(-(1 - (s.stop_now ?? s.stop) / s.exit_price) * s.exit_price / (s.risk * s.entry_price), 1)} eder.{" "}
            </span>
          )}
          {pending && <span>Stop ve adet tahmindir; gerçeği yarınki açılış fiyatından çıkar. </span>}
        </div>
      )}
      <div className="micro sigcard-foot">
        {s.agree?.length > 0 && <>Sinyali veren {s.agree.length} kural: {s.agree.join(", ")}. </>}
        Bu enstrümanda geçmişte {s.own.trades} işlem, {s.own.wins} kazanç
        {s.own.net != null && <>, işlem başı {pct(s.own.net)}</>}.
        <span className="dim"> · {s.title}</span>
      </div>
    </button>
  );
}

/* What a system did, period by period. Profit per trade is the number the
   list is chosen by; beside it the same result in R (the trade's initial
   risk as the unit), and the edge: the part a random purchase of the same
   length would not have made. */
function Record({ system, cost = 0 }) {
  const later = [["2026", system.after], ["Kural sonrası", system.forward]];
  // A rule that holds for months has closed only its early stop-outs of the
  // year; the same year with the positions still open valued at the last close.
  if (system.after_all && system.after_all.open > 0) {
    later.splice(1, 0, [`2026, açık ${system.after_all.open} pozisyon dahil`, system.after_all]);
  }
  const base = system.baseline;
  // What is left of the edge over a random purchase once a round trip is paid.
  const left = (edge) => (edge == null ? null : edge - 2 * cost);
  return (
    <div className="sigrecord">
      <div className="sighead micro">
        <span>Dönem</span><span>İşlem</span><span>Kazanan</span>
        <span>Ort. kazanç / kayıp</span><span>İşlem başı net</span>
        <span>R: ort. (kazanç / kayıp)</span><span>Rastgele alışa göre, komisyon sonrası</span>
      </div>
      {PERIODS.map(([key, label]) => {
        const p = system.periods[key];
        return (
          <div className="sigrow small" key={key}>
            <span>{label}</span>
            <span className="num">{p.trades?.toLocaleString("tr-TR") ?? "–"}</span>
            <span className="num">{share(p.win_rate)}</span>
            <span className="num">{pct(p.avg_win)} / {pct(p.avg_loss)}</span>
            <span className={`num s-${tone(p.expectancy)}`}>{pct(p.expectancy, 2)}</span>
            <span className="num">
              <span className={`s-${tone(p.avg_r)}`}>{inR(p.avg_r)}</span>
              {p.avg_r != null && (
                <span className="dim"> ({inR(p.avg_win_r, 1)} / {inR(p.avg_loss_r, 1)})</span>
              )}
            </span>
            <span className={`num s-${tone(left(p.edge))}`}>{pct(left(p.edge), 2)}</span>
            {base && (
              <>
                <span className="dim micro">seçim yapmadan, her sinyal</span>
                <span className="num dim">{base[key].trades?.toLocaleString("tr-TR") ?? "–"}</span>
                <span className="num dim">{share(base[key].win_rate)}</span>
                <span className="num dim">{pct(base[key].avg_win)} / {pct(base[key].avg_loss)}</span>
                <span className="num dim">{pct(base[key].expectancy, 2)}</span>
                <span className="num dim">{inR(base[key].avg_r)}</span>
                <span className="num dim">{pct(left(base[key].edge), 2)}</span>
              </>
            )}
          </div>
        );
      })}
      {later.map(([label, p]) => (
        <div className="sigrow small" key={label}>
          <span>{label}</span>
          <span className="num">{p.trades}</span>
          <span className="num">{p.trades ? share(p.wins / p.trades) : "–"}</span>
          <span className="num dim">–</span>
          <span className={`num s-${tone(p.net)}`}>{pct(p.net, 2)}</span>
          <span className={`num s-${tone(p.r)}`}>{inR(p.r)}</span>
          <span className="num dim">–</span>
        </div>
      ))}
    </div>
  );
}

function SystemCard({ system, startOpen = false, cost = 0 }) {
  const [open, setOpen] = useState(startOpen);
  const sealed = system.periods.sealed;
  return (
    <div className="cell" style={{ display: "block" }}>
      <button className="sigtitle" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span>
          <span className="title">{system.title}</span>
          {system.combined && system.members && (
            <span className="dim small"> · {system.members} kuralın ortak kararı</span>
          )}
          {system.status === "marked" && (
            <span className="chip s-warning" style={{ marginLeft: 8 }}>{system.chip || "2022–25'te tutmadı"}</span>
          )}
        </span>
        <span className="small" style={{ whiteSpace: "nowrap" }}>
          <span className={`num s-${tone(sealed.expectancy)}`}>{pct(sealed.expectancy, 2)}</span>
          <span className="dim"> işlem başı · {share(sealed.win_rate)} kazanan {open ? "⌃" : "⌄"}</span>
        </span>
      </button>
      {open && (
        <div className="fade" style={{ marginTop: 10 }}>
          <div className="small">{system.rule}</div>
          <div className="micro" style={{ margin: "6px 0 12px" }}>
            Alış, sinyalden sonraki açılışta yapılır. {system.stop_text}
            {` En çok ${system.max_days} işlem günü tutulur.`}
            {sealed.risk != null &&
              ` Stop mesafesi (1R) 2022–25'te ortalama fiyatın ${riskOf(sealed.risk)}'i; işlemlerin ${share(sealed.stopped)}'i stopla kapandı.`}
          </div>
          <Record system={system} cost={cost} />
        </div>
      )}
    </div>
  );
}

/* The independent judge's finding, stated before anything that could be
   read as a suggestion to trade: what an account that follows the
   algorithm made, against what holding the market made. */
function Verdict({ systems, currency }) {
  const rows = systems.filter((s) => s.performance);
  if (!rows.length) return null;
  const worth = rows.some((s) => s.performance.account.yearly > s.performance.holding.yearly);
  return (
    <div className={`group group-pad verdict ${worth ? "" : "no"}`}>
      <div className="small">
        <b>{worth ? "Dikkatle okunmalı." : "Bu liste işlem önerisi değildir: algoritma işlem yapmaya değmiyor."}</b>
      </div>
      {rows.map((s) => {
        const p = s.performance, f = p.funded;
        const base = f?.rows.find((r) => r.registered && r.idle === "bills");
        const best = f?.rows.filter((r) => r.idle === "index").slice(-1)[0];
        if (!base) {
          return (
            <div className="small" key={s.id} style={{ marginTop: 6 }}>
              {s.title}: {p.since}'den beri {p.slots} pozisyonluk bir hesap yılda{" "}
              <span className={`num s-${tone(p.account.yearly)}`}>{pct(p.account.yearly, 1)}</span> getirdi;
              aynı dönemde piyasayı olduğu gibi tutmak yılda{" "}
              <span className="num">{pct(p.holding.yearly, 1)}</span>. İşlem başı {inR(p.avg_r)}, kazanan{" "}
              {share(p.win_rate)}.
            </div>
          );
        }
        return (
          <div className="small" key={s.id} style={{ marginTop: 6 }}>
            <b>{s.title}:</b> {money(f.start, currency)} hesap, her işlemde hesabın %{f.risk * 100}'i riskte,
            pozisyon tam büyüklükte alınır ya da hiç alınmaz. {f.since}'den beri yılda{" "}
            <span className={`num s-${tone(base.yearly)}`}>{pct(base.yearly, 1)}</span>, en derin düşüş{" "}
            <span className="num">{pct(base.drawdown, 0)}</span>, ayda{" "}
            {base.trades_a_month.toFixed(1).replace(".", ",")} işlem.
            {best && (
              <> Boş para SPY'da ve taraf başına %{(best.cost * 100).toFixed(2).replace(".", ",")} maliyetle
                (varsayım, ölçülmedi; SPY emirleri de bu maliyetle sayıldı) yılda{" "}
                <span className="num">{pct(best.yearly, 1)}</span>,
                düşüş <span className="num">{pct(best.drawdown, 0)}</span>.</>
            )}{" "}
            {f.index ? "SPY'ı tutmak" : "Piyasayı tutmak"} yılda{" "}
            <span className="num">{pct((f.index || f.members).yearly, 1)}</span>, düşüş{" "}
            <span className="num">{pct((f.index || f.members).drawdown, 0)}</span>.
            {best?.against_index?.gap_without_best != null && best.yearly > f.index.yearly && (
              <> SPY'ın üstündeki fark {best.against_index.years} yılın {best.against_index.years_over}'inde var
                ve en iyi yılı ({best.against_index.best_year}) çıkınca yılda{" "}
                {pct(best.against_index.gap_without_best, 1)}; SPY yerine işlem yapmak için neden değil.</>
            )}{" "}
            Hesabın alabildiği işlemlerde işlem başı {inR(base.avg_r)}; her sinyal alınabilseydi {inR(p.avg_r)}.
          </div>
        );
      })}
      <div className="micro" style={{ marginTop: 8 }}>
        Bağımsız değerlendirme, 21 Kas 2026: bu kuralların kazancı piyasada bulunmanın getirisidir; en iyi
        satır, ölçülmemiş bir maliyet varsayımıyla, SPY ile aynı düzeyde ve daha derin düşüşle; hiçbiri SPY
        yerine işlem yapmaya değmez ve bir hesap sinyallerin çoğunu alamıyor.
        {currency === "TRY" && " BIST rakamları nominal liradır."} Ayrıntı "Performans" sekmesinde.
      </div>
    </div>
  );
}

function useCountUp(target, ms = 700) {
  const [v, setV] = useState(target);
  useEffect(() => {
    if (target == null || typeof window === "undefined"
        || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setV(target);
      return undefined;
    }
    let frame;
    const start = performance.now();
    const step = (now) => {
      const k = Math.min((now - start) / ms, 1);
      setV(target * (1 - (1 - k) ** 3));
      if (k < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, ms]);
  return v;
}

function Tile({ label, value, format, toneOf, hint }) {
  const shown = useCountUp(value);
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className={`num ${toneOf ? `s-${tone(value)}` : ""}`} style={{ fontSize: 24, fontWeight: 600 }}>
        {format(shown)}
      </div>
      {hint && <div className="micro" style={{ marginTop: 4 }}>{hint}</div>}
    </div>
  );
}

const BW = 720, BH = 190;

/* Average result of a trade in each year, in R. One measure, so one colour
   per sign; the years the algorithm was fitted on are drawn fainter and
   said to be so in words under the chart. */
function YearBars({ rows }) {
  const [hover, setHover] = useState(null);
  const top = Math.max(...rows.map((r) => Math.abs(r.avg_r)), 0.05) * 1.15;
  const left = 38, bottom = 20, plot = BH - bottom - 8;
  const zero = 8 + plot / 2;
  const step = (BW - left) / rows.length;
  const h = (v) => (Math.abs(v) / top) * (plot / 2);
  const at = hover != null ? rows[hover] : null;
  return (
    <div style={{ position: "relative" }} onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${BW} ${BH}`} width="100%" role="img"
           aria-label="Yıllara göre işlem başı ortalama sonuç, R olarak">
        {[top / 1.15, 0, -top / 1.15].map((g) => (
          <g key={g}>
            <line x1={left} x2={BW} y1={zero - (g / top) * (plot / 2)} y2={zero - (g / top) * (plot / 2)}
                  stroke="var(--hair)" strokeWidth="1" />
            <text x={left - 6} y={zero - (g / top) * (plot / 2) + 4} textAnchor="end"
                  fontSize="10" fill="var(--ink-3)">{inR(g, 1)}</text>
          </g>
        ))}
        {rows.map((r, i) => (
          <g key={r.year} onMouseEnter={() => setHover(i)}>
            <rect x={left + i * step} y={8} width={step} height={plot} fill="transparent" />
            <rect className="bar" style={{ "--i": i }}
                  x={left + i * step + 2} width={Math.max(step - 4, 2)} rx="3"
                  y={r.avg_r >= 0 ? zero - h(r.avg_r) : zero} height={Math.max(h(r.avg_r), 1)}
                  fill={`var(--${r.avg_r >= 0 ? "good" : "critical"})`}
                  opacity={r.fitted ? 0.35 : hover === i ? 1 : 0.9} />
            <text x={left + i * step + step / 2} y={BH - 6} textAnchor="middle" fontSize="10"
                  fill="var(--ink-3)">{`'${r.year.slice(2)}`}</text>
          </g>
        ))}
      </svg>
      {at && (
        <div className="tip" style={{
          left: `${Math.min(Math.max(((left + (hover + 0.5) * step) / BW) * 100, 18), 82)}%`,
          top: 0, transform: "translate(-50%, -100%)" }}>
          {at.year}{at.fitted ? " (öğrenme dönemi)" : ""} · {count(at.trades)} işlem · {share(at.win_rate)} kazanan
          · işlem başı {inR(at.avg_r)} ({pct(at.net, 2)})
        </div>
      )}
    </div>
  );
}

/* The questions an owner asks of an algorithm, answered from the years it
   was not fitted on. */
/* The algorithm as an account in the owner's terms: R a fixed sum, the
   position that sum over the stop's distance, taken in full or not at all.
   The reader chooses what an order costs and where idle money sits. */
function Funded({ f, currency }) {
  const keyOf = (r) => `${r.cost}-${r.ticket}`;
  const costs = [...new Map(f.rows.map((r) => [keyOf(r), r])).values()];
  const [cost, setCost] = useState(keyOf(costs[0]));
  const [idle, setIdle] = useState("bills");
  const [gate, setGate] = useState(false);
  const hasIndex = f.rows.some((r) => r.idle === "index");
  const hasGate = f.rows.some((r) => r.gate);
  const row = f.rows.find((r) => keyOf(r) === cost && r.idle === idle && Boolean(r.gate) === gate)
    || f.rows.find((r) => keyOf(r) === cost && Boolean(r.gate) === gate) || f.rows[0];
  const open = f.rows.find((r) => keyOf(r) === keyOf(row) && r.idle === row.idle && !r.gate);
  const bench = f.index || f.members;
  const benchName = f.index ? "SPY'ı tutmak" : "Piyasayı tutmak";
  return (
    <>
      <div className="section-title" style={{ marginTop: 26 }}>
        Senin tanımınla hesap <span className="dim">· 1R sabit tutar, tam büyüklük ya da hiç</span>
      </div>
      <div className="group group-pad">
        <div className="chart-head" style={{ flexWrap: "wrap", gap: 8 }}>
          <Segments label="Komisyon" value={keyOf(row)} onChange={setCost} className="filters tight"
                    options={costs.map((r) => ({
                      key: keyOf(r),
                      label: `%${(r.cost * 100).toFixed(2).replace(".", ",")}${r.ticket ? ` · en az ${String(r.ticket).replace(".", ",")} $` : ""}`,
                    }))} />
          {hasIndex && (
            <Segments label="Boş para" value={row.idle} onChange={setIdle} className="filters tight"
                      options={[{ key: "bills", label: "Boş para bonoda" }, { key: "index", label: "Boş para SPY'da" }]} />
          )}
          {hasGate && (
            <Segments label="Trend filtresi" value={row.gate ? "on" : "off"} onChange={(k) => setGate(k === "on")}
                      className="filters tight"
                      options={[{ key: "off", label: "Her piyasada alış" },
                                { key: "on", label: "Düşen piyasada alış yok" }]} />
          )}
        </div>
        <div className="tiles four" style={{ marginTop: 12 }}>
          <Tile label="Yıllık getiri" value={row.yearly} format={(v) => pct(v, 1)} toneOf
                hint={`denemeler ${pct(row.yearly_low, 1)} … ${pct(row.yearly_high, 1)}`} />
          <Tile label="En derin düşüş" value={row.drawdown} format={(v) => pct(v, 0)} />
          <Tile label={`${money(f.start, currency)} şuna döndü`} value={row.final} format={(v) => money(v, currency)}
                hint={`${benchName}: ${money(bench.final, currency)}`} />
          <Tile label="Ayda alınan işlem" value={row.trades_a_month} format={(v) => v.toFixed(1).replace(".", ",")}
                hint={`işlem başı ${inR(row.avg_r)} · ortalama %${Math.round(row.invested * 100)} yatırımda`} />
        </div>
        <div className="small" style={{ marginTop: 12 }}>
          <b>{benchName}:</b> yılda <span className="num">{pct(bench.yearly, 1)}</span>, en derin düşüş{" "}
          <span className="num">{pct(bench.drawdown, 0)}</span>.{" "}
          {row.yearly <= bench.yearly ? "Hesap bunun gerisinde."
            : Math.abs(row.yearly - bench.yearly) < 0.01
              ? `Hesap bununla aynı düzeyde (fark yılda ${pct(row.yearly - bench.yearly, 1)} puan)${row.drawdown < bench.drawdown ? ", düşüşü daha derin" : ""}.`
              : `Hesap getiride bunun üstünde${row.drawdown < bench.drawdown ? ", düşüşü daha derin" : ""}.`}
          {row.against_index?.gap_without_best != null && row.yearly > bench.yearly &&
            ` Üstünde olduğu yıl sayısı ${row.against_index.years_over} / ${row.against_index.years}; en iyi yılı (${row.against_index.best_year}) çıkınca fark yılda ${pct(row.against_index.gap_without_best, 1)}.`}
          {row.seeds_over_index != null &&
            ` Denemelerin %${Math.round(row.seeds_over_index * 100)}'i SPY'ın üstünde bitti; bu bir olasılık değildir, aynı geçmişin farklı sinyal sıralamalarıdır.`}
        </div>
        {row.gate && open && (
          <div className="small" style={{ marginTop: 8 }}>
            <b>Trend filtresi:</b> üyelerin %40'ından azı 200 günlük ortalamasının üstündeyken yeni alış
            yapılmaz. Filtresiz hâline göre yıllık getiri{" "}
            <span className="num">{pct(row.yearly - open.yearly, 1)}</span> puan, en derin düşüş{" "}
            <span className="num">{pct(open.drawdown, 0)}</span> yerine{" "}
            <span className="num">{pct(row.drawdown, 0)}</span>. Filtre çöküşteki alışları da toparlanmadaki
            alışları da keser; bu yıllara bakılarak bulundu ve denetlenmedi.
          </div>
        )}
        <div className="fundyears small num" style={{ marginTop: 12 }}>
          {Object.keys(row.by_year).map((y) => (
            <span key={y}>
              <span className="dim">{y}</span>{" "}
              <span className={`s-${tone(row.by_year[y])}`}>{pct(row.by_year[y], 0)}</span>
              <span className="dim"> / {pct(bench.by_year[y], 0)}</span>
            </span>
          ))}
        </div>
        <div className="micro" style={{ marginTop: 10 }}>
          Yıl yıl: hesap / {f.index ? "SPY" : "piyasa"}. Hesap {money(f.start, currency)} ile başlar, her işlemde
          başlangıcın %{f.risk * 100}'ini riske eder, pozisyona tavan koymaz; parası yetmeyen sinyali küçültmez,
          atlar. {f.seeds} denemenin ortancasıdır (aynı gün gelen sinyallerin sırası rastgele). Komisyon
          seçenekleri varsayımdır: gerçek aracının emir başı ücreti ve açılış fiyatındaki sapma ölçülmedi.
          {hasIndex && " \"Boş para SPY'da\": pozisyonda olmayan para endeks fonunda bekler ve fona her giriş çıkış aynı maliyetle sayılır; bu kısım algoritmanın değil endeksin getirisidir."}
          {" "}Bu yıllar algoritma seçilirken görülmüştür; ileriye dönük kanıt değildir.
        </div>
      </div>
    </>
  );
}

function Performance({ system, d }) {
  const p = system.performance;
  const [more, setMore] = useState(false);
  if (!p) {
    return <div className="group group-pad small dim">Bu algoritmanın 2017'den beri yeterli işlemi yok.</div>;
  }
  const wins = Math.round(p.win_rate * 100);
  const cost = d.cost_per_side;
  const good = p.by_instrument.filter((x) => x.avg_r > 0).length;
  const rows = more || p.by_instrument.length <= 12
    ? p.by_instrument : [...p.by_instrument.slice(0, 6), ...p.by_instrument.slice(-6)];
  const a = p.account;
  return (
    <div className="fade">
      <div className="section-title">Her sinyal alınsaydı (sınırsız para varsayımı)</div>
      <div className="group">
        <div className="tiles four">
          <Tile label={`İşlem (${p.since}'den beri)`} value={p.trades} format={count}
                hint={`yılda yaklaşık ${count(p.per_year)} sinyal`} />
          <Tile label="Kazanan işlem" value={p.win_rate} format={share}
                hint={`başabaş için gereken ${share(p.breakeven_win_rate)}`} />
          <Tile label="İşlem başı net kâr" value={p.net} format={(v) => pct(v, 2)} toneOf
                hint={`komisyon öncesi ${pct(p.gross, 2)}`} />
          <Tile label="İşlem başı R" value={p.avg_r} format={(v) => inR(v)} toneOf
                hint={`1R = fiyatın ${riskOf(p.risk)}'i · her sinyal alınsa toplam ${inR(p.sum_r, 0)}`} />
        </div>
      </div>

      <div className="group group-pad" style={{ marginTop: 14 }}>
        <div className="small">
          <b>100 işlemde:</b> {wins} tanesi kazanır, ortalama{" "}
          <span className="s-good num">{pct(p.avg_win)}</span> ({inR(p.avg_win_r, 1)}); {100 - wins} tanesi
          kaybeder, ortalama <span className="s-critical num">{pct(p.avg_loss)}</span> ({inR(p.avg_loss_r, 1)}).
          {p.avg_win < -p.avg_loss
            ? " Kazançlar kayıplardan küçük; sistem kazanan oranıyla ayakta duruyor."
            : " Kazançlar kayıplardan büyük; sistem az sayıda büyük kazançla ayakta duruyor."}
        </div>
        <div className="micro" style={{ marginTop: 8 }}>
          Ortalama işlem {p.avg_days.toFixed(1).replace(".", ",")} gün sürer. İşlemlerin {share(p.stopped)}'i
          stopla kapandı; {share(p.gapped)}'inde fiyat stopun altında açıldı (kayıp 1R'den büyük). En kötü
          işlem {pct(p.worst)}, en iyi {pct(p.best)}.
        </div>
      </div>

      {p.funded && p.funded.rows.length > 0 && <Funded key={system.id} f={p.funded} currency={d.currency} />}

      <div className="section-title" style={{ marginTop: 26 }}>
        Eski hesap <span className="dim">· 5 pozisyon, her biri en çok hesabın beşte biri</span>
      </div>
      <div className="group">
        <div className="tiles four">
          <Tile label="Yıllık getiri" value={a.yearly} format={(v) => pct(v, 1)} toneOf />
          <Tile label="En derin düşüş" value={a.drawdown} format={(v) => pct(v, 0)} />
          <Tile label="Yılda alınan işlem" value={a.trades_per_year} format={count}
                hint={`${count(a.offered_per_year)} sinyalden`} />
          <Tile label="Üst üste en çok kayıp" value={a.longest_losing_run} format={count} hint="işlem" />
        </div>
      </div>
      <div className="group group-pad" style={{ marginTop: 14 }}>
        <div className="small">
          <b>Aynı dönemde piyasayı olduğu gibi tutmak:</b> yılda{" "}
          <span className="num">{pct(p.holding.yearly, 1)}</span>, en derin düşüş{" "}
          <span className="num">{pct(p.holding.drawdown, 0)}</span>.{" "}
          {a.yearly > p.holding.yearly
            ? "Algoritma bunu geçti."
            : "Algoritma bunun gerisinde kaldı; bu hâliyle işlem yapmaya değmez."}
        </div>
      </div>
      <div className="section-foot">
        Hesap: aynı anda en çok {p.slots} pozisyon, her biri hesabın en çok %{d.position_cap * 100}'si, her
        işlemde hesabın %{d.risk_per_trade * 100}'i riskte; yer yokken gelen sinyal alınmaz. Tavan yüzünden
        stopu fiyatın {riskOf(d.risk_per_trade / d.position_cap)}'inden yakın olan işlemler 1R'den az riske
        eder; yukarıdaki işlem başı R ise her işlemi tam 1R sayar, yani iki bölüm aynı işlemleri aynı
        büyüklükte anlatmaz. {p.since}'den{" "}
        {day(p.through)} tarihine, komisyon dahil. Sermayenin ortalama {share(a.invested)}'i yatırımdaydı.
        Düşüş kapanan işlemlerden hesaplanır; gün içindeki en kötü an daha derindir. "Piyasayı tutmak":
        her gün listedeki bütün enstrümanlar eşit ağırlıkla, komisyonsuz.
        {d.currency === "TRY" && " Getiri nominal liradır; enflasyon düşülmemiştir."}
      </div>

      <div className="section-title" style={{ marginTop: 26 }}>Yıllara göre</div>
      <div className="group group-pad">
        <YearBars rows={p.by_year} />
        <div className="micro" style={{ marginTop: 6 }}>
          Çubuk, o yıl açılan işlemlerin ortalama sonucudur (R). Soluk yıllar algoritmanın öğrenildiği
          dönemdir ve yukarıdaki özetlerin hiçbirinde sayılmaz.
        </div>
      </div>

      <div className="section-title" style={{ marginTop: 26 }}>Piyasanın durumuna göre</div>
      <div className="group">
        <div className="perfrow sighead micro">
          <span>Sinyal günü</span><span>İşlem</span><span>Kazanan</span><span>İşlem başı net</span><span>R</span>
        </div>
        {p.by_regime.map((r) => (
          <div className="perfrow small" key={r.regime}>
            <span>{REGIME[r.regime][0]} <span className="dim micro">· {REGIME[r.regime][1]}</span></span>
            <span className="num">{count(r.trades)}</span>
            <span className="num">{share(r.win_rate)}</span>
            <span className={`num s-${tone(r.net)}`}>{pct(r.net, 2)}</span>
            <span className={`num s-${tone(r.avg_r)}`}>{inR(r.avg_r)}</span>
          </div>
        ))}
      </div>

      <div className="section-title" style={{ marginTop: 26 }}>Komisyon değişirse</div>
      <div className="group">
        <div className="perfrow sighead micro">
          <span>Tek yön maliyet (komisyon + alış-satış farkı)</span><span /><span>Kazanan</span>
          <span>İşlem başı net</span><span />
        </div>
        {p.costs.map((c) => (
          <div className="perfrow small" key={c.per_side}>
            <span>
              %{(c.per_side * 100).toFixed(2).replace(".", ",")}
              {Math.abs(c.per_side - cost) < 1e-9 && (
                <span className="chip s-accent" style={{ marginLeft: 8 }}>hesaplarda kullanılan</span>
              )}
            </span>
            <span />
            <span className="num">{share(c.win_rate)}</span>
            <span className={`num s-${tone(c.net)}`}>{pct(c.net, 2)}</span>
            <span />
          </div>
        ))}
      </div>

      <div className="section-title" style={{ marginTop: 26 }}>
        Enstrümandan enstrümana{" "}
        <span className="dim">· {p.by_instrument.length} enstrümanın {good} tanesi artıda</span>
      </div>
      <div className="group">
        <div className="perfrow sighead micro">
          <span>Enstrüman (en az 10 işlem)</span><span>İşlem</span><span>Kazanan</span>
          <span>İşlem başı net</span><span>R</span>
        </div>
        {rows.map((r, i) => (
          <div className="perfrow small" key={r.instrument}
               style={!more && p.by_instrument.length > 12 && i === 6
                 ? { borderTop: "2px solid var(--hair)" } : undefined}>
            <span>
              {r.instrument}
              {r.name !== r.instrument && <span className="dim micro"> · {r.name}</span>}
            </span>
            <span className="num">{count(r.trades)}</span>
            <span className="num">{share(r.win_rate)}</span>
            <span className={`num s-${tone(r.net)}`}>{pct(r.net, 2)}</span>
            <span className={`num s-${tone(r.avg_r)}`}>{inR(r.avg_r)}</span>
          </div>
        ))}
        {p.by_instrument.length > 12 && (
          <button className="listbtn more" onClick={() => setMore(!more)}>
            {more ? "Yalnızca en iyi ve en kötü 6'yı göster" : `Tümünü göster (${p.by_instrument.length})`}
          </button>
        )}
      </div>
      <div className="section-foot">
        {d.market === "sp500"
          ? "Bu sayfa, 2017'den beri endekste bulunmuş bütün şirketler üzerindedir; endeksten çıkanlar dahildir."
          : "Bu sayfa bugün işlem gören enstrümanlar üzerindedir; listeden çıkmış olanlar yoktur, bu yüzden sonuçlar gerçekte olacağından iyi görünür."}
        {" "}"Her sinyal alınsa" toplamı hiçbir hesabın ulaşamayacağı bir üst sınırdır.
      </div>
    </div>
  );
}

const W = 720, H = 300, PL = 6, PR = 52, PT = 12, PB = 22;
const RANGES = [{ key: 60, label: "3 ay" }, { key: 125, label: "6 ay" }, { key: 250, label: "1 yıl" },
                { key: 750, label: "3 yıl" }];

/* Daily candles: body from open to close, wick from low to high, green
   when the day closed up. A trade is the band from its purchase to its
   sale, with its stop as a dashed line while it is open. */
function CandleChart({ prices, trades, through }) {
  const [hover, setHover] = useState(null);
  const [range, setRange] = useState(125);
  const box = useRef(null);
  const view = useMemo(() => prices.slice(-range), [prices, range]);
  const index = useMemo(() => new Map(view.map((p, i) => [p[0], i])), [view]);
  if (view.length < 2) return null;
  const held = trades.find((t) => t.entry && !t.exit);
  const stop = held ? held.stop_now ?? held.stop : null;
  let lo = Math.min(...view.map((p) => p[3])), hi = Math.max(...view.map((p) => p[2]));
  if (stop != null && stop > lo * 0.7) lo = Math.min(lo, stop);
  const pad = (hi - lo) * 0.06 || 1;
  lo -= pad; hi += pad;
  const step = (W - PL - PR) / view.length;
  const x = (i) => PL + (i + 0.5) * step;
  const y = (v) => PT + (1 - (v - lo) / (hi - lo)) * (H - PT - PB);
  const body = Math.max(Math.min(step * 0.7, 9), 1);
  const first = view[0][0];
  const bands = trades
    .filter((t) => t.entry && (t.exit || through) >= first)
    .map((t) => {
      const a = index.get(t.entry) ?? 0;
      const b = t.exit ? index.get(t.exit) ?? view.length - 1 : view.length - 1;
      return { t, a, b: Math.max(b, a) };
    });
  const at = hover ?? view.length - 1;
  const inside = bands.find((b) => at >= b.a && at <= b.b);
  const grid = [0.1, 0.35, 0.6, 0.85].map((k) => lo + (hi - lo) * k);
  const open = bands.find((b) => !b.t.exit);

  function onMove(e) {
    const r = box.current.getBoundingClientRect();
    const rel = ((e.clientX - r.left) / r.width) * W;
    setHover(Math.max(0, Math.min(view.length - 1, Math.floor((rel - PL) / step))));
  }
  const bar = view[at];

  return (
    <>
      <div className="chart-head">
        <div className="micro num">
          {day(bar[0])} · Açılış {price(bar[1])} · Yüksek {price(bar[2])} · Düşük {price(bar[3])} ·{" "}
          <span className={`s-${bar[4] >= bar[1] ? "good" : "critical"}`}>Kapanış {price(bar[4])}</span>
        </div>
        <Segments label="Aralık" value={range} onChange={(k) => { setRange(k); setHover(null); }}
                  options={RANGES} className="filters tight" />
      </div>
      <div ref={box} style={{ position: "relative" }} onMouseMove={onMove}
           onMouseLeave={() => setHover(null)}>
        <svg key={range} viewBox={`0 0 ${W} ${H}`} width="100%" role="img"
             aria-label={`Son ${view.length} işlem gününün mum grafiği ve ${bands.length} işlem`}>
          {grid.map((g) => (
            <g key={g}>
              <line x1={PL} x2={W - PR} y1={y(g)} y2={y(g)} stroke="var(--hair)" strokeWidth="1" />
              <text x={W - PR + 6} y={y(g) + 4} fontSize="10" fill="var(--ink-3)">{price(g)}</text>
            </g>
          ))}
          {bands.map(({ t, a, b }, i) => (
            <g key={i} className="fade">
              <rect x={x(a) - step / 2} width={Math.max(x(b) - x(a) + step, 2)} y={PT}
                    height={H - PT - PB} fill={`var(--${t.exit ? tone(t.net) : "accent"})`} opacity="0.1" />
              <path d={`M${x(a) - 5},${H - PB + 11} L${x(a) + 5},${H - PB + 11} L${x(a)},${H - PB + 3} Z`}
                    fill={`var(--${t.exit ? tone(t.net) : "accent"})`} />
            </g>
          ))}
          {view.map((p, i) => {
            const up = p[4] >= p[1];
            const top = y(Math.max(p[1], p[4])), bottom = y(Math.min(p[1], p[4]));
            return (
              <g key={p[0]} className="candle" style={{ "--d": `${(i / view.length) * 500}ms` }}
                 fill={`var(--${up ? "good" : "critical"})`} stroke={`var(--${up ? "good" : "critical"})`}>
                <line x1={x(i)} x2={x(i)} y1={y(p[2])} y2={y(p[3])} strokeWidth="1" />
                <rect x={x(i) - body / 2} width={body} y={top} height={Math.max(bottom - top, 1)}
                      stroke="none" rx={body > 4 ? 1 : 0} />
              </g>
            );
          })}
          {open && stop != null && stop > lo && (
            <g className="fade">
              <line x1={x(open.a)} x2={W - PR} y1={y(stop)} y2={y(stop)} stroke="var(--critical)"
                    strokeWidth="1.5" strokeDasharray="5 4" />
              <text x={W - PR + 6} y={y(stop) + 4} fontSize="10" fill="var(--ink-2)">stop</text>
            </g>
          )}
          {hover !== null && (
            <line x1={x(at)} x2={x(at)} y1={PT} y2={H - PB} stroke="var(--ink-3)" strokeWidth="1" />
          )}
        </svg>
        <div className="micro" style={{ display: "flex", justifyContent: "space-between", paddingRight: 52 }}>
          <span>{day(view[0][0])}</span><span>{day(view[view.length - 1][0])}</span>
        </div>
        {hover !== null && inside && (
          <div className="tip" style={{
            left: `${Math.min(Math.max((x(at) / W) * 100, 18), 82)}%`, top: 0,
            transform: "translate(-50%, -100%)" }}>
            {inside.t.exit
              ? `Alış ${shortDay(inside.t.entry)} · satış ${shortDay(inside.t.exit)} · ${pct(inside.t.net)} (${inR(inside.t.r, 1)})`
              : `Alış ${shortDay(inside.t.entry)} · açık · ${pct(inside.t.net)} (${inR(inside.t.r, 1)})`}
          </div>
        )}
      </div>
    </>
  );
}

const RW = 720, RH = 360;

/* One trade replayed bar by bar: the bars before the signal, the signal's
   close, the purchase at the next open with the position tool laid over the
   chart (red from the entry down to the stop, green above it, a line at
   every R), each day of the hold, and the sale. The reader moves the bars. */
function TradeReplay({ prices, trade: t, title, currency, cost, onClose }) {
  const [accountText] = useStored(currency === "TRY" ? "account-try" : "account-usd");
  const [riskText] = useStored("risk-percent");
  const index = useMemo(() => new Map(prices.map((p, i) => [p[0], i])), [prices]);
  const a = index.get(t.entry);
  const s = index.get(t.signal) ?? a - 1;
  const b = t.exit ? index.get(t.exit) ?? prices.length - 1 : prices.length - 1;
  const from = Math.max(0, s - 30), to = Math.min(prices.length - 1, b + 5);
  const view = useMemo(() => prices.slice(from, to + 1), [prices, from, to]);
  const is = s - from, ia = a - from, ib = b - from;
  const [shown, setShown] = useState(is);
  const [playing, setPlaying] = useState(false);
  useEffect(() => { setShown(is); setPlaying(false); }, [t.signal, t.entry, is]);
  useEffect(() => {
    if (!playing) return undefined;
    if (shown >= view.length - 1) { setPlaying(false); return undefined; }
    const id = setTimeout(() => setShown((v) => Math.min(v + 1, view.length - 1)), 650);
    return () => clearTimeout(id);
  }, [playing, shown, view.length]);

  const entry = t.entry_price, stop = t.stop;
  const unit = stop != null ? Math.max(entry - stop, entry * MIN_STOP) : null;
  let lo = Math.min(...view.map((p) => p[3])), hi = Math.max(...view.map((p) => p[2]));
  if (stop != null) { lo = Math.min(lo, stop); hi = Math.max(hi, entry + 2 * unit); }
  const pad = (hi - lo) * 0.05 || 1;
  lo -= pad; hi += pad;
  const step = (RW - PL - PR) / view.length;
  const x = (i) => PL + (i + 0.5) * step;
  const y = (v) => PT + (1 - (v - lo) / (hi - lo)) * (RH - PT - PB);
  const body = Math.max(Math.min(step * 0.7, 11), 1);
  const bar = view[shown];
  const inTrade = shown >= ia;
  const over = t.exit && shown >= ib;
  const right = x(Math.min(shown, ib)) + step / 2;
  const ladder = [];
  if (unit) for (let k = 1; entry + k * unit < hi; k += 1) ladder.push(k);
  const account = amount(accountText);
  const budget = (amount(riskText) ?? 1) / 100;
  const units = account && unit ? Math.floor((account * budget) / unit) : null;
  const closeR = unit ? (bar[4] - entry) / unit : null;
  const move = (n) => { setPlaying(false); setShown((v) => Math.max(0, Math.min(view.length - 1, v + n))); };

  let story;
  if (shown < is) story = "İşlemden önce. Kural henüz sinyal vermedi.";
  else if (shown === is && is < ia) {
    story = `Sinyal günü. Kapanışta koşullar sağlandı${t.agree?.length ? ` (${t.agree.join(", ")})` : ""}. Alış emri ertesi günün açılışına verilir.`;
  } else if (shown === ia && !(over && ib === ia)) {
    story = `Alış: açılışta ${price(entry)}.${stop != null ? ` Stop ${price(stop)}, alışın ${riskOf(t.risk)} altı; aradaki fark 1R.` : ""} Gün ${price(bar[4])} kapandı.`;
  } else if (!over) {
    story = `Pozisyonda, ${shown - ia + 1}. gün. Kapanış ${price(bar[4])}: ${pct(bar[4] / entry - 1)}${closeR != null ? ` (${inR(closeR, 2)}, komisyon öncesi)` : ""}.${stop != null ? ` Günün en düşüğü stopun ${pct(bar[3] / stop - 1)} üstünde kaldı.` : ""}`;
  } else if (shown === ib) {
    const how = t.reason === "stop"
      ? (t.gapped ? "fiyat stopun altında açıldı, açılıştan satıldı" : "gün içinde stop seviyesine değdi, o fiyattan satıldı")
      : t.reason === "exit" ? "çıkış kuralı bir önceki kapanışta oluştu, açılışta satıldı"
        : t.reason === "time" ? "süre doldu, açılışta satıldı" : (REASON[t.reason] || "").toLowerCase();
    story = `Satış: ${price(t.exit_price)}; ${how}. Sonuç komisyon sonrası ${pct(t.net)} (${inR(t.r, 2)}).`;
  } else story = `İşlem kapandı: ${pct(t.net)} (${inR(t.r, 2)}). Sonraki günler yalnız bağlam için.`;

  return (
    <div className="group group-pad replay" tabIndex={0}
         onKeyDown={(e) => { if (e.key === "ArrowRight") move(1); if (e.key === "ArrowLeft") move(-1); }}>
      <div className="chart-head">
        <div className="small">
          <b>Adım adım</b> <span className="dim">· {title} · </span><Side />{" "}
          <span className="dim">alış {day(t.entry)}</span>
        </div>
        <button className="link" onClick={onClose} style={{ fontSize: 13 }}>Kapat</button>
      </div>
      <div className="micro num" style={{ marginBottom: 6 }}>
        {day(bar[0])} · Açılış {price(bar[1])} · Yüksek {price(bar[2])} · Düşük {price(bar[3])} ·{" "}
        <span className={`s-${bar[4] >= bar[1] ? "good" : "critical"}`}>Kapanış {price(bar[4])}</span>
      </div>
      <svg viewBox={`0 0 ${RW} ${RH}`} width="100%" role="img"
           aria-label={`${title}: ${day(t.entry)} alışının mum mum yeniden oynatımı`}>
        {[0.1, 0.35, 0.6, 0.85].map((k) => lo + (hi - lo) * k).map((g) => (
          <g key={g}>
            <line x1={PL} x2={RW - PR} y1={y(g)} y2={y(g)} stroke="var(--hair)" strokeWidth="1" />
            <text x={RW - PR + 6} y={y(g) + 4} fontSize="10" fill="var(--ink-3)">{price(g)}</text>
          </g>
        ))}
        {inTrade && (
          <g>
            {unit && (
              <>
                <rect x={x(ia) - step / 2} width={Math.max(right - x(ia) + step / 2, 2)} y={y(entry)}
                      height={y(stop) - y(entry)} fill="var(--critical)" opacity="0.16" />
                <rect x={x(ia) - step / 2} width={Math.max(right - x(ia) + step / 2, 2)}
                      y={y(entry + ladder.length * unit || entry)}
                      height={y(entry) - y(entry + ladder.length * unit || entry)}
                      fill="var(--good)" opacity="0.13" />
                <line x1={x(ia) - step / 2} x2={RW - PR} y1={y(stop)} y2={y(stop)} stroke="var(--critical)"
                      strokeWidth="1.5" strokeDasharray="5 4" />
                <text x={RW - PR + 6} y={y(stop) + 4} fontSize="10" fill="var(--critical)">stop −1R</text>
                {ladder.map((k) => (
                  <g key={k}>
                    <line x1={x(ia) - step / 2} x2={RW - PR} y1={y(entry + k * unit)} y2={y(entry + k * unit)}
                          stroke="var(--good)" strokeWidth="1" strokeDasharray="2 4" />
                    <text x={RW - PR + 6} y={y(entry + k * unit) + 4} fontSize="10" fill="var(--good)">+{k}R</text>
                  </g>
                ))}
              </>
            )}
            <line x1={x(ia) - step / 2} x2={RW - PR} y1={y(entry)} y2={y(entry)} stroke="var(--ink)"
                  strokeWidth="1.2" />
            <text x={RW - PR + 6} y={y(entry) + 4} fontSize="10" fill="var(--ink)">alış</text>
          </g>
        )}
        {view.slice(0, shown + 1).map((p, i) => {
          const up = p[4] >= p[1];
          const top = y(Math.max(p[1], p[4])), bottom = y(Math.min(p[1], p[4]));
          return (
            <g key={p[0]} fill={`var(--${up ? "good" : "critical"})`} stroke={`var(--${up ? "good" : "critical"})`}
               opacity={i === shown ? 1 : 0.85}>
              <line x1={x(i)} x2={x(i)} y1={y(p[2])} y2={y(p[3])} strokeWidth="1" />
              <rect x={x(i) - body / 2} width={body} y={top} height={Math.max(bottom - top, 1)} stroke="none"
                    rx={body > 4 ? 1 : 0} />
            </g>
          );
        })}
        {shown >= is && is < ia && (
          <text x={x(is)} y={RH - PB + 14} fontSize="10" textAnchor="middle" fill="var(--ink-2)">sinyal</text>
        )}
        {inTrade && (
          <path d={`M${x(ia) - 6},${y(entry) + 12} L${x(ia) + 6},${y(entry) + 12} L${x(ia)},${y(entry) + 2} Z`}
                fill="var(--accent)" />
        )}
        {over && (
          <path d={`M${x(ib) - 6},${y(t.exit_price) - 12} L${x(ib) + 6},${y(t.exit_price) - 12} L${x(ib)},${y(t.exit_price) - 2} Z`}
                fill={`var(--${tone(t.net)})`} />
        )}
        <line x1={x(shown)} x2={x(shown)} y1={PT} y2={RH - PB} stroke="var(--ink-3)" strokeWidth="1"
              strokeDasharray="2 3" />
      </svg>
      <div className="replay-controls">
        <button className="seg" onClick={() => { setPlaying(false); setShown(0); }} aria-label="Başa dön">⏮</button>
        <button className="seg" onClick={() => move(-1)} disabled={shown === 0}>‹ Geri</button>
        <button className="seg on" onClick={() => move(1)} disabled={shown >= view.length - 1}>İleri ›</button>
        <button className="seg" onClick={() => setPlaying(!playing)} disabled={shown >= view.length - 1}>
          {playing ? "⏸ Durdur" : "▶ Oynat"}
        </button>
        <button className="seg" onClick={() => { setPlaying(false); setShown(view.length - 1); }}
                aria-label="Sona git">⏭</button>
        <span className="micro num">mum {shown + 1} / {view.length} · klavyede ← →</span>
      </div>
      <div className="small" style={{ marginTop: 10 }}>{story}</div>
      <div className="fields" style={{ marginTop: 12 }}>
        <Field label="Sinyal">{shortDay(t.signal)}</Field>
        <Field label="Alış">{shown >= ia ? price(entry) : "–"}</Field>
        <Field label="Stop · 1R">
          {shown >= ia && stop != null ? <>{price(stop)} <span className="dim">· {riskOf(t.risk)}</span></> : "–"}
        </Field>
        <Field label={over ? "Satış" : "Şu anki kapanış"}>{over ? price(t.exit_price) : price(bar[4])}</Field>
        <Field label={over ? "Sonuç (net)" : "Açık kâr / zarar"}>
          {over ? <span className={`s-${tone(t.net)}`}>{pct(t.net)} ({inR(t.r, 2)})</span>
            : inTrade ? <span className={`s-${tone(bar[4] - entry)}`}>
                {pct(bar[4] / entry - 1)}{closeR != null && <> ({inR(closeR, 2)})</>}
              </span> : "–"}
        </Field>
        <Field label={units != null ? `${count(units)} adetle` : "Hesap girilmedi"}>
          {units == null ? "–" : !inTrade ? money(units * entry, currency)
            : <span className={`s-${tone((over ? t.exit_price : bar[4]) - entry)}`}>
                {((over ? t.exit_price : bar[4]) - entry) >= 0 ? "+" : "−"}
                {money(Math.abs(units * ((over ? t.exit_price : bar[4]) - entry)), currency)}
              </span>}
        </Field>
      </div>
      <div className="micro" style={{ marginTop: 10 }}>
        Kırmızı bölge alıştan stopa kadar olan mesafedir (1R); yeşil bölge kâr tarafı, kesikli çizgiler her
        R'yi gösterir. Kuralın sabit bir kâr hedefi yoktur: çıkış kuralı, süre sınırı ya da stop hangisi önce
        gelirse o kapatır. Uygulamadaki kuralların hepsi alış yönlüdür; açığa satış işlemi yoktur.
        {units != null && ` Adet, hesabının %${(budget * 100).toFixed(1).replace(".", ",")}'i riske edilerek hesaplandı; tutar komisyon öncesidir${cost ? ` (taraf başına %${(cost * 100).toFixed(2).replace(".", ",")})` : ""}.`}
      </div>
    </div>
  );
}

function Journal({ market, instrument, onCompany }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const [pick, setPick] = useState(null);
  const [all, setAll] = useState(false);
  const [single, setSingle] = useState(false);
  const [replay, setReplay] = useState(null);
  const known = useMemo(() => new Set((d?.prices || []).map((p) => p[0])), [d]);

  useEffect(() => {
    let live = true;
    setD(null); setError(null); setPick(null); setAll(false); setSingle(false); setReplay(null);
    fetch(`/api/signals/${market}/${encodeURIComponent(instrument)}`)
      .then(async (r) => {
        const body = await r.json();
        if (!live) return;
        if (!r.ok) setError(body.detail || "yüklenemedi");
        else setD(body);
      })
      .catch((e) => live && setError(String(e)));
    return () => { live = false; };
  }, [market, instrument]);

  // A link can open one trade's replay directly: ?r=<its entry date>.
  useEffect(() => {
    if (!d) return;
    const want = new URLSearchParams(window.location.search).get("r");
    if (!want) return;
    for (const s of d.systems.filter((x) => x.combined)) {
      const t = s.trades.find((x) => x.entry === want);
      if (t) { setPick(s.id); setReplay(t); return; }
    }
  }, [d]);

  if (error) return <div className="group group-pad small">{error}</div>;
  if (!d) return <div className="small dim" style={{ marginTop: 24 }}>Yükleniyor…</div>;
  if (!d.systems.length) {
    return <div className="group group-pad small">Bu enstrümanda hiçbir kural işlem açmamış.</div>;
  }
  const joint = d.systems.filter((s) => s.combined);
  const singles = d.systems.filter((s) => !s.combined);
  const system = d.systems.find((s) => s.id === pick) || joint.find((s) => s.state !== "flat")
    || joint[0] || d.systems.find((s) => s.state !== "flat" && s.status === "listed") || d.systems[0];
  const rows = all ? system.trades : system.trades.slice(0, 10);
  const own = system.own;
  const chips = (list) => list.map((s) => ({
    key: s.id, count: s.own.trades, label: `${s.state === "flat" ? "" : "● "}${s.title}`,
  }));
  const now = joint.find((s) => s.state !== "flat");
  const last = now?.trades[0];
  const f = d.fundamental;

  return (
    <div className="fade">
      <div style={{ margin: "8px 0 18px" }}>
        <div className="display" style={{ fontSize: 30 }}>{d.instrument}</div>
        <div className="lead">
          {d.name !== d.instrument ? d.name : null}
          {market === "sp500" && (
            <button className="link" style={{ marginLeft: d.name !== d.instrument ? 10 : 0 }}
                    onClick={() => onCompany(d.instrument)}>
              Şirket sayfası ›
            </button>
          )}
        </div>
      </div>

      <div className="group group-pad sigsummary">
        <div>
          <div className="label micro">Kısa vade · günler, haftalar</div>
          {joint.length === 0 && <div className="small">Bu piyasada birleşik algoritma yok.</div>}
          {joint.length > 0 && !now && (
            <div className="small">
              Şu an sinyal yok.
              <div className="micro" style={{ marginTop: 4 }}>
                Geçmişte {joint.map((s) =>
                  `${s.title}: ${s.own.trades} işlem, ${s.own.wins} kazanç`).join(" · ")}.
              </div>
            </div>
          )}
          {now && (
            <div className="small">
              <Side /> <Status state={now.state} closing={last.closing} days={last.days} />
              <div className="fields two" style={{ marginTop: 10 }}>
                <Field label="Alış">{last.entry ? price(last.entry_price) : "yarın açılışta"}</Field>
                <Field label="Kâr / zarar">
                  {last.entry
                    ? <span className={`s-${tone(last.net)}`}>{pct(last.net)} ({inR(last.r, 1)})</span> : "–"}
                </Field>
                <Field label="Zarar kes (stop)">{price(last.stop_now ?? last.stop)}</Field>
                <Field label="Riske edilen (1R)">fiyatın {riskOf(last.risk)}'i</Field>
              </div>
              {last.agree?.length > 0 && (
                <div className="micro" style={{ marginTop: 8 }}>
                  Sinyali veren {last.agree.length} kural: {last.agree.join(", ")}.
                </div>
              )}
            </div>
          )}
        </div>
        {f && (
          <div>
            <div className="label micro">Uzun vade · bilanço</div>
            <div className="small">
              <span className={`chip s-${(VERDICT[f.verdict] || VERDICT.kosullu)[0]}`}>
                {(VERDICT[f.verdict] || VERDICT.kosullu)[1]}
              </span>
              <div className="fields two" style={{ marginTop: 10 }}>
                <Field label="İşletme">
                  {f.business_score != null ? `${Math.round(f.business_score)}/100` : "–"}
                </Field>
                <Field label="Değerleme">
                  {f.valuation_score != null ? `${Math.round(f.valuation_score)}/100` : "–"}
                </Field>
              </div>
              <div className="micro" style={{ marginTop: 8 }}>
                İki okuma ayrı vadeler içindir: bilanço kararı kısa vadeli sinyalin sonucunu değiştirmedi.
              </div>
            </div>
          </div>
        )}
      </div>

      {(joint.length > 1 || single) && (
        <Segments label="Algoritma" value={system.id}
                  onChange={(k) => { setPick(k); setAll(false); setReplay(null); }}
                  options={chips(single ? [...joint, ...singles] : joint)} />
      )}

      <div className="section-title" style={{ marginTop: 22 }}>
        {system.title} <span className="dim">· bu enstrümandaki işlemleri</span>
      </div>
      <div className="group group-pad">
        <div className="tiles four" style={{ marginBottom: 14 }}>
          <Tile label="Kapanan işlem" value={own.trades} format={count} />
          <Tile label="Kazanan" value={own.trades ? own.wins / own.trades : null} format={share}
                hint={own.trades ? `${own.wins} / ${own.trades}` : null} />
          <Tile label="İşlem başı net" value={own.net} format={(v) => pct(v, 2)} toneOf />
          <Tile label="İşlem başı R" value={own.r} format={(v) => inR(v)} toneOf
                hint={own.r != null ? `toplam ${inR(own.r * own.trades, 1)}, ${own.trades} işlemde` : null} />
        </div>
        <CandleChart key={system.id} prices={d.prices} trades={system.trades} through={d.through} />
        <div className="micro" style={{ marginTop: 8 }}>
          Yeşil mum: gün yükselişle kapandı; kırmızı: düşüşle. Renkli bantlar işlemlerdir (yeşil kazanç,
          kırmızı kayıp, mavi açık); kesikli çizgi açık pozisyonun stopudur. Fiyatlar bölünme ve temettüye
          göre düzeltilmiştir. {system.status === "marked" && "Bu kural 2022–25 döneminde tutmadı."}
        </div>
      </div>

      {replay && (
        <div style={{ marginTop: 22 }}>
          <TradeReplay prices={d.prices} trade={replay} title={`${d.instrument} · ${system.title}`}
                       currency={d.currency} cost={d.cost_per_side ?? 0} onClose={() => setReplay(null)} />
        </div>
      )}

      <div className="section-title" style={{ marginTop: 28 }}>
        İşlemler <span className="dim">· 2006'dan bugüne {system.trades.length} · ▶ ile bir işlemi adım adım izle</span>
      </div>
      <div className="group">
        <div className="sigtrades sighead micro">
          <span>Alış</span><span>Satış</span><span>Gün</span><span>Nasıl kapandı</span>
          <span>Stop · risk</span><span>Net</span><span>R</span>
        </div>
        {rows.map((t, i) => (
          <div className="sigtrades small rise" style={{ "--i": i }} key={`${t.signal}-${i}`}>
            <span className="num">
              {t.entry && known.has(t.entry) && (
                <button className="link replay-go" aria-label={`${day(t.entry)} alışını adım adım izle`}
                        onClick={() => setReplay(t)}>▶</button>
              )}
              {t.entry ? <>{day(t.entry)} <span className="dim">· {price(t.entry_price)}</span></>
                : <span className="dim">yarın açılışta</span>}
            </span>
            <span className="num">
              {t.exit ? <>{day(t.exit)} <span className="dim">· {price(t.exit_price)}</span></>
                : t.entry ? <span className="dim">henüz satılmadı · son fiyat {price(t.exit_price)}</span>
                  : "–"}
            </span>
            <span className="num">{t.entry ? t.days : "–"}</span>
            <span>
              {t.exit ? reasonOf(t) : t.entry ? (t.closing ? "Açık · yarın satılır" : "Açık") : "Yeni sinyal"}
            </span>
            <span className="num">
              {t.stop == null ? "–"
                : <>{price(t.stop_now ?? t.stop)} <span className="dim">· {riskOf(t.risk)}</span></>}
            </span>
            <span className={`num s-${t.entry ? tone(t.net) : "neutral"}`}>{t.entry ? pct(t.net) : "–"}</span>
            <span className={`num s-${t.entry ? tone(t.r) : "neutral"}`}>{t.entry ? inR(t.r, 1) : "–"}</span>
          </div>
        ))}
        {system.trades.length > 10 && (
          <button className="listbtn more" onClick={() => setAll(!all)}>
            {all ? "Daha az göster" : `Tümünü göster (${system.trades.length})`}
          </button>
        )}
      </div>
      <div className="section-foot">
        Net: alış ve satış komisyonu düşülmüş sonuç. Risk: alış fiyatı ile stop arasındaki mesafe; bu mesafe
        1R'dir. Stop tam seviyesinde çalışırsa kayıp yaklaşık −1R olur; fiyat stopun altında açılırsa daha
        büyük olur ve "açılış boşluğu" diye yazılır.
      </div>

      {singles.length > 0 && (
        <button className="link" onClick={() => { setSingle(!single); setPick(null); }}
                style={{ margin: "18px 22px 0" }}>
          {single ? "Tek tek kuralları gizle" : `Tek tek kuralların işlemlerini de göster (${singles.length}) ›`}
        </button>
      )}
    </div>
  );
}

export default function Signals({ market, instrument, onMarket, onInstrument, onCompany }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const [kind, setKind] = useState("all");
  const [tab, setTab] = useState("signals");
  const [algo, setAlgo] = useState(null);
  const [rules, setRules] = useState(false);
  const [only, setOnly] = useState("all");
  // The reader's own account and risk a trade, kept in this browser only; a
  // lira account and a dollar account are different numbers.
  const [accountText, setAccountText] = useStored(market === "bist" ? "account-try" : "account-usd");
  const [riskText, setRiskText] = useStored("risk-percent");

  const load = useCallback(async () => {
    try {
      const r = await fetch(`/api/signals?market=${market}`);
      const body = await r.json();
      if (!r.ok) { setError(body.detail || "yüklenemedi"); setD(null); }
      else { setD(body); setError(null); }
      return body;
    } catch (e) { setError(String(e)); return null; }
  }, [market]);

  useEffect(() => { setD(null); setAlgo(null); setOnly("all"); load(); }, [load]);

  // While the rebuild runs the file on disk is the old one; ask again until
  // the job is over, then read the new file.
  useEffect(() => {
    if (!d?.refreshing) return undefined;
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [d?.refreshing, load]);

  async function refresh() {
    try {
      const r = await fetch("/api/signals/refresh", { method: "POST" });
      const body = await r.json();
      if (!r.ok) setError(body.detail || "yenilenemedi");
      else load();
    } catch (e) { setError(String(e)); }
  }

  const markets = d?.markets || [
    { key: "sp500", label: "ABD hisseleri" }, { key: "etf", label: "Endeks ve ETF" },
    { key: "bist", label: "BIST" },
  ];

  if (instrument) {
    return (
      <>
        <button className="link" onClick={() => onInstrument(null)}>‹ {d?.label || "Sinyaller"}</button>
        <Journal market={market} instrument={instrument} onCompany={onCompany} />
      </>
    );
  }

  const joint = (d?.systems || []).filter((s) => s.combined);
  const hasJoint = joint.length > 0;
  const every = (d?.signals || []).filter((s) => Boolean(s.combined) === hasJoint);
  const mine = every.filter((s) => only === "all" || s.system === only);
  const shown = mine.filter((s) => kind === "all" || s.state === kind);
  const counts = { pending: 0, open: 0 };
  for (const s of mine) counts[s.state] += 1;
  const listed = (d?.systems || []).filter((s) => !s.combined && s.status === "listed");
  const marked = (d?.systems || []).filter((s) => !s.combined && s.status === "marked");
  const current = joint.find((s) => s.id === algo) || joint[0];
  const account = amount(accountText);
  const budget = (amount(riskText) ?? (d?.risk_per_trade ?? 0.01) * 100) / 100;

  return (
    <>
      <Segments label="Piyasa" value={market} onChange={onMarket} options={markets} />

      {error && <div className="group group-pad small" style={{ marginTop: 16 }}>{error}</div>}
      {!d && !error && <div className="small dim" style={{ marginTop: 24 }}>Yükleniyor…</div>}

      {d && (
        <>
          <div className="subtabs">
            <Segments label="Görünüm" value={tab} onChange={setTab} className="filters underline"
                      options={[
                        { key: "signals", label: "Sinyaller", count: mine.length },
                        { key: "performance", label: "Performans" },
                        { key: "rules", label: "Kurallar" },
                      ]} />
            <span className="micro">
              {day(d.through)} kapanışı ·{" "}
              {missedSessions(d.through) > 0 && (
                <span className="s-warning">
                  {missedSessions(d.through)} seans eksik (tatil değilse) ·{" "}
                </span>
              )}
              <button className="link" onClick={refresh} disabled={d.refreshing} style={{ fontSize: 12.5 }}>
                {d.refreshing ? "yenileniyor…" : "veriyi yenile"}
              </button>
            </span>
          </div>

          {tab === "signals" && (
            <div className="fade" key={`signals-${market}`}>
              <Verdict systems={joint} currency={d.currency} />
              <div className="micro" style={{ margin: "14px 22px 12px" }}>
                {hasJoint
                  ? "Algoritmanın bugün pozisyonda olduğu ya da yarın alacağı enstrümanlar. Hepsi alış yönlüdür: alınır, çıkış kuralı ya da stop gelince satılır. Açığa satış yoktur."
                  : "Bu piyasada koşulları sağlayan bir birleşik algoritma çıkmadı; liste tek tek kurallardandır."}
              </div>
              <div className="sizing">
                <label className="micro">
                  Hesap ({d.currency === "TRY" ? "₺" : "$"})
                  <input inputMode="decimal" value={accountText} placeholder="örn. 10000"
                         onChange={(e) => setAccountText(e.target.value)} />
                </label>
                <label className="micro">
                  İşlem başı risk (%)
                  <input inputMode="decimal" value={riskText} placeholder="1"
                         onChange={(e) => setRiskText(e.target.value)} />
                </label>
                <span className="micro">
                  {account
                    ? `1R = ${money(account * budget, d.currency)}: stop olan her işlem bu kadar kaybettirir; adet buna göre çıkar, pozisyona tavan konmaz.`
                    : "Hesabını yazarsan her sinyalde alınacak adet ve tutar görünür. Yalnız bu tarayıcıda saklanır."}
                </span>
              </div>
              {joint.length > 1 && (
                <Segments label="Algoritma" value={only} onChange={setOnly} options={[
                  { key: "all", label: "Tüm algoritmalar", count: every.length },
                  ...joint.map((s) => ({ key: s.id, label: s.title,
                                         count: every.filter((x) => x.system === s.id).length })),
                ]} />
              )}
              {d.breadth && (
                <div className={`micro ${d.breadth.falling ? "note s-warning" : ""}`}
                     style={{ margin: "0 22px 12px" }}>
                  Piyasa trendi: üyelerin %{Math.round(d.breadth.share * 100)}'i 200 günlük ortalamasının üstünde
                  {d.breadth.falling
                    ? (joint.some((x) => x.performance?.funded?.rows.some((r) => r.gate))
                      ? " (düşen piyasa). Trend filtresine göre bugünkü \"Yeni sinyal\" satırları alınmaz."
                      : " (düşen piyasa).")
                    : d.breadth.share < 0.6 ? " (kararsız piyasa)." : " (yükselen piyasa)."}
                </div>
              )}
              {joint.filter((x) => x.note && (only === "all" || only === x.id)).map((x) => (
                <div className="micro note s-warning" key={x.id} style={{ margin: "0 22px 12px" }}>{x.note}</div>
              ))}
              <Segments label="Durum" value={kind} onChange={setKind} options={[
                { key: "all", label: "Tümü", count: counts.pending + counts.open },
                { key: "pending", label: "Yeni sinyal", count: counts.pending },
                { key: "open", label: "Pozisyonda", count: counts.open },
              ]} />
              <div style={{ marginTop: 12 }}>
                {shown.length === 0 && (
                  <div className="group group-pad small dim">Şu an bu durumda enstrüman yok.</div>
                )}
                {shown.map((s, i) => (
                  <SignalCard key={`${s.instrument}-${s.system}`} s={s} d={d} index={i}
                              onOpen={onInstrument} account={account} budget={budget} />
                ))}
              </div>
              <div className="section-title" style={{ marginTop: 26 }}>Başka bir enstrümanın geçmişi</div>
              <select className="sigselect" value="" aria-label="Enstrüman seç"
                      onChange={(e) => e.target.value && onInstrument(e.target.value)}>
                <option value="">Bir enstrüman seç…</option>
                {d.instruments.map((x) => (
                  <option key={x.instrument} value={x.instrument}>
                    {x.instrument}{x.name !== x.instrument ? ` · ${x.name}` : ""}
                  </option>
                ))}
              </select>
            </div>
          )}

          {tab === "performance" && (
            <div className="fade" key={`performance-${market}`}>
              {!hasJoint && (
                <div className="group group-pad small dim">Bu piyasada birleşik algoritma yok.</div>
              )}
              {joint.length > 1 && (
                <Segments label="Algoritma" value={current.id} onChange={setAlgo}
                          options={joint.map((s) => ({ key: s.id, label: s.title }))} />
              )}
              {current && (
                <div style={{ marginTop: 12 }}>
                  <Verdict systems={[current]} currency={d.currency} />
                  <div style={{ height: 14 }} />
                  <Performance key={current.id} system={current} d={d} />
                </div>
              )}
            </div>
          )}

          {tab === "rules" && (
            <div className="fade" key={`rules-${market}`}>
              <div className="section-title">Algoritma <span className="dim">· {joint.length}</span></div>
              <div className="group">
                {joint.map((s) => <SystemCard key={s.id} system={s} startOpen cost={d.cost_per_side} />)}
                {joint.length === 0 && (
                  <div className="group-pad small dim">
                    Bu piyasada koşulları sağlayan bir birleşim çıkmadı (en az %45 kazanan, yılda en az 20
                    işlem, tek tek kurallardan iyi).
                  </div>
                )}
              </div>
              <div className="section-foot">
                Algoritma, aşağıdaki kuralların hepsine aynı gün bakar ve hangi sinyalin alınacağına tek bir
                ölçüyle karar verir. Tablodaki soluk satır, hiç seçim yapılmadan her sinyalin alınması
                hâlidir; aradaki fark birleştirmenin katkısıdır. 2006–2016'da öğrenildi, 2017–2021'de
                seçildi, 2022–2025 bir kez okundu. Maliyet tek yön
                %{(d.cost_per_side * 100).toFixed(2).replace(".", ",")}.
                {market === "bist" && " BIST sonuçları nominal liradır ve yalnızca bugün işlem gören şirketleri kapsar."}
              </div>

              <button className="link" onClick={() => setRules(!rules)} style={{ margin: "22px 22px 0" }}>
                {rules ? "Tek tek kuralları gizle" : `Tek tek kurallar (${listed.length + marked.length}) ›`}
              </button>
              {rules && (
                <div className="fade">
                  <div className="section-title" style={{ marginTop: 14 }}>
                    Üç dönemde de kâr edenler <span className="dim">· {listed.length}</span>
                  </div>
                  <div className="group">
                    {listed.map((s) => <SystemCard key={s.id} system={s} cost={d.cost_per_side} />)}
                    {listed.length === 0 && <div className="group-pad small dim">Yok.</div>}
                  </div>
                  {marked.length > 0 && (
                    <>
                      <div className="section-title" style={{ marginTop: 22 }}>
                        Son dönemde tutmayanlar <span className="dim">· {marked.length}</span>
                      </div>
                      <div className="group">
                        {marked.map((s) => <SystemCard key={s.id} system={s} cost={d.cost_per_side} />)}
                      </div>
                    </>
                  )}
                  <div className="section-foot">
                    Denenen {d.tried} kuraldan {d.shown} tanesi iki dönemde, {d.listed} tanesi üç dönemde de
                    işlem başına kâr etti. Tek başlarına sinyal listesinde yer almazlar; algoritmanın
                    girdisidirler.
                  </div>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </>
  );
}

export { Segments, amount, day, inR, money, price, tone, useStored };
