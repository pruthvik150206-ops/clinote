"""Single-page web GUI served at "/". It holds no data; it calls /v1/analyze with the user's key."""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Clinical NLP</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:960px;margin:24px auto;padding:0 16px;color:#1d2433;background:#f6f7f9}
 h1{font-size:22px;margin:0 0 4px} p.sub{margin:0 0 16px;color:#5a6478;font-size:14px}
 textarea{width:100%;height:160px;box-sizing:border-box;padding:10px;font:14px/1.4 inherit;border:1px solid #c9ced8;border-radius:6px}
 input{padding:8px;border:1px solid #c9ced8;border-radius:6px;width:260px}
 button{padding:9px 18px;border:0;border-radius:6px;background:#2457c5;color:#fff;font-weight:600;cursor:pointer}
 .row{display:flex;gap:10px;align-items:center;margin:10px 0;flex-wrap:wrap}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:16px}
 .card{background:#fff;border:1px solid #dde1e8;border-radius:8px;padding:12px}
 .card h2{font-size:15px;margin:0 0 8px;text-transform:capitalize}
 .item{padding:6px 0;border-top:1px solid #eef0f4;font-size:14px}
 .tag{display:inline-block;font-size:11px;padding:1px 6px;border-radius:10px;margin-left:6px;background:#e6ecf8}
 .neg{background:#fbe4e4} .code{color:#5a6478;font-size:12px}
 .err{color:#b42318;font-weight:600} details{margin-top:16px} pre{white-space:pre-wrap;font-size:12px}
</style></head><body>
<h1>Clinical NLP</h1>
<p class="sub">Paste a clinical note to extract conditions, symptoms, medications and allergies.
Not a medical device &mdash; outputs need clinician review.</p>
<textarea id="text">Patient is a 54-year-old with type 2 diabetes and hypertension. Denies chest pain.
Takes metformin 500 mg twice daily. Allergic to penicillin.</textarea>
<div class="row">
 <input id="key" type="password" placeholder="API key (blank if auth disabled)" autocomplete="off">
 <button id="go">Analyze</button><span id="status"></span>
</div>
<div id="out" class="grid"></div>
<details><summary>Raw JSON</summary><pre id="raw"></pre></details>
<script>
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function label(it){ return it.term || it.substance || it.text || it.name || JSON.stringify(it); }
function codes(it){
  const c = it.codes || it.code || it.concept || null;
  if (!c) return "";
  return typeof c === "object" ? Object.entries(c).map(([k,v]) => k + ": " + (typeof v === "object" ? JSON.stringify(v) : v)).join(", ") : String(c);
}
document.getElementById("go").onclick = async () => {
  const st = document.getElementById("status"), out = document.getElementById("out");
  st.textContent = "Analyzing..."; st.className = ""; out.innerHTML = "";
  try {
    const r = await fetch("/v1/analyze", {method:"POST",
      headers:{"Content-Type":"application/json","X-API-Key":document.getElementById("key").value},
      body: JSON.stringify({text: document.getElementById("text").value})});
    const data = await r.json();
    document.getElementById("raw").textContent = JSON.stringify(data, null, 2);
    if (!r.ok) { st.textContent = data.error || ("Error " + r.status); st.className = "err"; return; }
    st.textContent = "Done";
    const groups = data.entities || data.summary || {};
    for (const [kind, items] of Object.entries(groups)) {
      if (!Array.isArray(items)) continue;
      const rows = items.length ? items.map(it => {
        const a = it.assertion || "";
        return '<div class="item">' + esc(label(it)) +
          (a ? '<span class="tag ' + (a === "present" ? "" : "neg") + '">' + esc(a) + '</span>' : "") +
          (codes(it) ? '<div class="code">' + esc(codes(it)) + '</div>' : "") + '</div>';
      }).join("") : '<div class="item code">none found</div>';
      out.insertAdjacentHTML("beforeend", '<div class="card"><h2>' + esc(kind) + ' (' + items.length + ')</h2>' + rows + '</div>');
    }
  } catch (e) { st.textContent = "Request failed: " + e; st.className = "err"; }
};
</script></body></html>"""
