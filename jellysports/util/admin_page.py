"""HTML for the admin panel. Kept as a Python string so the package needs no data files."""

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jellysports admin</title>
<link rel="icon" href="data:,">
<style>
:root{color-scheme:light dark;--bg:#fff;--panel:#f5f6f8;--fg:#1c1e21;--mut:#6b7078;--line:#d9dce1;--acc:#2563eb;
--ok:#16794a;--okbg:#dff3e8;--warn:#92580a;--warnbg:#fbeccd;--bad:#b42318;--badbg:#fbe0dd;--info:#1d4ed8;--infobg:#e0e9fd}
@media (prefers-color-scheme:dark){:root{--bg:#14161a;--panel:#1c1f25;--fg:#e6e8eb;--mut:#9aa0a8;--line:#2d3138;--acc:#6aa0ff;
--ok:#6fd49c;--okbg:#17352a;--warn:#f0b75e;--warnbg:#3b2d12;--bad:#ff8a80;--badbg:#412020;--info:#8fb4ff;--infobg:#1d2b4d}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif}
header{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding:12px 16px;border-bottom:1px solid var(--line)}
header h1{font-size:17px;margin:0}
header .sp{flex:1}
nav{display:flex;gap:2px;padding:0 12px;border-bottom:1px solid var(--line);overflow-x:auto}
nav button{border:0;background:none;color:var(--mut);padding:10px 12px;font:inherit;cursor:pointer;border-bottom:2px solid transparent;white-space:nowrap}
nav button[aria-selected=true]{color:var(--fg);border-bottom-color:var(--acc)}
main{padding:16px;max-width:1300px;margin:0 auto}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px;margin-bottom:18px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.card .k{color:var(--mut);font-size:12px}.card .v{font-size:20px;font-weight:600;margin-top:2px}.card .s{color:var(--mut);font-size:12px}
h2{font-size:14px;margin:20px 0 8px}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mut);font-weight:500;font-size:12px;white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.wrap{overflow-x:auto}
.mono,code,pre{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px}
pre{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px;overflow:auto;max-height:340px;margin:8px 0}
.b{display:inline-block;padding:1px 7px;border-radius:10px;font-size:11px;margin:0 3px 3px 0;white-space:nowrap}
.b.ok{background:var(--okbg);color:var(--ok)}.b.warn{background:var(--warnbg);color:var(--warn)}
.b.bad{background:var(--badbg);color:var(--bad)}.b.info{background:var(--infobg);color:var(--info)}
.b.mut{background:var(--panel);color:var(--mut);border:1px solid var(--line)}
button.a,select,input[type=search]{font:inherit;padding:4px 10px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--fg)}
button.a{cursor:pointer}button.a:hover{border-color:var(--acc)}button.a:disabled{opacity:.5;cursor:default}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px}
.mut{color:var(--mut)}
.lvl-- {color:var(--bad)}.lvl-\* {color:var(--mut)}
.log div{padding:1px 0;border-bottom:1px solid var(--line);white-space:pre-wrap;word-break:break-word}
.log .t{color:var(--mut)}
.toast{position:fixed;right:14px;bottom:14px;background:var(--fg);color:var(--bg);padding:8px 12px;border-radius:6px;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.on{opacity:1}
.kv td:first-child{color:var(--mut);width:220px}
#err{display:none;background:var(--badbg);color:var(--bad);padding:8px 16px}
</style></head><body>
<header>
  <h1>Jellysports admin</h1><span id="ver" class="mut"></span><span class="sp"></span>
  <label class="mut"><input type="checkbox" id="auto" checked> Auto-refresh</label>
  <button class="a" id="reload">Refresh now</button>
</header>
<div id="err"></div>
<nav role="tablist" id="tabs"></nav>
<main id="main"></main>
<div class="toast" id="toast"></div>
<script>
"use strict";
const TABS = ["Overview","Events","Requests","Logs","Config"];
let state = null, tab = (location.hash || "#Overview").slice(1), probe = null;
const ui = {eventFilter:"", onlyListed:false, logLevel:"all", logFilter:"", reqFilter:"", reqErrors:false};
const $ = s => document.querySelector(s);

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) e.append(kid.nodeType ? kid : String(kid));
  return e;
}
const badge = (text, cls) => h("span", {class: "b " + (cls || "mut")}, text);
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("on"); setTimeout(() => t.classList.remove("on"), 2500); }
function ago(ts) {
  if (ts == null) return "never";
  const s = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (s < 90) return s + "s ago"; if (s < 5400) return Math.round(s / 60) + "m ago";
  if (s < 172800) return Math.round(s / 3600) + "h ago"; return Math.round(s / 86400) + "d ago";
}
const isoAgo = iso => iso ? ago(Date.parse(iso) / 1000) : "never";
function until(iso) {
  const s = Math.round((Date.parse(iso) - Date.now()) / 1000), a = Math.abs(s);
  const t = a < 90 ? a + "s" : a < 5400 ? Math.round(a / 60) + "m" : a < 172800 ? (a / 3600).toFixed(1) + "h" : Math.round(a / 86400) + "d";
  return s >= 0 ? "in " + t : t + " ago";
}
function dur(s) { s = Math.round(s); const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return (d ? d + "d " : "") + (hh || d ? hh + "h " : "") + m + "m"; }
function bytes(n) { const u = ["B","KB","MB","GB","TB"]; let i = 0; while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; } return n.toFixed(i ? 1 : 0) + " " + u[i]; }
const clock = t => new Date(t * 1000).toLocaleTimeString([], {hour12: false});
const local = iso => new Date(iso).toLocaleString([], {weekday: "short", hour: "2-digit", minute: "2-digit"});

