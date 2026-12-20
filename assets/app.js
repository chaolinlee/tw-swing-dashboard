// 台股慣例：紅漲綠跌
const $ = (s) => document.querySelector(s);
const cls = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
const fmt = (v, d = 0) => (v == null ? "—" : v.toLocaleString("zh-TW", { minimumFractionDigits: d, maximumFractionDigits: d }));
const sgn = (v, d = 0) => (v == null ? "—" : (v > 0 ? "+" : "") + fmt(v, d));
const yi = (v) => (v == null ? null : v / 1e8); // 元 → 億
const lots = (v) => (v == null ? null : Math.round(v / 1000)); // 股 → 張

// trend：決定線條顏色的漲跌值（有給就跟卡片當日漲跌一致，沒給才看整段頭尾）
function spark(values, { baseline, trend } = {}) {
  const v = values.filter((x) => x != null);
  if (v.length < 2) return "";
  let min = Math.min(...v), max = Math.max(...v);
  if (baseline != null) { min = Math.min(min, baseline); max = Math.max(max, baseline); }
  const W = 200, H = 36, span = max - min || 1;
  const y = (x) => (H - 3 - ((x - min) / span) * (H - 6)).toFixed(1);
  const pts = v.map((x, i) => `${((i / (v.length - 1)) * W).toFixed(1)},${y(x)}`).join(" ");
  const t = trend != null ? trend : v[v.length - 1] - v[0];
  const color = t > 0 ? "var(--up)" : t < 0 ? "var(--down)" : "var(--muted)";
  const base = baseline != null
    ? `<line x1="0" x2="${W}" y1="${y(baseline)}" y2="${y(baseline)}" stroke="var(--muted)" stroke-dasharray="3 3" stroke-width="1"/>` : "";
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${base}<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>`;
}

function card({ label, value, delta, deltaVal, sub, series, baseline }) {
  return `<div class="card"><div class="label">${label}</div>
    <div class="value">${value}</div>
    ${delta != null ? `<div class="delta ${cls(deltaVal)}">${delta}</div>` : ""}
    ${series ? spark(series, { baseline, trend: delta != null ? deltaVal : null }) : ""}
    ${sub ? `<div class="sub">${sub}</div>` : ""}</div>`;
}

function manual(label, text) {
  return `<div class="card manual"><div class="label">${label}</div><div class="value">${text}</div></div>`;
}

function bars(dates, values) {
  const W = 800, H = 150, pad = 18;
  const max = Math.max(...values.map((v) => Math.abs(v)), 1);
  const bw = (W - pad * 2) / values.length;
  const mid = H / 2;
  const rects = values.map((v, i) => {
    const h = (Math.abs(v) / max) * (mid - 14);
    const x = pad + i * bw + bw * 0.15;
    const y = v >= 0 ? mid - h : mid;
    const fill = v >= 0 ? "var(--up)" : "var(--down)";
    return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${(bw * 0.7).toFixed(1)}" height="${h.toFixed(1)}" fill="${fill}"><title>${dates[i]}：${sgn(v, 1)} 億</title></rect>`;
  }).join("");
  const label = (i) => `<text x="${(pad + i * bw + bw / 2).toFixed(1)}" y="${H - 2}" font-size="11" text-anchor="middle" fill="var(--muted)">${dates[i].slice(5)}</text>`;
  const last = values.length - 1;
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <line x1="${pad}" x2="${W - pad}" y1="${mid}" y2="${mid}" stroke="var(--line)"/>${rects}${label(0)}${label(last)}
    <text x="${W - pad}" y="12" font-size="12" text-anchor="end" fill="var(--muted)">最新 ${sgn(values[last], 1)} 億</text></svg>`;
}

function streakOf(series) {
  let n = 0, s = 0;
  for (let i = series.length - 1; i >= 0; i--) {
    const v = series[i];
    if (!v) break;
    const k = Math.sign(v);
    if (s && k !== s) break;
    s = k; n++;
  }
  return n * s;
}
const streakTag = (n) => (Math.abs(n) >= 2 ? `<span class="streak ${n > 0 ? "up" : "down"}">${n > 0 ? "連買" : "連賣"}${Math.abs(n)}</span>` : "");

function render(d) {
  const days = Object.keys(d.tw).sort();
  const T = d.tw[d.tw_date];
  const P = d.tw[days[days.length - 2]];
  $("#meta").textContent = `台股資料日：${d.tw_date}　更新：${d.generated_at.replace("T", " ")}（台北時間）`;

  // 訊號
  const tagText = { bull: "偏多", bear: "偏空", warn: "留意" };
  $("#signals ul").innerHTML = d.signals.length
    ? d.signals.map((s) => `<li class="${s.level}"><span class="tag">${tagText[s.level]}</span>${s.text}</li>`).join("")
    : "<li>今日無觸發訊號</li>";

  // 開盤前
  const us = d.us, names = Object.fromEntries(d.config.us_symbols);
  const usCard = (sym, digits = sym.endsWith(".KS") ? 0 : 2, unit = "") => us[sym] && card({
    label: `${names[sym]}<span style="float:right">${us[sym].date.slice(5)}</span>`,
    value: fmt(us[sym].close, digits) + unit,
    delta: `${sgn(us[sym].chg, digits)}（${sgn(us[sym].pct, 2)}%）`, deltaVal: us[sym].chg,
    series: us[sym].series,
  });
  const n = d.night;
  const groups = d.config.us_groups.map(([title, syms]) =>
    `<h3>${title}</h3><div class="cards">${syms.map((s) => usCard(s)).filter(Boolean).join("")}</div>`).join("");
  $("#pre-open").innerHTML = groups + `<h3>台指期夜盤</h3><div class="cards">${[
    n && card({
      label: `台指期夜盤（${n.month}）<span style="float:right">${n.date.slice(5)}</span>`,
      value: fmt(n.close), delta: `${sgn(n.chg)}（${sgn(n.pct, 2)}%）`, deltaVal: n.chg,
      sub: `${n.date > d.tw_date ? "下一交易日夜盤" : `屬 ${n.date.slice(5)} 交易日（前一晚 15:00 開盤，已反映於日盤）`}｜量 ${fmt(n.volume)} 口`,
    }),
  ].join("")}</div>`;

  // 美債殖利率（財政部官方）
  const ust = d.treasury;
  if (ust) {
    $("#ust-date").textContent = `（美國財政部，${ust.date}）`;
    const tenorName = Object.fromEntries(d.config.treasury_tenors);
    const cards = Object.entries(ust.tenors).map(([k, t]) => card({
      label: `${tenorName[k]}期`, value: fmt(t.value, 2) + "%",
      delta: t.chg_bp != null ? `${sgn(t.chg_bp, 1)} bp` : null, deltaVal: t.chg_bp, series: t.series,
    }));
    if (ust.spread_10_2) cards.push(card({
      label: "10 年 − 2 年利差", value: sgn(ust.spread_10_2.value, 1) + " bp",
      sub: ust.spread_10_2.value < 0 ? "殖利率曲線倒掛" : "殖利率曲線正斜率｜虛線＝0",
      series: ust.spread_10_2.series, baseline: 0,
    }));
    $("#ust").innerHTML = cards.join("");
  }
  $("#assets").innerHTML = [usCard("GC=F", 1), usCard("SI=F", 2), usCard("BTC-USD", 0)].join("");

  // 盤中
  const twd = us["TWD=X"];
  $("#intraday").innerHTML = [
    twd && card({
      label: "美元/新台幣", value: fmt(twd.close, 3),
      delta: `${sgn(twd.chg, 3)}（${twd.chg < 0 ? "台幣升值" : twd.chg > 0 ? "台幣貶值" : "持平"}）`,
      // 以台幣角度上色：台幣升值紅、貶值綠；走勢線也翻成「往上＝台幣升值」
      deltaVal: -twd.chg, series: twd.series.map((x) => -x), sub: "紅＝台幣升值、綠＝台幣貶值｜走勢線向上＝台幣升值",
    }),
    T.market && card({
      label: "電子類成交比重（收盤）", value: fmt(T.market.elec_share, 1) + "%",
      delta: P?.market ? `較前日 ${sgn(T.market.elec_share - P.market.elec_share, 1)} 個百分點` : null,
      deltaVal: P?.market ? T.market.elec_share - P.market.elec_share : 0,
      series: days.map((k) => d.tw[k].market?.elec_share),
    }),
    T.market && card({
      label: "加權指數", value: fmt(T.market.taiex, 2),
      delta: sgn(T.market.taiex_chg, 2), deltaVal: T.market.taiex_chg,
      sub: `成交 ${fmt(yi(T.market.turnover), 0)} 億`, series: days.map((k) => d.tw[k].market?.taiex),
    }),
    manual("AI 權值股內外盤比、大單敲進", "點下方觀察名單連結看即時資料"),
  ].join("");

  // 盤中：觀察名單即時行情連結
  const wi = d.watch_info || {};
  const link = (href, text) => `<a href="${href}" target="_blank" rel="noopener">${text}</a>`;
  const liveRow = ([code, name]) => {
    const info = wi[code] || {};
    const ySym = info.mkt === "上櫃" ? `${code}.TWO` : `${code}.TW`;
    return `<tr><td>${name} <small>${code}</small></td><td>${info.mkt || "—"}</td>
      <td class="num">${info.close != null ? fmt(info.close, 2) : "—"}</td>
      <td>${link(`https://tw.stock.yahoo.com/quote/${ySym}`, "Yahoo")}</td>
      <td>${link(`https://histock.tw/stock/${code}`, "HiStock")}</td>
      <td>${link(`https://www.wantgoo.com/stock/${code}`, "玩股網")}</td>
      <td>${link(`https://goodinfo.tw/tw/StockDetail.asp?STOCK_ID=${code}`, "Goodinfo")}</td></tr>`;
  };
  const wlist = d.config.watchlist;
  $("#live-links").innerHTML = `<thead><tr><th>個股</th><th>市場</th><th>昨收</th><th colspan="4" style="text-align:left">即時行情</th></tr></thead><tbody>
    <tr class="group"><td colspan="7">大型 AI 權值</td></tr>${wlist.large.map(liveRow).join("")}
    <tr class="group"><td colspan="7">中小型 AI</td></tr>${wlist.small.map(liveRow).join("")}</tbody>`;

  // 三大法人
  const instCard = (key, label) => card({
    label, value: sgn(yi(T.inst[key]), 1) + " 億", deltaVal: T.inst[key],
    delta: streakOf(days.map((k) => d.tw[k].inst[key])) ? `連續 ${Math.abs(streakOf(days.map((k) => d.tw[k].inst[key])))} 日${T.inst[key] > 0 ? "買超" : "賣超"}` : "",
    series: days.map((k) => yi(d.tw[k].inst[key])), baseline: 0,
  });
  $("#inst-cards").innerHTML = [
    instCard("foreign", "外資及陸資"), instCard("trust", "投信"),
    instCard("dealer_self", "自營商（自行買賣）"), instCard("dealer_hedge", "自營商（避險）"),
  ].join("");
  $("#foreign-bars").innerHTML = bars(days, days.map((k) => yi(d.tw[k].inst.foreign)));

  const last5 = days.slice(-5);
  const row = (code, name) => {
    const s = T.stocks[code] || {};
    const ser = (key) => days.map((k) => d.tw[k].stocks[code]?.[key]);
    const sum5 = (key) => last5.reduce((a, k) => a + (d.tw[k].stocks[code]?.[key] || 0), 0);
    const c = (key) => `<td class="num ${cls(s[key])}">${sgn(lots(s[key]))}${streakTag(streakOf(ser(key)))}</td>`;
    return `<tr><td>${name} <small>${code}</small></td>${c("f")}<td class="num ${cls(sum5("f"))}">${sgn(lots(sum5("f")))}</td>${c("t")}<td class="num ${cls(sum5("t"))}">${sgn(lots(sum5("t")))}</td>${c("h")}</tr>`;
  };
  const wl = d.config.watchlist;
  $("#watch-table").innerHTML = `<thead><tr><th>個股</th><th>外資</th><th>外資 5 日</th><th>投信</th><th>投信 5 日</th><th>自營避險</th></tr></thead><tbody>
    <tr class="group"><td colspan="6">大型 AI 權值（看外資）</td></tr>${wl.large.map(([c, n]) => row(c, n)).join("")}
    <tr class="group"><td colspan="6">中小型 AI（看投信）</td></tr>${wl.small.map(([c, n]) => row(c, n)).join("")}</tbody>`;

  // 晚間：三大法人個股（分頁切換）
  const topList = (title, rows) => `<div><h3>${title}</h3><ol>${rows.map((r) =>
    `<li>${r.name} <small>${r.code}${r.mkt === "上櫃" ? " 櫃" : ""}</small><span class="v ${cls(r.lots)}">${r.amt != null ? sgn(r.amt, 2) + " 億" : ""}｜${sgn(r.lots)} 張</span></li>`).join("")}</ol></div>`;
  const instName = { f: "外資", t: "投信", d: "自營商" };
  const showInst = (k) => {
    $("#tops").innerHTML = topList(`${instName[k]}買超前 15`, d.tops[k].buy) + topList(`${instName[k]}賣超前 15`, d.tops[k].sell);
    document.querySelectorAll("#inst-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.k === k));
  };
  document.querySelectorAll("#inst-tabs button").forEach((b) => (b.onclick = () => showInst(b.dataset.k)));
  showInst("f");

  // 晚間：主動式 ETF
  const e = d.etf;
  if (e) {
    $("#etf-date").textContent = `（${e.to_date}）`;
    const etfName = Object.fromEntries(e.etfs.map((x) => [x.code, x.name.replace(/^主動/, "")]));
    const who = (codes) => codes.map((c) => etfName[c] || c).join("、");
    const etfList = (title, rows) => `<div><h3>${title}</h3><ol>${rows.map((r) =>
      `<li>${r.new ? '<span class="pill">新進</span>' : ""}${r.exit ? '<span class="pill">出清</span>' : ""}${r.name} <small>${r.code}</small>
       <span class="v ${cls(r.lots)}">${r.amt != null ? sgn(r.amt, 2) + " 億" : ""}｜${sgn(r.lots)} 張</span>
       <span class="etfs">${r.buy.length ? "加：" + who(r.buy) : ""}${r.buy.length && r.sell.length ? "　" : ""}${r.sell.length ? "減：" + who(r.sell) : ""}</span></li>`).join("")}</ol></div>`;
    $("#etf-tops").innerHTML = etfList("合計加碼前 15", e.increase) + etfList("合計減碼前 15", e.decrease);
    const simple = (title, rows) => `<div><h3>${title}</h3><p style="font-size:13px;margin:0">${rows.length
      ? rows.map((r) => `${r.name}<small>(${r.code})</small>`).join("、") : "無"}</p></div>`;
    $("#etf-newexit").innerHTML = simple("新進持股", e.new) + simple("出清持股", e.exit);
    const typeName = { ADD: "新進", REMOVE: "出清", INCREASE: "加碼", DECREASE: "減碼" };
    $("#etf-table").innerHTML = `<thead><tr><th>ETF</th><th>規模（億）</th><th>折溢價</th><th>資料日</th><th style="text-align:left">當日異動（張）</th></tr></thead><tbody>${
      e.etfs.map((x) => `<tr><td>${x.name} <small>${x.code}</small></td><td class="num">${fmt(x.scale, 0)}</td>
        <td class="num ${cls(x.premium)}">${x.premium != null ? sgn(x.premium, 2) + "%" : "—"}</td>
        <td class="num">${x.data_date ? x.data_date.slice(5) : "—"}${x.status === "stale" ? " ⚠" : ""}</td>
        <td style="text-align:left;white-space:normal">${x.events.length ? x.events.map((v) =>
          `<span class="${cls(v.lots)}">${typeName[v.type]} ${v.name.trim()} ${sgn(v.lots)}</span>`).join("、") : "—"}</td></tr>`).join("")}</tbody>`;
  }

  // 期貨／選擇權
  const fd = Object.keys(d.futures).sort();
  const fNow = d.futures[fd[fd.length - 1]], fPrev = d.futures[fd[fd.length - 2]];
  const pd = Object.keys(d.pc).sort();
  const pcNow = d.pc[pd[pd.length - 1]], pcPrev = d.pc[pd[pd.length - 2]];
  $("#deriv-cards").innerHTML = [
    fNow && card({
      label: `外資台指期淨未平倉 <span style="float:right">${fd[fd.length - 1].slice(5)}</span>`, value: sgn(fNow.foreign) + " 口",
      delta: fPrev ? `較前日 ${sgn(fNow.foreign - fPrev.foreign)} 口` : null, deltaVal: fPrev ? fNow.foreign - fPrev.foreign : 0,
      series: fd.map((k) => d.futures[k].foreign),
    }),
    fNow && card({
      label: "投信台指期淨未平倉", value: sgn(fNow.trust) + " 口",
      delta: fPrev ? `較前日 ${sgn(fNow.trust - fPrev.trust)} 口` : null, deltaVal: fPrev ? fNow.trust - fPrev.trust : 0,
      series: fd.map((k) => d.futures[k].trust),
    }),
    pcNow && card({
      label: "選擇權 P/C 未平倉比", value: fmt(pcNow.oi, 2) + "%",
      delta: pcPrev ? `較前日 ${sgn(pcNow.oi - pcPrev.oi, 2)}` : null, deltaVal: pcPrev ? pcNow.oi - pcPrev.oi : 0,
      series: pd.map((k) => d.pc[k].oi), baseline: 100, sub: `成交量比 ${fmt(pcNow.vol, 2)}%｜虛線＝100%`,
    }),
  ].join("");

  // 晚間
  const m = d.macro || {};
  const mCard = (o, label, unit, digits = 1) => o && card({ label, value: fmt(o.value, digits) + unit, sub: `資料月份 ${o.date.slice(0, 7)}` });
  const mg = T.margin, sb = T.sbl;
  $("#evening-cards").innerHTML = [
    mCard(m.cpi_yoy, "美國 CPI 年增率", "%", 2), mCard(m.core_cpi_yoy, "美國核心 CPI 年增率", "%", 2),
    m.nfp_change && card({ label: "非農就業新增", value: sgn(m.nfp_change.value) + " 千人", sub: `資料月份 ${m.nfp_change.date.slice(0, 7)}` }),
    mCard(m.unrate, "失業率", "%"),
    mg && card({
      label: "融資餘額（上市）", value: fmt(mg.fin_amt / 1e5, 1) + " 億",
      delta: `${sgn((mg.fin_amt - mg.fin_amt_prev) / 1e5, 1)} 億`, deltaVal: mg.fin_amt - mg.fin_amt_prev,
      series: days.map((k) => d.tw[k].margin?.fin_amt),
    }),
    mg && card({
      label: "融券餘額（上市）", value: fmt(mg.short_lots) + " 張",
      delta: `${sgn(mg.short_lots - mg.short_lots_prev)} 張`, deltaVal: mg.short_lots - mg.short_lots_prev,
      series: days.map((k) => d.tw[k].margin?.short_lots),
    }),
    sb && card({
      label: "借券賣出餘額（上市）", value: fmt(sb.total / 1e7, 1) + " 萬張",
      delta: `${sgn((sb.total - sb.prev) / 1000)} 張`, deltaVal: sb.total - sb.prev,
      series: days.map((k) => d.tw[k].sbl?.total),
    }),
  ].join("");

  const td = Object.keys(d.tdcc).sort();
  const tNow = d.tdcc[td[td.length - 1]] || {}, tPrev = d.tdcc[td[td.length - 2]] || {};
  const chipRow = ([code, name]) => {
    const b = sb?.stocks[code];
    const big = tNow[code], bigChg = big != null && tPrev[code] != null ? big - tPrev[code] : null;
    return `<tr><td>${name} <small>${code}</small></td>
      <td class="num">${b ? fmt(b.bal / 1000) : "—"}</td><td class="num ${cls(b?.chg)}">${b ? sgn(b.chg / 1000) : "—"}</td>
      <td class="num">${big != null ? fmt(big, 2) + "%" : "—"}</td><td class="num ${cls(bigChg)}">${bigChg != null ? sgn(bigChg, 2) : "—"}</td>
      <td class="num">${d.etf?.watch_holders[code] ? d.etf.watch_holders[code].etfs + " 檔" : "—"}</td></tr>`;
  };
  const tdLabel = td.length ? `${td[td.length - 1].slice(4, 6)}/${td[td.length - 1].slice(6)}` : "";
  $("#chip-table").innerHTML = `<thead><tr><th>個股</th><th>借券賣出餘額（張）</th><th>日增減</th><th>千張大戶持股 ${tdLabel}</th><th>週增減（百分點）</th><th>主動 ETF 持有</th></tr></thead>
    <tbody>${[...wl.large, ...wl.small].map(chipRow).join("")}</tbody>`;
}

fetch("data/latest.json", { cache: "no-store" })
  .then((r) => r.json())
  .then(render)
  .catch((e) => { $("#meta").textContent = "資料載入失敗：" + e.message; });

// 頁籤：網址 #pre/#intra/#post 優先，否則依台北時間自動選
function defaultTab() {
  const t = new Date(Date.now() + 8 * 3600e3); // 台北時間
  const day = t.getUTCDay(), mins = t.getUTCHours() * 60 + t.getUTCMinutes();
  if (day === 0 || day === 6) return "pre";
  if (mins < 9 * 60) return "pre";
  if (mins <= 13 * 60 + 30) return "intra";
  return "post";
}
function showTab(tab) {
  document.querySelectorAll("section[data-tab]").forEach((s) => (s.hidden = s.dataset.tab !== tab));
  document.querySelectorAll("#page-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
}
document.querySelectorAll("#page-tabs button").forEach((b) => (b.onclick = () => {
  history.replaceState(null, "", "#" + b.dataset.tab);
  showTab(b.dataset.tab);
}));
const hashTab = location.hash.slice(1);
showTab(["pre", "intra", "post"].includes(hashTab) ? hashTab : defaultTab());
