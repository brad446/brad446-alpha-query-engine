// Honest event-study statistics. Port of study_stats.py — keep the two in step.
// The Query Machine worker calls scoreStudy; the page only renders the result.
import { REGIMES } from "./regimes.js";

export const SPLIT = "2023-01-01";
export const EDGE = 5.0;
export const Q_MAX = 0.20;
export const MIN_N = 10;
export const N_OOS = 8;
export const MIN_BASE = 30;
const Z = 1.6448536269514722;
const T90 = (
  "6.3138,2.9200,2.3534,2.1318,2.0150,1.9432,1.8946,1.8595,1.8331,1.8125,1.7959,1.7823,1.7709,1.7613," +
  "1.7531,1.7459,1.7396,1.7341,1.7291,1.7247,1.7207,1.7171,1.7139,1.7109,1.7081,1.7056,1.7033,1.7011," +
  "1.6991,1.6973,1.6955,1.6939,1.6924,1.6909,1.6896,1.6883,1.6871,1.6860,1.6849,1.6839,1.6829,1.6820," +
  "1.6811,1.6802,1.6794,1.6787,1.6779,1.6772,1.6766,1.6759,1.6753,1.6747,1.6741,1.6736,1.6730,1.6725," +
  "1.6720,1.6716,1.6711,1.6706,1.6702,1.6698,1.6694,1.6690,1.6686,1.6683,1.6679,1.6676,1.6672,1.6669," +
  "1.6666,1.6663,1.6660,1.6657,1.6654,1.6652,1.6649,1.6646,1.6644,1.6641,1.6639,1.6636,1.6634,1.6632," +
  "1.6630,1.6628,1.6626,1.6624,1.6622,1.6620,1.6618,1.6616,1.6614,1.6612,1.6611,1.6609,1.6607,1.6606," +
  "1.6604,1.6602,1.6601,1.6599,1.6598,1.6596,1.6595,1.6594,1.6592,1.6591,1.6590,1.6588,1.6587,1.6586," +
  "1.6585,1.6583,1.6582,1.6581,1.6580,1.6579,1.6578,1.6577,1.6575,1.6574,1.6573,1.6572,1.6571,1.6570," +
  "1.6569,1.6568,1.6568,1.6567,1.6566,1.6565,1.6564,1.6563,1.6562,1.6561,1.6561,1.6560,1.6559,1.6558," +
  "1.6557,1.6557,1.6556,1.6555,1.6554,1.6554,1.6553,1.6552,1.6551,1.6551,1.6550,1.6549,1.6549,1.6548," +
  "1.6547,1.6547,1.6546,1.6546,1.6545,1.6544,1.6544,1.6543,1.6543,1.6542,1.6541,1.6541,1.6540,1.6540," +
  "1.6539,1.6539,1.6538,1.6538,1.6537,1.6537,1.6536,1.6536,1.6535,1.6535,1.6534,1.6534,1.6533,1.6533," +
  "1.6532,1.6532,1.6531,1.6531,1.6530,1.6530,1.6530,1.6529,1.6529,1.6528,1.6528,1.6527,1.6527,1.6527," +
  "1.6526,1.6526,1.6525,1.6525"
).split(",").map(Number);

export const NOTE = "Episodes are signal days collapsed within the episode gap, then spaced so the forward windows do not overlap. " +
  "The count left is the effective n. An episode is counted in the regime of its event date, even when the forward " +
  "window runs into the next regime. Sessions before the first regime are in All History only. " +
  "Hit rate is the share of episodes that finished up. The 90% interval on the hit rate is a Wilson interval. " +
  "Edge is that hit rate minus the window's own base rate, in points of hit rate, not in the price's units. " +
  "The base rate is every session in the window (those windows overlap; it describes a normal session, it is not " +
  "an independent sample). The holdout forms the idea on the earlier part of the sample and checks the sign on the " +
  "later part: before 2023-01-01 when both sides have episodes, otherwise the first 60% of that window. " +
  "q is Benjamini-Hochberg across every window and horizon in this question, on the discovery-sample p-values. " +
  "It does not include other questions. Under 10 episodes is a small sample and is not an edge. " +
  "A positive edge that clears is a long candidate. A negative edge that clears is a short candidate. " +
  "If direction does not clear but the forward range of the close path does, that is a neutral candidate: " +
  "a reliably narrower range points to a premium-selling spread, a reliably wider range to a long-volatility structure. " +
  "No strike is chosen. The event itself is not a trade.";

