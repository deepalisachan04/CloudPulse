const demo = document.documentElement.hasAttribute("data-demo");
const $ = id => document.getElementById(id);
let key = "", data, incidents = false, version = 0, active = null;
const escapeText = text => String(text).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");
const stamp = at => new Date(at * 1000).toLocaleString();
const metric = (value, unit) => value == null ? "—" : value + unit;
const badge = (text, cls="") => `<span class="status ${cls}">${text}</span>`;
const arrow = '<span class="arrow">›</span>';

async function api(route, method="GET", body) {
  const response = await fetch("/api/" + route, {
    method, headers: {Authorization: "Bearer " + key, "Content-Type":"application/json"},
    body: JSON.stringify(body)
  });
  const result = await response.json();
  if (!response.ok) throw Error(typeof result.detail === "string" ? result.detail : "Check the values and try again.");
  return result;
}

function status(s) {
  const last = s.history.at(-1);
  return !last ? badge("Waiting","wait") : last.ok ? badge("● Healthy") : badge("● Down","down");
}

function render() {
  const services = data.services, issues = data.incidents;
  const healthy = services.filter(s => s.history.at(-1)?.ok).length;
  const down = issues.filter(i => i.resolved == null).length;
  $("clock").textContent = "Updated " + new Date(data.now * 1000).toLocaleTimeString();
  $("stats").innerHTML = [["Healthy",healthy + " / " + services.length],["Open incidents",down],
    ["Waiting",services.length - healthy - down],["Demo services",services.filter(s=>s.demo).length]]
    .map(([title,value])=>`<article><small>${title}</small><b>${value}</b></article>`).join("");
  $("services").ariaPressed = String(!incidents);
  $("issues").ariaPressed = String(incidents);
  const rows = incidents ? issues.map(i => `
    <button class="row inc" data-i="${i.id}"><b>${escapeText(i.name)}<em>#${i.id}</em></b>
    ${i.resolved ? badge("Resolved") : i.acknowledged ? badge("Acknowledged","wait") : badge("Open","down")}
    <span>${i.reason}</span><time>${stamp(i.opened)}</time>${arrow}</button>`) :
    services.map(s => `
    <button class="row" data-s="${s.id}"><b>${escapeText(s.name)}<em>${s.demo?"Demo":"Heartbeat"} · ${s.period}s</em></b>
    ${status(s)}<span class="bars">${s.history.slice(-40).map(h =>
      `<i class="${h.ok?"":"fail"}" title="${stamp(h.at)} · ${h.reason || metric(h.ms," ms")}"></i>`).join("")}</span>
    <span class="metric" data-label="Success">${metric(s.success,"%")}</span>
    <span class="metric" data-label="P95">${metric(s.p95," ms")}</span>${arrow}</button>`);
  const headings = incidents ? ["Service","Status","Trigger","Opened"] :
    ["Service","Status","Last 40 checks","Success","P95"];
  const focus = document.activeElement.dataset;
  $("list").innerHTML = rows.length ? `<div class="row head ${incidents?"inc":""}">${headings.map(h=>"<span>"+h+"</span>").join("")}</div>` + rows.join("") :
    `<p class="empty">${incidents?"No incidents recorded.":"Add a service to start monitoring."}</p>`;
  if (focus.s || focus.i) document.querySelector(focus.s ? `[data-s="${focus.s}"]` : `[data-i="${focus.i}"]`)?.focus({preventScroll:true});
  $("legend").textContent = incidents ? "Select an incident to review its timeline or add a note. Times are local." :
    "Green = passed · Coral = failed · Newest on the right. Metrics use up to 120 checks per service. Select a demo service to run an outage drill.";
}

async function refresh() {
  const request = ++version;
  try {
    const result = await api("overview");
    if (request !== version) return;
    data = result;
    $("login").hidden = true;
    $("dashboard").hidden = $("logout").hidden = false;
    $("error").textContent = "";
    render();
  } catch (e) {
    $("error").textContent = data ? "Refresh failed. Showing the last snapshot. " + e.message : e.message;
    if (!data) key = "";
  }
}

function show(html) {
  $("detail").innerHTML = html;
  $("warning").textContent = "";
  if (!$("dialog").open) $("dialog").showModal();
}