async function api(path, body) {
  const opt = body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json", "X-Jellysports-Admin": "1"}, body: JSON.stringify(body)};
  const r = await fetch("/admin/api/" + path, opt);
  if (r.status === 401) { location.reload(); throw new Error("Signed out"); }
  return r.json();
}
async function act(action, key, btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await api("action", {action, key});
    if (action === "probe") { probe = {key, result: r}; render(); }
    else toast(r.message || r.error || "Done");
    setTimeout(load, 800);
  } catch (e) { toast(String(e)); } finally { if (btn) btn.disabled = false; }
}
function actBtn(label, action, key) { const b = h("button", {class: "a", onclick: () => act(action, key, b)}, label); return b; }

async function load() {
  try {
    state = await api("state");
    $("#err").style.display = "none";
  } catch (e) {
    $("#err").textContent = "Cannot reach Jellysports: " + e.message; $("#err").style.display = "block"; return;
  }
  render();
}

function card(k, v, s) { return h("div", {class: "card"}, h("div", {class: "k"}, k), h("div", {class: "v"}, v), s ? h("div", {class: "s"}, s) : null); }
function table(head, rows, empty) {
  if (!rows.length) return h("p", {class: "mut"}, empty || "Nothing to show.");
  return h("div", {class: "wrap"}, h("table", {}, h("thead", {}, h("tr", {}, head.map(c => h("th", {class: c[1] || ""}, c[0])))), h("tbody", {}, rows)));
}

function overview() {
  const s = state, c = s.proxy.counters, ev = s.events;
  const onAir = ev.filter(e => e.ready).length, listed = ev.filter(e => e.listed).length;
  const watchers = new Set(Object.values(s.proxy.viewers).flat()).size;
  const reqs = Object.entries(c).filter(([k]) => k.startsWith("route.")).reduce((a, [, v]) => a + v, 0);
  const errs = (c["status.4xx"] || 0) + (c["status.5xx"] || 0);
  const ch = s.proxy.cache, ratio = ch.hits + ch.misses ? Math.round(100 * ch.hits / (ch.hits + ch.misses)) + "%" : "n/a";
  const L = s.listing;
  const out = h("div", {},
    h("div", {class: "cards"},
      card("Uptime", dur(s.uptime)),
      card("Events tracked", ev.length, listed + " in playlist"),
      card("Streams on air", onAir),
      card("Active viewers", watchers, Object.keys(s.proxy.viewers).length + " stream(s)"),
      card("Requests served", reqs, errs + " 4xx/5xx, " + bytes(s.proxy.bytes)),
      card("Segment cache", ratio, ch.hits + " hits / " + ch.misses + " misses"),
      card("Listing", L.last_error_at && (!L.last_ok || L.last_error_at > L.last_ok) ? "Failing" : "OK",
           "last success " + ago(L.last_ok))),
    h("div", {class: "bar"}, actBtn("Refresh event listing", "refresh_listing"), actBtn("Recheck all events", "recheck"),
      actBtn("Rewrite playlist and guide", "rewrite")),
    h("h2", {}, "Event listing"),
    h("table", {class: "kv"}, h("tbody", {},
      kv("Site", L.site), kv("Last fetch", isoAgo(L.last_run)), kv("Runs / errors", L.runs + " / " + L.errors),
      kv("Last result", L.last_count == null ? "none yet" : L.last_count + " listed, " + L.last_matched + " match the filter (" + L.last_seconds + " s)"),
      L.last_error ? kv("Last error", L.last_error + " (" + ago(L.last_error_at) + ")") : null)),
    h("h2", {}, "Output files"),
    table([["File"], ["Size", "n"], ["Written"], ["Channels", "n"]], s.files.map(f => h("tr", {},
      h("td", {}, h("a", {href: "/" + f.name, target: "_blank", style: "color:var(--acc)"}, f.name)),
      h("td", {class: "n"}, f.size == null ? "missing" : bytes(f.size)), h("td", {}, f.modified ? ago(f.modified) : "never"),
      h("td", {class: "n"}, f.name.endsWith(".m3u") ? s.listed_keys.length : "")))),
    h("h2", {}, "Requests by type"),
    table([["Type"], ["Count", "n"]], Object.entries(c).filter(([k]) => k.startsWith("route.")).sort((a, b) => b[1] - a[1])
      .map(([k, v]) => h("tr", {}, h("td", {}, k.slice(6)), h("td", {class: "n"}, v))), "No requests yet."),
  );
  return out;
}
function kv(k, v) { return h("tr", {}, h("td", {}, k), h("td", {class: "mono"}, v == null ? "" : v)); }

