(async () => {
  const frontend = "http://frontend.40407952.qpc.qubcloud.uk";
  const primary = "http://proxy.40407952.qpc.qubcloud.uk";
  if (location.origin !== frontend || typeof screenTransactions !== "function") {
    throw new Error("Open your FraudGuard frontend app before running this snippet.");
  }
  if (window.fraudGuardB3Running) throw new Error("The B.3 demo is already running.");
  window.fraudGuardB3Running = true;

  try {
    const config = await fetch("/config.json").then((response) => response.json());
    if (config.proxyUrls?.[0] !== primary) throw new Error("Check the primary proxy in config.json.");

    const sample = "6000-4567-DE,120-2222-DE";
    const largeBatch = Array.from({ length: 20000 }, (_, index) => `100-${1000 + index % 8000}-UK`).join(",");
    const start = performance.now();

    async function post(path, items, name) {
      const response = await fetch(primary + path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items }),
        signal: AbortSignal.timeout(20000),
      });
      const result = await response.json();
      return {
        request: name,
        status: response.status,
        finishedMs: Math.round(performance.now() - start),
        checked: result.total_checked,
        retryAfter: response.headers.get("Retry-After"),
        student: response.headers.get("X-QPC-Student"),
        error: result.error,
      };
    }

    const screening = Array.from({ length: 4 }, (_, index) =>
      post("/screen", largeBatch, `Screen batch ${index + 1}`),
    );
    //after the first response, run tally and a real frontend action alongside
    //any admitted screening batches that are still running.
    await Promise.race(screening);
    document.getElementById("input-text").value = sample;
    const [screeningResults, tally] = await Promise.all([
      Promise.all(screening),
      post("/tally", sample, "Tally"),
      screenTransactions(),
    ]);
    console.table([...screeningResults, tally]);
    if (tally.status !== 200 || !screeningResults.some((result) => result.status === 503)) {
      console.warn("This run did not show both a screening rejection and a successful tally.");
    }
  } finally {
    window.fraudGuardB3Running = false;
  }
})().catch(console.error);
