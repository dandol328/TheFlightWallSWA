// Home Assistant supplies hass and panel. Only render remote values as text.
class FlightWallSwa extends HTMLElement {
  constructor() {
    super();
    const root = this.attachShadow({mode: "open"});
    root.innerHTML = `
      <style>
        :host{display:block;height:100%;overflow:auto;background:var(--primary-background-color,#f4f6fa);color:var(--primary-text-color,#17263c);font:15px/1.45 var(--paper-font-body1_-_font-family,system-ui)}
        *{box-sizing:border-box}header,section,.row,.bar,form{display:flex;align-items:center;gap:12px}
        header{padding:10px 16px;background:#102844;color:white;font-size:18px}
        main{max-width:950px;margin:auto;padding:24px 16px 60px}
        section,.bar,.row{justify-content:space-between}section{flex-wrap:wrap;margin-bottom:18px}
        h1,h2,p{margin:0}h1{font-size:26px;letter-spacing:-.6px}h2{font-size:17px}
        .grid{display:grid;grid-template-columns:1.15fr 1fr;gap:16px;align-items:start}
        article{background:var(--card-background-color,white);border:1px solid var(--divider-color,#dce2eb);padding:18px;border-radius:16px;margin-bottom:16px}
        .bar{margin-bottom:12px}.row{padding:12px 0;border-top:1px solid var(--divider-color,#dde3e8)}
        .row:last-child{padding-bottom:0}small,p{color:var(--secondary-text-color,#546881);font-size:13px}small{display:block}
        strong{font-size:17px;font-variant-numeric:tabular-nums}output{font-weight:600;color:var(--primary-color,#11649d)}
        button,input{font:inherit;padding:10px 13px;border-radius:10px;border:0;min-height:44px}
        button{cursor:pointer;background:#1758ad;color:white;font-weight:600}
        button:disabled{opacity:.55;cursor:default}button.remove{color:var(--error-color,#af3442);background:transparent;font-size:14px}
        input{flex:1;min-width:0;width:100%;background:var(--primary-background-color,#f4f6fa);color:inherit;border:1px solid var(--divider-color,#ccc)}
        form{margin:12px 0;gap:8px}#error{color:var(--error-color,#af3442)}#error:empty{display:none}
        #slots{display:flex;gap:5px;margin-bottom:14px}i{height:6px;flex:1;border-radius:4px;background:var(--divider-color,#dde3e8)}i.used{background:#269f91}
        #toggle.on{background:#116658}#menu{background:transparent;padding:6px;font-size:21px}
        [hidden]{display:none!important}@media(max-width:700px){.grid{display:block}main{padding:16px 12px}article{padding:15px}h1{font-size:22px}}
      #settingsButton{margin-left:auto;background:#ffffff20;border:1px solid #ffffff50}
        #settings{display:block;margin:0}
        label{display:block;margin:12px 0;font-weight:500}
        select{width:100%;margin-top:5px;padding:11px;border:1px solid var(--divider-color,#ddd);border-radius:10px;background:var(--primary-background-color,#f4f6fa);color:inherit;font:inherit}
        label input{display:block;margin-top:5px;font-weight:400}
        label input[type=checkbox]{display:inline;width:auto;vertical-align:middle;min-height:0;margin:0 6px 0 0}
        #settings input.has-saved-value::placeholder{color:var(--secondary-text-color,#768291);opacity:.8}
        #settings input.has-saved-value:disabled{opacity:1}
        fieldset{margin:0;padding:0;border:0;min-width:0}
        #settings h2:not(:first-child){margin-top:18px;padding-top:14px;border-top:1px solid var(--divider-color,#ddd)}
        #feedback{margin-top:10px;color:var(--primary-text-color)}
        #feedback.fail{color:var(--error-color,#b33)}
        #cancel{background:transparent;color:inherit}
        .rates{display:grid;grid-template-columns:1fr 1fr;gap:12px;font-size:13px}
        .rates label{min-width:0}
        @media(max-width:700px){.grid.editing{display:flex;flex-direction:column;align-items:stretch}.editing #preferences{order:-1}}
      </style>
      <header><button id="menu" aria-label="Menu">☰</button>✈ &nbsp; Flight Wall<button id="settingsButton" aria-expanded="false" hidden>⚙ Settings</button></header>
      <main>
        <section><div><h1>Flight tracker</h1><p id="status" role="status"></p></div><button id="toggle" hidden></button></section>
        <div class="grid"><div>
          <article><div class="bar"><h2>Last confirmed flights</h2><output id="count"></output></div>
            <div id="slots"></div><div id="tracked"></div><p id="waiting"></p></article>
          <article id="controls"><h2>Manual flights</h2>
            <form><input aria-label="Flight number" placeholder="SWA1792 or 1792" maxlength="12" required autocomplete="off"><button>Add flight</button></form>
            <p id="error" role="alert"></p><div id="manual"></div>
          </article>
        </div><article id="schedule"><div class="bar"><h2>Schedule</h2><small id="source"></small></div><div id="legs"></div></article>
        <article id="preferences" hidden>
          <form id="settings" autocomplete="off">
            <fieldset>
              <h2>Shared calendar</h2>
              <p id="linkState"></p>
              <label>iCloud calendar link<input id="calendar" type="password" autocomplete="new-password" placeholder="webcal:// or https://"></label>
              <label><input type="checkbox" id="syncCalendar" aria-describedby="syncCalendarHelp">Show flights in Home Assistant Calendar</label>
              <p id="syncCalendarHelp">Show every dated flight leg from iCloud, even when broadcasting is off. Demo and manual flights are excluded.</p>
              <label id="disconnectRow"><input type="checkbox" id="disconnect">Disconnect calendar and keep manual flights</label>
              <h2>FlightWall API</h2>
              <p id="keyState"></p>
              <label>API key · x-api-key<input id="key" type="password" autocomplete="new-password" placeholder="Enter API key"></label>
              <label>User ID · x-user-id<input id="user" type="password" autocomplete="new-password" placeholder="Enter user ID"></label>
              <h2>Flight tracking</h2>
              <label>Drop flight after landing
                <select id="drop">
                  <option value="5">5 minutes</option>
                  <option value="15">15 minutes</option>
                  <option value="30">30 minutes</option>
                </select>
              </label>
              <p>Applies to manual and calendar flights managed by Home Assistant. FlightWall times removal from landing. App-added flights keep their own settings.</p>
              <h2>Request limits</h2>
              <div class="rates">
                <label>Request gap (sec)<input required id="interval" type="number" min="1" max="30"></label>
                <label>Recheck (sec)<input required id="recheck" type="number" min="60" max="3600"></label>
              </div>
              <div class="bar"><button id="save">Save settings</button><button type="button" id="cancel">Cancel</button></div>
            </fieldset>
            <p id="feedback" role="status"></p>
          </form>
        </article></div>
      </main>`;
    this.q = s => root.querySelector(s);
    // A placeholder never becomes an input value, even when the form is saved.
    this.savedField = (id, saved, mask) => {
      const input = this.q(id);
      input.classList.toggle("has-saved-value", saved);
      input.placeholder = saved ? mask : input.dataset.prompt;
    };
    for (const id of ["#calendar", "#key", "#user"]) {
      const input = this.q(id);
      input.dataset.prompt = input.placeholder;
    }
    this.q("#settingsButton").onclick = () => this.settings(this.q("#preferences").hidden);
    this.q("#cancel").onclick = () => this.settings(false);
    this.q("#disconnect").onchange = e => {
      this.q("#calendar").disabled = e.target.checked;
      if (e.target.checked) this.q("#calendar").value = "";
    };
    this.q("#settings").onsubmit = e => { e.preventDefault(); this.saveSettings(); };
    this.q("#menu").onclick = () => this.dispatchEvent(new CustomEvent("hass-toggle-menu",{bubbles:true,composed:true}));
    this.q("#toggle").onclick = () => this.send("switch", this.on ? "turn_off" : "turn_on", "broadcast");
    this.q("form").onsubmit = async event => {
      event.preventDefault();
      const input = this.q("input");
      if (await this.send("text","set_value","manual","+" + input.value.trim())) input.value = "";
    };
  }
  settings(open) {
    const q = this.q;
    q("#settings").reset();
    q("#calendar").disabled = false;
    q("#feedback").textContent = "";
    q("#preferences").hidden = !open;
    q("#schedule").hidden = open;
    q(".grid").classList.toggle("editing", open);
    q("#settingsButton").setAttribute("aria-expanded",String(open));
    q("#settingsButton").textContent = open ? "Close settings" : "⚙ Settings";
    if (open) {
      const attr = this.ha.states[this.ids.status]?.attributes;
      q("#syncCalendar").checked = attr?.sync_calendar ?? this.config.sync_calendar ?? false;
      q("#drop").value = String(attr?.drop_minutes ?? this.config.drop_minutes ?? 30);
      q("#interval").value = attr?.interval ?? this.config.interval ?? 2;
      q("#recheck").value = attr?.recheck ?? this.config.recheck ?? 600;
    }
  }
  async saveSettings() {
    if (this.busy || !this.ha.user?.is_admin) return;
    const q = this.q;
    const message = q("#feedback");
    const payload = {
      type:"flightwall_swa/settings", entry_id:this.config.entry_id,
      url:q("#calendar").value.trim(), disconnect:q("#disconnect").checked,
      sync_calendar:q("#syncCalendar").checked,
      api_key:q("#key").value.trim(), user_id:q("#user").value.trim(),
      drop_minutes:Number(q("#drop").value),
      interval:Number(q("#interval").value), recheck:Number(q("#recheck").value)
    };
    message.className = "";
    message.textContent = "Checking settings…";
    this.busy = true;
    this.render();
    try {
      const result = await this.ha.callWS(payload);
      for (const id of ["#calendar","#key","#user"]) q(id).value = "";
      q("#disconnect").checked = false;
      q("#calendar").disabled = false;
      message.textContent = result.reload ? "Saved. Reloading Flight Wall…" : "Settings saved.";
    } catch (err) {
      const errors = {
        calendar:"Check the public iCloud link. The calendar could not be read.",
        credentials:"Enter both the API key and user ID.",
        cloud_auth:"FlightWall rejected the credentials. Check both fields.",
        pause_first:"Turn off broadcast before replacing credentials.",
        rate_limited:"FlightWall is rate limiting requests. Try again later.",
        cloud_error:"Could not reach FlightWall. Check the connection and try again."
      };
      message.className = "fail";
      message.textContent = errors[err.code] || "Could not save settings. Check your connection and permissions.";
    } finally { this.busy = false; this.render(); }
  }
  set panel(value) { this.config = value?.config; this.ids = value?.config?.entities; this.render(); }
  set hass(value) { this.ha = value; this.render(); }
  async send(domain, service, key, value) {
    if (this.busy) return false;
    const data = {entity_id:this.ids[key]};
    if (value !== undefined) data.value = value;
    this.busy = true;
    this.q("#error").textContent = "";
    this.render();
    try {
      await this.ha.callService(domain,service,data);
      return true;
    } catch (e) {
      this.q("#error").textContent = e.message || "Could not update Flight Wall.";
      return false;
    } finally { this.busy = false; this.render(); }
  }
  row(parent, title, detail, remove) {
    const row = document.createElement("div");
    row.className = "row";
    const body = document.createElement("div");
    const label = document.createElement("strong");
    label.textContent = title;
    const sub = document.createElement("small");
    sub.textContent = detail;
    body.append(label,sub);
    row.append(body);
    if (remove) {
      const button = document.createElement("button");
      button.className = "remove";
      button.textContent = "Remove";
      button.setAttribute("aria-label","Remove " + title);
      button.disabled = !!this.busy;
      button.onclick = remove;
      row.append(button);
    }
    this.q(parent).append(row);
  }
  render() {
    if (!this.ha || !this.ids) return;
    const state = key => this.ha.states[this.ids[key]];
    const signature = [state("status"), state("manual"), state("schedule"), state("broadcast"), this.busy, this.ids, this.ha.user?.is_admin];
    if (this.last && signature.every((item, i) => item === this.last[i])) return;
    this.last = signature;
    const status = state("status");
    const rows = status?.attributes.tracked;
    const calendar = status?.attributes.active_calendar || [];
    const limit = status?.attributes.capacity || 5;
    const schedule = state("schedule")?.attributes;
    const raw = state("manual")?.state;
    const ready = raw != null && !["unknown","unavailable"].includes(raw);
    const manual = ready ? raw.split(",").filter(Boolean) : [];
    const q = this.q;
    this.on = state("broadcast")?.state === "on";
    q("#settingsButton").hidden = !this.ha.user?.is_admin;
    if (q("#settingsButton").hidden && !q("#preferences").hidden) this.settings(false);
    q("#settingsButton").disabled = q("fieldset").disabled = !!this.busy;
    const attr = status?.attributes;
    const linked = attr?.calendar_saved ?? (schedule?.source === "icloud" || status?.state === "calendar_error");
    const credentialsSaved = attr?.credentials_saved ?? !!this.ids.broadcast;
    const keySaved = attr?.api_key_saved ?? credentialsSaved;
    const userSaved = attr?.user_id_saved ?? credentialsSaved;
    this.savedField("#calendar", linked, "webcal://…icloud.com/********");
    this.savedField("#key", keySaved, "********");
    this.savedField("#user", userSaved, "********");
    q("#disconnectRow").hidden = !linked;
    q("#linkState").textContent = linked ? "Calendar link saved. Leave blank to keep it." : "Paste a public iCloud link to sync flights.";
    q("#keyState").textContent = this.on ? "Credentials saved. Turn off broadcast to replace them." :
      keySaved && userSaved ? "Credentials saved. Leave fields blank to keep them." :
      keySaved ? "API key saved. Enter your user ID." :
      userSaved ? "User ID saved. Enter your API key." : "Enter both credentials to enable manual and calendar tracking.";
    q("#key").disabled = q("#user").disabled = this.on;
    if (this.on) q("#key").value = q("#user").value = "";
    const toggle = q("#toggle");
    toggle.hidden = !this.ids.broadcast;
    toggle.disabled = !!this.busy || !["on","off"].includes(state("broadcast")?.state);
    toggle.textContent = this.on ? "Broadcast on" : "Broadcast off";
    toggle.classList.toggle("on",this.on);
    toggle.setAttribute("aria-pressed",String(this.on));
    const messages = {preview:"Preview · Configure cloud access to add flights",paused:"Paused · Turn on broadcast to sync your list",
      synced:"Cloud synced",capacity:"Five slots in use · Extra flights will wait",
      calendar_error:"Calendar unavailable · Changes saved locally until recovery",
      rate_limited:"Rate limited · Retrying automatically",cloud_auth:"Check your FlightWall credentials"};
    q("#status").textContent = this.busy ? "Updating…" : messages[status?.state] || (status?.state || "Unavailable").replaceAll("_"," ");
    q("#count").textContent = (rows?.length ?? "–") + " / " + limit;
    q("#slots").replaceChildren();
    for(let i=0;i<limit;i++){
      const slot = document.createElement("i");
      if (i < rows?.length) slot.className = "used";
      q("#slots").append(slot);
    }
    q("#tracked").textContent = !rows ? "No cloud check yet" : rows.length ? "" : "No flights tracked";
    for (const r of rows || []) {
      const labels = [];
      if (!r.managed) labels.push("FlightWall app");
      if (manual.includes(r.flight)) labels.push("Manual");
      if (calendar.includes(r.flight)) labels.push("Calendar");
      this.row("#tracked",r.flight,labels.join(" · ") || "Home Assistant");
    }
    const missing = [...new Set([...manual,...calendar])].filter(c=>!rows?.some(r=>r.flight===c));
    q("#waiting").textContent = this.on && missing.length ? "Waiting · " + missing.join(", ") : "";
    q("#controls").hidden = !this.ids.manual;
    q("form button").disabled = q("input").disabled = !!this.busy || !ready || manual.length >= limit;
    q("#manual").textContent = !ready ? "Manual controls unavailable" : manual.length ? "" : "Add flights without changing your calendar.";
    for (const code of manual) {
      const other = rows?.some(r=>r.flight===code && !r.managed) || calendar.includes(code);
      this.row("#manual",code,other ? "Also tracked by another source" : "Drop " + (status?.attributes.drop_minutes ?? 30) + " min after landing",
        () => this.send("text","set_value","manual","-"+code));
    }
    q("#source").textContent = schedule?.source === "demo" ? "Demo" : schedule?.source === "icloud" ? "iCloud" : "";
    q("#legs").textContent = !schedule?.legs ? "Schedule unavailable" : schedule.legs.length ? "" : "No upcoming flights";
    for (const leg of schedule?.legs || []) {
      const clock = (v,z) => v.slice(5,10) + " " + v.slice(11,16) + " " + z;
      this.row("#legs",leg.flight + " · " + leg.origin + " → " + leg.destination,
        clock(leg.departure,leg.departure_zone) + " – " + clock(leg.arrival,leg.arrival_zone));
    }
  }
}
if (!customElements.get("flight-wall-swa")) customElements.define("flight-wall-swa",FlightWallSwa);
