const assert = require("node:assert/strict");
const { setTimeout: delay } = require("node:timers/promises");

const baseUrl = process.env.BASE_URL || "http://127.0.0.1:8071";

function post(path, payload) {
  return fetch(baseUrl + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(5000),
  });
}

async function waitForHealth() {
  let lastError;
  for (let attempt = 0; attempt < 20; attempt += 1) {
    try {
      const response = await fetch(baseUrl + "/health", {
        signal: AbortSignal.timeout(2000),
      });
      assert.equal(response.status, 200);
      assert.deepEqual(await response.json(), { status: "ok" });
      return;
    } catch (error) {
      lastError = error;
      await delay(500);
    }
  }
  throw lastError;
}

async function checkTally() {
  const items = [
    "5000-1234-UK", "6000-4567-DE", "200-4567-US", "100-2222-FR",
    "150-2222-FR", "120-2222-DE", "5500-1234-UK", "300-8888-UK",
  ].join(",");
  const expected = {
    counts: { UK: 3, DE: 2, US: 1, FR: 2 },
    amounts: { UK: 10800, DE: 6120, US: 200, FR: 250 },
    watch: { country: "DE", count: 2, amount: 6120 },
    total_checked: 8,
  };
  for (const path of ["/tally", "/"]) {
    const response = await post(path, { items });
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), expected);
  }

  const original = await fetch(baseUrl + "/tally?" + new URLSearchParams({ items }), {
    signal: AbortSignal.timeout(5000),
  });
  assert.equal(original.status, 200);
  assert.deepEqual(await original.json(), expected);

  const malformed = await fetch(baseUrl + "/tally?items=500-12-DE,42-1234-UK", {
    signal: AbortSignal.timeout(5000),
  });
  assert.equal(malformed.status, 200);
  assert.deepEqual(await malformed.json(), {
    counts: { UK: 1 },
    amounts: { UK: 42 },
    watch: { country: "DE", count: 0, amount: 0 },
    total_checked: 2,
  });

  const missing = await fetch(baseUrl + "/tally", { signal: AbortSignal.timeout(5000) });
  assert.equal(missing.status, 400);
  assert.deepEqual(await missing.json(), { error: "Missing required query parameter 'items'." });

  const missingBody = await post("/tally", {});
  assert.equal(missingBody.status, 400);
  assert.deepEqual(await missingBody.json(), { error: "Missing required JSON field 'items'." });
  const invalidItems = await post("/tally", { items: [] });
  assert.equal(invalidItems.status, 400);
  assert.deepEqual(await invalidItems.json(), { error: "JSON field 'items' must be a string." });

  const tooLarge = await post("/tally", { items: "0".repeat(1024 * 1024) });
  assert.equal(tooLarge.status, 413);
  assert.deepEqual(await tooLarge.json(), { error: "Request body exceeds 1 MiB." });

  const largeBatch = await post("/tally", { items: Array(20000).fill("6000-1234-DE").join(",") });
  assert.equal(largeBatch.status, 200);
  assert.deepEqual(await largeBatch.json(), {
    counts: { DE: 20000 },
    amounts: { DE: 120000000 },
    watch: { country: "DE", count: 20000, amount: 120000000 },
    total_checked: 20000,
  });

  const large = await post("/tally", { items: "9007199254740991-1234-DE,2-0001-DE" });
  assert.equal(large.status, 200);
  const largeTally = JSON.parse(await large.text(), (_key, value, context) =>
    typeof value === "number" && !Number.isSafeInteger(value) ? BigInt(context.source) : value,
  );
  assert.equal(largeTally.amounts.DE, 9007199254740993n);
  assert.equal(largeTally.watch.amount, 9007199254740993n);
}

async function main() {
  await waitForHealth();
  await checkTally();
  console.log("Country-tally HTTP checks passed.");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
