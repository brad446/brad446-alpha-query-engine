// AQI Trading — light access gate (shared password). Cloudflare Pages advanced-mode Worker.
// The code is read from env.ACCESS_CODE, an ENCRYPTED variable set in the Pages project
// (Settings -> Variables and Secrets -> Production). It never lives in this file or git.
// A correct entry sets a 7-day cookie; all requests are gated until then.

const COOKIE = "aqi_gate";
const MAXAGE = 604800; // 7 days

async function tokenFor(code) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("aqi::" + code));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}

function gatePage(msg) {
  const html = `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AlphaQuery Intelligence · Trading</title>
<style>
 html,body{height:100%;margin:0;background:#0a0e14;color:#e6edf3;font-family:"Inter",-apple-system,system-ui,sans-serif}
 .wrap{min-height:100%;display:flex;align-items:center;justify-content:center;padding:20px}
 .card{width:100%;max-width:360px;background:#0d1219;border:1px solid #26313f;border-radius:16px;padding:34px 30px;box-shadow:0 20px 60px rgba(0,0,0,.5)}
 .brand{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#39c5cf;font-weight:800;margin-bottom:4px}
 h1{font-size:17px;margin:0 0 2px;font-weight:700}
 .sub{font-size:12.5px;color:#8b97a8;margin-bottom:22px;line-height:1.5}
 label{display:block;font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:#8b97a8;margin-bottom:7px}
 input{width:100%;box-sizing:border-box;background:#070b10;border:1px solid #2a3746;border-radius:9px;color:#e6edf3;font-size:15px;padding:12px 13px;outline:none}
 input:focus{border-color:#39c5cf}
 button{width:100%;margin-top:16px;background:#1f6feb;border:0;border-radius:9px;color:#fff;font-size:14px;font-weight:700;padding:12px;cursor:pointer}
 button:hover{background:#2a7bff}
 .err{color:#f85149;font-size:12px;margin-top:12px;min-height:14px}
 .foot{margin-top:18px;font-size:10.5px;color:#5c6773;line-height:1.5}
</style></head><body>
<div class="wrap"><form class="card" method="POST" action="/__gate">
 <div class="brand">AlphaQuery Intelligence</div>
 <h1>Trading Desk</h1>
 <div class="sub">Private model ledger — enter the access code to continue.</div>
 <label for="c">Access code</label>
 <input id="c" name="code" type="password" autocomplete="current-password" autofocus>
 <button type="submit">Enter</button>
 <div class="err">${msg || ""}</div>
 <div class="foot">Internal desk · model/mechanical ledger, not audited broker fills. Authorized viewers only.</div>
</form></div></body></html>`;
  return new Response(html, { status: msg ? 401 : 200,
    headers: { "content-type": "text/html;charset=utf-8", "cache-control": "no-store" } });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const code = (env.ACCESS_CODE || "").trim();   // tolerate stray whitespace in the saved value

    if (!code) {
      return new Response("Access gate not configured — set ACCESS_CODE in the Pages project (Settings -> Variables and Secrets), then redeploy.",
        { status: 503, headers: { "content-type": "text/plain", "cache-control": "no-store" } });
    }
    const expected = await tokenFor(code);

    // login submission
    if (request.method === "POST" && url.pathname === "/__gate") {
      const form = await request.formData();
      const entry = (form.get("code") || "").toString().trim();
      if (entry === code) {
        return new Response(null, { status: 302, headers: {
          "location": "/",
          "set-cookie": `${COOKIE}=${expected}; Path=/; Max-Age=${MAXAGE}; HttpOnly; Secure; SameSite=Lax`,
          "cache-control": "no-store" } });
      }
      return gatePage("Incorrect code — try again.");
    }

    // already authenticated?
    const cookies = request.headers.get("cookie") || "";
    if (cookies.split(";").some(c => c.trim() === `${COOKIE}=${expected}`)) {
      return env.ASSETS.fetch(request);
    }

    // otherwise show the gate
    return gatePage("");
  }
};