function eventsView() {
  const f = ui.eventFilter.toLowerCase();
  const rows = state.events.filter(e => (!ui.onlyListed || e.listed) && (!f || (e.title + " " + e.sport + " " + e.league + " " + e.key).toLowerCase().includes(f)))
    .map(e => {
      const st = [];
      if (e.ready) st.push(badge("on air", "ok")); else if (e.was_live) st.push(badge("was live", "warn"));
      if (e.listed) st.push(badge("in playlist", "info"));
      if (e.site_live) st.push(badge("site says live", "ok"));
      if (e.due) st.push(badge("checking", "warn"));
      if (!st.length) st.push(badge("waiting"));
      return h("tr", {},
        h("td", {}, local(e.kickoff), h("div", {class: "mut"}, until(e.kickoff))),
        h("td", {}, h("div", {}, e.title), h("div", {class: "mut"}, e.sport + (e.league ? " / " + e.league : ""), " ", h("span", {class: "mono"}, e.key))),
        h("td", {}, st),
        h("td", {class: "n"}, e.attempts), h("td", {}, isoAgo(e.checked_at), h("div", {class: "mut"}, e.status)),
        h("td", {class: "n"}, e.viewers.length || ""),
        h("td", {}, actBtn("Recheck", "recheck", e.key), " ", actBtn("Probe", "probe", e.key), " ",
          h("button", {class: "a", onclick: () => navigator.clipboard.writeText(e.stream_url).then(() => toast("Stream URL copied"), () => toast(e.stream_url))}, "Copy URL")));
    });
  return h("div", {},
    h("div", {class: "bar"},
      h("input", {type: "search", placeholder: "Filter events", value: ui.eventFilter, oninput: ev => { ui.eventFilter = ev.target.value; keepFocus(eventsView, ev.target); }}),
      h("label", {}, h("input", {type: "checkbox", checked: ui.onlyListed, onchange: ev => { ui.onlyListed = ev.target.checked; render(); }}), " Only events in the playlist"),
      h("span", {class: "mut"}, rows.length + " of " + state.events.length)),
    table([["Kickoff"], ["Event"], ["State"], ["Checks", "n"], ["Last check"], ["Viewers", "n"], [""]], rows, "No events match."),
    probeView());
}
function probeView() {
  if (!probe) return null;
  const r = probe.result, ev = state.events.find(e => e.key === probe.key), c = r.channel;
  const box = h("div", {}, h("h2", {}, "Probe: " + (ev ? ev.title : probe.key)),
    h("p", {}, r.error ? badge("error", "bad") : badge(r.live ? "live" : "not live", r.live ? "ok" : "warn"), " ", r.message || r.error));
  if (c) box.append(h("table", {class: "kv"}, h("tbody", {},
    kv("Embed page", c.page_url), kv("Grants / index ok / index errors / not live", [c.grants, c.index_ok, c.index_errors, c.not_live].join(" / ")),
    kv("Segments in window", c.segments + " (" + c.window + " s, target " + c.target_duration + " s)"),
    kv("Sequence", c.first_sn == null ? "" : c.first_sn + " - " + c.last_sn), kv("Grant age", c.granted_age == null ? "none" : c.granted_age + " s"),
    c.last_error ? kv("Last error", c.last_error + " (" + ago(c.last_error_at) + ")") : null)));
  if (r.playlist) box.append(h("pre", {}, r.playlist));
  box.append(h("button", {class: "a", onclick: () => { probe = null; render(); }}, "Close"));
  return box;
}
function keepFocus(view, input) {
  const pos = input.selectionStart; render(); const el = document.querySelector("input[type=search]");
  if (el) { el.focus(); el.setSelectionRange(pos, pos); }
}

