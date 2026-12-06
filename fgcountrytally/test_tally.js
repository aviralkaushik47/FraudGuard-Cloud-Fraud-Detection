const test = require("node:test");
const assert = require("node:assert/strict");

const { tallyByCountry } = require("./tally");

test("matches the worked example", () => {
  const items = [
    "5000-1234-UK", "6000-4567-DE", "200-4567-US", "100-2222-FR",
    "150-2222-FR", "120-2222-DE", "5500-1234-UK", "300-8888-UK",
  ].join(",");

  assert.deepEqual(tallyByCountry(items), {
    counts: { UK: 3, DE: 2, US: 1, FR: 2 },
    amounts: { UK: 10800, DE: 6120, US: 200, FR: 250 },
    watch: { country: "DE", count: 2, amount: 6120 },
    total_checked: 8,
  });
});

test("skips malformed transactions and tallies the selected watch country", () => {
  const items = [
    " 00500-0000-UK ", "bad", "40-1234-DE", "500-12-UK", "9999-0000-",
    "0-1234-UK", "12.5-1234-DE", "-10-1234-DE", "300-1234-uk",
    "400-1234-DE-extra", "", "1e2-1234-DE",
  ].join(",");

  assert.deepEqual(tallyByCountry(items, "UK"), {
    counts: { UK: 1, DE: 1 },
    amounts: { UK: 500, DE: 40 },
    watch: { country: "UK", count: 1, amount: 500 },
    total_checked: 12,
  });
});

test("returns zero for an absent watch country", () => {
  assert.deepEqual(tallyByCountry("5000-1234-UK", "US").watch, {
    country: "US", count: 0, amount: 0,
  });
});

test("returns empty tallies for an empty batch", () => {
  assert.deepEqual(tallyByCountry(""), {
    counts: {},
    amounts: {},
    watch: { country: "DE", count: 0, amount: 0 },
    total_checked: 0,
  });
});

test("keeps large whole-number amounts exact", () => {
  const result = tallyByCountry("9007199254740991-1234-DE,2-0001-DE");
  assert.equal(result.amounts.DE, 9007199254740993n);
  assert.equal(result.watch.amount, 9007199254740993n);
});