export function tCrit(df){ if(df == null || df < 1) return null; if(df <= T90.length) return T90[df - 1]; return Z; }
export function rdigits(x, d){
  if(x == null || !isFinite(x)) return null;
  const s = x < 0 ? -1 : 1, f = 10 ** d;
  return s * Math.floor(Math.abs(x) * f + 0.5 + 1e-8) / f;
}
export function median(xs){
  if(!xs.length) return null;
  const a = xs.slice().sort((p, q) => p - q), n = a.length;
  return n % 2 ? a[n >> 1] : (a[n / 2 - 1] + a[n / 2]) / 2;
}
export function decluster(indexes, cooldown){
  const kept = []; let last = null;
  for(const i of indexes){ if(last == null || i - last > cooldown){ kept.push(i); last = i; } }
  return kept;
}
export function wilson(k, n, z = Z){
  if(!n) return [null, null];
  const p = k / n, z2 = z * z, den = 1 + z2 / n;
  const centre = (p + z2 / (2 * n)) / den;
  const half = z * Math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / den;
  return [Math.max(0, centre - half), Math.min(1, centre + half)];
}
function meanCi(xs){
  const n = xs.length;
  if(n < 2) return [null, null];
  const m = xs.reduce((s, v) => s + v, 0) / n;
  const var_ = xs.reduce((s, v) => s + (v - m) ** 2, 0) / (n - 1);
  if(var_ < 0) return [null, null];
  const se = Math.sqrt(var_ / n), tc = tCrit(n - 1);
  return [m - tc * se, m + tc * se];
}
const LG = [676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61503916999185, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
function lgam(x){
  if(x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgam(1 - x);
  x -= 1; let a = 0.99999999999980993; const t = x + 7.5;
  for(let i = 0; i < 8; i++) a += LG[i] / (x + i + 1);
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
}
export function binomP(k, n, p){
  if(!n || p == null) return null;
  p = Math.min(Math.max(+p, 1e-6), 1 - 1e-6);
  const lpmf = j => lgam(n + 1) - lgam(j + 1) - lgam(n - j + 1) + j * Math.log(p) + (n - j) * Math.log(1 - p);
  const d = lpmf(k), limit = d + Math.log(1 + 1e-7); let s = 0;
  for(let j = 0; j <= n; j++){ const lj = lpmf(j); if(lj <= limit) s += Math.exp(lj); }
  return Math.min(1, s);
}
export function bhQ(pvals){
  const idx = [];
  for(let i = 0; i < pvals.length; i++) if(pvals[i] != null) idx.push(i);
  idx.sort((a, b) => pvals[a] - pvals[b] || a - b);
  const m = idx.length, out = new Array(pvals.length).fill(null); let prev = 1;
  for(let rank = m - 1; rank >= 0; rank--){
    const i = idx[rank];
    const q = Math.min(prev, pvals[i] * m / (rank + 1));
    out[i] = rdigits(q, 4); prev = q;
  }
  return out;
}
function inWindow(day, start, end){ if(start && day < start) return false; if(end && day > end) return false; return true; }
function hitEdge(rets, base, mode){
  const n = rets.length, bn = base.length;
  const rawMed = n ? median(rets) : null, rawAvg = n ? rets.reduce((s, v) => s + v, 0) / n : null;
  const rawBmed = bn ? median(base) : null, rawBavg = bn ? base.reduce((s, v) => s + v, 0) / bn : null;
  let k, bk;
  if(mode === "range"){
    if(rawBmed == null) return { n, k: 0, hit: null, base_n: bn, base_hit: null, edge: null, p: null, med: rawMed, avg: rawAvg, base_med: null, base_avg: rawBavg };
    k = rets.filter(r => r > rawBmed).length; bk = base.filter(r => r > rawBmed).length;
  } else {
    k = rets.filter(r => r > 0).length; bk = base.filter(r => r > 0).length;
  }
  const hit = n ? k / n * 100 : null, bup = bn ? bk / bn * 100 : null;
  const edge = hit != null && bup != null ? hit - bup : null;
  const p = n && bup != null ? binomP(k, n, bup / 100) : null;
  return { n, k, hit, base_n: bn, base_hit: bup, edge, p, med: rawMed, avg: rawAvg, base_med: rawBmed, base_avg: rawBavg };
}
function sidePub(s){
  return { n: s.n, hit: rdigits(s.hit, 1), edge: rdigits(s.edge, 1), p: rdigits(s.p, 4), med: rdigits(s.med, 2) };
}
function oos(eventPairs, basePairs, split, mode){
  const empty = { n: 0, hit: null, edge: null, p: null, med: null };
  if(eventPairs.length < 2) return { kind: "within-window", status: "thin", discover: empty, validate: { ...empty }, _p: null, _dn: 0 };
  let disc = eventPairs.filter(p => p[0] < split), val = eventPairs.filter(p => p[0] >= split);
  let kind, de, ve, bd, bv;
  if(disc.length && val.length){
    kind = "2023-01-01"; de = disc; ve = val;
    bd = basePairs.filter(p => p[0] < split).map(p => p[1]);
    bv = basePairs.filter(p => p[0] >= split).map(p => p[1]);
  } else {
    kind = "within-window";
    const k = Math.max(1, Math.min(eventPairs.length - 1, Math.trunc(eventPairs.length * 0.6)));
    de = eventPairs.slice(0, k); ve = eventPairs.slice(k);
    const cut = ve[0][0];
    bd = basePairs.filter(p => p[0] < cut).map(p => p[1]);
    bv = basePairs.filter(p => p[0] >= cut).map(p => p[1]);
  }
  const ds = hitEdge(de.map(p => p[1]), bd, mode), vs = hitEdge(ve.map(p => p[1]), bv, mode);
  let status;
  if(ds.n < MIN_N || vs.n < N_OOS) status = "thin";
  else if(ds.edge == null || Math.abs(ds.edge) < EDGE) status = "none";
  else if(vs.edge == null) status = "thin";
  else if((ds.edge > 0 && vs.edge > 0) || (ds.edge < 0 && vs.edge < 0)) status = "confirmed";
  else status = "failed";
  return { kind, status, discover: sidePub(ds), validate: sidePub(vs), _p: ds.p, _dn: ds.n };
}
function collect(dates, indexes, series){
  const pairs = [];
  for(const i of indexes){ const v = series[i]; if(v == null) continue; pairs.push([dates[i], +v]); }
  return pairs;
}
function basePairs(dates, series, start, end){
  const pairs = [];
  for(let i = 0; i < series.length; i++){
    if(series[i] == null || !inWindow(dates[i], start, end)) continue;
    pairs.push([dates[i], +series[i]]);
  }
  return pairs;
}
function rowRaw(spec, dates, kept, fwdH, baseH, split, mode){
  const ev = kept.filter(i => inWindow(dates[i], spec.start, spec.end));
  const epairs = collect(dates, ev, fwdH), bpairs = basePairs(dates, baseH, spec.start, spec.end);
  const st = hitEdge(epairs.map(p => p[1]), bpairs.map(p => p[1]), mode);
  const [lo, hi] = wilson(st.k, st.n), [mlo, mhi] = meanCi(epairs.map(p => p[1]));
  return {
    id: spec.id, label: spec.label, vote: spec.vote, start: spec.start, end: spec.end, description: spec.description,
    n: st.n, hit: st.hit, hit_lo: lo == null ? null : lo * 100, hit_hi: hi == null ? null : hi * 100,
    avg: st.avg, avg_lo: mlo, avg_hi: mhi, med: st.med,
    base_hit: st.base_hit, base_avg: st.base_avg, base_med: st.base_med, base_n: st.base_n,
    edge: st.edge, edge_lo: lo != null && st.base_hit != null ? lo * 100 - st.base_hit : null,
    edge_hi: hi != null && st.base_hit != null ? hi * 100 - st.base_hit : null,
    edge_med: st.med == null || st.base_med == null ? null : st.med - st.base_med,
    p: st.p, small: st.n < MIN_N, base_thin: st.base_n < MIN_BASE, oos: oos(epairs, bpairs, split, mode),
  };
}
export function consistency(rows){
  const voters = [], quiet = [];
  for(const r of rows){
    if(!r.vote) continue;
    if(r.small || r.n < MIN_N || r.edge == null || r.base_thin){ quiet.push(r.label); continue; }
    voters.push([r, r.edge >= EDGE ? "up" : r.edge <= -EDGE ? "down" : "flat"]);
  }
  const tail = quiet.length ? " Not enough episodes to vote: " + quiet.join(", ") + "." : "";
  const ups = voters.filter(v => v[1] === "up").map(v => v[0]);
  const dns = voters.filter(v => v[1] === "down").map(v => v[0]);
  const flats = voters.filter(v => v[1] === "flat").map(v => v[0]);
  if(ups.length && dns.length){
    return { verdict: "not robust", detail: "not robust",
             reason: "Regimes disagree on the sign (" + voters.map(v => v[0].label).join(", ") + ")." + tail };
  }
  const chosen = ups.length ? ups : dns;
  if(!chosen.length) return { verdict: "not robust", detail: "not robust", reason: ("No regime with enough episodes clears a 5 point gap." + tail).trim() };
  const labels = chosen.map(r => r.label);
  if(chosen.length >= 2 && !flats.length){
    return { verdict: "holds", detail: "holds across regimes",
             reason: ("Every regime with enough episodes agrees (" + labels.join(", ") + ")." + tail).trim() };
  }
  if(chosen.length >= 2 && flats.length){
    return { verdict: "regime-specific", detail: "regime-specific (only in " + labels.join(", ") + ")",
             reason: ("Other regimes with enough episodes do not clear 5 points: " + flats.map(r => r.label).join(", ") + "." + tail).trim() };
  }
  return { verdict: "regime-specific", detail: "regime-specific (only in " + labels[0] + ")", reason: tail.trim() };
}
function cellPass(row){
  if(row.small || row.base_thin) return false;
  if(row.edge == null || Math.abs(row.edge) < EDGE) return false;
  if(row.oos.status !== "confirmed") return false;
  if(row.q == null || row.q > Q_MAX) return false;
  return true;
}
function fmtEdge(edge){ if(edge == null) return "n/a"; return (edge < 0 ? "-" : "+") + Math.abs(edge).toFixed(1) + " pts"; }
function decideAction(cons, allRow, rangeCons, rangeRow){
  const directional = cellPass(allRow) && cons.verdict === "holds" && allRow.edge != null;
  if(directional && allRow.edge > 0) return { action: "long", structure: null, calls: true };
  if(directional && allRow.edge < 0) return { action: "short", structure: null, calls: true };
  if(rangeRow && rangeCons && rangeRow.edge != null && cellPass(rangeRow) && rangeCons.verdict === "holds"){
    if(rangeRow.edge <= -EDGE) return { action: "neutral", structure: "premium-selling spread", calls: false };
    if(rangeRow.edge >= EDGE) return { action: "neutral", structure: "long-volatility structure", calls: false };
  }
  return { action: "none", structure: null, calls: false };
}
function horizonText(cons, all, action, structure, rangeRow){
  let lead;
  if(all.small) lead = `All History has ${all.n} episodes. That is a small sample.`;
  else if(all.hit == null || all.base_hit == null) lead = `All History: ${all.n} episodes.`;
  else lead = `All History: ${all.hit.toFixed(1)}% finished up vs ${all.base_hit.toFixed(1)}% normally (${fmtEdge(all.edge)}, ${all.n} episodes).`;
  let detail = cons.detail || "";
  if(detail && detail[0] === detail[0].toLowerCase()) detail = detail[0].toUpperCase() + detail.slice(1);
  const bits = [lead, detail.endsWith(".") ? detail : detail + "."];
  if(cons.reason) bits.push(cons.reason.endsWith(".") ? cons.reason : cons.reason + ".");
  const talked = (action === "neutral" && rangeRow) ? rangeRow : all;
  const status = talked.oos.status;
  if(status === "confirmed") bits.push("The later holdout agrees in sign.");
  else if(status === "failed") bits.push("The later holdout does not agree.");
  else if(status === "thin") bits.push("The holdout is too small to confirm anything.");
  else if(status === "none") bits.push("The early sample does not clear a 5 point gap, so there is nothing to confirm.");
  if(talked.q != null && talked.q > Q_MAX) bits.push(`It does not survive the multiple-testing check (q ${talked.q.toFixed(2)}).`);
  else if(talked.q != null && (action === "long" || action === "short" || action === "neutral")) bits.push(`It survives the multiple-testing check (q ${talked.q.toFixed(2)}).`);
  if(action === "long") bits.push("Long candidate. What followed finished higher than normal.");
  else if(action === "short") bits.push("Short candidate. What followed finished lower than normal.");
  else if(action === "neutral"){
    const way = structure === "premium-selling spread" ? "narrower" : "wider";
    bits.push(`Neutral candidate. Direction does not clear. The forward range was reliably ${way} than a normal session, which points to a ${structure}. No strike is chosen.`);
  } else bits.push("No action.");
  if(rangeRow && rangeRow.n != null){
    const rp = rangeRow.p == null ? "n/a" : rangeRow.p.toFixed(4);
    const rq = rangeRow.q == null ? "n/a" : rangeRow.q.toFixed(2);
    bits.push(`Range test: n ${rangeRow.n}, p ${rp}, q ${rq} (${fmtEdge(rangeRow.edge)} wider than normal).`);
  }
  bits.push("The event itself is not a trade. It is an unusual reading, and this check only asks whether what followed is something to trade.");
  return bits.join(" ");
}
function publish(row){
  const pub = {};
  for(const k of Object.keys(row)) if(k !== "oos") pub[k] = row[k];
  for(const key of ["hit", "hit_lo", "hit_hi", "base_hit", "edge", "edge_lo", "edge_hi", "avg", "avg_lo", "avg_hi", "base_avg"]) pub[key] = rdigits(row[key], 1);
  for(const key of ["med", "base_med", "edge_med"]) pub[key] = rdigits(row[key], 2);
  pub.p = rdigits(row.p, 4);
  pub.q = row.q == null ? null : row.q;
  const o = row.oos;
  const pick = s => ({ n: s.n, hit: s.hit, edge: s.edge, p: s.p, med: s.med });
  pub.oos = { kind: o.kind, status: o.status, discover: pick(o.discover), validate: pick(o.validate) };
  return pub;
}
function cleanIdx(eventIdx, n){
  const seen = new Set(), out = [];
  for(const raw of eventIdx || []){
    const i = +raw;
    if(!Number.isInteger(i) || i < 0 || i >= n || seen.has(i)) continue;
    seen.add(i); out.push(i);
  }
  out.sort((a, b) => a - b);
  return out;
}
function seriesOf(map, h){
  if(!map) throw new Error("missing series for horizon " + h);
  if(map[h] != null) return map[h];
  if(map[String(h)] != null) return map[String(h)];
  throw new Error("missing series for horizon " + h);
}
export function scoreStudy(input){
  const dates = input.dates, n = dates.length;
  const horizons = input.horizons.map(h => +h);
  const gap = input.gap == null ? 10 : +input.gap;
  const split = input.split || SPLIT;
  const regs = input.regimes || REGIMES;
  const specs = [{ id: "all", label: "All History", start: null, end: null, vote: false,
                   description: "Every session the series has, including dates before the first named regime." }]
    .concat(regs.map(r => ({ id: r.id, label: r.label, start: r.start, end: r.end || null, vote: r.vote !== false, description: r.description })));
  const clustered = decluster(cleanIdx(input.eventIdx, n), gap);
  const blocks = [], family = [];
  for(const h of horizons){
    const fh = seriesOf(input.fwd, h), bh = seriesOf(input.base, h);
    if(fh.length !== n || bh.length !== n) throw new Error("horizon " + h + " series length does not match the dates");
    const kept = decluster(clustered, h);
    const rows = specs.map(spec => rowRaw(spec, dates, kept, fh, bh, split, "return"));
    for(const row of rows) family.push([h, row.id, "return", row.oos._dn >= MIN_N ? row.oos._p : null]);
    let rrows = null;
    if(input.rng){
      const rh = seriesOf(input.rng, h);
      if(rh.length !== n) throw new Error("horizon " + h + " range length does not match the dates");
      rrows = specs.map(spec => rowRaw(spec, dates, kept, rh, rh, split, "range"));
      for(const row of rrows) family.push([h, row.id, "range", row.oos._dn >= MIN_N ? row.oos._p : null]);
    }
    blocks.push({ h, rows, range_rows: rrows });
  }
  const qs = bhQ(family.map(f => f[3]));
  const qOf = {};
  family.forEach((f, i) => { qOf[f[0] + "|" + f[1] + "|" + f[2]] = qs[i]; });
  const published = [];
  for(const block of blocks){
    for(const row of block.rows) row.q = qOf[block.h + "|" + row.id + "|return"];
    let rrows = null;
    if(block.range_rows){
      rrows = block.range_rows;
      for(const row of rrows) row.q = qOf[block.h + "|" + row.id + "|range"];
    }
    const cons = consistency(block.rows);
    const allRow = block.rows.find(r => r.id === "all");
    const rcons = rrows ? consistency(rrows) : null;
    const rall = rrows ? rrows.find(r => r.id === "all") : null;
    const decided = decideAction(cons, allRow, rcons, rall);
    const pubRows = block.rows.map(publish);
    const pubRange = rrows ? rrows.map(publish) : null;
    const allPub = pubRows.find(r => r.id === "all");
    const rallPub = pubRange ? pubRange.find(r => r.id === "all") : null;
    published.push({ h: block.h, verdict: cons.verdict, detail: cons.detail, reason: cons.reason,
                     calls_edge: decided.calls, action: decided.action, structure: decided.structure,
                     text: horizonText(cons, allPub, decided.action, decided.structure, rallPub), rows: pubRows,
                     range_rows: pubRange, range_verdict: rcons ? rcons.verdict : null, range_reason: rcons ? rcons.reason : null });
  }
  let headline;
  if(!published.length) headline = { horizon: null, verdict: "not robust", detail: "not robust", calls_edge: false, action: "none", structure: null, scored: true, text: "No horizon to test. No action. The event itself is not a trade." };
  else {
    const primary = published.slice().sort((a, b) => {
      const an = a.rows.find(r => r.id === "all"), bn = b.rows.find(r => r.id === "all");
      if(bn.n !== an.n) return bn.n - an.n;
      return (an.p == null ? 1 : an.p) - (bn.p == null ? 1 : bn.p);
    })[0];
    const rall = (primary.range_rows || []).find(r => r.id === "all") || null;
    const dall = primary.rows.find(r => r.id === "all");
    headline = { horizon: primary.h, verdict: primary.verdict, detail: primary.detail, calls_edge: primary.calls_edge,
                 action: primary.action, structure: primary.structure, text: primary.text, scored: true,
                 n: dall.n, edge: dall.edge, p: dall.p, q: dall.q,
                 range_n: rall ? rall.n : null, range_p: rall ? rall.p : null,
                 range_q: rall ? rall.q : null, range_edge: rall ? rall.edge : null };
  }
  return {
    gap, split, min_n: MIN_N, edge_pts: EDGE, q_max: Q_MAX, n_oos: N_OOS,
    family: family.filter(f => f[3] != null).length, signal_days: cleanIdx(input.eventIdx, n).length, episodes: clustered.length,
    headline, horizons: published, regimes: regs.map(r => ({ id: r.id, label: r.label, start: r.start, end: r.end || null, description: r.description, vote: r.vote !== false })),
    note: NOTE,
  };
}
