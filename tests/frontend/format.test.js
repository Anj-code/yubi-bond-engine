"use strict";
const assert = require("assert");
const { percentToFraction, roundDec, group, showMoney, showMeasure } = require("../../frontend/format.js");
const eq = (a, b) => assert.strictEqual(a, b);

for (const [i, o] of [["5", "0.05"], ["5.25", "0.0525"], ["0.5", "0.005"], ["100", "1.00"], ["-0.25", "-0.0025"],
  [".5", "0.005"], ["7.1", "0.071"], ["abc", "abc"], ["", ""]]) eq(percentToFraction(i), o);

// half-even rounding on decimal strings
for (const [s, dp, o] of [["1.2345", 2, "1.23"], ["1.2355", 3, "1.236"], ["1.2350", 2, "1.24"], ["1.2250", 2, "1.22"],
  ["0.995", 2, "1.00"], ["9.9999", 2, "10.00"], ["-0.004", 2, "0.00"], ["-1.005", 2, "-1.00"], ["5", 2, "5.00"],
  ["12.5", 0, "12"], ["13.5", 0, "14"]]) eq(roundDec(s, dp), o);

// The point of string formatting: values a double cannot hold survive exactly.
const big = "123456789012345.123457";
assert.notStrictEqual(Number(big).toFixed(6), big);          // a Number would corrupt it
eq(showMoney(big), "123,456,789,012,345.123457");             // string path does not
eq(group("1234567.5"), "1,234,567.5");
eq(group("-999"), "-999");
eq(showMeasure("5.21515129", 4), "5.2152");
console.log("format.test.js ok");
