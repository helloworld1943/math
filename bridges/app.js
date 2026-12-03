"use strict";
const el = id => document.getElementById(id);
let components = [], graph = [], selected = null, generation = 0, controller = null;
const examples = {
  arithmetic: "let x = 7\nlet y = (x + 3) * 2\nprint y\nprint -7 // 3",
  nominal: "type Token\nfn identity(x:Token) -> Token = x\n# A type and a checked body, but no Token value is constructed.",
  reject: "type Token\nfn identity(x:Token) -> Token = x\nprint identity(3)",
  sharing: "let x = 10\nlet z = x + x\nprint z\n# Select the + node: two logical arguments, one physical target.",
};
function status(state, message) {
  el("status").dataset.state = state;
  el("status").textContent = message;
}
async function request(path, payload, signal) {
  const response = await fetch(path, payload === undefined ? {signal} : {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload), signal,
  });
  const result = await response.json();
  if (!response.ok || result.ok !== true) throw new Error(result.error || `Request failed (${response.status})`);
  return result;
}
function showCode(id, scroll = false) {
  const item = components.find(component => component.id === id);
  if (!item) return;
  el("component").value = id;
  el("code-role").textContent = item.role;
  el("code-file").textContent = `bridges/${item.file} / complete source file, not just a handler`;
  el("code").textContent = item.source;
  if (scroll) el("implementation").scrollIntoView({behavior: "smooth", block: "start"});
}
function svgElement(tag, attributes = {}, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
function selectNode(id) {
  const node = graph.find(item => item.id === id);
  if (!node) return;
  selected = node;
  el("node-details").textContent = JSON.stringify(node, null, 2);
  el("node-code").disabled = false;
  for (const button of el("nodes").querySelectorAll("[data-id]"))
    button.setAttribute("aria-pressed", String(Number(button.dataset.id) === id));
  const dependencies = [...new Set(node.arguments)];
  const incoming = graph.filter(item => item.arguments.includes(id));
  const displayed = dependencies.length ? dependencies : [0];
  const height = Math.max(140, displayed.length * 52 + 20);
  const svg = svgElement("svg", {viewBox: `0 0 620 ${height}`, role: "img",
    "aria-label": `Node ${id} with ${dependencies.length} distinct dependencies`});
  const defs = svgElement("defs"), marker = svgElement("marker",
    {id: "arrow", markerWidth: 7, markerHeight: 7, refX: 6, refY: 3, orient: "auto"});
  marker.append(svgElement("path", {d: "M0,0 L0,6 L6,3 z", fill: "#8c9f8b"}));
  defs.append(marker); svg.append(defs);
  const y = height / 2;
  displayed.forEach((target, index) => {
    const dependency = graph.find(item => item.id === target);
    const dy = (index + 0.5) * height / displayed.length;
    svg.append(svgElement("line", {x1: 230, y1: y, x2: 370, y2: dy, "marker-end": "url(#arrow)"}));
    svg.append(svgElement("rect", {x: 375, y: dy - 17, width: 225, height: 34, rx: 5}));
    svg.append(svgElement("text", {x: 387, y: dy + 4},
      dependency ? `n${target} / ${dependency.system}:${dependency.kind}` : "n0 / foundation root"));
  });
  svg.append(svgElement("rect", {x: 10, y: y - 22, width: 220, height: 44, rx: 5}));
  svg.append(svgElement("text", {x: 22, y: y + 4}, `n${id} / ${node.system}:${node.kind}`));
  const note = document.createElement("p"); note.className = "hint";
  note.textContent = `${node.arguments.length} logical arguments / ${node.physicalTargets.length} physical links. `
    + `Used by: ${incoming.map(item => `n${item.id}`).join(", ") || "no later descriptions"}.`;
  el("graph").replaceChildren(svg, note);
}
function renderGraph(nodes) {
  graph = nodes; selected = null;
  el("graph-count").textContent = `${nodes.length} description nodes + root`;
  el("nodes").replaceChildren();
  for (const owner of ["number", "type", "function", "bridge"]) {
    const group = document.createElement("div"); group.className = "node-group";
    const heading = document.createElement("h3");
    const items = nodes.filter(node => node.system === owner);
    heading.textContent = `${owner} / ${items.length}`;
    const list = document.createElement("div"); list.className = "node-list";
    for (const node of items) {
      const button = document.createElement("button");
      button.dataset.id = node.id; button.dataset.owner = owner;
      button.textContent = `n${node.id} ${node.kind}${node.text ? ` / ${node.text}` : ""}`;
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => selectNode(node.id)); list.append(button);
    }
    group.append(heading, list); el("nodes").append(group);
  }
  if (nodes.length) selectNode(nodes[nodes.length - 1].id);
}
function renderTrace(trace) {
  for (const [prefix, target] of [["number/type:", "number"], ["function/type:", "type"],
    ["function/number:", "function"]]) {
    const list = el(`trace-${target}`); list.replaceChildren();
    const entries = trace.filter(line => line.startsWith(prefix));
    for (const line of entries.length ? entries : ["No events for this bridge in this program."]) {
      const row = document.createElement("li"); row.textContent = line; list.append(row);
    }
  }
}
function invalidate() {
  controller?.abort(); generation++;
  el("run-state").textContent = "Edited";
  status("stale", "Source changed. Any visible results and graph belong to the previous run.");
}
async function execute() {
  controller?.abort(); controller = new AbortController();
  const own = ++generation, source = el("source").value;
  status("pending", "Checking the composed program, then evaluating through the explicit bridge...");
  el("run-state").textContent = "Running";
  try {
    const result = await request("/api/run", {source}, controller.signal);
    if (own !== generation || source !== el("source").value) return;
    el("output").textContent = result.output.length ? result.output.join("\n") : "(No printed output)";
    el("variables").textContent = JSON.stringify(result.variables, null, 2);
    renderTrace(result.trace); renderGraph(result.nodes);
    el("run-state").textContent = "Completed";
    status("success", "Checked and executed. The trace and graph below belong to this source.");
  } catch (error) {
    if (error.name === "AbortError" || own !== generation) return;
    el("run-state").textContent = "Rejected / failed";
    status("error", `${error.message}. No result is accepted for this source; any earlier results below are retained and are NOT current.`);
  }
}
for (const button of document.querySelectorAll("[data-demo]")) {
  button.addEventListener("click", async () => {
    const target = el(`demo-${button.dataset.demo}`); button.disabled = true;
    target.textContent = "Running the subsystem directly...";
    try {
      const result = await request("/api/demo", {system: button.dataset.demo});
      target.textContent = `${JSON.stringify(result.result)}\n${result.explanation}\n${result.boundary}`;
    } catch (error) { target.textContent = `Failed: ${error.message}`; }
    finally { button.disabled = false; }
  });
}
for (const button of document.querySelectorAll("[data-code]"))
  button.addEventListener("click", () => showCode(button.dataset.code, true));
for (const button of document.querySelectorAll("[data-example]")) {
  button.disabled = true;
  button.addEventListener("click", () => {
    el("source").value = examples[button.dataset.example];
    invalidate(); execute();
  });
}
el("source").addEventListener("input", invalidate);
el("source").addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") { event.preventDefault(); execute(); }
});
el("run").addEventListener("click", execute);
el("component").addEventListener("change", () => showCode(el("component").value));
el("node-code").addEventListener("click", () => { if (selected) showCode(selected.system, true); });
async function start() {
  try {
    const result = await request("/api/components"); components = result.components;
    examples.combined = result.example;
    for (const item of components) {
      const option = document.createElement("option"); option.value = item.id; option.textContent = item.name;
      el("component").append(option);
    }
    el("component").disabled = false; showCode("bridge");
    el("source").value = result.example; el("source").disabled = false; el("run").disabled = false;
    for (const button of document.querySelectorAll("[data-example]")) button.disabled = false;
    await execute();
  } catch (error) {
    status("error", `Cannot initialize demonstration: ${error.message}. Reload to retry.`);
  }
}
start();
