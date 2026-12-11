"use strict";

const $ = (id) => document.getElementById(id);
const examples = {
  class: { "main.nod": "class Counter { Int value; }" },
  returns: { "main.nod": `package main {
class Functions {}
static func Functions.identity(Int value) Int {
    return value;
}
print(Functions.identity(7));
}` },
  sequence: { "main.nod": "package main { print(1); print(1); print(2); }" },
  counter: { "main.nod": `package main {
class Counter { Int value; }
constructor func Counter(Int value) Counter { this.value=value; }
func Counter.add(Int amount) Int {
    this.value=this.value+amount;
    return this.value;
}
Counter counter=Counter(3);
Counter alias=counter;
print(alias.add(2));
print(counter.value);
print(counter==alias);
}` },
  family: { "main.nod": `package main {
class Chain@Type {
    empty: {},
    link: {
        const @@Chain previous;
        func link(@@Chain previous) {this.previous=previous;}
    }
}
const Chain base=Chain.empty();
const Chain value=Chain.link(base);
match value {
    case Chain.empty e {print("empty");}
    case Chain.link l {print(l.previous==base);}
}
}` },
  contract: { "main.nod": `package main {
class Contracts:Sort(2) {
    TypeAlias Identity=((T:Type)->(x:T)->T);
}
static func Identity Contracts.identity {return x;}
print(Contracts.identity(Int,7));
print(Contracts.identity(Bool,true));
}` },
  formal: { "main.nod": `package main {
class Contracts:Sort(2) {
    TypeAlias Identity=((T:Type)->(x:T)->T);
}
static func Identity Contracts.identity {return x;}
check Contracts.Identity:Sort(2);
print("must not execute");
}` },
  packages: {
    "main.nod": `package main {
import math;
print(Functions.add(answer,1));
}`,
    "lib/math.nod": `package math {
public Int answer=41;
public class Functions {}
public static func Functions.add(Int a,Int b) Int {return a+b;}
}`,
  },
};

let files = { ...examples.counter };
let selectedFile = "main.nod";
let busy = false;
const diagram = new FrozenGraphViewer({
  svg: $("rel-diagram"), status: $("diagram-status"), details: $("node-details"),
  count: $("diagram-count"), relationKind: "relation", relationLabel: "Rel", graphLabel: "source",
});

function showDiagram(data) {
  if (data.nodes.length > 10000) {
    diagram.clear(`This graph has ${data.nodes.length.toLocaleString()} nodes. Diagram rendering is limited to 10,000; inspect a smaller u+ input.`);
    return;
  }
  const firstClass = data.nodes.find(node => node.kind === "relation" && node.label === "Core_Class");
  const fallback = data.nodes.find(node => node.kind === "entity" && !node.isContext)
    ?? data.nodes.filter(node => node.kind === "entity").slice(-1)[0];
  const initial = firstClass?.arguments?.find(argument => argument.role === "class")?.target
    ?? fallback?.id ?? data.root;
  diagram.load(data, initial);
  if (data.nodes.length > 60) {
    diagram.focused = true;
    diagram.inspect(initial);
  }
}

function selectView(view) {
  const drawing = view === "diagram";
  $("code-panel").hidden = drawing;
  $("diagram-panel").hidden = !drawing;
  $("code-tab").setAttribute("aria-selected", String(!drawing));
  $("diagram-tab").setAttribute("aria-selected", String(drawing));
  $("code-tab").tabIndex = drawing ? -1 : 0;
  $("diagram-tab").tabIndex = drawing ? 0 : -1;
  document.querySelector(".editors").classList.toggle("diagram-mode", drawing);
  if (drawing) diagram.fit();
}

async function drawDiagram() {
  await action(async () => {
    const result = await request("/api/graph", { rel: $("rel").value });
    showDiagram(result.diagram);
    $("output").textContent = result.validation;
    $("state").textContent = "Composition-only diagram; no semantic checks or runtime effects.";
    status(result.validation);
  });
}

function status(message, error = false) {
  $("status").textContent = message;
  $("status").dataset.error = String(error);
}

function options(element, names) {
  element.replaceChildren(...names.map((name) => {
    const option = document.createElement("option");
    option.value = name;
    option.textContent = name;
    return option;
  }));
}

function invalidate(message) {
  diagram.clear("Diagram invalidated by edits. Draw, compile or check the current u+ again.");
  $("output").textContent = "Previous results invalidated. No current run.";
  $("state").textContent = "No current execution state.";
  $("reductions").textContent = "No current Nod reduction trace.";
  $("inferences").textContent = "No current inference results.";
  $("decorated").value = "";
  $("expanded").value = "";
  $("explicit-u").value = "";
  status(message);
}

function showGraph(result) {
  showDiagram(result.diagram);
  $("decorated").value = result.decorated;
  $("expanded").value = result.expanded;
  $("explicit-u").value = result.explicitU;
  $("reductions").textContent = result.reductions
    ? [...new Set(result.reductions.map((row) => `${row.file}: ${row.production} → ${row.meaning}`))].join("\n")
    : "Rel graph checked directly: no Nod source parser or source generator was used.";
  $("inferences").textContent = result.inferences.map((row) =>
    `${row.rule}\n  derived ${row.relation}(${row.arguments.join(", ")})`).join("\n\n") || "No additional facts derived.";
}

async function request(path, payload) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok || !result.ok) {
    const error = result.error || {};
    throw new Error(`${error.stage || "request"}: ${error.message || response.statusText}`);
  }
  return result;
}

