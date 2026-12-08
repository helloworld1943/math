"use strict";
const el = id => document.getElementById(id);
let catalog = [], fixture = null, accepted = null, generation = 0, questionGeneration = 0;
let openaiKeyConfigured = false, connectionGeneration = 0;
function aiConfig() {
  const mode = el("provider").value;
  if (mode === "openai" && !el("remote-consent").checked)
    throw new Error("Enable explicit remote consent before contacting OpenAI.");
  return {mode, remoteConsent: el("remote-consent").checked,
    endpoint: el("endpoint").value, model: el("model").value};
}
const viewer = new FrozenGraphViewer({
  svg: el("grammar-graph"), status: el("graph-status"), count: el("graph-count"), details: el("details"),
  onSelect(node) {
    const spec = catalog.find(item => item.name === node.predicate);
    el("contract").textContent = spec ? JSON.stringify(spec, null, 2) : "";
    if (node.evidence) {
      // JavaScript textarea indices are UTF-16, source offsets are code points.
      const points = Array.from(accepted.source);
      el("source").setSelectionRange(points.slice(0, node.evidence.start).join("").length,
        points.slice(0, node.evidence.end).join("").length);
    }
  },
});

function status(message, failed = false) {
  el("status").textContent = message; el("status").dataset.state = failed ? "error" : "success";
}

