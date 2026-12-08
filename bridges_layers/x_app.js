"use strict";
const el = id => document.getElementById(id);
let catalog = [], shared = [], translation = null, acceptedNod = "";
let analysis = null, checkedText = "", selectedRow = null, generation = 0, controller = null;
let referenceSnapshot = "";
let standaloneExample = "";
let runtimePrograms = [];
const graphViewer = new FrozenGraphViewer({
  svg: el("grammar-graph"), status: el("grammar-graph-status"),
  details: el("grammar-node-details"), count: el("grammar-graph-count"),
  onSelect: node => {
    if (node.predicate || node.isContext) selectRule(node.predicate || "Req_Context");
    for (const button of el("x-lines").querySelectorAll("button"))
      button.setAttribute("aria-pressed", String(Number(button.dataset.line) === node.line
        && (node.kind === "requirement" || node.isContext)));
  },
});
function clearGrammarGraph(message) {
  graphViewer.clear(message); el("graph-download").disabled = true;
}
function rtProgram(program) {
  const section = document.createElement("section");
  const heading = document.createElement("h4"); heading.textContent = program.name;
  const meaning = document.createElement("p"); meaning.className = "hint";
  meaning.textContent = `${program.meaning} Prerequisites: ${program.prerequisites} Reexecuted when reached; never memoized.`;
  const location = document.createElement("p"); location.className = "muted";
  location.textContent = `${program.file}:${program.line} / ${program.physicalLines} physical lines / actual registered code`;
  const source = document.createElement("pre"); source.tabIndex = 0; source.textContent = program.source;
  const calls = document.createElement("div"); calls.className = "rt-subcalls";
  for (const name of program.calls) {
    const button = document.createElement("button"); button.textContent = name;
    button.addEventListener("click", () => showRuntimeProgram(name, true)); calls.append(button);
  }
  section.append(heading, meaning, location, source, calls);
  return section;
}
function showRuntimeProgram(name, scroll = false) {
  const program = runtimePrograms.find(item => item.name === name);
  if (!program) return;
  el("rt-picker").value = name;
  el("rt-helper").replaceChildren(rtProgram(program));
  if (scroll) el("rt-helper").scrollIntoView({block: "nearest", behavior: "smooth"});
}
function renderRuntimeTrace(subject = null) {
  const events = analysis?.runtimeTrace || [];
  el("rt-count").textContent = `${events.length} recorded RT calls`
    + (analysis?.runtimeTraceOmitted ? ` / ${analysis.runtimeTraceOmitted} omitted: trace INCOMPLETE` : " / no omitted calls");
  el("rt-trace").replaceChildren();
  function branch(id, depth) {
    const event = events[id], details = document.createElement("details");
    details.className = "call";
    const summary = document.createElement("summary"), button = document.createElement("button");
    button.className = "rule-link";
    button.textContent = `#${id} ${event.rule}${event.node ? ` (${event.node})` : ""} / ${event.status}`;
    button.addEventListener("click", e => { e.preventDefault(); showRuntimeProgram(event.rule, true); });
    summary.append(button); details.append(summary);
    let built = false;
    const populate = () => {
      if (built) return;
      built = true;
      const info = document.createElement("pre"); info.textContent = JSON.stringify({
        inputs: event.inputs, options: event.options, result: event.result, error: event.error,
        outputCountBefore: event.outputCountBefore, outputCountAfter: event.outputCountAfter,
      }, null, 2);
      details.append(info);
      for (const child of event.children) details.append(branch(child, depth + 1));
    };
    details.addEventListener("toggle", () => { if (details.open) populate(); });
    if (depth < 1) { populate(); details.open = true; }
    return details;
  }
  const matching = events.filter(event => !subject ? event.parent === null : event.node === subject);
  const ids = new Set(matching.map(event => event.id));
  for (const event of matching.filter(event => !ids.has(event.parent)))
    el("rt-trace").append(branch(event.id, 0));
  if (!matching.length)
    el("rt-trace").textContent = events.length ? "No runtime call reached this node in this run. Unchosen branches and checking-only metadata do not execute."
      : "Runtime was not invoked. Use Check & execute X; check-only/formal/rejected programs have no RT calls.";
}
const xText = () => el("edit-x").checked ? el("x-source").value : translation?.text || "";
function status(state, message) { el("status").dataset.state = state; el("status").textContent = message; }
async function request(path, payload, signal) {
  const response = await fetch(path, payload === undefined ? {signal} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload), signal,
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error(result.error || `Request failed (${response.status})`);
  return result;
}
function setMode(standalone) {
  document.body.dataset.mode = standalone ? "x" : "translator";
  el("translator-mode").hidden = !standalone;
  el("translator-intro").hidden = standalone; el("direct-intro").hidden = !standalone;
  el("x-title").textContent = standalone || translation?.standalone ? "Language X program" : "2. Translated Language X";
  const url = new URL(location.href);
  if (standalone) url.searchParams.set("mode", "x"); else url.searchParams.delete("mode");
  history.replaceState(null, "", url);
  document.title = standalone ? "Bridges Layers / Direct X executor" : "Bridges Layers / Nod to Language X";
}
function loadStandalone(text, label) {
  if (typeof text !== "string" || text.length > 8000000)
    throw new Error("Language X input must contain at most 8 million characters.");
  invalidate("A standalone X program was loaded.");
  translation = {text, rows: [], standalone: true};
  acceptedNod = ""; analysis = null; checkedText = ""; selectedRow = null;
  el("x-source").value = text; el("edit-x").checked = true;
  el("x-source").hidden = false; el("x-lines").hidden = true;
  for (const id of ["edit-x", "grammar-x", "check-x", "run-x", "download"]) el(id).disabled = false;
  setMode(true); renderX();
  el("state").textContent = "Ready";
  el("result").textContent = "No check or execution has run for this input.";
  clearGrammarGraph();
  el("graph-boundary").textContent = "This input has not completed grammar/build. No frozen graph is accepted yet.";
  el("calls").textContent = "Check or execute X to inspect its actual rule invocations.";
  el("selected-row").textContent = "No current invocation selected";
  el("row-meaning").textContent = "Run or check this standalone X program, then click a Req line to inspect its actual checking.";
  el("instance").textContent = "No current judgment instance.";
  el("trace-warning").textContent = "";
  el("rt-trace").textContent = "This input has not executed; no current RT calls.";
  el("rt-count").textContent = "Runtime not invoked";
  el("provenance").textContent = `${label}. Standalone X is authoritative; the optional Nod editor is unrelated and is not sent to execution.`;
  status("ready", "Standalone X loaded. Use Check & execute X to run it directly, or Check X only.");
}
function invalidate(message) {
  controller?.abort(); generation++; el("state").textContent = "Edited";
  status("stale", message + " Any earlier results and invocation trees are NOT current.");
  graphViewer.stale();
  if (referenceSnapshot && referenceSnapshot !== JSON.stringify([el("nod-source").value, el("sources").value]))
    el("reference-result").textContent = "The Nod source changed. Any previous reference result is NOT current.";
}
function selectRule(method, event = null) {
  const item = catalog.find(rule => rule.method === method);
  if (!item) return;
  el("rule-picker").value = method; el("rule-name").textContent = item.name;
  el("rule-group").textContent = item.layer;
  el("large-rule").textContent = item.supported === false
    ? "NOT IMPLEMENTED: this rule explicitly returns Unsupported. It never invokes Nod."
    : item.large
    ? `Still a large X rule: ${item.physicalLines} physical lines. This independent implementation needs further decomposition.`
    : `${item.physicalLines} physical lines in this actual rule implementation. Small size alone is not a guarantee of simple dependencies.`;
  el("instance").textContent = event ? JSON.stringify(event, null, 2) : "Implementation definition; no invocation selected.";
  el("rule-file").textContent = `${item.file}:${item.line} / ${item.signature}`;
  el("rule-code").textContent = item.source; el("boundary").textContent =
    `${item.meaning || ""} Primitive work: ${item.primitive || "See implementation"}. ${item.boundary}`;
  el("rule-composition").textContent = item.composition;
  el("rt-policy").textContent = item.runtime?.explanation || "No independent runtime action.";
  el("rt-code").replaceChildren(...(item.runtime?.handlers || []).map(rtProgram));
}
function renderCalls(ids) {
  el("calls").replaceChildren();
  function branch(id, depth) {
    const item = analysis.events[id];
    const details = document.createElement("details"); details.className = "call";
    const summary = document.createElement("summary"), button = document.createElement("button");
    button.className = "rule-link"; button.textContent = `#${id} ${item.rule}`;
    button.addEventListener("click", event => { event.preventDefault(); selectRule(item.method, item); });
    const badge = document.createElement("span"); badge.className = `state ${item.status}`;
    badge.textContent = item.status === "returned" && item.result === false ? "returned false" : item.status;
    summary.append(button, badge); details.append(summary);
    let built = false;
    function populate() {
      if (built) return;
      built = true;
      const inputs = document.createElement("p"); inputs.className = "hint";
      inputs.textContent = `${item.phase} / ${item.origin ? item.origin.symbol : "shared / orchestration"} / Inputs: ${JSON.stringify(item.inputs)}`;
      const outcome = document.createElement("p"); outcome.className = "hint";
      outcome.textContent = item.status === "raised" ? `Raised: ${JSON.stringify(item.error)} (may be handled by caller)`
        : `Returned: ${JSON.stringify(item.result)}`;
      details.append(inputs, outcome);
      if (item.omittedDescendantCalls) {
        const note = document.createElement("p"); note.className = "notice";
        note.textContent = `${item.omittedDescendantCalls} descendant calls omitted by the trace display budget; this branch is incomplete.`;
        details.append(note);
      }
      for (const child of item.children) details.append(branch(child, depth + 1));
    }
    details.addEventListener("toggle", () => { if (details.open) populate(); });
    if (depth < 2) { populate(); details.open = true; }
    return details;
  }
  for (const id of ids) el("calls").append(branch(id, 0));
  if (!ids.length) el("calls").textContent = "No direct semantic invocation for this node in this run. Structural validity is not a claim that an independent semantic check ran.";
  if (ids.length) selectRule(analysis.events[ids[0]].method, analysis.events[ids[0]]);
}
function renderX() {
  const previousScroll = el("x-lines").scrollTop;
  const fragment = document.createDocumentFragment();
  const records = new Map((analysis?.records || []).map(row => [row.line, row]));
  for (const [index, line] of xText().split("\n").entries()) {
    if (!line) continue;
    const isReq = /^(?:Req_|context\s)/.test(line.trim()), row = records.get(index + 1);
    const element = document.createElement(isReq ? "button" : "span"); element.className = "x-line";
    const number = document.createElement("span"); number.className = "line-number"; number.textContent = index + 1;
    element.append(number, document.createTextNode(line));
    if (isReq) {
      element.dataset.line = index + 1; element.setAttribute("aria-pressed", "false");
      element.addEventListener("click", () => inspectLine(index + 1));
      if (row) element.dataset.subject = row.subject || "";
    }
    fragment.append(element);
  }
  el("x-lines").replaceChildren(fragment);
  el("x-lines").scrollTop = previousScroll;
}
async function performCheck(checkOnly = true, focus = null, compositionOnly = false) {
  const text = xText();
  if (!text.trim()) { status("error", "Translate or enter Language X first."); return false; }
  controller?.abort(); controller = new AbortController();
  const own = ++generation;
  el("state").textContent = "Checking X"; status("pending", focus
    ? "Checking the X program again, recording actual invocations for the selected node and its descendants..."
    : "Checking only the explicit Language X graph; no left-hand Nod source is sent...");
  try {
    const payload = {text, check_only: checkOnly};
    if (compositionOnly) payload.composition_only = true;
    if (focus) payload.focus = focus;
    const result = await request("/api/x/check", payload, controller.signal);
    if (own !== generation || text !== xText()) return false;
    analysis = result; checkedText = text;
    if (result.grammarGraph) {
      graphViewer.load(result.grammarGraph);
      el("graph-download").disabled = false;
    } else clearGrammarGraph("Grammar/build failed. No frozen result graph is available for this input.");
    el("graph-boundary").textContent = result.programGraph?.frozen
      ? `Graph frozen after grammar/build: ${result.programGraph.entityNodes} entity nodes + ${result.programGraph.reqNodes} Req fact nodes + foundation root. `
        + `Fingerprint: ${result.programGraph.fingerprint}. Semantic/RT calls and values are external state, not new program nodes.`
      : "Grammar/build did not complete. Semantic checking and runtime cannot receive an accepted frozen graph.";
    el("state").textContent = result.accepted ? result.compositionOnly ? "Composition checked"
      : result.checkOnly ? "X checked" : "X executed"
      : result.error?.stage === "unsupported" ? "Unsupported" : "Rejected / failed";
    status(result.accepted ? "success" : "error", result.accepted
      ? result.compositionOnly ? "Graph grammar passed. Semantic validity has NOT been checked; runtime was not invoked."
        : `${result.checkOnly ? "Checking completed without runtime effects" : "Checking and execution completed"} using independent Language X rules only.`
      : `${result.error.stage}: ${result.error.message}`);
    el("result").textContent = JSON.stringify({
      accepted: result.accepted, checkOnly: result.checkOnly, staticAccepted: result.staticAccepted,
      compositionOnly: result.compositionOnly, compositionAccepted: result.compositionAccepted,
      compositionReport: result.compositionReport,
      programGraph: result.programGraph,
      error: result.error, execution: result.execution, ...result.summary,
    }, null, 2);
    el("trace-warning").textContent = `${result.events.length} actual X judgments, with shared context-sensitive subchecks. `
      + (result.traceComplete ? "The dependency record is complete; selecting a row inspects this record without invoking Nod."
        : `${result.omittedCalls} calls exceed the trace budget. Select a specific Req to recheck with focused tracing; omitted calls are NOT claimed to be explained.`);
    renderX();
    renderRuntimeTrace();
    return true;
  } catch (error) {
    if (error.name === "AbortError" || own !== generation) return false;
    el("state").textContent = "Input / structural error";
    clearGrammarGraph("Input or build error. No current frozen result graph is available.");
    status("error", `${error.message}. Any earlier results and calls are NOT current.`);
    return false;
  }
}
async function inspectLine(line) {
  if (!analysis || checkedText !== xText()) {
    if (!await performCheck()) return;
  }
  const record = analysis.records.find(row => row.line === line);
  if (!record) return;
  selectedRow = line;
  const isGoal = ["Req_CheckProgram", "Req_Program"].includes(record.predicate);
  const focus = record.focus || record.subject;
  if (selectedRow !== line) return;
  el("selected-row").textContent = `X line ${line} / ${record.predicate}(${record.subject})`;
  for (const button of el("x-lines").querySelectorAll("button"))
    button.setAttribute("aria-pressed", String(Number(button.dataset.line) === line));
  const selectedButton = el("x-lines").querySelector(`[data-line="${line}"]`);
  if (selectedButton && !el("edit-x").checked) {
    const bounds = selectedButton.getBoundingClientRect(), container = el("x-lines").getBoundingClientRect();
    if (bounds.top < container.top || bounds.bottom > container.bottom)
      el("x-lines").scrollTop += bounds.top - container.top - el("x-lines").clientHeight / 3;
  }
  el("row-meaning").textContent = `${record.predicate} is defined by a Language X rule, not a renamed Nod method. `
    + "The tree shows actual independent judgments. Later obligations may be unreached if an earlier prerequisite failed.";
  const matching = analysis.events.filter(event => isGoal ? event.rule === "Req_CheckProgram"
    : event.origin?.symbol === focus || event.relatedOrigins?.some(origin => origin.symbol === focus));
  const direct = analysis.events.filter(event => event.rule === record.predicate &&
    (event.origin?.symbol === record.subject || event.origin?.symbol === focus));
  const candidates = direct.length ? direct : matching.filter(event => !matching.some(parent => parent.id === event.parent));
  renderCalls(candidates.map(event => event.id));
  if (!candidates.length) {
    el("calls").textContent = "This semantic relation passed graph-schema and placement validation. No distinct contextual checker invocation was reached for this focus; no typing proof is inferred from registration.";
    selectRule(record.predicate);
    el("instance").textContent = "This rule was not reached in the current checking path. Its implementation is shown, but no successful judgment is claimed.";
  }
  const provenance = translation?.rows.find(row => row.line === line);
  if (provenance && Number.isInteger(provenance.sourceLine)) {
    el("row-meaning").textContent += ` Source: ${provenance.file}:${provenance.sourceLine}.`;
    if (provenance.file === "main.nod" && el("nod-source").value === acceptedNod) {
      const lines = acceptedNod.split("\n");
      const start = lines.slice(0, provenance.sourceLine - 1).reduce((sum, item) => sum + item.length + 1, 0);
      el("nod-source").setSelectionRange(start, start + (lines[provenance.sourceLine - 1]?.length || 0));
    }
  }
  renderRuntimeTrace(record.subject);
}
async function translate() {
  setMode(false);
  controller?.abort(); controller = new AbortController();
  const own = ++generation, source = el("nod-source").value, files = el("sources").value;
  status("pending", "Parsing Nod and lowering its semantic entities and relations to Language X...");
  try {
    const sources = JSON.parse(files);
    const result = await request("/api/x/translate", {source, sources}, controller.signal);
    if (own !== generation || source !== el("nod-source").value || files !== el("sources").value) return;
    translation = result; acceptedNod = source;
    el("x-title").textContent = "2. Translated Language X";
    analysis = null; checkedText = ""; el("x-source").value = result.text;
    el("edit-x").checked = false; el("x-source").hidden = true; el("x-lines").hidden = false;
    for (const id of ["edit-x", "grammar-x", "check-x", "run-x", "download"]) el(id).disabled = false;
    el("provenance").textContent = `${result.units} explicit source units. The right side is now the complete input to checking; no original source is required.`;
    renderX();
    if (await performCheck()) {
      const call = analysis.records.find(row => row.predicate === "Req_Apply")
        || analysis.records.find(row => row.predicate === "Req_Initialize");
      const goal = analysis.records.find(row => row.predicate === "Req_CheckProgram");
      if (call || goal) await inspectLine((call || goal).line);
    }
  } catch (error) {
    if (error.name === "AbortError" || own !== generation) return;
    status("error", `${error.message}. Previous accepted X, if any, is retained and does NOT match this source.`);
  }
}
el("nod-source").addEventListener("input", () => invalidate("Nod changed. Translate again to update X."));
el("sources").addEventListener("input", () => invalidate("Additional sources changed. Translate again."));
el("x-source").addEventListener("input", () => {
  invalidate("Language X changed. Its next check will use your edited graph.");
  el("provenance").textContent = "X was edited independently; no equivalence to the Nod editor is claimed.";
});
el("x-source").addEventListener("click", () => {
  const text = el("x-source").value.slice(0, el("x-source").selectionStart);
  const line = text.split("\n").length;
  if (/^(?:Req_|context\s)/.test(el("x-source").value.split("\n")[line - 1]?.trim() || "")) inspectLine(line);
});
el("edit-x").addEventListener("change", () => {
  invalidate("Input view changed. Check the selected Language X text again.");
  el("x-source").hidden = !el("edit-x").checked; el("x-lines").hidden = el("edit-x").checked;
  renderX();
});
el("translate").addEventListener("click", translate);
el("check-x").addEventListener("click", async () => { if (await performCheck()) renderCalls(analysis.roots); });
el("grammar-x").addEventListener("click", async () => { if (await performCheck(true, null, true)) renderCalls(analysis.roots); });
el("run-x").addEventListener("click", async () => { if (await performCheck(false)) renderCalls(analysis.roots); });
el("standalone").addEventListener("click", () => loadStandalone(standaloneExample, "Handwritten standalone example"));
el("translator-mode").addEventListener("click", () => setMode(false));
el("open-x").addEventListener("click", () => el("x-file").click());
el("x-file").addEventListener("change", async () => {
  const file = el("x-file").files[0];
  if (!file) return;
  invalidate("Loading a local X file.");
  const own = generation;
  try {
    if (file.size > 32000000) throw new Error("The X file exceeds the 32 MB UTF-8 read limit.");
    const text = await file.text();
    if (own !== generation) return;
    loadStandalone(text, `Local file: ${file.name}`);
  } catch (error) {
    if (own === generation) status("error", `Cannot load X: ${error.message}. Previous input, if any, is retained.`);
  } finally { el("x-file").value = ""; }
});
el("rule-picker").addEventListener("change", () => selectRule(el("rule-picker").value));
el("graph-zoom-in").addEventListener("click", () => graphViewer.zoom(1.4));
el("graph-zoom-out").addEventListener("click", () => graphViewer.zoom(1 / 1.4));
el("graph-fit").addEventListener("click", () => graphViewer.fit());
el("graph-all").addEventListener("click", () => graphViewer.showAll());
el("graph-neighborhood").addEventListener("click", () => graphViewer.neighborhood());
el("graph-search-form").addEventListener("submit", event => {
  event.preventDefault(); graphViewer.find(el("graph-search").value);
});
el("graph-download").addEventListener("click", () => {
  if (!graphViewer.data) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(graphViewer.data, null, 2)], {type: "application/json"}));
  const anchor = document.createElement("a"); anchor.href = url; anchor.download = "frozen-grammar-graph.json";
  anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
