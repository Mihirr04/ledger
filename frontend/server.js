// Minimal static file server for the built frontend, used only in
// production (Railway). Vite's own dev server handles local development;
// this exists so we can gate the built app behind the same shared HTTP
// Basic auth credential as the API, since both services are reachable
// over the network and the app displays real financial data.
//
// Not a login system: one shared username/password for the whole team,
// enforced only when LEDGER_USERNAME/LEDGER_PASSWORD are both set. If
// either is unset, the server runs without auth (matches the backend's
// same opt-in behavior for local use).

import express from "express";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const distDir = path.join(__dirname, "dist");

const app = express();

const USERNAME = process.env.LEDGER_USERNAME;
const PASSWORD = process.env.LEDGER_PASSWORD;

if (USERNAME && PASSWORD) {
  app.use((req, res, next) => {
    const header = req.headers.authorization || "";
    const [scheme, encoded] = header.split(" ");

    if (scheme === "Basic" && encoded) {
      const [user, pass] = Buffer.from(encoded, "base64").toString().split(":");
      if (user === USERNAME && pass === PASSWORD) {
        return next();
      }
    }

    res.set("WWW-Authenticate", 'Basic realm="Ledger"');
    res.status(401).send("Authentication required");
  });
} else {
  console.warn(
    "LEDGER_USERNAME/LEDGER_PASSWORD not set, serving without auth. " +
      "Set both before deploying anywhere reachable over the network."
  );
}

app.use(express.static(distDir));

// SPA fallback: any non-file route serves index.html so client-side
// routing (none yet, but this is the standard shape) doesn't 404.
app.get("*", (req, res) => {
  res.sendFile(path.join(distDir, "index.html"));
});

const port = process.env.PORT || 4173;
app.listen(port, () => {
  console.log(`Ledger frontend listening on port ${port}`);
});
