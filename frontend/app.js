"use strict";
const $ = (id) => document.getElementById(id);
const charts = {};

const FIELD_IDS = ["face_value", "coupon_rate", "market_yield", "coupon_frequency", "day_count",
  "issue_date", "settlement_date", "maturity_date", "end_of_month", "currency", "q0", "epsilon", "p0",
  "fx_target", "fx_rate", "fx_source", "fx_date"];
// API field name -> input id where they differ
const FIELD_ALIAS = { reference_demand: "q0", elasticity: "epsilon", reference_price: "p0",
  rate: "fx_rate", rate_source: "fx_source", rate_date: "fx_date", target_currency: "fx_target",
  source_currency: "currency" };

function bondPayload() {
  const eom = $("end_of_month").value;     // "" = automatic: field omitted
  return {
    ...(eom ? { end_of_month: eom === "true" } : {}),
    face_value: $("face_value").value.trim(),
    coupon_rate: percentToFraction($("coupon_rate").value),
    market_yield: percentToFraction($("market_yield").value),
    coupon_frequency: Number($("coupon_frequency").value),
    day_count: $("day_count").value,
    issue_date: $("issue_date").value,
    settlement_date: $("settlement_date").value,
    maturity_date: $("maturity_date").value,
    currency: $("currency").value,
  };
}

