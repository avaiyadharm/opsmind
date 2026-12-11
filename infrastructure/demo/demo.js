"use strict";

const byId = (id) => document.getElementById(id);
const host = byId("host");
const sample = byId("sample");
const incident = byId("incident");
const playback = byId("playback");
let data;
let timer;

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function table(id, labels, records) {
  const tableNode = element("table", "");
  const head = tableNode.createTHead().insertRow();
  labels.forEach((label) => head.append(element("th", label)));
  const body = tableNode.createTBody();
  for (const record of records) {
    const row = body.insertRow();
    record.forEach((value) => row.append(element("td", value)));
  }
  byId(id).replaceChildren(tableNode);
}

function list(items) {
  const ul = element("ul", "");
  items.forEach((item) => ul.append(element("li", item)));
  return ul;
}

const pct = (value) => value == null ? "—" : value.toFixed(1) + "%";

function chart(series, index) {
  const canvas = byId("chart");
  const ctx = canvas.getContext("2d");
  const { width, height } = canvas;
  ctx.clearRect(0, 0, width, height);
  const y = (cpu) => height - 15 - Math.max(0, Math.min(100, cpu)) * (height - 30) / 100;
  const x = (position) => 40 + position * (width - 55) / Math.max(1, series.length - 1);
  ctx.strokeStyle = "#29334a";
  ctx.fillStyle = "#aab8cf";
  ctx.font = "13px system-ui";
  for (const value of [0, 25, 50, 75, 100]) {
    ctx.fillText(String(value), 2, y(value) + 4);
    ctx.beginPath();
    ctx.moveTo(38, y(value));
    ctx.lineTo(width - 12, y(value));
    ctx.stroke();
  }
  ctx.strokeStyle = "#83a9ff";
  ctx.lineWidth = 3;
  ctx.beginPath();
  series.slice(0, index + 1).forEach(({ cpu }, i) => {
    if (i === 0) ctx.moveTo(x(i), y(cpu ?? 0));
    else ctx.lineTo(x(i), y(cpu ?? 0));
  });
  ctx.stroke();
  ctx.fillStyle = series[index].anomaly ? "#f7a56c" : "#83a9ff";
  ctx.beginPath();
  ctx.arc(x(index), y(series[index].cpu ?? 0), 5, 0, Math.PI * 2);
  ctx.fill();
}

function renderSample() {
  const series = data.hosts[host.value].metrics;
  const index = Number(sample.value);
  const metric = series[index];
  const values = [["CPU", pct(metric.cpu)], ["Memory", pct(metric.memory)],
    ["Disk", pct(metric.disk)], ["Network received", metric.network == null ? "—" : (metric.network / 1024).toFixed(1) + " KiB/s"]];
  byId("stats").replaceChildren(...values.map(([label, value]) => {
    const card = element("div", "");
    card.className = "stat";
    card.append(element("span", label), element("strong", value));
    return card;
  }));
  chart(series, index);
  playback.textContent = `Sample ${index + 1} of ${series.length} · CPU ${pct(metric.cpu)} · ${metric.anomaly ? "flagged by the detector" : "recorded telemetry"}`;
}

function stop() {
  if (timer !== undefined) window.clearInterval(timer);
  timer = undefined;
  byId("play").textContent = "Replay CPU spike";
}

function selectHost(atEnd = true) {
  const current = data.hosts[host.value];
  sample.max = String(current.metrics.length - 1);
  sample.value = atEnd ? sample.max : "0";
  table("processes", ["Recorded process", "CPU", "Memory"],
    current.processes.map(({ name, cpu, memory }) => [name, pct(cpu), pct(memory)]));
  renderSample();
}

function renderIncident() {
  const entry = data.incidents[Number(incident.value)];
  const pane = byId("evidence");
  pane.replaceChildren();
  if (!entry) return;
  pane.append(element("p", `${entry.host} · ${entry.severity} severity · ${entry.status}`));
  if (!entry.diagnosis) {
    pane.append(element("p", "No diagnosis was captured for this incident."));
    return;
  }
  const { observations, hypotheses, sources } = entry.diagnosis;
  pane.append(element("h3", "Observed facts"), list(observations),
    element("h3", "Advisory hypotheses"), list(hypotheses.map(({ cause, refs }) => `${cause} (${refs.join(", ")})`)),
    element("h3", "Evidence references"), list(sources.map(({ id, title, kind }) => `${id} · ${title} (${kind})`)));
}

async function start() {
  const response = await fetch("snapshot.json");
  if (!response.ok) throw new Error("Replay data is unavailable.");
  data = await response.json();
  if (data.mode !== "recorded-synthetic") throw new Error("Unsupported replay data.");
  host.replaceChildren(...Object.keys(data.hosts).map((name) => new Option(name)));
  host.value = "web-01";
  incident.replaceChildren(...data.incidents.map(({ title }, index) => new Option(title, index)));
  byId("dependencies").replaceChildren(...data.dependencies.map(({ source, target }) => element("li", `${source} depends on ${target}`)));
  table("models", ["Detector", "Precision", "Recall", "F1"],
    data.models.map(({ name, precision, recall, f1 }) => [name, precision, recall, f1]));
  table("jobs", ["Job type", "Complete", "Pending", "Failed"],
    data.jobs.map(({ kind, completed, pending, failed }) => [kind, completed, pending ?? 0, failed]));
  host.addEventListener("change", () => { stop(); selectHost(); });
  sample.addEventListener("input", () => { stop(); renderSample(); });
  incident.addEventListener("change", renderIncident);
  byId("reset").addEventListener("click", () => {
    stop();
    host.value = "web-01";
    incident.selectedIndex = 0;
    selectHost();
    renderIncident();
  });
  byId("play").addEventListener("click", () => {
    if (timer !== undefined) { stop(); return; }
    host.value = "web-01";
    selectHost(false);
    const series = data.hosts[host.value].metrics;
    const spike = series.findIndex(({ cpu }) => cpu >= 90);
    const cpuIncident = data.incidents.findIndex(({ host: name, title }) => name === host.value && /cpu/i.test(title));
    sample.value = String(Math.max(0, spike - 20));
    renderSample();
    byId("play").textContent = "Pause replay";
    timer = window.setInterval(() => {
      const index = Number(sample.value) + 1;
      sample.value = String(index);
      renderSample();
      if (index === spike && cpuIncident >= 0) {
        incident.selectedIndex = cpuIncident;
        renderIncident();
      }
      if (index >= Math.min(series.length - 1, Math.max(0, spike) + 36)) stop();
    }, 180);
  });
  selectHost();
  renderIncident();
  byId("replay").hidden = false;
}

start().catch(() => {
  const error = byId("error");
  error.textContent = "Replay data could not be loaded. Serve this directory over HTTP and reload.";
  error.hidden = false;
});
