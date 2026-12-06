// ============================================================================
// app.js  —  THE WEB SERVER FOR THE COUNTRY-TALLY SERVICE (Node.js + Express)
// ============================================================================
//
// tally.js knows HOW to count transactions by country, but it can't talk to
// the internet on its own. This file wraps that logic in a tiny web server so
// the web page can ask it questions over HTTP.
//
// It offers two web addresses ("endpoints"):
//     POST /tally           -> counts, amounts and the watch-country summary
//     GET /health            -> say "ok" so we can tell the service is alive
//
// Like the screening service, this is STATELESS: it saves nothing to disk.
// ============================================================================

const express = require("express"); // a simple web framework for Node

const { tallyByCountry } = require("./tally"); // our counting logic

const app = express();

// The network port this service listens on. Default 8071.
// (The screening service uses 8070; this one uses 8071 so they don't clash.)
const PORT = parseInt(process.env.PORT || "8071", 10);
const WATCH_COUNTRY = process.env.WATCH_COUNTRY || "DE";

// Keep large totals exact while returning JSON numbers for every amount.
app.set("json replacer", (_key, value) =>
  typeof value === "bigint" ? JSON.rawJSON(value.toString()) : value,
);

// The web page runs on a different address from this service, so browsers block
// the request by default for security. This header tells the browser it's fine
// to let them talk to us. (CORS = Cross-Origin Resource Sharing.)
app.use((req, res, next) => {
  res.header("Access-Control-Allow-Origin", "*");
  res.header("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  res.header("Access-Control-Allow-Headers", "Content-Type");
  next(); // carry on to the actual handler below
});

// Runs for BOTH the root "/" and "/tally". Listing two paths on one handler
// means these two addresses behave identically:
//     http://localhost:8071/?items=...       (the root)
//     http://localhost:8071/tally?items=...  (the named endpoint)
app.get(["/", "/tally"], (req, res) => {
  const items = req.query.items;
  if (items === undefined) {
    return res.status(400).json({ error: "Missing required query parameter 'items'." });
  }
  if (typeof items !== "string") {
    return res.status(400).json({ error: "Query parameter 'items' must be a single string." });
  }

  res.json(tallyByCountry(items, WATCH_COUNTRY));
});

app.options(["/", "/tally"], (_req, res) => res.sendStatus(204));

app.post(["/", "/tally"], express.json({ limit: 1024 * 1024 }), (req, res) => {
  const items = req.body?.items;
  if (items === undefined) {
    return res.status(400).json({ error: "Missing required JSON field 'items'." });
  }
  if (typeof items !== "string") {
    return res.status(400).json({ error: "JSON field 'items' must be a string." });
  }

  res.json(tallyByCountry(items, WATCH_COUNTRY));
});

app.use((error, _req, res, next) => {
  if (error.type === "entity.too.large") {
    return res.status(413).json({ error: "Request body exceeds 1 MiB." });
  }
  if (error.type === "entity.parse.failed") {
    return res.status(400).json({ error: "Expected a JSON object with an 'items' field." });
  }
  next(error);
});

// A simple "are you alive?" endpoint. Handy for testing and for Docker.
app.get("/health", (req, res) => {
  res.json({ status: "ok" });
});

// Start listening. "0.0.0.0" means "accept connections from anywhere", which is
// needed so the service is reachable from outside its Docker container.
const server = app.listen(PORT, "0.0.0.0", () => {
  console.log(`country-tally listening on :${PORT}`);
});

// Export the app and server so the automated test can start and stop them.
module.exports = { app, server };
