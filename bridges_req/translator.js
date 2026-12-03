"use strict";
const el = id => document.getElementById(id);
let accepted = null, acceptedSource = "", acceptedSources = "", selected = 0, controller = null, generation = 0, timer = null, acceptedCheck = true;
let executionController = null, executionGeneration = 0, lastExecution = null, catalog = null;
const requirementText = () => el("edit-requirements").checked ? el("requirement-source").value : accepted?.text || "";
function sourceFiles() {
  const sources = JSON.parse(el("sources").value);
  if (!sources || typeof sources !== "object" || Array.isArray(sources)
      || Object.values(sources).some(value => typeof value !== "string"))
    throw new Error("Additional sources must be a filename-to-source JSON object.");
  return sources;
}
function runSnapshot() {
  return JSON.stringify({source: el("source").value, sources: el("sources").value, text: requirementText()});
}
function invalidateExecution() {
  executionController?.abort(); executionGeneration++;
  if (lastExecution !== null)
    el("execution-status").textContent = "The source or requirement text changed. Showing the previous run—not the current program.";
}
function status(state, message) { el("status").dataset.state = state; el("status").textContent = message; }
function provenance() {
  el("provenance").textContent = !accepted ? "Generated descriptions are requirements—not proof evidence."
    : el("source").value === acceptedSource && el("sources").value === acceptedSources && el("check").checked === acceptedCheck
      ? "The description matches the current source. " + accepted.validation
      : "Showing the previous accepted description, NOT the current source/options.";
}
function select(id, sourceFocus = true) {
  selected = id;
  const node = accepted.graph.nodes.find(node => node.id === id);
  if (!node) throw new Error("Missing translated graph node");
  el("inspector-title").textContent = `n${id} / ${node.kind}`;
  el("details").textContent = JSON.stringify(node, null, 2);
  if (catalog && node.predicate) {
    const index = catalog.programs.findIndex(program => program.name === node.predicate);
    if (index >= 0) { el("program-picker").value = `programs:${index}`; catalogSelection(); }
  }
  for (const button of el("output").querySelectorAll("[data-node]"))
    button.setAttribute("aria-pressed", String(Number(button.dataset.node) === id));
  if (sourceFocus && node.source && (!node.source.file || node.source.file === "main.nod") && el("source").value === acceptedSource) {
    el("source").focus({preventScroll: true});
    const characters = Array.from(acceptedSource);
    el("source").setSelectionRange(characters.slice(0, node.source.start).join("").length,
      characters.slice(0, node.source.end).join("").length);
  }
  draw();
}
function draw() {
  if (!accepted) return;
  const byId = new Map(accepted.graph.nodes.map(node => [node.id, node]));
  const focus = byId.get(selected), visible = new Set([0, selected, ...(focus?.outputs || [])]);
  // Show incoming constraints as well when a symbol is selected.
  if (focus?.kind === "Symbol")
    for (const node of accepted.graph.nodes)
      if (node.kind === "Requirement" && node.outputs.includes(selected)) {
        visible.add(node.id);
        for (const target of node.outputs) visible.add(target);
      }
  const nodes = el("show-all").checked ? accepted.graph.nodes : accepted.graph.nodes.filter(node => visible.has(node.id));
  drawNodGraph(el("graph"), nodes, {
    label: node => node.label, final: accepted.graph.final, selected, onSelect: id => select(id),
  });
}
function render() {
  const fragment = document.createDocumentFragment();
  for (const row of accepted.rows) {
    const button = document.createElement("button"), number = document.createElement("span"), code = document.createElement("code");
    button.type = "button"; button.className = "generated-line" + (row.text.startsWith("node ") ? " declaration" : "");
    button.dataset.node = row.node; button.setAttribute("aria-pressed", "false");
    button.title = row.source ? `Nod ${row.source.kind} at ${row.source.line}:${row.source.column}` : "Language primitive";
    number.className = "line-number"; number.textContent = row.line; number.setAttribute("aria-hidden", "true");
    code.textContent = row.text; button.append(number, code);
    button.addEventListener("click", () => select(row.node)); fragment.append(button);
  }
  el("output").replaceChildren(fragment);
  el("output").scrollLeft = 0; el("output").scrollTop = 0;
  el("schemas").replaceChildren();
  for (const [name, schema] of Object.entries(accepted.schemas).sort(([a], [b]) => a.localeCompare(b))) {
    const row = document.createElement("tr");
    for (const text of [name, schema.meaning, schema.implies.join("; ") || "No additional implied classification"]) {
      const cell = document.createElement("td"); cell.textContent = text; row.append(cell);
    }
    el("schemas").append(row);
  }
  const facts = accepted.graph.nodes.filter(node => node.kind === "Requirement").length;
  el("metrics").textContent = `${accepted.sourceNodes} Nod description nodes / ${accepted.rows.length - facts} declared Bridges symbols / ${facts} requirements / ${accepted.graph.nodes.length} Node graph entries`
    + (accepted.externalSymbols.length ? ` / ${accepted.externalSymbols.length} explicit name-resolution references` : "");
  el("copy").disabled = false; el("download").disabled = false;
  for (const id of ["run-requirements", "validate-requirements", "compare", "edit-requirements"]) el(id).disabled = false;
  el("requirement-source").value = accepted.text;
  el("edit-requirements").checked = false;
  el("requirement-source").hidden = true; el("output").hidden = false;
  const first = accepted.rows.find(row => row.text.startsWith("Req_ClassField")) || accepted.rows[0];
  select(first?.node || accepted.graph.final, false); provenance();
}
async function build() {
  clearTimeout(timer); controller?.abort(); controller = new AbortController();
  const own = ++generation, source = el("source").value, filesText = el("sources").value, check = el("check").checked;
  status("pending", check ? "Parse → check specifications → lower explicit relations..." : "Parse → lower descriptions (semantic checking disabled)...");
  provenance();
  try {
    const response = await fetch("/api/translate", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({source, sources: sourceFiles(), check}), signal: controller.signal,
    });
    const result = await response.json();
    if (own !== generation || source !== el("source").value || filesText !== el("sources").value || check !== el("check").checked) return;
    if (!response.ok || !result.ok) {
      const error = result.error;
      status("error", `${error.stage || "request"}${error.line ? ` at ${error.line}:${error.column}` : ""}: ${error.message}\nPrevious accepted output is retained.`);
      provenance(); return;
    }
    invalidateExecution();
    accepted = result; acceptedSource = source; acceptedSources = filesText; acceptedCheck = check;
    render(); status("success", result.validation);
  } catch (error) {
    if (error.name === "AbortError" || own !== generation) return;
    status("error", `Cannot translate: ${error.message}. Check that the local Bridges server is running.`); provenance();
  }
}
function changed() {
  invalidateExecution();
  clearTimeout(timer); controller?.abort(); generation++; provenance();
  status("pending", el("auto").checked ? "Source changed; waiting to translate..." : "Source changed. Click Translate.");
  if (el("auto").checked) timer = setTimeout(build, 500);
}
el("source").addEventListener("input", changed); el("check").addEventListener("change", changed);
el("sources").addEventListener("input", changed);
el("source").addEventListener("keydown", event => { if ((event.ctrlKey || event.metaKey) && event.key === "Enter") { event.preventDefault(); build(); } });
el("translate").addEventListener("click", build);
el("auto").addEventListener("change", () => { clearTimeout(timer); if (el("auto").checked) build(); });
el("show-all").addEventListener("change", draw);
el("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(requirementText()); el("copy-status").textContent = "Copied the current Bridges description.";
  } catch (error) {
    el("copy-status").textContent = `Clipboard unavailable: ${error.message}. Use the copy dialog.`;
    el("copy-text").value = requirementText(); el("copy-dialog").showModal(); el("copy-text").select();
  }
});
el("close-copy").addEventListener("click", () => el("copy-dialog").close());
el("download").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([requirementText()], {type: "text/plain"})), link = document.createElement("a");
  link.href = url; link.download = "description.bridge"; document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
