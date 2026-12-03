"use strict";
const el = id => document.getElementById(id);
let catalog = [], shared = [], report = null, generation = 0, controller = null;
function status(state, message) { el("status").dataset.state = state; el("status").textContent = message; }
async function request(path, payload, signal) {
  const response = await fetch(path, payload === undefined ? {signal} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload), signal,
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error(result.error || `Request failed (${response.status})`);
  return result;
}
function selectRule(name, instance = null) {
  const rule = catalog.find(item => item.name === name);
  if (!rule) return;
  el("rule-name").textContent = rule.name; el("rule-meaning").textContent = rule.meaning;
  el("rule-layer").textContent = rule.layer; el("rule-file").textContent = `${rule.file}:${rule.line} / this rule only`;
  el("rule-code").textContent = rule.source;
  el("contract").replaceChildren();
  for (const [label, key] of [["Inputs", "inputs"], ["Assumptions", "assumptions"],
    ["Conclusion", "conclusion"], ["Primitive work / trusted policy", "primitive"]]) {
    const term = document.createElement("dt"), value = document.createElement("dd");
    term.textContent = label; value.textContent = rule[key]; el("contract").append(term, value);
  }
  el("instance").textContent = instance ? JSON.stringify(instance, null, 2)
    : "Rule definition only. Select an obligation to inspect a particular judgment.";
}
function focusObligation(id) {
  const item = report.obligations[id];
  selectRule(item.rule, item);
  const target = document.getElementById(`obligation-${id}`);
  if (!target) return;
  let parent = target.parentElement;
  while (parent && parent !== el("tree")) {
    if (parent.tagName === "DETAILS") parent.open = true;
    parent = parent.parentElement;
  }
  target.open = true; target.scrollIntoView({block: "nearest", behavior: "smooth"});
}
function renderTree() {
  const visited = new Set(), fragment = document.createDocumentFragment();
  function build(id, depth) {
    const item = report.obligations[id];
    if (visited.has(id)) {
      const link = document.createElement("button"); link.className = "shared-link";
      link.textContent = `Shared #${id} / ${item.rule} / ${item.status}`;
      link.addEventListener("click", () => focusObligation(id)); return link;
    }
    visited.add(id);
    const details = document.createElement("details"); details.className = "obligation";
    details.id = `obligation-${id}`; details.dataset.status = item.status; details.open = depth < 1;
    const summary = document.createElement("summary");
    const button = document.createElement("button"); button.className = "rule-link";
    button.textContent = `#${id} ${item.rule}`;
    button.addEventListener("click", event => { event.preventDefault(); selectRule(item.rule, item); });
    const badge = document.createElement("span"); badge.className = `state ${item.status}`; badge.textContent = item.status;
    summary.append(button, badge);
    const args = document.createElement("p"); args.className = "hint";
    args.textContent = `Inputs: ${JSON.stringify(item.arguments)}`;
    const outcome = document.createElement("p"); outcome.className = "hint";
    outcome.textContent = `${item.message}${item.status === "satisfied" ? ` Conclusion: ${JSON.stringify(item.result)}` : ""}`;
    details.append(summary, args, outcome);
    if (!item.premises.length) {
      const leaf = document.createElement("p"); leaf.className = "hint";
      leaf.textContent = "Primitive leaf: inspect its declared work and code. No hidden child checks.";
      details.append(leaf);
    }
    for (const child of item.premises) details.append(build(child, depth + 1));
    return details;
  }
  for (const root of report.roots) {
    const label = document.createElement("p"); label.className = "root-label"; label.textContent = root.label;
    fragment.append(label, build(root.id, 0));
  }
  el("tree").replaceChildren(fragment);
  if (!report.roots.length) el("tree").textContent = "No expression or function obligations in this source.";
  const edges = report.obligations.reduce((sum, item) => sum + item.premises.length, 0);
  el("counts").textContent = `${report.obligations.length} unique judgments / ${edges} premise uses`;
  const selected = report.obligations.find(item => item.rule === "Req_ValidCall") || report.obligations[0];
  if (selected) selectRule(selected.rule, selected);
  else selectRule("Req_ValidCall");
}
function invalidate() {
  controller?.abort(); generation++;
  el("state").textContent = "Edited";
  status("stale", "Source changed. Any displayed judgments, results and explanations belong to the previous source.");
}
async function analyze(checkOnly = false) {
  controller?.abort(); controller = new AbortController();
  const own = ++generation, source = el("source").value;
  el("state").textContent = "Checking"; status("pending", "Building and checking the actual obligation DAG...");
  try {
    const result = await request("/api/analyze", {source, check_only: checkOnly}, controller.signal);
    if (own !== generation || source !== el("source").value) return;
    report = result;
    el("acceptance").textContent = result.accepted ? "Accepted: every root obligation is satisfied."
      : "Rejected: at least one root is violated or blocked.";
    el("execution").textContent = JSON.stringify(result.execution, null, 2);
    el("output").textContent = result.execution.status === "completed"
      ? result.output.length ? result.output.map(value => String(value)).join("\n") : "(No printed output)"
      : "(No accepted runtime output)";
    el("variables").textContent = JSON.stringify(result.variables, null, 2);
    el("runtime").textContent = `${result.runtimeSteps} visits\n${result.runtimeEvents.join("\n")}`;
    el("descriptions").textContent = JSON.stringify(result.descriptions, null, 2);
    renderTree();
    const failed = !result.accepted || result.execution.status === "failed";
    el("state").textContent = !result.accepted ? "Static rejection" : result.execution.status === "failed"
      ? "Runtime failure" : checkOnly ? "Checked only" : "Completed";
    status(failed ? "error" : "success", !result.accepted
      ? "Static obligations failed. No runtime execution occurred. Expand the failed paths below."
      : result.execution.status === "failed"
        ? `Static checks passed, but execution failed: ${result.execution.error}`
        : checkOnly ? "Static checks passed. Runtime was deliberately not invoked."
          : "Static checks passed; the separate runtime completed. These are distinct results.");
  } catch (error) {
    if (error.name === "AbortError" || own !== generation) return;
    el("state").textContent = "Input / resource error";
    status("error", `${error.message}. Any earlier explanation remains visible but is NOT current.`);
  }
}
function showShared() {
  const item = shared.find(entry => entry.id === el("shared").value);
  if (!item) return;
  el("shared-role").textContent = `${item.file} / ${item.role}`;
  el("shared-code").textContent = item.source;
}
el("source").addEventListener("input", invalidate);
el("source").addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") { event.preventDefault(); analyze(); }
});
el("run").addEventListener("click", () => analyze());
el("check").addEventListener("click", () => analyze(true));
el("shared").addEventListener("change", showShared);
el("expand").addEventListener("click", () => {
  for (const node of el("tree").querySelectorAll("details")) node.open = true;
});
el("collapse").addEventListener("click", () => {
  for (const node of el("tree").querySelectorAll("details")) node.open = false;
});
el("failures").addEventListener("click", () => {
  for (const node of el("tree").querySelectorAll("details"))
    node.open = node.dataset.status !== "satisfied";
});
async function start() {
  try {
    const result = await request("/api/catalog"); catalog = result.rules; shared = result.shared;
    for (const example of result.examples) {
      const button = document.createElement("button"); button.textContent = example.name; button.dataset.example = example.id;
      button.addEventListener("click", () => { el("source").value = example.source; invalidate(); analyze(); });
      el("examples").append(button);
    }
    const groups = [...new Set(catalog.map(item => item.layer))].sort();
    for (const layer of groups) {
      const section = document.createElement("div"); section.className = "layer";
      const heading = document.createElement("h3"); heading.textContent = layer; section.append(heading);
      for (const item of catalog.filter(rule => rule.layer === layer)) {
        const button = document.createElement("button"); button.textContent = item.name;
        button.addEventListener("click", () => {
          selectRule(item.name); el("rule-name").scrollIntoView({behavior: "smooth", block: "start"});
        });
        section.append(button);
      }
      el("layers").append(section);
    }
    for (const item of shared) {
      const option = document.createElement("option"); option.value = item.id; option.textContent = item.file; el("shared").append(option);
    }
    el("shared").disabled = false; showShared();
    el("source").value = result.examples[0].source; el("source").disabled = false;
    el("run").disabled = false; el("check").disabled = false; await analyze();
  } catch (error) { status("error", `Cannot initialize the playground: ${error.message}. Reload to retry.`); }
}
start();
