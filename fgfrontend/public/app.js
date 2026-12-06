// app.js  —  THE WEB PAGE'S BRAIN (JavaScript that runs INSIDE the browser)

const buttons = document.querySelectorAll(".buttons button");
const proxyConfig = loadProxyConfig().then(
  (config) => ({ config }),
  (error) => ({ error }),
);
let requestInProgress = false;

async function loadProxyConfig() {
  try {
    const response = await fetch("config.json", {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const { proxyUrls, requestTimeoutMs } = await response.json();
    if (!Array.isArray(proxyUrls) || !Number.isSafeInteger(requestTimeoutMs) || requestTimeoutMs < 1) {
      throw new Error("Expected proxyUrls and a positive requestTimeoutMs");
    }

    const urls = proxyUrls.map((baseUrl) => {
      const url = new URL(baseUrl);
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
        throw new Error("Expected an HTTP or HTTPS proxy base URL");
      }
      return url.href.replace(/\/+$/, "");
    });
    if (new Set(urls).size !== urls.length || urls.length < 2) {
      throw new Error("Configure at least two distinct proxy URLs");
    }
    return { urls, requestTimeoutMs };
  } catch (error) {
    throw new Error(`Could not load proxy configuration (${error.message}). Refresh the page to try again.`);
  }
}

function screenTransactions() {
  return requestResults("/screen", renderScreenResults);
}

function tallyTransactions() {
  return requestResults("/tally", renderTallyResults);
}

async function requestResults(path, renderResults) {
  if (requestInProgress) return;
  clearOutput();
  const summary = document.getElementById("summary");
  const items = readInput();

  requestInProgress = true;
  buttons.forEach((button) => { button.disabled = true; });
  summary.textContent = "Sending request…";
  try {
    const { config, error } = await proxyConfig;
    if (error) throw error;
    const { data, usedBackup } = await requestThroughProxies(config, path, items, summary);
    renderResults(data);
    if (usedBackup) summary.textContent += " Used backup proxy.";
  } catch (error) {
    summary.textContent = error.message;
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
    requestInProgress = false;
  }
}

async function requestThroughProxies({ urls, requestTimeoutMs }, path, items, summary) {
  const body = JSON.stringify(items ? { items } : {});
  let lastError;
  for (const [index, baseUrl] of urls.entries()) {
    if (index > 0) summary.textContent = "Trying backup proxy…";
    const signal = AbortSignal.timeout(requestTimeoutMs);
    let response;
    let content;
    try {
      response = await fetch(baseUrl + path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        signal,
      });
      content = await response.text();
    } catch {
      lastError = signal.aborted
        ? `Request timed out after ${requestTimeoutMs / 1000} seconds.`
        : "Could not reach the proxy or read its response.";
      continue;
    }

    let data;
    try {
      //preserve the original digits of amounts that exceed JavaScript's safe integer range
      data = JSON.parse(content, (_key, value, context) => {
        const digits = context?.source;
        if (typeof value === "number" && !Number.isSafeInteger(value) && /^[0-9]+$/.test(digits)) {
          return digits;
        }
        return value;
      });
    } catch {
      //an ingress can return an HTML error page instead of JSON
    }

    if (response.ok && data) return { data, usedBackup: index > 0 };
    if (response.ok) {
      lastError = "The proxy returned an invalid response.";
      continue;
    }

    const detail = typeof data?.error === "string" ? ` ${data.error}` : "";
    lastError = `Request failed (HTTP ${response.status}).${detail}`;
    const retryAfter = response.headers.get("Retry-After");
    //a structured overload response asks the client to back off
    if (response.status === 503 && detail && retryAfter) {
      const retryMessage = /^\d+$/.test(retryAfter) ? ` Try again in ${retryAfter} seconds.` : "";
      throw new Error(lastError + retryMessage);
    }
    if (response.status < 500) throw new Error(lastError);
  }
  throw new Error(`All configured proxies failed. ${lastError}`);
}


//draw the SCREENING results: one table row per transaction

function renderScreenResults(data) {
  const summary = document.getElementById("summary");
  const table = document.getElementById("results");

  // One-line summary, e.g. "Checked 4, flagged 1."
  summary.textContent =
    "Checked " + data.total_checked + ", flagged " + data.flagged + ".";

  //header row (column titles)
  addHeaderRow(table, ["Transaction", "Decision", "Reason"]);

  //one row per transaction
  const rows = document.createDocumentFragment();
  data.results.forEach((r) => {
    const row = document.createElement("tr");
    addCell(row, r.transaction);
    addCell(row, r.decision, "decision-" + r.decision); // colour by decision
    addCell(row, r.reason || ""); // OK results have no reason
    rows.appendChild(row);
  });
  table.appendChild(rows);
}


//draw the TALLY results: one table row per country

function renderTallyResults(data) {
  const summary = document.getElementById("summary");
  const table = document.getElementById("results");
  const { counts, amounts, watch, total_checked } = data;
  const countryCounts = Object.entries(counts);

  //the checked total includes malformed items that the tally skips
  summary.textContent = `Items checked: ${total_checked}. Countries tallied: ${countryCounts.length}.`;
  if (watch) {
    summary.textContent += ` Watch country ${watch.country}: count ${watch.count}, total amount ${watch.amount}.`;
  }

  //the lecturer's original response contains counts only
  addHeaderRow(table, amounts ? ["Country", "Count", "Total amount"] : ["Country", "Count"]);

  countryCounts.forEach(([country, count]) => {
    const row = document.createElement("tr");
    addCell(row, country);
    addCell(row, String(count));
    if (amounts) addCell(row, String(amounts[country] ?? ""));
    table.appendChild(row);
  });
}


//"Clear" button: empty the input box and the results

function clearAll() {
  document.getElementById("input-text").value = "";
  clearOutput();
}


//small helpers used by the functions above (so we don't repeat ourselves)



function readInput() {
  return document.getElementById("input-text").value.trim();
}

//empty the summary line and the results table
function clearOutput() {
  document.getElementById("summary").textContent = "";
  document.getElementById("results").innerHTML = "";
}

//add a header row (the bold column titles) to a table
function addHeaderRow(table, titles) {
  const row = document.createElement("tr");
  titles.forEach((t) => {
    const th = document.createElement("th");
    th.textContent = t;
    row.appendChild(th);
  });
  table.appendChild(row);
}

//add one cell to a row. The optional className lets us colour it
function addCell(row, text, className) {
  const td = document.createElement("td");
  td.textContent = text;
  if (className) td.className = className;
  row.appendChild(td);
}