async function example(path, json = false) {
  try {
    const response = await fetch(path);
    if (!response.ok) throw new Error(`Example request failed (${response.status})`);
    const data = json ? await response.json() : {source: await response.text(), sources: {}};
    el("source").value = data.source; el("sources").value = JSON.stringify(data.sources, null, 2); await build();
  } catch (error) { status("error", `Cannot load example: ${error.message}`); }
}
for (const button of document.querySelectorAll("[data-example]"))
  button.addEventListener("click", () => example(button.dataset.example, button.dataset.json === "true"));

el("edit-requirements").addEventListener("change", () => {
  el("requirement-source").hidden = !el("edit-requirements").checked;
  el("output").hidden = el("edit-requirements").checked;
  invalidateExecution();
});
el("requirement-source").addEventListener("input", invalidateExecution);

function showRun(result) {
  if (!result || typeof result !== "object") return JSON.stringify(result, null, 2);
  const omitted = new Set(["ruleTrace", "ruleStats", "ruleResults", "proofGraph", "sourceGraph", "packageGraphs", "fileGraphs", "nodes", "graph"]);
  return JSON.stringify(Object.fromEntries(Object.entries(result).filter(([key]) => !omitted.has(key))), null, 2);
}
async function execute(compare = false, checkOnly = false) {
  if (!accepted) return;
  if (compare && el("edit-requirements").checked && requirementText() !== accepted.text) {
    el("execution-status").dataset.state = "error";
    el("execution-status").textContent = "Comparison translates the original Nod source. Run your edited Req text separately, or translate again before comparing.";
    return;
  }
  executionController?.abort(); executionController = new AbortController();
  const own = ++executionGeneration, snapshot = runSnapshot();
  el("execution-state").textContent = "Running";
  el("execution-status").dataset.state = "pending";
  el("execution-status").textContent = compare
    ? "Run translated requirements independently, then run original Nod as an explicit reference."
    : checkOnly ? "Check the requirement graph without executing its statements." : "Check and execute the Req description; no Nod source is sent to this execution endpoint.";
  try {
    const payload = compare ? {source: el("source").value, sources: sourceFiles()}
      : {text: requirementText(), check_only: checkOnly};
    const response = await fetch(compare ? "/api/compare" : "/api/run-requirements", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload), signal: executionController.signal,
    });
    const result = await response.json();
    if (own !== executionGeneration || snapshot !== runSnapshot()) return;
    if (!response.ok || result.ok === false) {
      const error = result.error;
      throw new Error(error ? `${error.stage || "request"}: ${error.message}` : `Request failed (${response.status})`);
    }
    lastExecution = snapshot;
    const requirementRun = compare ? result.requirementRun : result;
    el("req-result").textContent = showRun(requirementRun);
    el("nod-result").textContent = compare ? showRun(result.originalRun) : "Not run. Only explicit comparison invokes the original Nod program.";
    el("rule-trace").textContent = JSON.stringify({
      ruleTrace: requirementRun?.ruleTrace,
      ruleStats: requirementRun?.ruleStats,
      ruleResults: requirementRun?.ruleResults,
      support: requirementRun?.support || result.support,
    }, null, 2);
    el("execution-state").textContent = checkOnly ? "Checked" : "Completed";
    el("execution-status").dataset.state = "success";
    el("execution-status").textContent = compare ? "Both requested paths completed. Inspect their results and differences below."
      : checkOnly ? "Requirement validation completed without executing statements. This does not certify full Nod equivalence."
      : "Requirement execution completed for this supported program. The visible result belongs to this Req text; the engine is not yet a full implementation of Nod.";
    if (compare && requirementRun?.ok === false) {
      el("execution-state").textContent = "Req program rejected";
      el("execution-status").dataset.state = "error";
      el("execution-status").textContent = `${requirementRun.error?.stage || "error"}: ${requirementRun.error?.message || "Requirement execution failed"}\nComparison is shown below; unsupported features are not equivalent execution.`;
    } else if (compare && result.originalRun?.ok === false) {
      el("execution-state").textContent = "Reference rejected";
      el("execution-status").dataset.state = "error";
      el("execution-status").textContent = "The Req program ran, but original Nod rejected the input. This is a mismatch, not successful equivalence.";
    }
    el("equivalence").dataset.state = compare ? result.equivalent === true ? "success" : "error" : "";
    el("equivalence").textContent = compare
      ? (result.equivalent === true
        ? requirementRun?.ok === false ? "Both paths rejected this program in matching failure categories. This is not a successful execution."
          : "Equivalent for this supplied program and measured outputs—not a full-language equivalence claim."
        : "Not equivalent for this program.")
        + "\n" + JSON.stringify(result.differences, null, 2)
      : "No cross-implementation equivalence claim: use Compare with Nod to test this program against the reference.";
  } catch (error) {
    if (error.name === "AbortError" || own !== executionGeneration) return;
    el("execution-state").textContent = "Rejected / failed";
    el("execution-status").dataset.state = "error";
    el("execution-status").textContent = `${error.message}\nPrevious successful run results are retained. Rejection is not an equivalence success.`;
  }
}
el("run-requirements").addEventListener("click", () => execute());
el("validate-requirements").addEventListener("click", () => execute(false, true));
el("compare").addEventListener("click", () => execute(true));

