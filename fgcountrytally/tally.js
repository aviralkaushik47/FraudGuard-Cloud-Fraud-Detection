// Validate the trimmed transaction and capture just the amount and country.
const TRANSACTION_FORMAT = /^(0*[1-9][0-9]*)-[0-9]{4}-([A-Z]{2})$/;

function tallyByCountry(items, watchCountry = "DE") {
  const transactions = items === "" ? [] : items.split(",");
  const counts = {};
  const totals = new Map();

  for (const transaction of transactions) {
    const match = TRANSACTION_FORMAT.exec(transaction.trim());
    // Malformed entries still contribute to total_checked.
    if (!match) continue;

    const [, amount, country] = match;
    counts[country] = (counts[country] ?? 0) + 1;
    totals.set(country, (totals.get(country) ?? 0n) + BigInt(amount));
  }

  const amounts = {};
  for (const [country, total] of totals) {
    amounts[country] = total <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(total) : total;
  }

  const hasWatchCountry = totals.has(watchCountry);
  return {
    counts,
    amounts,
    watch: {
      country: watchCountry,
      count: hasWatchCountry ? counts[watchCountry] : 0,
      amount: hasWatchCountry ? amounts[watchCountry] : 0,
    },
    total_checked: transactions.length,
  };
}

module.exports = { tallyByCountry };