async function request(path, data) {
  const response = await fetch(path, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
  return result;
}

function invalidate() {
  generation++; accepted = null;
  questionGeneration++;
  viewer.clear("Inputs changed. Build again; no current accepted graph.");
  for (const id of ["query", "ask", "download"]) el(id).disabled = true;
  el("answer").textContent = "Inputs changed; previous answer is not current.";
  el("boundary").textContent = "Inputs changed; validate or extract again.";
  el("source-note").textContent = "";
  el("x-text").textContent = ""; status("Inputs changed. Rebuild required.");
}

function options(id, values) {
  el(id).replaceChildren(...values.map(([value, label]) => {
    const option = document.createElement("option"); option.value = value; option.textContent = label; return option;
  }));
}

function show(result) {
  accepted = result;
  questionGeneration++;
  el("answer").textContent = "Graph changed; select a relation or ask a new question.";
  el("proposal").value = JSON.stringify(result.proposal, null, 2);
  viewer.load(result.graph);
  el("boundary").textContent = `${result.origin}. STRUCTURE ACCEPTED; MEANING NOT VERIFIED. ${result.boundary}`;
  el("source-note").textContent = result.sourceNote || "";
  el("x-text").textContent = result.xText;
  const entities = result.proposal.entities.map(item => [item.id, `${item.label} (${item.id})`]);
  options("query-first", entities); options("query-second", entities);
  for (const id of ["query", "ask", "download"]) el(id).disabled = false;
  status(`Built ${result.graph.nodes.length} nodes from ${result.origin}; AI interpretation is not certified.`);
}

async function buildGraph(ai = false) {
  const own = ++generation, source = el("source").value;
  status(ai ? "AI extraction in progress. Output must pass all admission checks..." : "Validating supplied graph...");
  el(ai ? "extract" : "build").disabled = true;
  try {
    const result = await request(ai ? "/api/extract" : "/api/build", ai
      ? {source, ...aiConfig()}
      : {source, proposal: JSON.parse(el("proposal").value)});
    if (own !== generation || source !== el("source").value) return;
    show(result);
  } catch (error) {
    if (own !== generation) return;
    invalidate(); status(error.message, true);
  } finally {
    el(ai ? "extract" : "build").disabled = false;
  }
}

function queryShape() {
  const relation = catalog.find(item => item.name === el("query-relation").value);
  el("second-label").hidden = relation?.inputs.length !== 2;
}

async function ask(ai = false) {
  if (!accepted) return;
  const snapshot = accepted, own = generation, question = el("question").value;
  const questionOwn = ++questionGeneration;
  el("answer").textContent = ai ? "AI selecting a relation; this is not an answer yet..." : "Checking exact relation...";
  try {
    const spec = catalog.find(item => item.name === el("query-relation").value);
    const result = await request("/api/ask", {source: snapshot.source, proposal: snapshot.proposal,
      query: ai ? null : {predicate: spec.name,
        arguments: [el("query-first").value, ...(spec.inputs.length === 2 ? [el("query-second").value] : [])]},
      question, ...(ai ? aiConfig() : {endpoint: "", model: ""})});
    if (own !== generation || questionOwn !== questionGeneration || snapshot !== accepted
        || (ai && question !== el("question").value)) return;
    el("answer").textContent = JSON.stringify(result, null, 2);
  } catch (error) {
    if (own === generation && questionOwn === questionGeneration) el("answer").textContent = `Question failed: ${error.message}`;
  }
}

function renderCatalog() {
  const search = el("catalog-search").value.toLowerCase();
  el("catalog").replaceChildren();
  let count = 0;
  for (const group of [...new Set(catalog.map(item => item.group))]) {
    const items = catalog.filter(item => item.group === group
      && `${item.name} ${item.meaning} ${item.group}`.toLowerCase().includes(search));
    if (!items.length) continue;
    const section = document.createElement("details"); section.open = Boolean(search);
    const title = document.createElement("summary"); title.textContent = `${group} (${items.length})`; section.append(title);
    for (const item of items) {
      const line = document.createElement("p");
      line.textContent = `${item.name}(${item.inputs.join(", ")}) — ${item.meaning} `
        + `Allowed kinds: ${item.kinds.map(kinds => kinds.join("/")).join("; ")}`
        + (item.permittedLiteral ? ` Literal permission: ${item.permittedLiteral}` : "");
      section.append(line);
    }
    el("catalog").append(section); count += items.length;
  }
  el("catalog-count").textContent = `${count}/${catalog.length}`;
}

el("models").addEventListener("click", async () => {
  const own = ++connectionGeneration;
  el("models").disabled = true; el("connection").textContent = "Connecting to selected AI provider...";
  try {
    const {model, ...config} = aiConfig();
    const result = await request("/api/models", config);
    if (own !== connectionGeneration) return;
    options("model-list", result.models.map(name => [name, name]));
    el("connection").textContent = `Connected: ${result.models.length} model ID(s). Select a chat-completions model; not every listed model supports this API.`;
    if (el("provider").value === "local") el("model").value = result.models[0];
    else if (model && !result.models.includes(model)) el("connection").textContent += ` "${model}" is not an API model ID returned by this account.`;
  } catch (error) { if (own === connectionGeneration) el("connection").textContent = error.message; }
  finally { el("models").disabled = false; }
});
el("provider").addEventListener("change", () => {
  connectionGeneration++; questionGeneration++; generation++;
  const remote = el("provider").value === "openai";
  el("endpoint").value = remote ? "https://api.openai.com/v1" : "http://127.0.0.1:11434/v1";
  el("endpoint").readOnly = remote;
  el("remote-consent").checked = false;
  el("remote-consent-label").hidden = !remote;
  el("remote-key-status").hidden = !remote;
  el("remote-key-status").textContent = openaiKeyConfigured ? "Server API key is configured; its value is never exposed."
    : "Server API key is missing. Set OPENAI_API_KEY privately and restart the demo server. An editor model subscription is not an API key.";
  el("model").value = "";
  options("model-list", []);
  el("connection").textContent = remote ? "Remote mode selected. Consent and an API key are required." : "No local model connected.";
});
for (const id of ["endpoint", "model", "remote-consent"]) {
  el(id).addEventListener(id === "remote-consent" ? "change" : "input", () => {
    connectionGeneration++; generation++; questionGeneration++;
    el("connection").textContent = "AI configuration changed. Connect again.";
  });
}
el("extract").addEventListener("click", () => buildGraph(true));
el("build").addEventListener("click", () => buildGraph());
el("source").addEventListener("input", invalidate);
el("proposal").addEventListener("input", invalidate);
el("question").addEventListener("input", () => {
  questionGeneration++; el("answer").textContent = "Question changed; ask again.";
});
el("query-relation").addEventListener("change", queryShape);
for (const id of ["query-relation", "query-first", "query-second"])
  el(id).addEventListener("change", () => {
    questionGeneration++; el("answer").textContent = "Selection changed; check again.";
  });
el("query").addEventListener("click", () => ask());
el("ask").addEventListener("click", () => ask(true));
el("sample").addEventListener("click", async () => {
  if (!fixture) return;
  invalidate(); el("source").value = fixture.source;
  el("proposal").value = JSON.stringify(fixture.proposal, null, 2);
  await buildGraph();
  if (accepted) { accepted.origin = "Hand-authored fixture (not AI)"; el("boundary").textContent =
    `${accepted.origin}. STRUCTURE ACCEPTED; MEANING NOT VERIFIED. ${accepted.boundary}`; status(accepted.origin); }
});
el("article").addEventListener("click", async () => {
  const own = ++generation;
  try {
    const result = await request("/api/article");
    if (own !== generation) return;
    el("source").value = result.source;
    show(result);
    viewer.find(result.focus);
    el("grammar-graph").scrollIntoView({block: "center"});
  } catch (error) { if (own === generation) status(error.message, true); }
});
for (const [id, action] of [["zoom-in", () => viewer.zoom(1.4)], ["zoom-out", () => viewer.zoom(1 / 1.4)],
  ["fit", () => viewer.fit()], ["all", () => viewer.showAll()], ["neighbors", () => viewer.neighborhood()],
  ["find", () => viewer.find(el("search").value)]]) el(id).addEventListener("click", action);
el("download").addEventListener("click", () => {
  if (!accepted) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(accepted, null, 2)], {type: "application/json"}));
  const a = document.createElement("a"); a.href = url; a.download = "english-req-graph.json"; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
el("catalog-search").addEventListener("input", renderCatalog);
(async () => {
  try {
    const result = await request("/api/catalog"); catalog = result.requirements; fixture = result.sample;
    openaiKeyConfigured = result.openaiKeyConfigured;
    el("grammar-description").textContent = result.grammarDescription;
    el("source").value = fixture.source;
    options("query-relation", catalog.map(item => [item.name, item.name]));
    queryShape(); renderCatalog();
  } catch (error) { status(`Cannot load catalog: ${error.message}`, true); }
})();
