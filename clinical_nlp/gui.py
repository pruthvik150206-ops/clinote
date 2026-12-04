"""Clinote web interface, served at "/".

A single self-contained page. It holds no patient data: it calls POST /v1/analyze (and POST /v1/ocr
for photos when the server has the handwriting reader) and renders the result, with a plain-language
"Simple explanation" first. The only external file is Tesseract.js (cdn.jsdelivr.net), loaded on demand
for the in-browser "basic reader". GET /health tells the page what the server supports.
"""

import json

from .ui_i18n import LANG_NAMES, SPEECH_LANG, UI


def _js(obj: object) -> str:
    # safe inside <script>: no "</" sequences, no raw U+2028/9
    return (json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Clinote</title>
<meta name="description" content="Clinote extracts conditions, symptoms, medications, allergies and care plans from clinical notes, mapped to SNOMED CT, ICD-10-CM and RxNorm.">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%230f766e'/%3E%3Cpath d='M14 8h4v6h6v4h-6v6h-4v-6H8v-4h6z' fill='white'/%3E%3C/svg%3E">
<style>
:root{
  --bg:#f4f6f8; --panel:#ffffff; --ink:#15202b; --muted:#5b6b7b; --line:#dde3ea; --soft:#eef2f6;
  --brand:#0f766e; --brand-ink:#ffffff; --focus:#0ea5e9;
  --cond:#b42318; --cond-bg:#fde8e7; --sym:#a15c07; --sym-bg:#fdf0d9; --med:#1d4ed8; --med-bg:#e3ebfd;
  --alg:#7e22ce; --alg-bg:#f1e5fc; --plan:#047857; --plan-bg:#dcf5ea;
  --ok:#047857; --bad:#b42318; --warn:#a15c07;
  --shadow:0 1px 2px rgba(16,24,40,.06),0 1px 3px rgba(16,24,40,.08);
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    --bg:#0d1117; --panel:#151b23; --ink:#e6edf3; --muted:#9aa7b4; --line:#2a333d; --soft:#1c242e;
    --brand:#2dd4bf; --brand-ink:#04201d; --focus:#38bdf8;
    --cond:#ff8a80; --cond-bg:#3a1a19; --sym:#f5b94a; --sym-bg:#36280f; --med:#8ab4ff; --med-bg:#16244a;
    --alg:#d7a6ff; --alg-bg:#2c1942; --plan:#5fe0a8; --plan-bg:#0f3326;
    --ok:#5fe0a8; --bad:#ff8a80; --warn:#f5b94a; --shadow:none;
  }
}
:root[data-theme="dark"]{
  --bg:#0d1117; --panel:#151b23; --ink:#e6edf3; --muted:#9aa7b4; --line:#2a333d; --soft:#1c242e;
  --brand:#2dd4bf; --brand-ink:#04201d; --focus:#38bdf8;
  --cond:#ff8a80; --cond-bg:#3a1a19; --sym:#f5b94a; --sym-bg:#36280f; --med:#8ab4ff; --med-bg:#16244a;
  --alg:#d7a6ff; --alg-bg:#2c1942; --plan:#5fe0a8; --plan-bg:#0f3326;
  --ok:#5fe0a8; --bad:#ff8a80; --warn:#f5b94a; --shadow:none;
}
*{box-sizing:border-box}
[hidden]{display:none!important}
html,body{margin:0}
body{background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
button,input,select,textarea{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.wrap{max-width:1280px;margin:0 auto;padding:0 16px}
header.top{background:var(--panel);border-bottom:1px solid var(--line)}
header.top .wrap{display:flex;align-items:center;gap:14px;min-height:60px;flex-wrap:wrap;padding-top:8px;padding-bottom:8px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:20px;letter-spacing:-.01em}
.logo{width:30px;height:30px;border-radius:8px;background:var(--brand);display:grid;place-items:center}
.logo svg{width:18px;height:18px;fill:var(--brand-ink)}
.tag{color:var(--muted);font-size:14px}
.spacer{flex:1}
.pill{display:inline-flex;align-items:center;gap:6px;font-size:12.5px;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:3px 10px;background:var(--panel)}
.dot{width:8px;height:8px;border-radius:50%;background:var(--muted)}
.dot.ok{background:var(--ok)} .dot.bad{background:var(--bad)}
.iconbtn{border:1px solid var(--line);background:var(--panel);border-radius:8px;padding:5px 9px;cursor:pointer}
main.wrap{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:16px;padding-top:16px;padding-bottom:24px;align-items:start}
@media (max-width:980px){main.wrap{grid-template-columns:minmax(0,1fr)}}
.panel{min-width:0;background:var(--panel);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow)}
.panel>.hd{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.panel>.hd h2{font-size:15px;margin:0}
.panel>.bd{padding:14px}
.input-panel{position:sticky;top:12px}
@media (max-width:980px){.input-panel{position:static}}
.samples{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.chip{border:1px solid var(--line);background:var(--soft);border-radius:999px;padding:4px 11px;font-size:13px;cursor:pointer}
.chip:hover{border-color:var(--brand)}
textarea#text{width:100%;min-height:300px;resize:vertical;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--panel);font:14px/1.55 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}
.muted{color:var(--muted)} .small{font-size:12.5px}
input#key{flex:1;min-width:180px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.btn{border:1px solid var(--line);background:var(--panel);border-radius:8px;padding:8px 14px;cursor:pointer;font-weight:600}
.btn.primary{background:var(--brand);border-color:var(--brand);color:var(--brand-ink)}
.btn:disabled{opacity:.55;cursor:not-allowed}
.kbd{font:12px ui-monospace,Menlo,monospace;border:1px solid var(--line);border-bottom-width:2px;border-radius:4px;padding:0 4px;color:var(--muted)}
.note{margin-top:12px;padding:10px 12px;border-radius:8px;background:var(--soft);font-size:12.5px;color:var(--muted)}
.langsel select{font:inherit;font-size:14px;padding:5px 8px;border:1px solid var(--line);border-radius:8px;background:var(--panel);color:var(--ink);cursor:pointer}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.alert.warn{border-color:var(--warn);color:var(--ink);background:var(--sym-bg);margin:12px 0 0}
.asw{margin:0 0 6px;font-size:.9em;color:var(--muted)}
.alert{padding:10px 12px;border-radius:8px;border:1px solid var(--bad);color:var(--bad);background:var(--cond-bg);margin-bottom:12px}
.empty{padding:48px 20px;text-align:center;color:var(--muted)}
.empty b{display:block;color:var(--ink);font-size:16px;margin-bottom:4px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin-bottom:14px}
.stat{border:1px solid var(--line);border-radius:10px;padding:8px 10px;background:var(--panel)}
.stat .n{font-size:22px;font-weight:700;line-height:1.1}
.stat .l{font-size:12px;color:var(--muted)}
.stat.cond .n{color:var(--cond)} .stat.sym .n{color:var(--sym)} .stat.med .n{color:var(--med)} .stat.alg .n{color:var(--alg)} .stat.plan .n{color:var(--plan)}
.tabs{display:flex;gap:2px;border-bottom:1px solid var(--line);margin:0 -14px 14px;padding:0 10px;overflow-x:auto}
.tab{border:0;background:none;padding:9px 12px;cursor:pointer;color:var(--muted);border-bottom:2px solid transparent;white-space:nowrap;font-weight:600}
.tab[aria-selected="true"]{color:var(--ink);border-bottom-color:var(--brand)}
.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:12.5px;color:var(--muted);margin-bottom:10px}
.legend span{display:inline-flex;align-items:center;gap:5px}
.sw{width:12px;height:12px;border-radius:3px;display:inline-block}
.hl{white-space:pre-wrap;word-wrap:break-word;font:14px/1.75 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--panel);max-height:560px;overflow:auto}
mark{border-radius:4px;padding:1px 2px;color:inherit;cursor:help}
mark.condition{background:var(--cond-bg);box-shadow:inset 0 -2px 0 var(--cond)}
mark.symptom{background:var(--sym-bg);box-shadow:inset 0 -2px 0 var(--sym)}
mark.medication{background:var(--med-bg);box-shadow:inset 0 -2px 0 var(--med)}
mark.allergy{background:var(--alg-bg);box-shadow:inset 0 -2px 0 var(--alg)}
mark.absent{text-decoration:line-through;opacity:.7}
mark.possible{box-shadow:inset 0 -2px 0 var(--warn);background-image:repeating-linear-gradient(90deg,transparent 0 3px,rgba(127,127,127,.12) 3px 6px)}
mark.family{font-style:italic}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.card{border:1px solid var(--line);border-radius:10px;overflow:hidden}
.card h3{margin:0;font-size:14px;padding:9px 12px;display:flex;align-items:center;gap:8px;border-bottom:1px solid var(--line);background:var(--soft)}
.card h3 .sw{width:10px;height:10px}
.card .count{margin-left:auto;font-size:12px;color:var(--muted);font-weight:500}
.item{padding:9px 12px;border-top:1px solid var(--line)}
.item:first-of-type{border-top:0}
.item .t{font-weight:600}
.item .sub{font-size:12.5px;color:var(--muted)}
.badges{display:flex;gap:4px;flex-wrap:wrap;margin-top:4px}
.b{font-size:11.5px;border-radius:999px;padding:1px 8px;border:1px solid var(--line);color:var(--muted);white-space:nowrap}
.b.present{color:var(--ok);border-color:var(--ok)} .b.absent{color:var(--bad);border-color:var(--bad)} .b.possible{color:var(--warn);border-color:var(--warn)}
.code{font:11.5px ui-monospace,Menlo,monospace;background:var(--soft);border:1px solid var(--line);border-radius:5px;padding:1px 6px;white-space:nowrap}
.none{padding:12px;color:var(--muted);font-size:13px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:600;background:var(--soft)}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px}
.arrow{color:var(--muted);padding:0 6px}
pre.json{margin:0;max-height:560px;overflow:auto;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--soft);font:12.5px/1.5 ui-monospace,Menlo,monospace}
footer{color:var(--muted);font-size:12.5px;padding:8px 16px 28px;text-align:center}
.spin{width:14px;height:14px;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;display:inline-block;animation:r .7s linear infinite;vertical-align:-2px}
@keyframes r{to{transform:rotate(360deg)}}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.modes{display:grid;grid-template-columns:1fr 1fr;gap:6px;background:var(--soft);padding:4px;border-radius:10px;margin-bottom:12px}
.mode{border:0;background:none;border-radius:8px;padding:9px 8px;font-weight:600;cursor:pointer;color:var(--muted)}
.mode[aria-selected="true"]{background:var(--panel);color:var(--ink);box-shadow:var(--shadow);outline:1px solid var(--line)}
.drop{border:2px dashed var(--line);border-radius:12px;padding:18px 14px;text-align:center;background:var(--panel)}
.drop.over{border-color:var(--brand);background:var(--soft)}
.drop b{display:block;font-size:16px;margin:6px 0 2px}
.big-ico{font-size:34px;line-height:1}
.row.center{justify-content:center}
.linkbtn{border:0;background:none;color:var(--brand);text-decoration:underline;cursor:pointer;padding:0;font-size:inherit}
#preview{max-width:100%;max-height:300px;border-radius:8px;border:1px solid var(--line);display:block;margin:0 auto 10px}
.reader{border:1px solid var(--line);border-radius:10px;padding:8px 12px 10px;margin:12px 0}
.reader label{display:block;padding:4px 0;cursor:pointer}
.reader label.off{opacity:.55;cursor:not-allowed}
.btn.wide{width:100%;padding:11px;font-size:16px}
.progress{margin-top:10px}
.progress .bar{height:6px;border-radius:99px;background:var(--soft);overflow:hidden;margin-bottom:4px}
.progress .bar i{display:block;height:100%;width:0;background:var(--brand);transition:width .3s}
.progress.busy .bar i{width:40%!important;animation:slide 1.2s ease-in-out infinite}
@keyframes slide{0%{margin-left:-40%}100%{margin-left:100%}}
.lbl{display:block;font-weight:600;margin:14px 0 6px}
.lbl .small{font-weight:400}
.pl{font-size:16px;line-height:1.6}
.pl.big{font-size:19px}
.pl-top{display:flex;gap:10px;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;margin-bottom:12px}
.headline{font-size:1.25em;font-weight:700;margin:0;flex:1 1 260px}
.urgent{border:2px solid var(--bad);background:var(--cond-bg);color:var(--ink);border-radius:10px;padding:10px 12px;margin-bottom:14px}
.psec{border:1px solid var(--line);border-radius:12px;margin-bottom:12px;overflow:hidden}
.psec>h3{margin:0;font-size:1em;padding:10px 14px;background:var(--soft);display:flex;gap:8px;align-items:center}
.psec>h3 .ico{font-size:1.2em}
.pitem{padding:10px 14px;border-top:1px solid var(--line)}
.psec>h3+.pitem{border-top:0}
.pitem .nm{font-weight:700}
.pitem .term{color:var(--muted);font-size:.85em;margin-left:6px}
.pitem .ex{color:var(--ink);opacity:.9;margin-top:2px}
.medgrid{display:grid;grid-template-columns:max-content 1fr;gap:2px 12px;margin-top:6px;font-size:.95em}
.medgrid dt{color:var(--muted)} .medgrid dd{margin:0}
.chipok{display:inline-block;font-size:.75em;border-radius:99px;padding:1px 9px;margin-left:6px;border:1px solid var(--plan);color:var(--plan);vertical-align:2px}
.psec.avoid{border-color:var(--bad)} .psec.avoid>h3{background:var(--cond-bg);color:var(--bad)}
.psec.good>h3{background:var(--plan-bg)}
.steps{margin:0;padding:6px 14px 10px 36px} .steps li{padding:4px 0}
.steps li.no{color:var(--bad);font-weight:600}
.gloss{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;padding:10px 14px;margin:0}
.gloss dt{font:600 .9em ui-monospace,Menlo,monospace;background:var(--soft);border-radius:5px;padding:1px 7px;align-self:start}
.gloss dd{margin:0}
.disc{font-size:.85em;color:var(--muted);border-top:1px solid var(--line);padding-top:10px;margin-top:4px}
.tabsep{align-self:center;color:var(--muted);font-size:12px;padding:0 6px 0 10px;white-space:nowrap}
</style>
</head>
<body>
<header class="top">
  <div class="wrap">
    <div class="brand"><div class="logo" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M10 3h4v7h7v4h-7v7h-4v-7H3v-4h7z"/></svg></div>Clinote</div>
    <div class="tag" data-i18n="tag">Understand your clinical notes in plain words</div>
    <div class="spacer"></div>
    <label class="langsel"><span class="sr" data-i18n="lang_label">Language</span><select id="lang">
      <option value="en">English</option><option value="hi" lang="hi">हिन्दी</option><option value="kn" lang="kn">ಕನ್ನಡ</option></select></label>
    <span class="pill" id="health"><span class="dot" id="hdot"></span><span id="htext">Checking API…</span></span>
    <button class="iconbtn" id="theme" type="button" aria-label="Toggle colour theme" title="Toggle colour theme">◐</button>
  </div>
