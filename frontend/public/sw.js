// Makes Mealplanner installable and gives it an offline screen. Nothing is
// cached: every page load still comes from the server, so no stale versions.
const OFFLINE_HTML = `<!doctype html><html lang="sv"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Mealplanner</title><style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#faf6f1;color:#2f2820;text-align:center;padding:24px}
h1{font-family:Georgia,serif;font-size:1.6rem;margin:0 0 8px}p{color:#8a7a64;margin:0 0 20px}
button{font:inherit;font-weight:600;padding:12px 24px;border-radius:999px;border:0;background:#344c31;color:#fffefb}
</style></head><body><main><h1>Ingen anslutning</h1><p>Mealplanner behöver internet. Försök igen när du är uppkopplad.</p>
<button onclick="location.reload()">Försök igen</button></main></body></html>`;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(
    fetch(event.request).catch(() =>
      new Response(OFFLINE_HTML, { headers: { "Content-Type": "text/html; charset=utf-8" } }),
    ),
  );
});
