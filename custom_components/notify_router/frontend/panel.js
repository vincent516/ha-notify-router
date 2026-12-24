/* Notification Router settings panel. Plain web component, no build step. */
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ZONES = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : ["UTC"];
const CSS = `
:host{display:block;background:var(--primary-background-color);color:var(--primary-text-color);min-height:100vh;font-family:var(--paper-font-body1_-_font-family,Roboto,sans-serif)}
.bar{background:var(--app-header-background-color,var(--primary-color,#03a9f4));color:var(--app-header-text-color,#fff);padding:14px 20px;display:flex;align-items:center;gap:12px;font-size:20px}
.bar button.menu{background:none;border:0;color:inherit;font-size:22px;cursor:pointer;padding:0 6px}
.wrap{max-width:1100px;margin:0 auto;padding:16px;display:grid;gap:16px;grid-template-columns:minmax(0,1fr)}
.card{background:var(--card-background-color);border-radius:12px;box-shadow:var(--ha-card-box-shadow,0 1px 3px rgba(0,0,0,.2));padding:16px;min-width:0;overflow-x:auto}
h2{margin:0 0 4px;font-size:18px;font-weight:500}.sub{color:var(--secondary-text-color);font-size:13px;margin:0 0 12px}
table{width:100%;border-collapse:collapse}th{text-align:left;color:var(--secondary-text-color);font-weight:500;font-size:12px;padding:6px 8px}
td{padding:8px;border-top:1px solid var(--divider-color);font-size:14px;vertical-align:middle}
.pk .pki{width:100%;box-sizing:border-box}.pkc{margin-bottom:4px}.pkc .chip{font-size:13px;padding:3px 4px 3px 10px}.x{border:0;background:none;color:var(--secondary-text-color);cursor:pointer;font-size:16px;line-height:1;padding:0 6px}.chip{display:inline-block;background:var(--secondary-background-color);border-radius:10px;padding:1px 8px;margin:1px 3px 1px 0;font-size:12px}
button.b{background:var(--primary-color,#03a9f4);color:var(--text-primary-color,#fff);border:0;border-radius:8px;padding:8px 14px;cursor:pointer;font-size:14px}
button.t{background:none;color:var(--primary-color,#03a9f4);border:0;cursor:pointer;font-size:13px;padding:4px 6px}
button.t.d{color:var(--error-color,#db4437)}button.o{background:none;border:1px solid var(--divider-color);color:var(--primary-text-color);border-radius:8px;padding:8px 14px;cursor:pointer}
.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:6px 0}
dialog{border:0;border-radius:14px;padding:20px;max-width:480px;width:92%;background:var(--card-background-color);color:var(--primary-text-color)}
dialog::backdrop{background:rgba(0,0,0,.5)}
label{display:block;font-size:12px;color:var(--secondary-text-color);margin:10px 0 3px}
input,select{width:100%;box-sizing:border-box;padding:8px;border-radius:8px;border:1px solid var(--divider-color);background:var(--secondary-background-color);color:var(--primary-text-color);font-size:14px}
.mem{margin:4px 0 0;padding-left:18px;font-size:13px}input[type=checkbox]{width:auto}.chk{display:inline-flex;gap:5px;align-items:center;margin:4px 10px 4px 0;font-size:14px;color:var(--primary-text-color)}
.acts{display:flex;justify-content:flex-end;gap:8px;margin-top:16px}.err{color:var(--error-color,#db4437);font-size:13px;margin-top:8px}
pre{background:var(--secondary-background-color);padding:8px;border-radius:8px;font-size:12px;overflow:auto;white-space:pre-wrap}
.empty{color:var(--secondary-text-color);padding:8px 0;font-size:14px}`;