function service(s) {
  const last = s.history.at(-1);
  const issue = data.incidents.find(i=>i.service===s.id && !i.resolved);
  show(`<small>${s.demo?"Outage lab":"Heartbeat"} · Service #${s.id}</small><h2>${escapeText(s.name)}</h2>
    ${status(s)}<p>${last ? stamp(last.at)+" · "+(last.reason || "Passed") : "Awaiting first report"}</p>
    <p>${s.history.length} checks · ${metric(s.success,"%")} success · P95 ${metric(s.p95," ms")}</p>
    ${s.demo ? "<p>This drill changes only simulated data. The service stays down until you restore it.</p>" :
    `<p>Send a report every ${s.period}s to /api/services/${s.id}/report. Silence for ${2*s.period}s triggers an incident.</p>`}
    <div class="tools">${s.demo?`<button id="toggle" class="${issue?"primary":"danger"}">${issue?"Restore service":"Simulate outage"}</button>`:'<button id="rotate">Rotate token</button>'}
    ${issue?`<button id="review">Review incident #${issue.id}</button>`:""}</div>
    <small>Recent checks</small><ul>${s.history.slice(-5).reverse().map(h=>`<li>${h.reason || "Passed"} · ${metric(h.ms," ms")}<time>${stamp(h.at)}</time></li>`).join("")}</ul>`);
  if (!s.demo) $("rotate").onclick = ()=>{
    if (confirm("This immediately invalidates the current token. Rotate it?"))
      mutate("services/"+s.id+"/rotate","POST",{});
  };
  if (issue) $("review").onclick = ()=>incident(issue);
  if (s.demo) $("toggle").onclick = ()=>mutate("services/"+s.id+"/drill","PUT",{broken:!issue});
}

function incident(i) {
  const events = [[i.opened,i.reason], [i.acknowledged,"Acknowledged"],
    ...i.notes.map(n=>[n.at,"Note · "+escapeText(n.body)]), [i.resolved,"Recovered"]];
  show(`<small>Incident #${i.id}</small><h2>${escapeText(i.name)}</h2>
    <ol>${events.filter(([at])=>at).sort((a,b)=>a[0]-b[0]).map(([at,text])=>`<li>${text}<time>${stamp(at)}</time></li>`).join("")}</ol>
    <div class="tools">${!i.resolved && !i.acknowledged?'<button id="ack">Acknowledge</button>':""}
    <button id="view">View service</button></div>
    <form id="note"><label>Incident note<textarea id="body" required maxlength="500"></textarea></label><button class="primary">Save note</button></form>`);
  $("view").onclick = ()=>service(data.services.find(s=>s.id===i.service));
  if ($("ack")) $("ack").onclick = ()=>mutate("incidents/"+i.id+"/ack","PUT",{});
  $("note").onsubmit = e=>{e.preventDefault();mutate("incidents/"+i.id+"/notes","POST",{body:$("body").value});};
}

async function mutate(route, method, payload) {
  if (active) return;
  active = true;
  try {
    const result = await api(route,method,payload);
    if (result.token) {
      show(`<small>Service #${result.id}</small><h2>Save your service token</h2>
      <p>Shown once. Store it privately before closing. Send reports to /api/services/${result.id}/report.</p>
      <label>Service token<input readonly id="token" value="${result.token}"></label><button id="done">Done</button>`);
      $("done").onclick = ()=>$("dialog").close();
      $("token").select();
    }
    await refresh();
    if (!result.token) $("dialog").close();
  } catch(e) {
    $("warning").textContent = e.message;
  } finally {active = false;}
}

$("login").onsubmit = e=>{e.preventDefault();key=$("key").value;$("key").value="";refresh();};
$("logout").onclick = ()=>location.reload();
$("close").onclick = ()=>$("dialog").close();
$("dialog").onclose = ()=>{if (!$("dialog").open) $("detail").textContent="";};
$("services").onclick = ()=>{incidents=false;render();};
$("issues").onclick = ()=>{incidents=true;render();};
$("list").onclick = e=>{
  const row = e.target.closest("button");
  if (!row) return;
  if (row.dataset.s) service(data.services.find(s=>s.id===+row.dataset.s));
  else incident(data.incidents.find(i=>i.id===+row.dataset.i));
};
$("add").onclick = ()=>{
  show(`<small>Heartbeat monitor</small><h2>Add service</h2>
    <form id="new"><label>Service name<input required maxlength="48" id="name" placeholder="Orders API"></label>
    <label>Interval in seconds<input required type="number" min="5" max="3600" value="30" id="period"></label>
    <p>Monitoring starts immediately. Two intervals without a report open an incident.</p>
    <button class="primary">Create service</button></form>`);
  $("new").onsubmit = e=>{e.preventDefault();mutate("services","POST",{name:$("name").value,period:+$("period").value});};
};
setInterval(()=>{if(data && !$("dialog").open && !active) refresh();},5000);
if (demo) {
  $("add").hidden = true;
  $("logout").textContent = "Reset demo";
  $("logout").onclick = async () => {
    if (confirm("Clear your demo incidents and notes?")) {
      await api("reset", "POST", {});
      location.reload();
    }
  };
  refresh();
}
