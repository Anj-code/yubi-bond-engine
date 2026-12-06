"use strict";
// Pure helpers (no DOM). Loaded by the page and by the Node test.
// Money and ratios arrive from the backend as decimal STRINGS. They are formatted
// by string/BigInt arithmetic so JavaScript's 53-bit Number never touches a displayed price.

// "5.25" (percent) -> "0.0525" via string shifting, so no float error is introduced.
function percentToFraction(text) {
  const s = text.trim();
  const m = /^([+-]?)(\d*)\.?(\d*)$/.exec(s);
  if (!m || (m[2] === "" && m[3] === "")) return s;      // let the backend reject it
  const int = m[2].padStart(3, "0");
  const digits = int + m[3];
  const cut = int.length - 2;
  return (m[1] === "-" ? "-" : "") + digits.slice(0, cut) + "." + digits.slice(cut);
}

// Round a plain decimal string to dp places, half-even (same rule as the backend).
function roundDec(s, dp) {
  const m = /^(-?)(\d+)(?:\.(\d*))?$/.exec(s);
  if (!m) return s;
  const sign = m[1], int = m[2], frac = m[3] || "";
  if (frac.length <= dp) return sign + int + (dp ? "." + frac.padEnd(dp, "0") : "");
  let n = BigInt(int + frac.slice(0, dp));
  const rest = frac.slice(dp), half = "5" + "0".repeat(rest.length - 1);
  if (rest > half || (rest === half && n % 2n === 1n)) n += 1n;
  const t = n.toString().padStart(dp + 1, "0");
  const out = dp ? t.slice(0, -dp) + "." + t.slice(-dp) : t;
  return (sign && /[1-9]/.test(out) ? "-" : "") + out;
}

// Thousands separators on the integer part of a decimal string.
function group(s) {
  const m = /^(-?)(\d+)(\.\d+)?$/.exec(s);
  if (!m) return s;
  return m[1] + m[2].replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (m[3] || "");
}

// Displayed money: exactly the backend's 6 dp, grouped. Measures: rounded to dp.
const showMoney = (s) => group(s);
const showMeasure = (s, dp) => group(roundDec(s, dp));

if (typeof module !== "undefined") module.exports = { percentToFraction, roundDec, group, showMoney, showMeasure };