class NotifyRouterPanel extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: "open" }); this._sig = ""; this._built = false; this._test = ""; }
  set hass(h) { this._hass = h; if (!this._built) this._build(); this._update(); }
  set narrow(v) { this._narrow = v; }
  set route(v) {} set panel(v) {}

  _cfg() {
    for (const [id, s] of Object.entries(this._hass.states)) {
      const a = s.attributes;
      if (id.startsWith("sensor.") && a && a.phones && a.sites && a.speakers && a.options) return a;
    }
    return null;
  }
  _build() {
    this._built = true;
    this.shadowRoot.innerHTML = `<style>${CSS}</style>
      <div class="bar"><button class="menu" id="menu">&#9776;</button><span>Notification Router</span></div>
      <div class="wrap" id="main"></div><dialog id="dlg"></dialog>`;
    const r = this.shadowRoot;
    r.getElementById("menu").onclick = () => this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
    r.getElementById("main").addEventListener("click", (e) => { const b = e.target.closest("[data-act]"); if (b) this._act(b.dataset.act, b.dataset.key); });
    this._openKeys = new Set(); this._pk = {};
    const dl = r.getElementById("dlg");
    dl.addEventListener("input", (e) => {
      const t = e.target; if (!t.classList || !t.classList.contains("pki")) return;
      const box = t.closest(".pk"), pk = this._pk[box.dataset.pk], id = pk && pk.map.get(t.value);
      if (id && pk.multi) {
        if (![...box.querySelectorAll(".chip")].some((c) => c.dataset.id === id))
          box.querySelector(".pkc").insertAdjacentHTML("beforeend", this._chip(id, pk.label.get(id)));
        t.value = "";
      }
    });
    dl.addEventListener("click", (e) => { const x = e.target.closest("[data-rm]"); if (x) x.closest(".chip").remove(); });
    r.getElementById("main").addEventListener("toggle", (e) => { const k = e.target.dataset?.k; if (k) e.target.open ? this._openKeys.add(k) : this._openKeys.delete(k); }, true);
    r.getElementById("dlg").addEventListener("click", (e) => { if (e.target.dataset.close !== undefined) r.getElementById("dlg").close(); });
  }
  _update() {
    const c = this._cfg(), sig = JSON.stringify([c, this._test]);
    if (c) this._loadTz(c);
    if (sig === this._sig) return;
    this._sig = sig;
    const main = this.shadowRoot.getElementById("main");
    if (!c) { main.innerHTML = `<div class="card"><h2>Not set up</h2><p class="sub">Add the Notification Router integration under Settings, Devices and services.</p></div>`; return; }
    this._c = c;
    const chips = (l) => (l || []).map((g) => `<span class="chip">${esc(g)}</span>`).join("") || `<span class="sub">none</span>`;
    const fname = (e) => this._hass.states[e]?.attributes.friendly_name || e;
    const trks = (p) => p.trackers || (p.tracker ? [p.tracker] : []);
    const phoneRows = Object.entries(c.phones).map(([k, p]) => `<tr><td>${esc(p.name)}<div class="sub" style="margin:0">${esc(k)} &middot; ${esc(p.platform || "ios")}</div></td><td>${chips(p.groups)}</td>
      <td>${p.start === p.end ? "off" : esc(p.start.slice(0, 5)) + " - " + esc(p.end.slice(0, 5))}</td><td data-tz="${esc(k)}">${this._tzCell(k, p)}</td><td>${trks(p).length ? `${trks(p).map((e) => `${esc(fname(e))}<div class="sub" style="margin:0">${esc(e)}</div>`).join("")}<div class="sub" style="margin:0">device location</div>` : p.person ? `${esc(fname(p.person))}<div class="sub" style="margin:0">person's location</div>` : ""}</td>
      <td><button class="t" data-act="edit-phone" data-key="${esc(k)}">Edit</button><button class="t d" data-act="del-phone" data-key="${esc(k)}">Remove</button></td></tr>`).join("");
    const spRows = Object.entries(c.speakers).map(([k, s]) => `<tr><td>${esc(this._hass.states[k]?.attributes.friendly_name || k)}<div class="sub" style="margin:0">${esc(k)}</div></td><td>${chips(s.groups)}</td><td>${esc(s.site ? (c.sites[s.site]?.name || s.site) : "none")}</td>
      <td><button class="t" data-act="edit-speaker" data-key="${esc(k)}">Edit</button><button class="t d" data-act="del-speaker" data-key="${esc(k)}">Remove</button></td></tr>`).join("");
    const det = (key, label, items) => `<details data-k="${esc(key)}" ${this._openKeys.has(key) ? "open" : ""}><summary class="sub" style="cursor:pointer">${label}</summary>${
      items.length ? `<ul class="mem">${items.map((i) => `<li>${i}</li>`).join("")}</ul>` : `<div class="sub">nothing configured</div>`}</details>`;
    const grMembers = (k) => {
      const ph = Object.values(c.phones).filter((p) => p.groups.includes(k)).map((p) => `${esc(p.name)} <span class="sub">mobile device</span>`);
      const sp = Object.entries(c.speakers).filter(([, x]) => x.groups.includes(k)).map(([e]) => `${esc(fname(e))} <span class="sub">speaker</span>`);
      return det("g:" + k, `${ph.length} mobile devices, ${sp.length} speakers`, [...ph, ...sp]);
    };
    const siMembers = (k, s) => {
      const sp = Object.entries(c.speakers).filter(([, x]) => x.site === k).map(([e]) => `${esc(fname(e))} <span class="sub">speaker</span>`);
      const pe = (s.presence_entities || []).map((e) => `${esc(fname(e))} <span class="sub">presence sensor</span>`);
      const pd = (s.presence_devices || []).map((e) => `${esc(fname(e))} <span class="sub">mobile device</span>`);
      return det("s:" + k, `${sp.length} speakers, ${pe.length} presence sensors, ${pd.length} mobile devices`, [...sp, ...pe, ...pd]);
    };
    const grRows = Object.entries(c.groups).map(([k, g]) => `<tr><td>${esc(g.name)}</td><td><code>${esc(k)}</code></td><td>${grMembers(k)}</td>
      <td><button class="t" data-act="edit-group" data-key="${esc(k)}">Rename</button><button class="t d" data-act="del-group" data-key="${esc(k)}">Remove</button></td></tr>`).join("");
    const voiceState = (s) => {
      const u = s.voice_suspended_until;
      if (!u) return null;
      if (u === "indefinite") return "Suspended until resumed";
      const d = new Date(u);
      return d > new Date() ? "Suspended until " + d.toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : null;
    };
    const o = c.options, K = c.constants || {};
    const siRows = Object.entries(c.sites).map(([k, s]) => { const vs = voiceState(s); return `<tr><td>${esc(s.name)}</td><td><code>${esc(k)}</code></td><td>${esc(s.zone)}${s.notify_radius_m ? `<div class="sub" style="margin:0">+ ${Math.round(s.notify_radius_m / 160.9344) / 10} mi notify radius</div>` : ""}</td><td>${esc(s.tz || "HA zone")}</td><td>${siMembers(k, s)}</td>
      <td>${vs ? `<b>${esc(vs)}</b>` : "On"}<div class="sub" style="margin:0">${(() => { const a = s.voice_quiet_start || o.voice_quiet_start, b = s.voice_quiet_end || o.voice_quiet_end; return a === b ? "no quiet hours" : `quiet ${esc(a.slice(0, 5))} - ${esc(b.slice(0, 5))}${s.voice_quiet_start ? "" : " (global)"}`; })()}</div></td>
      <td>${vs ? `<button class="t" data-act="resume-voice" data-key="${esc(k)}">Resume voice</button>` : `<button class="t" data-act="suspend-voice" data-key="${esc(k)}">Suspend voice</button>`}<button class="t" data-act="edit-site" data-key="${esc(k)}">Edit</button><button class="t d" data-act="del-site" data-key="${esc(k)}">Remove</button></td></tr>`; }).join("");
    const act = c.activity || [];
    const summ = (d) => { const n = {}; d.forEach((x) => { const k = (x.split(": ").pop() || "").replace(/\s*\(.*\)/, ""); n[k] = (n[k] || 0) + 1; }); return Object.entries(n).map(([k, v]) => `<span class="chip">${v} ${esc(k)}</span>`).join(""); };
    const actRows = act.map((a) => `<tr><td style="white-space:nowrap">${esc(new Date(a.ts).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}</td>
      <td><b>${esc(a.title || "")}</b> ${esc(a.message)}<details><summary class="sub" style="cursor:pointer">details</summary><pre>${esc(a.decisions.join("\n"))}</pre></details></td>
      <td>${esc(a.target)}${a.site.length ? `<div class="sub" style="margin:0">${esc(a.site.join(", "))} only</div>` : ""}</td><td>${esc(a.priority.replace("_", " "))}<div class="sub" style="margin:0">${esc(a.channel)}</div></td>
      <td>${summ(a.decisions)}${a.dry_run ? `<span class="chip">dry run</span>` : ""}</td></tr>`).join("");
    const tbl = (head, rows, add, addAct) => `<table><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr>${rows}</table>${rows ? "" : `<div class="empty">Nothing here yet.</div>`}<div class="row"><button class="b" data-act="${addAct}">${add}</button></div>`;
    main.innerHTML = `
      <div class="card"><h2>Recent activity</h2><p class="sub">Every notification sent through the router, newest first, and what happened for each recipient.</p>
        ${act.length ? `<table><tr><th>When</th><th>Notification</th><th>To</th><th>Priority</th><th>Result</th></tr>${actRows}</table><div class="row"><button class="t d" data-act="clear-activity">Clear activity</button></div>` : `<div class="empty">No notifications yet.</div>`}</div>
      <div class="card"><h2>Mobile devices</h2><p class="sub">Phones and tablets that receive push notifications, their groups and their quiet hours. During quiet hours normal alerts arrive silently; time-sensitive and critical are never silenced.</p>
        ${tbl(["Device", "Groups", "Quiet hours", "Time zone", "Location from", ""], phoneRows, "Add mobile device", "add-phone")}</div>
      <div class="card"><h2>Groups</h2><p class="sub">Automations send to a group by its id.</p>${tbl(["Name", "Id", "Members", ""], grRows, "Add group", "add-group")}</div>
      <div class="card"><h2>Speakers</h2><p class="sub">Voice announcements. A speaker follows its site's local time zone for voice quiet hours and only announces a site alert when someone is at that site.</p>
        ${tbl(["Speaker", "Groups", "Site", ""], spRows, "Add speaker", "add-speaker")}</div>
      <div class="card"><h2>Sites</h2><p class="sub">A site is a place: a zone plus a time zone. Voice can be suspended per site; critical alerts are still spoken.</p>${tbl(["Name", "Id", "Zone", "Time zone", "Devices", "Voice", ""], siRows, "Add site", "add-site")}</div>
      <div class="card"><h2>Global options</h2><p class="sub">Apply to every notification unless a call, mobile device or site overrides them.</p>
        <div class="row"><label class="chk"><input type="checkbox" id="o-q" ${o.quiet_enabled ? "checked" : ""}> Quiet hours enabled</label>
        <label class="chk"><input type="checkbox" id="o-d" ${o.dry_run ? "checked" : ""}> Dry run (log decisions, send nothing)</label></div>
        <label class="chk"><input type="checkbox" id="o-tz" ${o.time_zone_lookup ? "checked" : ""}> Look up a device's time zone online when it is away from every site</label>
        <p class="sub">Used for quiet hours when the device's own app does not report a time zone. Sends the device's location, rounded to about 11 km (7 miles), to Open-Meteo.com.</p>
        <h2 style="font-size:15px;margin-top:12px">In quiet hours</h2>
        <div class="row">${[["critical", "Critical"], ["time_sensitive", "Time sensitive"], ["normal", "Normal"]].map(([p, l]) => `<div><label>${l}</label><select id="o-qb-${p}">${(K.quiet_behaviors || ["deliver", "silent", "drop"]).map((b) => `<option ${b === o["quiet_" + p] ? "selected" : ""}>${b}</option>`).join("")}</select></div>`).join("")}</div>
        <p class="sub">deliver = as normal, silent = arrives without sound (iOS passive, Android low-importance channel), drop = not sent. A call can override this with quiet_behavior.</p>
        <h2 style="font-size:15px;margin-top:12px">Voice</h2>
        <div class="row"><div><label>Voice silent from (site local time)</label><input type="time" id="o-s" value="${esc(o.voice_quiet_start.slice(0, 5))}"></div>
        <div><label>Voice speaks again at (site local time)</label><input type="time" id="o-e" value="${esc(o.voice_quiet_end.slice(0, 5))}"></div></div>
        <p class="sub">The default voice window. A site can set its own under Sites &rarr; Edit. Each speaker applies it in its own site's time zone; speakers with no site use Home Assistant's time zone. Phones have their own quiet hours.</p>
        <h2 style="font-size:15px;margin-top:12px">Defaults for new items</h2>
        <div class="row"><div><label>New mobile device quiet from</label><input type="time" id="o-ps" value="${esc(o.phone_quiet_start.slice(0, 5))}"></div>
        <div><label>New mobile device quiet until</label><input type="time" id="o-pe" value="${esc(o.phone_quiet_end.slice(0, 5))}"></div>
        <div><label>Presence sensors: minutes still occupied</label><input type="number" min="1" id="o-pm" value="${esc(String(o.presence_minutes))}"></div>
        <div><label>When nobody is at the site</label><select id="o-in">${(K.if_nobody_there || ["drop", "everyone", "nearest"]).map((b) => `<option ${b === o.if_nobody_there ? "selected" : ""}>${b}</option>`).join("")}</select></div></div>
        <p class="sub">drop = send nothing, everyone = the whole group, nearest = only the group member closest to the site (speakers treat nearest as drop). A call can override it with if_nobody_there.</p>
        <h2 style="font-size:15px;margin-top:12px">Night window</h2>
        <div class="row"><div><label>Starts (site local time)</label><input type="time" id="o-ns" value="${esc(o.night_start.slice(0, 5))}"></div>
        <div><label>Ends</label><input type="time" id="o-ne" value="${esc(o.night_end.slice(0, 5))}"></div></div>
        <p class="sub">Alerts sent with escalate_at_night are raised to critical inside this window, for example a door left open overnight.</p>
        <h2 style="font-size:15px;margin-top:12px">Activity log</h2>
        <div class="row"><div><label>Entries kept</label><input type="number" min="1" id="o-al" value="${esc(String(o.activity_limit))}"></div>
        <div><label>Entries shown on the sensor</label><input type="number" min="1" id="o-as" value="${esc(String(o.activity_shown))}"></div>
        <div><label>Message characters kept</label><input type="number" min="20" id="o-ac" value="${esc(String(o.activity_message_chars))}"></div></div>
        <p class="sub">Home Assistant stores at most 16 KB of sensor attributes, so fewer entries may show than you ask for when messages are long.</p>
        <div class="row"><button class="b" data-act="save-options">Save options</button></div></div>
      <div class="card"><h2>Send a test</h2><p class="sub">Uses the real routing rules, including your dry run setting.</p>
        <div class="row"><select id="t-g" style="max-width:200px">${Object.entries(c.groups).map(([k, g]) => `<option value="${esc(k)}">${esc(g.name)}</option>`).join("")}</select>
        <select id="t-p" style="max-width:180px"><option value="normal">normal</option><option value="time_sensitive">time sensitive</option><option value="critical">critical</option></select>
        <select id="t-c" style="max-width:120px"><option>push</option><option>voice</option><option>both</option></select>
        <select id="t-s" style="max-width:200px"><option value="">every site</option>${Object.entries(c.sites).map(([k, s]) => `<option value="${esc(k)}">${esc(s.name)} only</option>`).join("")}</select>
        <button class="b" data-act="send-test">Send</button></div>${this._test ? `<pre>${esc(this._test)}</pre>` : ""}</div>`;
  }

  // Time zone cell: what the device's location gives right now, and the default behind it.
  _tzCell(key, p) {
    const z = (this._tz || {})[key], small = (t) => `<div class="sub" style="margin:0">${t}</div>`;
    const line = (l, v, on) => `<div style="white-space:nowrap"><span style="color:var(--secondary-text-color);font-size:12px">${l}:</span> ${on ? `<b>${esc(v)}</b>` : esc(v)}</div>`;
    const def = z?.default || p.tz || "Home Assistant's";
    if (!z) return line("Detected", "checking...") + line("Default", def);
    if (!z.detected) return line("Detected", "none") + line("Default", def, true) + small("Using the default");
    const at = Object.values(this._c.sites).find((s) => s.tz === z.detected && (p.trackers || [p.tracker]).some((e) => (this._hass.states[e]?.attributes.in_zones || []).includes(s.zone)));
    const how = { site: at ? `Device is in ${esc(at.name)}` : "Device is near one of your sites", app: "Reported by the device's app", lookup: "Looked up from its location" }[z.source];
    return line("Detected", z.detected, true) + line("Default", def) + small(how);
  }
  // Refreshed when the settings change or a device moves, and at least every minute while the page is open.
  _loadTz(c) {
    const st = (e) => { const s = this._hass.states[e]; return s ? [s.state, s.last_updated] : 0; };
    const sig = JSON.stringify([Object.values(c.phones).map((p) => [p, (p.trackers || [p.tracker]).map(st)]), c.sites, c.options.time_zone_lookup, Math.floor(Date.now() / 60000)]);
    if (sig === this._tzSig || this._tzBusy) return;
    this._tzSig = sig; this._tzBusy = true;
    this._hass.callWS({ type: "notify_router/time_zones" }).then((r) => {
      this._tz = r;
      this.shadowRoot.querySelectorAll("[data-tz]").forEach((td) => { const p = this._c.phones[td.dataset.tz]; if (p) td.innerHTML = this._tzCell(td.dataset.tz, p); });
    }).catch(() => {}).finally(() => { this._tzBusy = false; });
  }
  _chip(id, label) { return `<span class="chip" data-id="${esc(id)}">${esc(label)}<button type="button" class="x" data-rm aria-label="Remove">&times;</button></span>`; }
  // Type-ahead picker: a text field with a native suggestion list that filters as you type.
  // opts: [{id, label}]. multi=true shows chosen items as removable chips.
  _picker(name, opts, sel, multi, disabled = false) {
    const text = (o) => (o.label && o.label !== o.id ? `${o.label} (${o.id})` : o.id);
    const pk = { multi, map: new Map(opts.map((o) => [text(o), o.id])), label: new Map(opts.map((o) => [o.id, o.label || o.id])), text: new Map(opts.map((o) => [o.id, text(o)])) };
    this._pk[name] = pk;
    const chosen = (sel || []).filter(Boolean);
    return `<div class="pk" data-pk="${esc(name)}">${multi ? `<div class="pkc">${chosen.map((id) => this._chip(id, pk.label.get(id) || id)).join("")}</div>` : ""}
      <input class="pki" list="dl-${esc(name)}" placeholder="Start typing to search" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false"
        value="${multi ? "" : esc(pk.text.get(chosen[0]) || chosen[0] || "")}" ${disabled ? "disabled" : ""}>
      <datalist id="dl-${esc(name)}">${opts.map((o) => `<option value="${esc(text(o))}"></option>`).join("")}</datalist></div>`;
  }
  _pickerValue(f, name) {
    const box = f.querySelector(`.pk[data-pk="${name}"]`), pk = this._pk[name];
    if (pk.multi) return [...box.querySelectorAll(".chip")].map((c) => c.dataset.id);
    const v = box.querySelector(".pki").value.trim();
    return pk.map.get(v) || (pk.label.has(v) ? v : "");
  }
  _groupBoxes(sel) {
    const gs = Object.entries(this._c.groups);
    return `<label>Groups</label>${gs.map(([k, g]) => `<label class="chk"><input type="checkbox" name="g" value="${esc(k)}" ${sel.includes(k) ? "checked" : ""}>${esc(g.name)}</label>`).join("") || `<p class="sub">No groups yet. Add one in the Groups section first.</p>`}`;
  }
  _groupsValue(f) {
    const v = [...f.querySelectorAll("input[name=g]:checked")].map((i) => i.value);
    return v.join(", ");
  }
  _tzSelect(name, cur, blank) {
    return `<select name="${name}"><option value="">${blank}</option>${ZONES.map((z) => `<option ${z === cur ? "selected" : ""}>${esc(z)}</option>`).join("")}</select>`;
  }
  _open(title, body, onSave, saveLabel = "Save") {
    const d = this.shadowRoot.getElementById("dlg");
    d.innerHTML = `<form method="dialog"><h2 tabindex="-1" autofocus style="outline:none">${esc(title)}</h2>${body}<div class="err" id="err"></div>
      <div class="acts"><button type="button" class="o" data-close>Cancel</button><button class="b" id="ok" type="submit">${saveLabel}</button></div></form>`;
    const f = d.querySelector("form");
    f.onsubmit = async (e) => {
      e.preventDefault();
      try { await onSave(f); d.close(); } catch (x) { d.querySelector("#err").textContent = x.message || String(x); }
    };
    d.showModal();
    // Keep focus off the first field so a dropdown does not pop open on its own.
    d.querySelector("h2").focus({ preventScroll: true });
  }
  _svc(s, data) { return this._hass.callService("notify_router", s, data); }

  _act(act, key) {
    const c = this._c, h = this._hass;
    if (act === "clear-activity") return this._svc("clear_activity", {});
    if (act === "save-options") {
      const r = this.shadowRoot, v = (id) => r.getElementById(id).value, t = (id) => v(id) + ":00", n = (id) => Number(v(id));
      return h.callWS({ type: "notify_router/set_options", quiet_enabled: r.getElementById("o-q").checked, dry_run: r.getElementById("o-d").checked, time_zone_lookup: r.getElementById("o-tz").checked,
        voice_quiet_start: t("o-s"), voice_quiet_end: t("o-e"),
        quiet_critical: v("o-qb-critical"), quiet_time_sensitive: v("o-qb-time_sensitive"), quiet_normal: v("o-qb-normal"),
        phone_quiet_start: t("o-ps"), phone_quiet_end: t("o-pe"), presence_minutes: n("o-pm"), if_nobody_there: v("o-in"),
        night_start: t("o-ns"), night_end: t("o-ne"), activity_limit: n("o-al"), activity_shown: n("o-as"), activity_message_chars: n("o-ac") });
    }
    if (act === "send-test") {
      const r = this.shadowRoot, g = r.getElementById("t-g").value, site = r.getElementById("t-s").value;
      return h.callWS({ type: "call_service", domain: "notify_router", service: "send", return_response: true,
        service_data: { target: g, title: "Notification Router test", message: "Test notification from the settings page.", priority: r.getElementById("t-p").value,
          channel: r.getElementById("t-c").value, site: site ? [site] : [], tag: "router-test" } })
        .then((res) => { this._test = (res.response?.decisions || []).join("\n") || "No decisions returned"; this._sig = ""; this._update(); })
        .catch((e) => { this._test = "Error: " + (e.message || e); this._sig = ""; this._update(); });
    }
    if (act.startsWith("del-")) {
      const kind = act.slice(4), name = { phone: c.phones, speaker: c.speakers, group: c.groups, site: c.sites }[kind][key];
      const label = name.name || key;
      return this._open(`Remove ${kind === "phone" ? "mobile device" : kind}`, `<p>Remove <b>${esc(label)}</b>?${kind === "group" ? " It is taken off every mobile device and speaker." : ""}</p>`, async () => {
        if (kind === "phone") await this._svc("remove_phone", { notify_service: key });
        if (kind === "speaker") await this._svc("remove_speaker", { entity_id: key });
        if (kind === "group") await this._svc("remove_group", { group_id: key });
        if (kind === "site") await this._svc("remove_site", { site_id: key });
      }, "Remove");
    }
    if (act === "add-phone" || act === "edit-phone") {
      const p = act === "edit-phone" ? c.phones[key] : { notify_service: "", name: "", groups: [], start: c.options.phone_quiet_start, end: c.options.phone_quiet_end, tz: "", person: "", trackers: [], platform: "ios" };
      const svcs = Object.keys(h.services.notify || {}).filter((s) => s.startsWith("mobile_app_") && (act === "edit-phone" || !(s in c.phones))).sort();
      const persons = Object.keys(h.states).filter((e) => e.startsWith("person."));
      return this._open(act === "add-phone" ? "Add mobile device" : "Edit mobile device", `
        <label>Mobile device</label>${this._picker("svc", svcs.map((s) => ({ id: s, label: s })), act === "edit-phone" ? [key] : [], false, act === "edit-phone")}
        <label>Name</label><input name="name" value="${esc(p.name)}" placeholder="shown in lists">
        ${this._groupBoxes(p.groups)}
        <div class="row"><div><label>Quiet from</label><input type="time" name="start" value="${esc(p.start.slice(0, 5))}"></div><div><label>Quiet until</label><input type="time" name="end" value="${esc(p.end.slice(0, 5))}"></div></div>
        <p class="sub">Same start and end turns quiet hours off.</p>
        <label>Default time zone (used when the device's location does not give one)</label>${this._tzSelect("tz", p.tz, "Home Assistant's time zone")}
        <label>Platform</label><select name="platform">${((c.constants || {}).platforms || ["ios", "android", "other"]).map((x) => `<option ${x === (p.platform || "ios") ? "selected" : ""}>${x}</option>`).join("")}</select>
        <p class="sub">ios: interruption levels and critical sound. android: high priority and notification channels. other: plain notification.</p>
        <label>Device trackers (this device's own location)</label>
        ${this._picker("trk", Object.keys(h.states).filter((e) => e.startsWith("device_tracker.")).sort().map((e) => ({ id: e, label: h.states[e].attributes.friendly_name || e })), p.trackers || [p.tracker], true)}
        <p class="sub">Add more than one, for example the mobile app and iCloud3, and the most recent location is used. Site alerts go to this device when the device itself is at the site. Its quiet hours use the time zone where it is.</p>
        <label>Person (used when there is no device location)</label><select name="person"><option value="">none</option>${persons.map((e) => `<option value="${esc(e)}" ${e === p.person ? "selected" : ""}>${esc(h.states[e].attributes.friendly_name || e)}</option>`).join("")}</select>`,
        async (f) => {
          const svc = act === "edit-phone" ? key : this._pickerValue(f, "svc");
          if (!svc) throw new Error(act === "add-phone" && !svcs.length ? "Every mobile device is already added" : "Pick a mobile device from the list");
          if (act === "add-phone" && c.phones[svc]) throw new Error("That mobile device is already added. Edit it instead.");
          const groups = this._groupsValue(f);
          if (!groups) throw new Error("Choose at least one group");
          const tracker = this._pickerValue(f, "trk");
          if (f.querySelector('.pk[data-pk="trk"] .pki').value.trim()) throw new Error("Pick a device tracker from the list, or leave the box blank");
          await this._svc("save_phone", { notify_service: svc, name: f.elements.name.value || svc, groups, quiet_start: f.elements.start.value + ":00",
            quiet_end: f.elements.end.value + ":00", time_zone: f.elements.tz.value, platform: f.elements.platform.value, tracker, ...(f.elements.person.value ? { person: f.elements.person.value } : {}) });
        });
    }
    if (act === "add-speaker" || act === "edit-speaker") {
      const s = act === "edit-speaker" ? c.speakers[key] : { groups: [], site: "" };
      const ents = Object.keys(h.states).filter((e) => e.startsWith("notify.") && (act === "edit-speaker" || !(e in c.speakers))).sort();
      return this._open(act === "add-speaker" ? "Add speaker" : "Edit speaker", `
        <label>Speaker (notify entity)</label>${this._picker("ent", ents.map((e) => ({ id: e, label: h.states[e].attributes.friendly_name || e })), act === "edit-speaker" ? [key] : [], false, act === "edit-speaker")}
        ${this._groupBoxes(s.groups)}
        <label>Site</label><select name="site"><option value="">none</option>${Object.entries(c.sites).map(([k, x]) => `<option value="${esc(k)}" ${k === s.site ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>`,
        async (f) => {
          const groups = this._groupsValue(f);
          const ent = act === "edit-speaker" ? key : this._pickerValue(f, "ent");
          if (!ent) throw new Error(ents.length ? "Pick a speaker from the list" : "Every speaker is already added");
          if (act === "add-speaker" && c.speakers[ent]) throw new Error("That speaker is already added. Edit it instead.");
          if (!groups) throw new Error("Choose at least one group");
          await this._svc("save_speaker", { entity_id: ent, groups, site: f.elements.site.value });
        });
    }
    if (act === "add-group" || act === "edit-group") {
      const g = act === "edit-group" ? c.groups[key] : { name: "" };
      return this._open(act === "add-group" ? "Add group" : "Rename group", `
        <label>Id (used by automations)</label><input name="id" value="${act === "edit-group" ? esc(key) : ""}" ${act === "edit-group" ? "disabled" : ""} placeholder="e.g. household">
        <label>Name</label><input name="name" value="${esc(g.name)}">`,
        async (f) => {
          const id = act === "edit-group" ? key : f.elements.id.value.trim();
          if (!id) throw new Error("Enter an id");
          if (act === "add-group" && c.groups[id.toLowerCase().replace(/ /g, "_")]) throw new Error("A group with that id already exists");
          await this._svc("save_group", { group_id: id, name: f.elements.name.value });
        });
    }
    if (act === "resume-voice") return this._svc("resume_voice", { site_id: key });
    if (act === "suspend-voice") {
      return this._open("Suspend voice", `<p>Stop voice announcements at <b>${esc(c.sites[key].name)}</b>. Critical alerts are still spoken.</p>
        <label>For</label><select name="dur">${((c.constants || {}).suspend_minutes || [60, 240, 480, 1440, 4320, 0]).map((m) => `<option value="${m}">${m === 0 ? "Until I resume" : m % 1440 === 0 ? m / 1440 + (m === 1440 ? " day" : " days") : m % 60 === 0 ? m / 60 + (m === 60 ? " hour" : " hours") : m + " minutes"}</option>`).join("")}</select>`,
        async (f) => { const m = Number(f.elements.dur.value); await this._svc("suspend_voice", m ? { site_id: key, minutes: m } : { site_id: key }); }, "Suspend");
    }
    if (act === "add-site" || act === "edit-site") {
      const s = act === "edit-site" ? c.sites[key] : { name: "", zone: "", tz: "" };
      const zones = Object.keys(h.states).filter((e) => e.startsWith("zone."));
      return this._open(act === "add-site" ? "Add site" : "Edit site", `
        <label>Id</label><input name="id" value="${act === "edit-site" ? esc(key) : ""}" ${act === "edit-site" ? "disabled" : ""} placeholder="e.g. cabin">
        <label>Name</label><input name="name" value="${esc(s.name)}">
        <label>Zone</label><select name="zone">${zones.map((e) => `<option value="${esc(e)}" ${e === s.zone ? "selected" : ""}>${esc(h.states[e].attributes.friendly_name || e)}</option>`).join("")}</select>
        <label>Time zone</label>${this._tzSelect("tz", s.tz, "Home Assistant's time zone")}
        <label>Extra presence sensors (optional)</label>
        ${this._picker("pe", Object.keys(h.states).filter((e) => e.startsWith("binary_sensor.")).sort().map((e) => ({ id: e, label: h.states[e].attributes.friendly_name || e })), s.presence_entities, true)}
        <p class="sub">Motion, occupancy or door sensors that also count the site as occupied, for guests without a tracked mobile device.</p>
        <label>Mobile devices that count as presence (optional)</label>
        ${this._picker("pd", Object.keys(h.states).filter((e) => e.startsWith("device_tracker.")).sort().map((e) => ({ id: e, label: h.states[e].attributes.friendly_name || e })), s.presence_devices, true)}
        <p class="sub">Phones, tablets and iCloud3 devices. The site counts as occupied while any of them is in this site's zone.</p>
        <label>Also notify mobile devices within (miles of the zone center, optional)</label>
        <input type="number" name="rad" min="0" step="0.1" value="${s.notify_radius_m ? esc(String(Math.round(s.notify_radius_m / 160.9344) / 10)) : ""}" placeholder="blank = inside the zone only">
        <p class="sub">Extends who gets a site's push notifications without enlarging the zone. Speakers still need someone inside the zone.</p>
        <label>Still occupied for (minutes after last activity)</label><input type="number" name="pm" min="1" value="${esc(String(s.presence_minutes || c.options.presence_minutes))}">
        <label>Voice quiet hours for this site (optional)</label>
        <div class="row"><div><label>Silent from</label><input type="time" name="vqs" value="${esc((s.voice_quiet_start || "").slice(0, 5))}"></div><div><label>Speaks again at</label><input type="time" name="vqe" value="${esc((s.voice_quiet_end || "").slice(0, 5))}"></div></div>
        <p class="sub">Blank = the global window (${esc(c.options.voice_quiet_start.slice(0, 5))} - ${esc(c.options.voice_quiet_end.slice(0, 5))}). Same start and end = never quiet. Needs both times.</p>`,
        async (f) => {
          const id = act === "edit-site" ? key : f.elements.id.value.trim();
          if (!id) throw new Error("Enter an id");
          if (act === "add-site" && c.sites[id.toLowerCase().replace(/ /g, "_")]) throw new Error("A site with that id already exists");
          if (!!f.elements.vqs.value !== !!f.elements.vqe.value) throw new Error("Set both voice quiet times, or leave both blank");
          const pe = this._pickerValue(f, "pe"), pd = this._pickerValue(f, "pd");
          await this._svc("save_site", { site_id: id, name: f.elements.name.value, zone: f.elements.zone.value, time_zone: f.elements.tz.value,
            ...(pe.length ? { presence_entities: pe, presence_minutes: Number(f.elements.pm.value) || c.options.presence_minutes } : {}),
            ...(f.elements.vqs.value && f.elements.vqe.value ? { voice_quiet_start: f.elements.vqs.value + ":00", voice_quiet_end: f.elements.vqe.value + ":00" } : {}),
            ...(pd.length ? { presence_devices: pd } : {}),
            ...(Number(f.elements.rad.value) > 0 ? { notify_radius_miles: Number(f.elements.rad.value) } : {}) });
        });
    }
  }
}
customElements.define("notify-router-panel", NotifyRouterPanel);
