"use strict";
// Drives frontend/app.js against a fake DOM and mocked fetch. It exercises the UI logic only;
// the backend contract is covered by tests/test_api.py.
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

function makeEl() {
  const el = { hidden: false, value: "", textContent: "", children: [], classes: new Set(), listeners: {},
    classList: { add: (c) => el.classes.add(c), remove: (c) => el.classes.delete(c) },
    addEventListener: (t, f) => { el.listeners[t] = f; }, replaceChildren() { el.children = []; }, append(c) { el.children.push(c); },
    tBodies: [{ rows: [], insertRow() { const r = { cells: [], insertCell() { const c = {}; r.cells.push(c); return c; } }; this.rows.push(r); return r; }, replaceChildren() { this.rows = []; } }] };
  return el;
}
const els = {};
const document = { getElementById: (id) => (els[id] ||= makeEl()), createElement: () => makeEl() };
const defaults = { face_value: "1000", coupon_rate: "5", market_yield: "6", coupon_frequency: "2", day_count: "ACT/ACT ISDA",
  issue_date: "2023-03-15", settlement_date: "2026-12-06", maturity_date: "2033-03-15", currency: "USD", q0: "1000", epsilon: "1.5", p0: "", fx_target: "", fx_rate: "", fx_source: "", fx_date: "" };
for (const [k, v] of Object.entries(defaults)) document.getElementById(k).value = v;

const price = (clean) => ({ currency: "USD", clean_price: clean, dirty_price: "959.679753", accrued_interest: "11.325967",
  previous_coupon_date: "2026-09-15", next_coupon_date: "2027-03-15",
  cashflows: [{ payment_date: "2027-03-15", coupon: "25.000000", principal: "0.000000", total: "25.000000", year_fraction: "0.27123288", discount_factor: "0.9740000000", present_value: "24.350000" }] });
const analytics = { dirty_price: "959.679753", macaulay_duration: "5.37160583", modified_duration: "5.21515129", convexity: "32.60309414", dv01: "0.500500",
  sensitivity: [{ shock_bps: -50, yield: "0.0550000000", dirty_price: "980", clean_price: "968", pct_change: "2.1", approx_dirty_price: "980" }], skipped_shocks: [{ shock_bps: -9000, reason: "x" }] };
const demand = { classification: "elastic (revenue falls as price rises)", disclaimer: "Illustrative", scenarios: [{ price: "90.0", demand: "1", revenue: "2" }], current: null };

let calls = [], failNext = null, cleanPrice = "948.353786";
const fetchMock = async (url, opts) => {
  calls.push({ url, body: JSON.parse(opts.body) });
  if (failNext) { const f = failNext; failNext = null; return { ok: false, status: 422, json: async () => ({ error: f }) }; }
  const data = url.endsWith("/price") ? price(cleanPrice) : url.endsWith("/analytics") ? analytics : url.endsWith("/elasticity") ? demand
    : { quote: { source_currency: "USD", target_currency: "INR", rate: "83.25", rate_source: "manual", rate_date: "2026-12-01" }, clean_price: "1", dirty_price: "2", accrued_interest: "1", dv01: "0.5" };
  return { ok: true, status: 200, json: async () => data };
};
const ctx = vm.createContext({ document, fetch: fetchMock, console, Number, BigInt, JSON, Promise, Set, Object, module: undefined });
vm.runInContext(fs.readFileSync("frontend/format.js", "utf8"), ctx);
vm.runInContext(fs.readFileSync("frontend/app.js", "utf8"), ctx);   // Chart is undefined: library "unavailable"

const submit = () => els["bond-form"].listeners.submit({ preventDefault() {} });
(async () => {
  await submit();
  assert.strictEqual(els.output.hidden, false, "results shown");
  assert.strictEqual(els.clean.textContent, "948.353786");
  assert.strictEqual(els["sens-chart"].hidden, true, "canvas hidden when Chart.js missing");
  assert.strictEqual(els["sens-chart-fallback"].hidden, false);
  assert.strictEqual(els["sens-skipped"].hidden, false, "skipped shocks are surfaced");
  assert.ok(els["sens-skipped"].textContent.includes("-9000"));
  const body = calls.find((c) => c.url.endsWith("/price")).body;
  assert.deepStrictEqual([body.coupon_rate, body.market_yield, body.coupon_frequency], ["0.05", "0.06", 2], "submits current form values as exact strings");
  assert.strictEqual(calls.find((c) => c.url.endsWith("/elasticity")).body.reference_price, "948.353786", "P0 defaults to API clean price");

  // Second submit with changed inputs must refresh (this crashed before the fix: canvas was replaced on 1st run).
  document.getElementById("market_yield").value = "7"; cleanPrice = "910.000001";
  await submit();
  assert.strictEqual(els.clean.textContent, "910.000001");
  assert.strictEqual(calls.filter((c) => c.url.endsWith("/price")).pop().body.market_yield, "0.07");

  // Error: old results must disappear and the field must be flagged.
  failNext = { code: "INVALID_BOND_TERMS", message: "Invalid bond terms", details: [{ field: "coupon_frequency", message: "unsupported" }] };
  await submit();
  assert.strictEqual(els.output.hidden, true, "stale results hidden on error");
  assert.strictEqual(els.errors.hidden, false);
  assert.ok(els.coupon_frequency.classes.has("invalid"));

  // Recovery clears the error state.
  await submit();
  assert.strictEqual(els.errors.hidden, true);
  assert.ok(!els.coupon_frequency.classes.has("invalid"));

  // FX: only requested when a different reporting currency is chosen, and it carries the user's rate/source/date.
  document.getElementById("fx_target").value = "INR"; document.getElementById("fx_rate").value = "83.25";
  document.getElementById("fx_source").value = "manual"; document.getElementById("fx_date").value = "2026-12-01";
  calls = []; await submit();
  const fx = calls.find((c) => c.url.endsWith("/fx/convert")).body;
  assert.deepStrictEqual([fx.source_currency, fx.target_currency, fx.rate, fx.rate_source], ["USD", "INR", "83.25", "manual"]);
  assert.strictEqual(els["fx-out"].hidden, false);
  // Month-end rule: omitted when "Automatic", sent as a real boolean otherwise.
  assert.ok(!("end_of_month" in calls.find((c) => c.url.endsWith("/price")).body), "automatic omits the field");
  document.getElementById("end_of_month").value = "false"; calls = []; await submit();
  assert.strictEqual(calls.find((c) => c.url.endsWith("/price")).body.end_of_month, false);
  console.log("app_flow.test.js ok");
})().catch((e) => { console.error(e); process.exit(1); });
