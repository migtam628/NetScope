// Runs inside the touch UI's frame, before the UI itself.  The UI was written to call the engine's HTTP API;
// in the phone app the engine is on the other side of a Bluetooth link, so `fetch('/api/...')` is answered
// by the app shell (window.parent.nsApp), which sends it over the link.  Nothing else about the UI changes.
(() => {
  const app = window.parent && window.parent !== window ? window.parent.nsApp : null;
  if (!app) return;                                       // not embedded: leave the page alone
  const realFetch = window.fetch.bind(window);
  const NO_BODY = new Set([101, 204, 205, 304]);

  window.fetch = async (input, init = {}) => {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (!url.pathname.startsWith("/api/")) return realFetch(input, init);
    const method = (init.method || (typeof input !== "string" && input.method) || "GET").toUpperCase();
    const body = typeof init.body === "string" ? init.body : null;
    const res = await app.request(method, url.pathname + url.search, body);
    return new Response(NO_BODY.has(res.status) ? null : res.body, { status: res.status, headers: { "content-type": res.contentType } });
  };
  window.nsDownload = (path) => app.download("/api/" + path);
})();