function catalogSelection() {
  const [kind, index] = el("program-picker").value.split(":");
  const program = catalog?.[kind]?.[Number(index)];
  if (!program) return;
  el("program-name").textContent = program.name;
  el("program-metrics").textContent = `${program.file} / ${program.implementationLines} implementation lines in the complete grouped file`
    + ` / ${program.declarationLines} declaration lines / ${program.physicalLines} physical lines`
    + (program.supported === false ? " / NOT IMPLEMENTED: rejection handler only" : "");
  el("program-source").textContent = program.source;
  el("program-dependencies").replaceChildren();
  for (const [label, values] of [["Concepts", program.concepts], ["Rule dependencies", program.dependsOn],
    ["Shared services", program.sharedServices], ["Grouped rules", program.groupedWith],
    ["Imported files", program.fileDependencies], ["Other imports", program.externalModuleDependencies],
    ["Counting method", program.counting], ["Source accounting", program.sourceAccounting],
    ...(program.supported === undefined ? [] : [["Hooks",
      `validation: ${program.validation}; execution: ${program.execution}; type interpretation: ${program.typeInterpretation}`]])]) {
    const term = document.createElement("dt"), description = document.createElement("dd");
    term.textContent = label;
    description.textContent = Array.isArray(values) ? values.join(", ") || "None declared" : JSON.stringify(values ?? "Not declared");
    el("program-dependencies").append(term, description);
  }
  el("program-closure").textContent = `Tracked transitive import closure: ${program.dependencyClosureFiles?.length ?? "unknown"} distinct files, `
    + `${program.dependencyClosureImplementationLines ?? "unknown"} implementation lines. `
    + "Shared files are counted once in that closure. Other imports are listed separately. "
    + "Source shown is the complete implementation file, not just a tiny predicate wrapper; these counts do not prove semantic independence.";
}
async function loadPrograms() {
  el("programs-status").textContent = "Loading registered rule and shared-service implementations...";
  try {
    const response = await fetch("/api/programs");
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error?.message || `Request failed (${response.status})`);
    if (!Array.isArray(result.programs) || !Array.isArray(result.sharedServices))
      throw new Error("Implementation catalog has an invalid shape.");
    catalog = result;
    const selected = el("program-picker").value;
    el("program-picker").replaceChildren();
    for (const [kind, title] of [["programs", "Req programs"], ["sharedServices", "Shared services"]]) {
      const group = document.createElement("optgroup"); group.label = title;
      for (const [index, program] of result[kind].entries()) {
        const option = document.createElement("option"); option.value = `${kind}:${index}`;
        option.textContent = `${program.name}${program.supported === false ? " [not implemented]" : ""} (${program.implementationLines} lines)`; group.append(option);
      }
      el("program-picker").append(group);
    }
    el("program-picker").value = selected;
    if (!el("program-picker").value) el("program-picker").selectedIndex = 0;
    const implemented = result.programs.filter(program => program.supported !== false).length;
    el("programs-status").dataset.state = "success";
    el("programs-status").textContent = `${implemented} implemented rule handlers / ${result.programs.length} registered predicates. `
      + `${result.metrics.uniqueProgramFiles} distinct grouped rule files: ${result.metrics.uniqueProgramImplementationLines} implementation lines. `
      + `${result.sharedServices.length} shared-service files: ${result.metrics.sharedServiceImplementationLines} lines (listed separately, not hidden).`;
    el("engine-coverage").replaceChildren();
    const heading = document.createElement("strong"); heading.textContent = "Runnable foundation only — NOT full Nod equivalence.";
    el("engine-coverage").append(heading);
    for (const [label, values] of [["Implemented and tested", result.support.supported], ["Explicitly unsupported", result.support.unsupported]]) {
      const title = document.createElement("p"), list = document.createElement("ul");
      title.textContent = label;
      for (const item of values) { const row = document.createElement("li"); row.textContent = item; list.append(row); }
      el("engine-coverage").append(title, list);
    }
    catalogSelection();
  } catch (error) {
    el("programs-status").dataset.state = "error";
    el("programs-status").textContent = `Cannot load implementations: ${error.message}`;
  }
}
el("program-picker").addEventListener("change", catalogSelection);
el("reload-programs").addEventListener("click", loadPrograms);
loadPrograms();
example("/execution.nod");