</header>

<main class="wrap">
  <section class="panel input-panel" aria-labelledby="in-h">
    <div class="hd"><h2 id="in-h" data-i18n="in_h">Your clinical note</h2><span class="spacer"></span><span class="small muted" id="chars"></span></div>
    <div class="bd">
      <div class="modes" role="tablist" aria-label="How to add your note">
        <button class="mode" role="tab" type="button" data-mode="photo" aria-selected="true" data-i18n="mode_photo">📷 Photo of note</button>
        <button class="mode" role="tab" type="button" data-mode="type" aria-selected="false" data-i18n="mode_type">⌨️ Type or paste</button>
      </div>

      <div id="photo-pane">
        <div class="drop" id="drop">
          <div id="drop-empty">
            <div class="big-ico" aria-hidden="true">📄</div>
            <b data-i18n="drop_title">Take a photo of your note or prescription</b>
            <div class="small muted" data-i18n="drop_tip">Lay the paper flat, in good light, and fill the frame.</div>
            <div class="row center">
              <label class="btn primary" for="cam" data-i18n="take">📷 Take photo</label>
              <label class="btn" for="gallery" data-i18n="choose">🖼️ Choose image</label>
            </div>
            <div class="small muted" style="margin-top:8px"><span data-i18n="drag">or drag an image here ·</span> <button class="linkbtn" id="sampleimg" type="button" data-i18n="sample_photo">try a sample photo</button></div>
          </div>
          <div id="drop-full" hidden>
            <img id="preview" alt="Your photo of the clinical note">
            <button class="btn" id="removeimg" type="button" style="font-weight:500" data-i18n="change_photo">Use a different photo</button>
          </div>
        </div>
        <input id="cam" type="file" accept="image/*" capture="environment" hidden>
        <input id="gallery" type="file" accept="image/*" hidden>
        <fieldset class="reader">
          <legend class="small muted" data-i18n="reader_q">How should we read the photo?</legend>
          <label id="lbl-server"><input type="radio" name="reader" value="server" id="r-server"> <b data-i18n="r_server">Handwriting reader</b>
            <span class="small muted" id="server-desc">— best for handwritten notes; the photo is sent to Claude (Anthropic) only to read the words</span></label>
          <label><input type="radio" name="reader" value="local" id="r-local"> <b data-i18n="r_local">Basic reader</b>
            <span class="small muted" data-i18n="local_desc">— for printed or typed notes only (it cannot read handwriting); the photo never leaves your device</span></label>
        </fieldset>
        <button class="btn primary wide" id="readbtn" type="button" disabled data-i18n="readbtn">Read &amp; explain my note</button>
        <div id="progress" class="progress" hidden role="status"><div class="bar"><i id="pbar"></i></div><span id="ptext" class="small muted"></span></div>
        <div id="readwarn" class="alert warn" role="alert" hidden></div>
      </div>

      <div id="type-pane" hidden>
        <div class="samples" role="group" aria-label="Load a sample note">
          <span class="small muted" style="align-self:center" data-i18n="samples">Samples:</span>
          <button class="chip" type="button" data-sample="discharge">Discharge summary</button>
          <button class="chip" type="button" data-sample="messy">Messy ER note</button>
          <button class="chip" type="button" data-sample="afib">AFib / warfarin</button>
          <button class="chip" type="button" data-sample="allergy">Drug reaction</button>
          <button class="chip" type="button" data-sample="negation">Negations &amp; family</button>
        </div>
      </div>

      <div id="textwrap">
        <label for="text" class="lbl" id="textlbl">Note text</label>
        <textarea id="text" spellcheck="false" data-i18n-ph="placeholder" placeholder="Paste or type a clinical note, load a sample, or open a .txt file…"></textarea>
        <div class="row" id="keyrow" hidden>
          <label for="key" class="small muted">API key</label>
          <input id="key" type="password" autocomplete="off" placeholder="Required by this server">
        </div>
        <div class="row">
          <button class="btn primary" id="go" type="button">Explain</button>
          <span class="small muted kbdhint"><span class="kbd">⌘/Ctrl</span> + <span class="kbd">Enter</span></span>
          <span class="spacer"></span>
          <label class="btn" for="file" style="font-weight:500" id="txtbtn" data-i18n="open_txt">Open .txt</label>
          <input id="file" type="file" accept=".txt,text/plain" hidden>
          <button class="btn" id="clear" type="button" style="font-weight:500" data-i18n="clear">Clear</button>
        </div>
      </div>
      <div class="note" data-i18n="demo">Demo only — please do not use real patient information. Clinote is not a medical device; always check with your doctor.</div>
    </div>
  </section>

  <section class="panel" aria-labelledby="out-h" aria-live="polite">
    <div class="hd"><h2 id="out-h" data-i18n="out_h">Results</h2><span class="spacer"></span><span class="small muted" id="meta"></span></div>
    <div class="bd" id="out">
      <div class="empty"><b data-i18n="empty_t">Your explanation will appear here</b><span data-i18n="empty_s">Take or choose a photo of a clinical note, or type it in.</span></div>
    </div>
  </section>