function requestsView() {
  const f = ui.reqFilter.toLowerCase();
  const rows = state.requests.slice().reverse().filter(r => (!ui.reqErrors || r.status >= 400) && (!f || (r.path + " " + r.client + " " + r.route).toLowerCase().includes(f)))
    .map(r => h("tr", {}, h("td", {class: "mono"}, clock(r.t)), h("td", {}, r.client), h("td", {}, r.method + " " + r.route),
      h("td", {class: "mono"}, r.path.length > 70 ? r.path.slice(0, 70) + "..." : r.path),
      h("td", {}, badge(r.status, r.status >= 500 ? "bad" : r.status >= 400 ? "warn" : "ok")),
      h("td", {class: "n"}, bytes(r.bytes)), h("td", {class: "n"}, r.ms + " ms")));
  return h("div", {},
    h("div", {class: "bar"},
      h("input", {type: "search", placeholder: "Filter by path or client", value: ui.reqFilter, oninput: ev => { ui.reqFilter = ev.target.value; keepFocus(requestsView, ev.target); }}),
      h("label", {}, h("input", {type: "checkbox", checked: ui.reqErrors, onchange: ev => { ui.reqErrors = ev.target.checked; render(); }}), " Only errors"),
      h("span", {class: "mut"}, "Last " + state.requests.length + " requests; admin requests are not listed")),
    table([["Time"], ["Client"], ["Type"], ["Path"], ["Status"], ["Size", "n"], ["Time", "n"]], rows, "No requests yet."));
}

function logsView() {
  const f = ui.logFilter.toLowerCase();
  const names = {"-": "error", "*": "debug", "+": "info"};
  const lines = state.logs.filter(l => (ui.logLevel === "all" || names[l.level] === ui.logLevel) && (!f || l.msg.toLowerCase().includes(f)));
  return h("div", {},
    h("div", {class: "bar"},
      h("input", {type: "search", placeholder: "Filter log", value: ui.logFilter, oninput: ev => { ui.logFilter = ev.target.value; keepFocus(logsView, ev.target); }}),
      h("select", {onchange: ev => { ui.logLevel = ev.target.value; render(); }}, ["all", "info", "debug", "error"].map(l => h("option", {value: l, selected: l === ui.logLevel}, l))),
      h("span", {class: "mut"}, lines.length + " lines. Debug lines are kept here even without -v")),
    h("div", {class: "log mono"}, lines.slice().reverse().map(l => h("div", {class: "lvl-" + l.level},
      h("span", {class: "t"}, clock(l.t) + " "), "[" + l.level + "] " + l.msg))));
}

function configView() {
  return h("div", {}, h("table", {class: "kv"}, h("tbody", {},
    kv("Version", state.version), kv("Output directory", state.output),
    Object.entries(state.config).map(([k, v]) => kv(k, Array.isArray(v) ? (v.length ? v.join(", ") : "[]") : String(v))))));
}

const VIEWS = {Overview: overview, Events: eventsView, Requests: requestsView, Logs: logsView, Config: configView};
function render() {
  if (!state) return;
  $("#ver").textContent = "v" + state.version;
  const nav = $("#tabs"); nav.textContent = "";
  for (const t of TABS) nav.append(h("button", {role: "tab", "aria-selected": t === tab, onclick: () => { tab = t; location.hash = t; render(); }}, t));
  const main = $("#main"), y = window.scrollY;
  main.textContent = ""; main.append((VIEWS[tab] || overview)());
  window.scrollTo(0, y);
}

$("#reload").addEventListener("click", load);
window.addEventListener("hashchange", () => { tab = location.hash.slice(1); render(); });
load();
setInterval(() => {
  const typing = document.activeElement && document.activeElement.matches("input[type=search]");
  if ($("#auto").checked && !typing && !document.hidden) load();
}, 3000);
</script></body></html>
"""