async function post(path, body) {
  let res;
  try {
    res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch (_) {
    throw { code: "NETWORK", message: "Could not reach the pricing service", details: [] };
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw data.error || { code: "HTTP_" + res.status, message: "Request failed (" + res.status + ")", details: [] };
  return data;
}

function showErrors(err) {
  const box = $("errors");
  box.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = err.message || "Something went wrong";
  box.append(title);
  const ul = document.createElement("ul");
  for (const d of err.details || []) {
    const li = document.createElement("li");
    li.textContent = (d.field ? d.field.replace(/_/g, " ") + ": " : "") + d.message;
    ul.append(li);
    const el = $(FIELD_ALIAS[d.field] || d.field);
    if (el) el.classList.add("invalid");
  }
  if (ul.children.length) box.append(ul);
  box.hidden = false;
}

function clearErrors() {
  $("errors").hidden = true;
  FIELD_IDS.forEach((id) => $(id).classList.remove("invalid"));
}

// Charts use Number: they are visual only. Every printed figure uses the string formatters.
function drawChart(key, canvasId, config) {
  const canvas = $(canvasId), fallback = $(canvasId + "-fallback");
  if (charts[key]) { charts[key].destroy(); delete charts[key]; }
  if (typeof Chart === "undefined") {
    canvas.hidden = true; fallback.hidden = false;
    return;
  }
  canvas.hidden = false; fallback.hidden = true;
  charts[key] = new Chart(canvas, config);
}

function renderPrice(p) {
  $("clean").textContent = showMoney(p.clean_price);
  $("ccy").textContent = p.currency + " (denomination currency)";
  $("dirty").textContent = showMoney(p.dirty_price);
  $("accrued").textContent = showMoney(p.accrued_interest);
  $("prev").textContent = p.previous_coupon_date;
  $("next").textContent = p.next_coupon_date;
  const body = $("cf-table").tBodies[0];
  body.replaceChildren();
  for (const cf of p.cashflows) {
    const tr = body.insertRow();
    [cf.payment_date, showMoney(cf.coupon), showMoney(cf.principal), showMoney(cf.total),
     cf.year_fraction, cf.discount_factor, showMoney(cf.present_value)]
      .forEach((t) => { tr.insertCell().textContent = t; });
  }
}

function renderAnalytics(a, currency) {
  $("mac").textContent = showMeasure(a.macaulay_duration, 4) + " yrs";
  $("mod").textContent = showMeasure(a.modified_duration, 4);
  $("cvx").textContent = showMeasure(a.convexity, 4);
  $("dv01").textContent = showMeasure(a.dv01, 4) + " " + currency + " per +1 bp";
  const note = $("sens-skipped");
  note.hidden = !a.skipped_shocks.length;
  note.textContent = a.skipped_shocks.length
    ? "Not shown (shifted yield invalid): " + a.skipped_shocks.map((s) => s.shock_bps + " bp").join(", ") : "";
  const labels = a.sensitivity.map((s) => (s.shock_bps > 0 ? "+" : "") + s.shock_bps + " bp");
  const accrued = (s) => Number(s.dirty_price) - Number(s.clean_price);
  drawChart("sens", "sens-chart", {
    type: "line",
    data: { labels, datasets: [
      { label: "Clean price (repriced)", data: a.sensitivity.map((s) => Number(s.clean_price)), borderColor: "#23497a", backgroundColor: "#23497a", tension: 0.15, pointRadius: 3 },
      { label: "Duration + convexity approx.", data: a.sensitivity.map((s) => Number(s.approx_dirty_price) - accrued(s)), borderColor: "#c77d00", borderDash: [6, 4], pointRadius: 0 },
    ] },
    options: { maintainAspectRatio: false, scales: { x: { title: { display: true, text: "Yield change" } }, y: { title: { display: true, text: "Price (" + currency + ")" } } } },
  });
}

function renderDemand(d) {
  $("elast-class").textContent = "Demand is " + d.classification + ".";
  $("elast-note").textContent = d.disclaimer;
  drawChart("demand", "demand-chart", {
    type: "line",
    data: { labels: d.scenarios.map((s) => roundDec(s.price, 2)), datasets: [
      { label: "Demand", data: d.scenarios.map((s) => Number(s.demand)), borderColor: "#23497a", backgroundColor: "#23497a", yAxisID: "y", tension: 0.2 },
      { label: "Revenue (P × Q)", data: d.scenarios.map((s) => Number(s.revenue)), borderColor: "#7a8a99", borderDash: [6, 4], yAxisID: "y1", pointRadius: 0 },
    ] },
    options: { maintainAspectRatio: false, scales: {
      x: { title: { display: true, text: "Price" } },
      y: { title: { display: true, text: "Demand (units)" } },
      y1: { position: "right", grid: { drawOnChartArea: false }, title: { display: true, text: "Revenue" } } } },
  });
}

function renderFx(fx) {
  const box = $("fx-out");
  if (!fx) { box.hidden = true; return; }
  const q = fx.quote;
  box.hidden = false;
  box.textContent = "Reporting view in " + q.target_currency + ": clean " + showMoney(fx.clean_price) +
    ", dirty " + showMoney(fx.dirty_price) + ", accrued " + showMoney(fx.accrued_interest) +
    (fx.dv01 ? ", DV01 " + showMeasure(fx.dv01, 4) : "") +
    ". Rate " + q.rate + " " + q.target_currency + " per " + q.source_currency +
    " (" + q.rate_source + ", " + q.rate_date + "). Conversion only; the bond was priced in " + q.source_currency + ".";
}

function fxRequested() {
  const target = $("fx_target").value;
  return target && target !== $("currency").value;
}

$("bond-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  clearErrors();
  const btn = $("go");
  btn.disabled = true;
  try {
    const bond = bondPayload();
    const [price, analytics] = await Promise.all([post("/api/price", bond), post("/api/analytics", bond)]);
    const p0 = $("p0").value.trim() || price.clean_price;
    const demand = await post("/api/elasticity", {
      reference_price: p0, reference_demand: $("q0").value.trim(), elasticity: $("epsilon").value.trim(),
      current_price: price.clean_price,
    });
    const fx = fxRequested() ? await post("/api/fx/convert", {
      source_currency: bond.currency, target_currency: $("fx_target").value,
      rate: $("fx_rate").value.trim(), rate_source: $("fx_source").value.trim(), rate_date: $("fx_date").value,
      clean_price: price.clean_price, dirty_price: price.dirty_price,
      accrued_interest: price.accrued_interest, dv01: analytics.dv01,
    }) : null;
    // Render only after every call succeeded, so the page never mixes old and new results.
    $("empty").hidden = true;
    $("output").hidden = false;
    renderPrice(price);
    renderAnalytics(analytics, price.currency);
    renderDemand(demand);
    renderFx(fx);
  } catch (err) {
    $("output").hidden = true;       // never leave results from different inputs on screen
    $("empty").hidden = false;
    showErrors(err && err.message ? err : { message: "Unexpected error", details: [] });
  } finally {
    btn.disabled = false;
  }
});