el("rt-picker").addEventListener("change", () => showRuntimeProgram(el("rt-picker").value));
el("reference").addEventListener("click", async () => {
  const source = el("nod-source").value, sources = el("sources").value;
  el("reference-result").textContent = "Running the separate Nod specification reference...";
  try {
    const result = await request("/api/reference-nod/check", {source, sources: JSON.parse(sources)});
    referenceSnapshot = JSON.stringify([source, sources]);
    el("reference-result").textContent = JSON.stringify(result, null, 2)
      + (source !== el("nod-source").value || sources !== el("sources").value ? "\nPrevious source; NOT current." : "");
  } catch (error) { el("reference-result").textContent = `Reference failed: ${error.message}`; }
});
el("shared").addEventListener("change", () => { el("shared-code").textContent = shared[Number(el("shared").value)].source; });
el("download").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([xText()], {type: "text/plain"}));
  const anchor = document.createElement("a"); anchor.href = url; anchor.download = "program.x";
  anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
async function start() {
  try {
    const result = await request("/api/x/catalog"); catalog = result.rules; shared = result.shared;
    runtimePrograms = result.runtimePrograms;
    for (const program of runtimePrograms) {
      const option = document.createElement("option"); option.value = program.name; option.textContent = program.name;
      el("rt-picker").append(option);
    }
    el("rt-picker").disabled = false; showRuntimeProgram("Req_CheckProgram_RT");
    standaloneExample = result.standaloneExample;
    el("composition-source").textContent = result.composition.source;
    for (const group of result.composition.groups) {
      const heading = document.createElement("h3"); heading.textContent = group.name;
      const expanded = document.createElement("pre");
      expanded.textContent = group.expanded.join(" | ");
      el("composition-groups").append(heading, expanded);
    }
    const exampleGroups = new Map();
    for (const example of result.examples) {
      if (!exampleGroups.has(example.group)) {
        const group = document.createElement("section"); group.className = "x-example-group";
        const heading = document.createElement("h3"); heading.textContent = example.group;
        const buttons = document.createElement("div"); buttons.className = "actions";
        group.append(heading, buttons);
        if (example.group === "Nod-only references") {
          const note = document.createElement("p"); note.className = "hint";
          note.textContent = "Independent X intentionally rejects these unported forms. Use Check Nod reference separately; no fallback occurs.";
          group.append(note);
        }
        exampleGroups.set(example.group, buttons); el("examples").append(group);
      }
      const button = document.createElement("button"); button.textContent = example.name; button.dataset.example = example.id;
      button.dataset.expectedStatus = example.expectedStatus;
      button.title = `Expected independent X result: ${example.expectedStatus}`;
      button.addEventListener("click", () => {
        el("nod-source").value = example.source; el("sources").value = "{}";
        invalidate("Example project changed."); translate();
      });
      exampleGroups.get(example.group).append(button);
    }
    for (const group of [...new Set(catalog.map(rule => rule.layer))].sort()) {
      const options = document.createElement("optgroup"); options.label = group;
      for (const item of catalog.filter(rule => rule.layer === group)) {
        const option = document.createElement("option"); option.value = item.method;
        option.textContent = `${item.name} (${item.physicalLines} lines${item.supported === false ? " / NOT IMPLEMENTED" : item.large ? " / still large" : ""})`; options.append(option);
      }
      el("rule-picker").append(options);
    }
    el("rule-picker").disabled = false;
    el("catalog-count").textContent = `${result.implementedWrittenRules}/${result.writtenRules} relation kinds have implemented cores; this is NOT full feature coverage. See explicit restrictions.`;
    el("catalog-notice").textContent = result.mode;
    for (const [id, values] of [["supported", result.supported], ["unsupported", result.unsupported]])
      for (const text of values) { const item = document.createElement("li"); item.textContent = text; el(id).append(item); }
    el("vocabulary-count").textContent = `${result.vocabulary.length} semantic classifications and relations / no grammar constructors`;
    for (const item of result.vocabulary) {
      const code = document.createElement("code");
      code.textContent = `${item.name}(${[...item.arguments, ...(item.rest ? [item.rest + "*"] : [])].join(" ")}) / ${item.role}`;
      el("vocabulary").append(code);
    }
    shared.forEach((item, index) => {
      const option = document.createElement("option"); option.value = index; option.textContent = item.name; el("shared").append(option);
    });
    el("shared").disabled = false; el("shared-code").textContent = shared[0].source;
    el("nod-source").value = result.examples[0].source;
    el("nod-source").disabled = false; el("translate").disabled = false; el("reference").disabled = false;
    el("standalone").disabled = false; el("open-x").disabled = false;
    selectRule("Req_IsFunction");
    if (new URLSearchParams(location.search).get("mode") === "x")
      loadStandalone(standaloneExample, "Handwritten standalone example");
    else await translate();
  } catch (error) { status("error", `Cannot initialize the playground: ${error.message}`); }
}
start();