async function action(work) {
  if (busy) return;
  busy = true;
  const controls = [...document.querySelectorAll("button, select, input")];
  controls.forEach((element) => { element.disabled = true; });
  $("source").readOnly = true;
  $("rel").readOnly = true;
  status("Working locally…");
  try {
    await work();
  } catch (error) {
    diagram.clear("No accepted graph for this request. Correct the input and draw again.");
    $("state").textContent = "No accepted execution state.";
    $("decorated").value = "";
    $("expanded").value = "";
    $("explicit-u").value = "";
    $("reductions").textContent = "No accepted result.";
    $("inferences").textContent = "No accepted result.";
    $("output").textContent = error.message;
    status(error.message, true);
  } finally {
    busy = false;
    controls.forEach((element) => { element.disabled = false; });
    $("source").readOnly = false;
    $("rel").readOnly = false;
  }
}

$("source").addEventListener("input", () => {
  files[selectedFile] = $("source").value;
  $("rel").value = "";
  invalidate("Nod changed. Compile again to create a current named-view u+ program.");
});
$("rel").addEventListener("input", () => invalidate("u+ changed. Check or run the edited graph directly."));
$("source-file").addEventListener("change", () => {
  selectedFile = $("source-file").value;
  $("source").value = files[selectedFile];
});
$("load").addEventListener("click", () => {
  files = { ...examples[$("example").value] };
  selectedFile = "main.nod";
  options($("source-file"), Object.keys(files));
  $("source").value = files[selectedFile];
  $("rel").value = "";
  invalidate("Example loaded. Compile Nod to named-view u+.");
});
$("compile").addEventListener("click", () => action(async () => {
  const { "main.nod": source, ...sources } = files;
  const result = await request("/api/compile", { source, sources });
  $("rel").value = result.rel;
  showGraph(result);
  $("output").textContent = `Compiled and checked. ${result.inferences.length} relations derived by <= rules.\nRun u+ to execute; no source reconstruction is needed.`;
  $("state").textContent = "Checked graph ready. No runtime effects executed.";
  status(`${result.validation} ${result.characters.toLocaleString()} characters; ${result.baseStats.entities} entities, ${result.baseStats.relations} relations; ordered contexts: ${result.baseStats.orderedContexts}.`);
}));
$("check").addEventListener("click", () => action(async () => {
  const result = await request("/api/check", { rel: $("rel").value });
  showGraph(result);
  $("output").textContent = "Rel type/proof checks passed directly through the shared kernel. No runtime effects executed.";
  $("state").textContent = "Check-only result; no runtime variables or objects.";
  status(result.validation);
}));
$("run").addEventListener("click", () => action(async () => {
  const result = await request("/api/execute", { rel: $("rel").value });
  showDiagram(result.diagram);
  $("output").textContent = [
    result.engine,
    result.execution,
    `Formal judgments: ${result.theory?.reports?.length || 0}`,
    "",
    ...result.output,
  ].join("\n");
  $("state").textContent = JSON.stringify({
    variables: result.variables, objects: result.objects, inputGraph: result.inputGraph,
    initializationOrder: result.initializationOrder, executionOrder: result.executionOrder,
  }, null, 2);
  status("Rel execution succeeded. Shared semantic kernel; no Nod source generation or parsing.");
}));
$("compare").addEventListener("click", () => action(async () => {
  const { "main.nod": source, ...sources } = files;
  const result = await request("/api/compare", { rel: $("rel").value, source, sources });
  showDiagram(result.relExecution.diagram);
  $("output").textContent = [
    result.matches ? "MATCH" : "MISMATCH",
    "Rel output:", ...result.relExecution.output, "", "Original Nod output:", ...result.nodOutput,
  ].join("\n");
  $("state").textContent = JSON.stringify(result.comparisons, null, 2);
  status(result.matches ? "Rel output, variables and objects match original Nod." : "Rel and original Nod differ.", !result.matches);
}));
$("code-tab").addEventListener("click", () => selectView("code"));
$("diagram-tab").addEventListener("click", async () => {
  selectView("diagram");
  if (!diagram.data && $("rel").value.trim()) await drawDiagram();
});
for (const tab of [$("code-tab"), $("diagram-tab")]) {
  tab.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? $("code-tab") : event.key === "End" ? $("diagram-tab")
      : tab === $("code-tab") ? $("diagram-tab") : $("code-tab");
    next.focus();
    next.click();
  });
}
$("draw-diagram").addEventListener("click", drawDiagram);
$("diagram-fit").addEventListener("click", () => diagram.fit());
$("diagram-in").addEventListener("click", () => diagram.zoom(1.3));
$("diagram-out").addEventListener("click", () => diagram.zoom(1 / 1.3));
$("diagram-neighborhood").addEventListener("click", () => diagram.neighborhood());
$("diagram-all").addEventListener("click", () => {
  if (diagram.data?.nodes.length > 2000) {
    $("diagram-status").textContent = "Show all is limited to 2,000 nodes. Use Find node and Neighborhood for this large graph.";
    return;
  }
  diagram.showAll();
});
const findNode = () => diagram.find($("diagram-search").value);
$("diagram-find").addEventListener("click", findNode);
$("diagram-search").addEventListener("keydown", event => {
  if (event.key === "Enter") { event.preventDefault(); findNode(); }
});
$("download").addEventListener("click", () => {
  if (!$("rel").value) { status("Compile or open a u+ graph before downloading.", true); return; }
  const url = URL.createObjectURL(new Blob([$("rel").value], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "program.rel";
  link.click();
  URL.revokeObjectURL(url);
});
$("upload").addEventListener("change", () => action(async () => {
  const file = $("upload").files[0];
  if (!file) return;
  if (file.size > 12000000) throw new Error("Rel file exceeds 12 MB.");
  $("rel").value = await file.text();
  $("upload").value = "";
  invalidate("u+ file opened. Check or run it without an original Nod source.");
}));

$("example").value = "counter";
options($("source-file"), Object.keys(files));
$("source").value = files[selectedFile];