</main>
<footer data-i18n="footer">Clinote · explanations come from a fixed, reviewed medical dictionary, not from AI · SNOMED CT / ICD-10-CM / RxNorm codes are illustrative and must be verified against licensed terminology before clinical use.</footer>

<script>
(function () {
  "use strict";
  var SAMPLES = {
    discharge: "DISCHARGE SUMMARY\nChief Complaint: Chest pain x 2 days\nHPI: 64 y/o female with h/o HTN, hyperlipidemia and T2DM presented with substernal chest pressure radiating to left arm. No fever. Denies SOB, nausea or vomiting. Troponin elevated, ECG showed ST elevation. Diagnosed with NSTEMI.\nPMH: Hypertension, Type 2 DM, CKD stage 3\nFamily history: Father died of heart attack at 55.\nMedications on admission: lisinopril 20 mg daily, atorvastatin 40 mg qhs, metformin 1000 mg BID\nAllergies: Sulfa drugs (rash); iodine contrast - anaphylaxis\nHospital course: Started aspirin 325 mg and clopidogrel 600 mg load. Underwent angioplasty with stent.\nDischarge Plan:\n1. Continue aspirin 81 mg PO daily and clopidogrel 75 mg daily for 12 months.\n2. Hold metformin for 48 hours post contrast; restart thereafter.\n3. Cardiac rehab referral. Low sodium diet, no smoking.\n4. Follow-up with cardiology in 2 weeks. Repeat lipid panel in 6 weeks.",
    messy: "pt came w/ high temp n cough 3 days, throat paining. no breathlessness. he has asthma since childhood, uses ventolin prn. not allergic to anything known. doc said to take paracetamol 650mg tds for fever and drink lots of water, come back if fever persists > 3 days. ?viral URTI vs strep pharyngitis. will do throat swab",
    afib: "Pt c/o dizziness and palpitations. Hx of AFib on warfarin 5 mg daily. INR monitoring advised. Avoid NSAIDs.",
    allergy: "Child with fever, rash and swelling of lips after amoxicillin. Likely amoxicillin allergy (angioedema). Stop amoxicillin. Give cetirizine 10 mg.",
    negation: "Patient denies any chest pain. Mother has diabetes. No history of asthma. Takes omeprazole 20 mg for acid reflux."
  };
  var $ = function (id) { return document.getElementById(id); };
  var text = $("text"), go = $("go"), out = $("out"), keyInput = $("key");
  var needKey = false, maxChars = null, last = null, activeTab = "plain", serverOcr = false, photo = null, mode = "photo";
  var bigText = store("clinote-big") === "1";
  var UI = /*UI_JSON*/, LANG_NAMES = /*LANG_NAMES_JSON*/, SPEECH_LANG = /*SPEECH_JSON*/;
  var lang = store("clinote-lang");
  if (!UI[lang]) lang = /^kn/i.test(navigator.language || "") ? "kn" : /^hi/i.test(navigator.language || "") ? "hi" : "en";
  function T(k, vars) {
    var s = UI[lang] && UI[lang][k] != null ? UI[lang][k] : UI.en[k];
    if (s == null) s = k;
    if (vars) Object.keys(vars).forEach(function (v) { s = s.split("{" + v + "}").join(vars[v]); });
    return s;
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } }

  // ---------- theme ----------
  var saved = store("clinote-theme");
  if (saved === "light" || saved === "dark") document.documentElement.setAttribute("data-theme", saved);
  $("theme").addEventListener("click", function () {
    var cur = document.documentElement.getAttribute("data-theme") ||
      (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    var next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    store("clinote-theme", next);
  });

  // ---------- language ----------
  function applyLang() {
    document.documentElement.lang = lang;
    $("lang").value = lang;
    document.querySelectorAll("[data-i18n]").forEach(function (el) { el.innerHTML = T(el.getAttribute("data-i18n")); });
    document.querySelectorAll("[data-i18n-ph]").forEach(function (el) { el.placeholder = T(el.getAttribute("data-i18n-ph")); });
    if (!go.disabled) go.textContent = T("explain");
    setMode(mode); setReader(); updateChars();
  }
  $("lang").addEventListener("change", function () {
    lang = UI[this.value] ? this.value : "en";
    store("clinote-lang", lang);
    applyLang();
    $("readwarn").hidden = true;
    if (last && last.note) { text.value = last.note; updateChars(); analyze(); }
  });

  // ---------- health ----------
  function setHealth(ok, msg) { $("hdot").className = "dot " + (ok ? "ok" : "bad"); $("htext").textContent = msg; }
  fetch("/health", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (h) {
    needKey = !!(h.auth && h.auth.analyze === "key");
    maxChars = h.public_max_chars || null;
    $("keyrow").hidden = !needKey;
    serverOcr = !!(h.ocr && h.ocr.server);
    setReader(true);
    setHealth(true, "API online · v" + h.engine_version + " · " + h.concepts + " concepts");
    updateChars();
  }).catch(function () { setHealth(false, "API unreachable"); });

  // ---------- input ----------
  function updateChars() {
    var n = text.value.length;
    $("chars").textContent = n.toLocaleString() + (maxChars ? " / " + maxChars.toLocaleString() : "") + " " + T("chars");
    $("chars").style.color = maxChars && n > maxChars ? "var(--bad)" : "";
  }
  text.addEventListener("input", updateChars);
  document.querySelectorAll("[data-sample]").forEach(function (b) {
    b.addEventListener("click", function () { text.value = SAMPLES[b.getAttribute("data-sample")]; updateChars(); analyze(); });
  });
  $("clear").addEventListener("click", function () { text.value = ""; updateChars(); text.focus(); });
  $("file").addEventListener("change", function (e) {
    var f = e.target.files && e.target.files[0]; if (!f) return;
    var rd = new FileReader();
    rd.onload = function () { text.value = String(rd.result || ""); updateChars(); analyze(); };
    rd.readAsText(f); e.target.value = "";
  });
  text.addEventListener("keydown", function (e) { if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); analyze(); } });
  go.addEventListener("click", analyze);

  // ---------- input mode ----------
  function setMode(m) {
    mode = m;
    document.querySelectorAll("[data-mode]").forEach(function (b) { b.setAttribute("aria-selected", String(b.getAttribute("data-mode") === m)); });
    $("photo-pane").hidden = m !== "photo";
    $("type-pane").hidden = m !== "type";
    $("textwrap").hidden = m === "photo" && !text.value;
    $("textlbl").innerHTML = m === "photo" ? T("text_photo") : esc(T("text_type"));
    $("txtbtn").hidden = m === "photo";
    store("clinote-mode", m);
  }
  document.querySelectorAll("[data-mode]").forEach(function (b) { b.addEventListener("click", function () { setMode(b.getAttribute("data-mode")); }); });

  // ---------- photo ----------
  function setReader(reset) {
    var srv = $("r-server");
    srv.disabled = !serverOcr;
    $("lbl-server").className = serverOcr ? "" : "off";
    $("server-desc").textContent = serverOcr ? T("srv_on") : T("srv_off");
    if (reset || (srv.checked && !serverOcr) || (!srv.checked && !$("r-local").checked)) (serverOcr ? srv : $("r-local")).checked = true;
  }
  function setProgress(pct, msg, busy) {
    var pr = $("progress"); pr.hidden = pct == null; pr.className = "progress" + (busy ? " busy" : "");
    if (pct != null) { $("pbar").style.width = pct + "%"; $("ptext").textContent = msg || ""; }
  }
  function useCanvas(canvas) {
    photo = { canvas: canvas, dataUrl: canvas.toDataURL("image/jpeg", 0.85) };
    $("preview").src = photo.dataUrl;
    $("drop-empty").hidden = true; $("drop-full").hidden = false; $("readbtn").disabled = false;
    setProgress(null); $("readwarn").hidden = true;
  }
  function loadPhoto(file) {
    if (!file) return;
    if (!/^image\//.test(file.type)) { showError(T("choose_image")); return; }
    var draw = function (src, w, h) {
      var scale = Math.min(1, 2000 / Math.max(w, h));
      var c = document.createElement("canvas"); c.width = Math.round(w * scale); c.height = Math.round(h * scale);
      var g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(src, 0, 0, c.width, c.height);
      useCanvas(c);
    };
    var fail = function () { showError(T("open_fail")); };
    if (window.createImageBitmap) {
      createImageBitmap(file, { imageOrientation: "from-image" }).then(function (b) { draw(b, b.width, b.height); }, function () {
        var img = new Image(); img.onload = function () { draw(img, img.naturalWidth, img.naturalHeight); URL.revokeObjectURL(img.src); };
        img.onerror = fail; img.src = URL.createObjectURL(file);
      });
    } else {
      var img = new Image(); img.onload = function () { draw(img, img.naturalWidth, img.naturalHeight); }; img.onerror = fail; img.src = URL.createObjectURL(file);
    }
  }
  ["cam", "gallery"].forEach(function (id) {
    $(id).addEventListener("change", function (e) { loadPhoto(e.target.files && e.target.files[0]); e.target.value = ""; });
  });
  var drop = $("drop");
  ["dragenter", "dragover"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("over"); }); });
  ["dragleave", "drop"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("over"); }); });
  drop.addEventListener("drop", function (e) { loadPhoto(e.dataTransfer.files && e.dataTransfer.files[0]); });
  $("removeimg").addEventListener("click", function () {
    photo = null; $("drop-empty").hidden = false; $("drop-full").hidden = true; $("readbtn").disabled = true; setProgress(null); $("readwarn").hidden = true;
  });
  $("sampleimg").addEventListener("click", function () {
    var lines = ["CITY CLINIC - OUTPATIENT NOTE", "", "Pt: 45 y/o male. c/o fever and cough x 3 days,",
      "sore throat. No breathlessness.", "H/o hypertension on amlodipine 5 mg daily.", "Allergies: penicillin (rash).",
      "Dx: viral URTI", "", "Rx:", "1. Tab paracetamol 650 mg TDS x 3 days", "2. Tab cetirizine 10 mg at night x 5 days",
      "3. Continue amlodipine 5 mg daily", "Advice: warm fluids, rest. Avoid ibuprofen.", "Follow-up after 3 days if fever persists."];
    var c = document.createElement("canvas"); c.width = 1400; c.height = 90 + lines.length * 62;
    var g = c.getContext("2d"); g.fillStyle = "#fbfaf4"; g.fillRect(0, 0, c.width, c.height);
    g.fillStyle = "#1b2a52"; g.font = "40px Georgia, 'Times New Roman', serif";
    lines.forEach(function (l, i) { g.fillText(l, 60, 80 + i * 62); });
    useCanvas(c);
  });
  var tessLoading = null;
  function loadTesseract() {
    if (window.Tesseract) return Promise.resolve();
    if (tessLoading) return tessLoading;
    tessLoading = new Promise(function (ok, bad) {
      var sc = document.createElement("script");
      sc.src = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";
      sc.onload = ok; sc.onerror = function () { tessLoading = null; bad(new Error(T("reader_fail"))); };
      document.head.appendChild(sc);
    });
    return tessLoading;
  }
  function readLocal() {
    setProgress(3, T("loading_reader"));
    return loadTesseract().then(function () {
      return Tesseract.recognize(photo.canvas, "eng", { logger: function (m) {
        if (m.status === "recognizing text") setProgress(Math.max(10, Math.round(m.progress * 100)), T("reading_words", { n: Math.round(m.progress * 100) }));
        else if (m.status) setProgress(8, T("preparing"));
      } });
    }).then(function (r) {
      var d = (r && r.data) || {};
      // Tesseract only reads print; on handwriting its mean word confidence is low and the text is mostly wrong
      return { text: (d.text || "").replace(/[ \t]+\n/g, "\n").trim(), conf: typeof d.confidence === "number" ? d.confidence : null };
    });
  }
  function readServer() {
    setProgress(30, T("reading_hw"), true);
    var headers = { "Content-Type": "application/json" };
    if (keyInput.value) headers["X-API-Key"] = keyInput.value;
    return fetch("/v1/ocr", { method: "POST", headers: headers, body: JSON.stringify({ image: photo.dataUrl }) })
      .then(function (r) {
        return r.json().catch(function () { return { error: "HTTP " + r.status }; })
          .then(function (d) { if (!r.ok) throw new Error(d.error || ("HTTP " + r.status)); return { text: d.text || "", conf: null }; });
      });
  }
  $("readbtn").addEventListener("click", function () {
    if (!photo) return;
    var btn = $("readbtn"); btn.disabled = true; $("readwarn").hidden = true;
    var useServer = $("r-server").checked && serverOcr;
    (useServer ? readServer() : readLocal()).then(function (res) {
      var t = res.text;
      if (!t || t.replace(/\W/g, "").length < 8) throw new Error(T("no_text") + (useServer ? "" : (serverOcr ? T("low_conf_hw") : "")));
      text.value = t; updateChars(); $("textwrap").hidden = false;
      if (res.conf != null && res.conf < 65) {
        // don't explain text we probably misread; ask the person to check it first
        setProgress(null);
        var w = $("readwarn"); w.textContent = T("low_conf", { n: Math.round(res.conf) }) + (serverOcr ? T("low_conf_hw") : T("low_conf_off"));
        w.hidden = false; w.scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }
      setProgress(100, T("done", { n: t.split(/\s+/).length }));
      analyze();
    }).catch(function (e) {
      setProgress(null);
      showError((e.message === "Failed to fetch" ? T("cant_reach") : e.message));
    }).then(function () { btn.disabled = false; });
  });

  // ---------- analyze ----------
  function analyze() {
    var note = text.value;
    if (!note.trim()) { showError(T("enter_note")); return; }
    if (maxChars && note.length > maxChars) { showError(T("too_long", { n: maxChars.toLocaleString() })); return; }
    if (needKey && !keyInput.value) { showError(T("need_key")); keyInput.focus(); return; }
    $("readwarn").hidden = true;
    go.disabled = true; go.innerHTML = '<span class="spin"></span> ' + esc(T("explaining"));
    var headers = { "Content-Type": "application/json" };
    if (keyInput.value) headers["X-API-Key"] = keyInput.value;
    fetch("/v1/analyze", { method: "POST", headers: headers, body: JSON.stringify({ text: note, lang: lang }) })
      .then(function (r) {
        return r.json().catch(function () { return { error: "HTTP " + r.status }; })
          .then(function (d) { if (!r.ok) throw new Error(d.error || ("HTTP " + r.status)); return d; });
      })
      .then(function (d) {
        last = { note: note, res: d }; activeTab = "plain"; render();
        if (window.innerWidth <= 980) out.closest("section").scrollIntoView({ behavior: "smooth", block: "start" });
      })
      .catch(function (e) { showError(e.message === "Failed to fetch" ? T("cant_reach") : e.message); })
      .then(function () { go.disabled = false; go.textContent = T("explain"); });
  }
  function showError(msg) {
    var prev = out.querySelector(".alert"); if (prev) prev.remove();
    var d = document.createElement("div"); d.className = "alert"; d.setAttribute("role", "alert"); d.textContent = msg;
    out.prepend(d);
  }

  // ---------- helpers ----------
  var CODE_LABEL = { snomed_ct: "SNOMED", icd10_cm: "ICD-10", rxnorm: "RxNorm" };
  function codes(c) {
    if (!c) return "";
    return Object.keys(c).filter(function (k) { return c[k]; }).map(function (k) {
      return '<span class="code" title="' + esc(k) + '">' + esc((CODE_LABEL[k] || k) + " " + c[k]) + "</span>";
    }).join(" ");
  }
  function badge(v, cls) { return v ? '<span class="b ' + esc(cls || v) + '">' + esc(String(v).replace(/_/g, " ")) + "</span>" : ""; }
  function ctxBadges(o) {
    return badge(o.assertion) +
      (o.experiencer && o.experiencer !== "patient" ? badge(o.experiencer, "") : "") +
      (o.temporality && o.temporality !== "current" ? badge(o.temporality, "") : "");
  }
  function pref(e) { return (e.concept && e.concept.preferred) || e.text || ""; }

  // ---------- render ----------
  function render() {
    if (!last) return;
    var r = last.res, E = r.entities || {}, S = r.summary || {};
    var cond = S.conditions || [], sym = S.symptoms || [], meds = S.medications || [];
    var alg = E.allergies || [], plan = E.treatments || [], rel = r.relations || [];
    var m = r.meta || {};
    $("meta").textContent = (m.processing_ms != null ? m.processing_ms + " ms · " : "") +
      (m.sentences != null ? m.sentences + " sentences" : "") + (m.structured ? " · sectioned note" : "");

    var html = "";
    (m.warnings || []).forEach(function (w) { html += '<div class="alert" style="border-color:var(--warn);color:var(--warn);background:var(--sym-bg)">' + esc(w) + "</div>"; });
    if (activeTab !== "plain") html += '<div class="stats">' +
      stat("cond", cond.length, "Conditions") + stat("sym", sym.length, "Symptoms") + stat("med", meds.length, "Medications") +
      stat("alg", alg.filter(function (a) { return a.type === "allergy"; }).length, "Allergies") + stat("plan", plan.length, "Plan items") + "</div>";

    var tabs = [["plain", T("tab_plain")], ["sep", T("for_doctors")], ["highlight", "Annotated"], ["summary", "Summary"], ["meds", "Medicines"], ["plan", "Allergies & plan"], ["rel", "Relations (" + rel.length + ")"], ["json", "JSON"]];
    html += '<div class="tabs" role="tablist">' + tabs.map(function (t) {
      if (t[0] === "sep") return '<span class="tabsep">' + esc(t[1]) + "</span>";
      return '<button class="tab" role="tab" type="button" data-tab="' + t[0] + '" aria-selected="' + (t[0] === activeTab) + '">' + esc(t[1]) + "</button>";
    }).join("") + "</div>";
    html += '<div id="tabbody">' + tabBody(activeTab, r) + "</div>";
    stopSpeaking();
    out.innerHTML = html;
    var sp = $("speak"); if (sp) sp.addEventListener("click", function () { speak(r.plain); });
    var bt = $("bigtext"); if (bt) bt.addEventListener("click", function () { bigText = !bigText; store("clinote-big", bigText ? "1" : "0"); render(); });
    out.querySelectorAll("[data-tab]").forEach(function (b) {
      b.addEventListener("click", function () { activeTab = b.getAttribute("data-tab"); render(); });
    });
    var cp = $("copyjson"); if (cp) cp.addEventListener("click", function () {
      var s = JSON.stringify(r, null, 2);
      (navigator.clipboard ? navigator.clipboard.writeText(s) : Promise.reject()).then(function () { cp.textContent = "Copied"; }, function () { cp.textContent = "Copy failed"; });
    });
    var dl = $("dljson"); if (dl) dl.addEventListener("click", function () {
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }));
      a.download = "clinote-" + (r.note_id || "result") + ".json"; a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    });
  }
  function stat(cls, n, label) { return '<div class="stat ' + cls + '"><div class="n">' + n + '</div><div class="l">' + label + "</div></div>"; }

  function tabBody(tab, r) {
    var E = r.entities || {}, S = r.summary || {};
    if (tab === "plain") return plainView(r.plain);
    if (tab === "highlight") return highlight(last.note, E);
    if (tab === "summary") {
      return '<div class="grid2">' + listCard("Conditions", "var(--cond)", S.conditions, conceptItem) +
        listCard("Symptoms", "var(--sym)", S.symptoms, conceptItem) + "</div>";
    }
    if (tab === "meds") return medsTable(S.medications || [], E.medications || []);
    if (tab === "plan") {
      var alg = E.allergies || [];
      return '<div class="grid2">' + listCard("Allergies", "var(--alg)", alg, allergyItem) +
        listCard("Recommendations", "var(--plan)", E.treatments, planItem) + "</div>";
    }
    if (tab === "rel") return relTable(r.relations || []);
    return '<div class="row" style="margin:0 0 10px"><button class="btn" id="copyjson" type="button">Copy JSON</button><button class="btn" id="dljson" type="button">Download</button></div>' +
      '<pre class="json">' + esc(JSON.stringify(r, null, 2)) + "</pre>";
  }

  function listCard(title, color, items, fn) {
    items = items || [];
    return '<div class="card"><h3><span class="sw" style="background:' + color + '"></span>' + esc(title) +
      '<span class="count">' + items.length + "</span></h3>" +
      (items.length ? items.map(fn).join("") : '<div class="none">None found</div>') + "</div>";
  }
  function conceptItem(c) {
    return '<div class="item"><div class="t">' + esc(c.term) + (c.mentions > 1 ? ' <span class="small muted">×' + c.mentions + "</span>" : "") +
      '</div><div class="badges">' + ctxBadges(c) + " " + codes(c.codes) + "</div></div>";
  }
  function allergyItem(a) {
    if (a.type === "allergy_status") {
      return '<div class="item"><div class="t">' + esc(String(a.status || "").replace(/_/g, " ")) + '</div><div class="badges">' + badge(a.assertion) + "</div></div>";
    }
    var sub = a.substance || {}, name = (sub.concept && sub.concept.preferred) || sub.text || "";
    var reactions = (a.reactions || []).map(function (x) { return (x.concept && x.concept.preferred) || x.text; }).filter(Boolean);
    return '<div class="item"><div class="t">' + esc(name) + (sub.text && sub.text.toLowerCase() !== name.toLowerCase() ? ' <span class="small muted">“' + esc(sub.text) + "”</span>" : "") + "</div>" +
      (reactions.length ? '<div class="sub">Reaction: ' + esc(reactions.join(", ")) + "</div>" : "") +
      (a.severity ? '<div class="sub">Severity: ' + esc(a.severity) + "</div>" : "") +
      '<div class="badges">' + badge(a.assertion) + " " + codes(sub.concept && sub.concept.codes) + "</div></div>";
  }
  function planItem(t) {
    return '<div class="item"><div class="badges" style="margin:0 0 4px">' + badge(t.action, "") + badge(t.recommendation_type, "") +
      (t.polarity === "negative" ? badge("avoid", "absent") : "") + '</div><div>' + esc(t.text) + "</div></div>";
  }
  function medsTable(sum, ents) {
    if (!sum.length) return '<div class="none">No medications found</div>';
    var prn = {}; ents.forEach(function (e) { if (e.as_needed) prn[pref(e).toLowerCase()] = true; });
    return '<div class="tablewrap"><table><thead><tr><th>Medication</th><th>Dose</th><th>Frequency</th><th>Status</th><th>Codes</th></tr></thead><tbody>' +
      sum.map(function (m) {
        return "<tr><td><b>" + esc(m.term) + "</b>" + (prn[String(m.term).toLowerCase()] ? ' <span class="b">PRN</span>' : "") +
          '<div class="badges">' + ctxBadges(m) + "</div></td><td>" + esc(m.dose || "—") + "</td><td>" + esc(m.frequency || "—") +
          "</td><td>" + esc(String(m.status || "—").replace(/_/g, " ")) + "</td><td>" + (codes(m.codes) || '<span class="muted">—</span>') + "</td></tr>";
      }).join("") + "</tbody></table></div>";
  }
  function relTable(rel) {
    if (!rel.length) return '<div class="none">No relations found</div>';
    return '<div class="tablewrap"><table><thead><tr><th>Relation</th><th>From</th><th></th><th>To</th><th>Confidence</th></tr></thead><tbody>' +
      rel.map(function (x) {
        return '<tr><td><span class="code">' + esc(x.type) + "</span></td><td>" + esc(x.source_text) + '</td><td class="arrow">→</td><td>' +
          esc(x.target_text) + "</td><td>" + (x.confidence != null ? Math.round(x.confidence * 100) + "%" : "—") + "</td></tr>";
      }).join("") + "</tbody></table></div>";
  }

  // ---------- simple explanation ----------
  function psec(ico, title, body, cls) {
    return '<section class="psec ' + (cls || "") + '"><h3><span class="ico" aria-hidden="true">' + ico + "</span>" + esc(title) + "</h3>" + body + "</section>";
  }
  function pitems(list, extra) {
    return list.map(function (i) {
      return '<div class="pitem"><span class="nm">' + esc(i.name) + "</span>" +
        (i.medical_term && i.medical_term.toLowerCase() !== String(i.name).toLowerCase() ? '<span class="term">(' + esc(i.medical_term) + ")</span>" : "") +
        (extra ? '<span class="chipok">' + esc(extra) + "</span>" : "") +
        (i.explanation ? '<div class="ex">' + esc(i.explanation) + "</div>" : "") + "</div>";
    }).join("");
  }
  function plainView(p) {
    if (!p) return '<div class="none">' + esc(T("no_expl")) + "</div>";
    var h = '<div class="pl' + (bigText ? " big" : "") + '">';
    h += '<div class="pl-top"><p class="headline">' + esc(p.headline) + '</p><div class="row" style="margin:0">' +
      ('speechSynthesis' in window ? '<button class="btn" id="speak" type="button">' + esc(T("read_aloud")) + "</button>" : "") +
      '<button class="btn" id="bigtext" type="button" aria-pressed="' + bigText + '">' + esc(bigText ? T("normal") : T("bigger")) + "</button></div></div>";
    if (p.urgent_terms && p.urgent_terms.length) {
      h += '<div class="urgent" role="note">' + T("urgent", { x: esc(lang === "en" ? p.urgent_terms.join(", ").toLowerCase() : p.urgent_terms.join(", ")) }) + "</div>";
    }
    if (p.health_problems.length || p.past_problems.length)
      h += psec("🩺", T("sec_problems"), pitems(p.health_problems) + pitems(p.past_problems, T("known_before")));
    if (p.possible_problems.length) h += psec("🔎", T("sec_checking"), pitems(p.possible_problems));
    if (p.symptoms.length) h += psec("🤒", T("sec_feeling"), pitems(p.symptoms));
    if (p.medicines.length) {
      h += psec("💊", T("sec_meds"), p.medicines.map(function (m) {
        var aka = [m.medical_name ? T("medical_name") + m.medical_name : "", m.also_known_as ? T("also_called") + m.also_known_as : ""].filter(Boolean).join(" · ");
        return '<div class="pitem"><span class="nm">' + esc(m.name) + "</span>" + (aka ? '<span class="term">' + esc(aka) + "</span>" : "") +
          (m.status ? '<span class="chipok">' + esc(m.status) + "</span>" : "") +
          '<dl class="medgrid"><dt>' + esc(T("what_for")) + "</dt><dd>" + esc(m.what_it_is_for) + (m.for_condition ? " (" + esc(T("here")) + esc(m.for_condition) + ")" : "") +
          "</dd><dt>" + esc(T("how_take")) + "</dt><dd>" + esc(m.how_to_take) + "</dd></dl></div>";
      }).join(""));
    }
    if (p.allergies.length) {
      h += psec("⚠️", T("sec_allergies"), p.allergies.map(function (a) {
        return '<div class="pitem"><span class="nm">' + esc(a.avoid) + "</span>" + (a.reaction ? '<div class="ex">' + esc(T("it_caused")) + esc(a.reaction) + "</div>" : "") +
          '<div class="ex small muted">' + esc(a.note) + "</div></div>";
      }).join(""), "avoid");
    } else if (p.no_known_allergies) {
      h += psec("✅", T("allergies"), '<div class="pitem">' + T("no_known") + "</div>", "good");
    }
    if (p.next_steps.length) {
      h += psec("📋", T("sec_next"), (T("as_written") ? '<p class="asw">' + esc(T("as_written")) + "</p>" : "") + '<ol class="steps" lang="en">' + p.next_steps.map(function (s) {
        var already = /^(avoid|do not|don't|never|stop|no )/i.test(s.text);
        return '<li class="' + (s.avoid ? "no" : "") + '">' + (s.avoid && !already ? esc(T("do_not")) : "") + esc(s.text) + "</li>";
      }).join("") + "</ol>");
    }
    if (p.ruled_out.length) h += psec("👍", T("sec_good"), pitems(p.ruled_out.map(function (i) { return { name: i.name, medical_term: i.medical_term }; })), "good");
    if (p.family_history.length) h += psec("👪", T("sec_family"), pitems(p.family_history));
    if (p.glossary.length) {
      h += psec("📖", T("sec_gloss"), '<dl class="gloss">' + p.glossary.map(function (g) {
        return "<dt>" + esc(g.short) + "</dt><dd>" + esc(g.means) + "</dd>";
      }).join("") + "</dl>");
    }
    return h + '<p class="disc">' + esc(p.disclaimer) + "</p></div>";
  }
  function spokenText(p) {
    var parts = [p.headline];
    if (p.urgent_terms.length) parts.push(T("sp_important", { x: p.urgent_terms.join(", ") }));
    var names = function (l) { return l.map(function (i) { return i.name; }).join(", "); };
    if (p.health_problems.length || p.past_problems.length) parts.push(T("sp_problems") + names(p.health_problems.concat(p.past_problems)) + ".");
    if (p.possible_problems.length) parts.push(T("sp_checking", { x: names(p.possible_problems) }));
    if (p.symptoms.length) parts.push(T("sp_feeling") + names(p.symptoms) + ".");
    p.medicines.forEach(function (m) { parts.push(T("sp_medicine") + m.name + ". " + m.what_it_is_for + " " + T("sp_how") + m.how_to_take + "."); });
    p.allergies.forEach(function (a) { parts.push(T("sp_allergy", { x: a.avoid }) + (a.reaction ? " " + T("sp_caused", { x: a.reaction }) : "")); });
    if (p.next_steps.length) parts.push(T("sp_next") + p.next_steps.map(function (s) { return (s.avoid && !/^(avoid|do not|don't|never|stop|no )/i.test(s.text) ? T("do_not") : "") + s.text; }).join(". ") + ".");
    if (p.ruled_out.length) parts.push(T("sp_good") + names(p.ruled_out) + ".");
    parts.push(p.disclaimer);
    return parts.join(" ").replace(/([.।])\./g, "$1");
  }
  function stopSpeaking() { try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) {} }
  function pickVoice(code) {
    var vs = (window.speechSynthesis && speechSynthesis.getVoices()) || [], base = code.split("-")[0].toLowerCase();
    var norm = function (v) { return String(v.lang || "").replace("_", "-").toLowerCase(); };
    return { any: vs.length > 0, voice: vs.filter(function (v) { return norm(v) === code.toLowerCase(); })[0] ||
                                        vs.filter(function (v) { return norm(v).split("-")[0] === base; })[0] || null };
  }
  if (window.speechSynthesis) { try { speechSynthesis.getVoices(); speechSynthesis.onvoiceschanged = function () {}; } catch (e) {} }
  function speak(p) {
    var btn = $("speak");
    if (speechSynthesis.speaking) { stopSpeaking(); if (btn) btn.textContent = T("read_aloud"); return; }
    var code = SPEECH_LANG[p.lang || lang] || "en-IN", pick = pickVoice(code);
    if (pick.any && !pick.voice && code.indexOf("en") !== 0) { showError(T("no_voice", { name: LANG_NAMES[p.lang || lang] })); return; }
    var u = new SpeechSynthesisUtterance(spokenText(p));
    u.rate = 0.92; u.lang = code; if (pick.voice) u.voice = pick.voice;
    u.onend = function () { var b = $("speak"); if (b) b.textContent = T("read_aloud"); };
    if (btn) btn.textContent = T("stop_reading");
    speechSynthesis.speak(u);
  }

  function highlight(note, E) {
    var spans = [];
    ["conditions", "symptoms", "medications"].forEach(function (k) {
      (E[k] || []).forEach(function (e) { if (e.start != null && e.end != null) spans.push({ s: e.start, e: e.end, type: e.type, ent: e }); });
    });
    (E.allergies || []).forEach(function (a) { if (a.type === "allergy" && a.start != null) spans.push({ s: a.start, e: a.end, type: "allergy", ent: a }); });
    spans.sort(function (a, b) { return a.s - b.s || (b.e - b.s) - (a.e - a.s); });
    var html = "", pos = 0;
    spans.forEach(function (sp) {
      if (sp.s < pos || sp.e > note.length || sp.e <= sp.s) return;      // skip overlaps / bad offsets
      var e = sp.ent, cls = sp.type;
      if (e.assertion === "absent") cls += " absent";
      if (e.assertion === "possible") cls += " possible";
      if (e.experiencer && e.experiencer !== "patient") cls += " family";
      var name = sp.type === "allergy" ? ((e.substance && e.substance.concept && e.substance.concept.preferred) || "") : pref(e);
      var cds = sp.type === "allergy" ? (e.substance && e.substance.concept && e.substance.concept.codes) : (e.concept && e.concept.codes);
      var tip = sp.type + ": " + name + " · " + (e.assertion || "") +
        (e.experiencer && e.experiencer !== "patient" ? " · " + e.experiencer : "") +
        (e.temporality && e.temporality !== "current" ? " · " + e.temporality : "") +
        (cds ? Object.keys(cds).map(function (k) { return " · " + (CODE_LABEL[k] || k) + " " + cds[k]; }).join("") : "") +
        (e.dose ? " · " + e.dose : "") + (e.frequency ? " · " + e.frequency : "");
      html += esc(note.slice(pos, sp.s)) + '<mark class="' + cls + '" title="' + esc(tip) + '">' + esc(note.slice(sp.s, sp.e)) + "</mark>";
      pos = sp.e;
    });
    html += esc(note.slice(pos));
    return '<div class="legend"><span><i class="sw" style="background:var(--cond)"></i>Condition</span><span><i class="sw" style="background:var(--sym)"></i>Symptom</span>' +
      '<span><i class="sw" style="background:var(--med)"></i>Medication</span><span><i class="sw" style="background:var(--alg)"></i>Allergy</span>' +
      '<span><s>negated</s></span><span><i>family / other</i></span><span>hover a term for codes</span></div><div class="hl">' + html + "</div>";
  }
  mode = store("clinote-mode") === "type" ? "type" : "photo";
  applyLang();
})();
</script>
</body>
</html>
"""
PAGE = (PAGE.replace("/*UI_JSON*/", _js(UI)).replace("/*LANG_NAMES_JSON*/", _js(LANG_NAMES))
        .replace("/*SPEECH_JSON*/", _js(SPEECH_LANG)))
