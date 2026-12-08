"use strict";

const $ = (id) => document.getElementById(id);
const examples = {
  class: { "main.nod": "class Counter { Int value; }" },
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
  $("output").textContent = "Previous results invalidated. No current run.";
  $("state").textContent = "No current execution state.";
  $("reductions").textContent = "No current Nod reduction trace.";
  $("inferences").textContent = "No current inference results.";
  $("decorated").value = "";
  status(message);
}

function showGraph(result) {
  $("decorated").value = result.decorated;
  $("reductions").textContent = result.reductions
    ? [...new Set(result.reductions.map((row) => `${row.file}: ${row.production} → ${row.meaning}`))].join("\n")
    : "Req checked directly: no Nod source parser or source generator was used.";
  $("inferences").textContent = result.inferences.map((row) =>
    `${row.rule}\n  derived ${row.predicate}(${row.targets.join(", ")})`).join("\n\n") || "No additional facts derived.";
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
  $("req").readOnly = true;
  status("Working locally…");
  try {
    await work();
  } catch (error) {
    $("state").textContent = "No accepted execution state.";
    $("decorated").value = "";
    $("reductions").textContent = "No accepted result.";
    $("inferences").textContent = "No accepted result.";
    $("output").textContent = error.message;
    status(error.message, true);
  } finally {
    busy = false;
    controls.forEach((element) => { element.disabled = false; });
    $("source").readOnly = false;
    $("req").readOnly = false;
  }
}

$("source").addEventListener("input", () => {
  files[selectedFile] = $("source").value;
  $("req").value = "";
  invalidate("Nod changed. Compile again to create a current Req graph.");
});
$("req").addEventListener("input", () => invalidate("Req changed. Check or run the edited graph directly."));
$("source-file").addEventListener("change", () => {
  selectedFile = $("source-file").value;
  $("source").value = files[selectedFile];
});
$("load").addEventListener("click", () => {
  files = { ...examples[$("example").value] };
  selectedFile = "main.nod";
  options($("source-file"), Object.keys(files));
  $("source").value = files[selectedFile];
  $("req").value = "";
  invalidate("Example loaded. Compile Nod to executable Req.");
});
$("compile").addEventListener("click", () => action(async () => {
  const { "main.nod": source, ...sources } = files;
  const result = await request("/api/compile", { source, sources });
  $("req").value = result.req;
  showGraph(result);
  $("output").textContent = `Compiled and checked. ${result.inferences.length} facts derived by <= rules.\nRun Req to execute; no source reconstruction is needed.`;
  $("state").textContent = "Checked graph ready. No runtime effects executed.";
  status(`${result.validation} ${result.reqCharacters.toLocaleString()} characters; ${result.baseStats.entities} entities, ${result.baseStats.facts} base facts; ordered contexts: ${result.baseStats.orderedContexts}; ${result.inferences.length} inferences.`);
}));
$("check").addEventListener("click", () => action(async () => {
  const result = await request("/api/check", { req: $("req").value });
  showGraph(result);
  $("output").textContent = "Req type/proof checks passed directly through the shared kernel. No runtime effects executed.";
  $("state").textContent = "Check-only result; no runtime variables or objects.";
  status(result.validation);
}));
$("run").addEventListener("click", () => action(async () => {
  const result = await request("/api/execute", { req: $("req").value });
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
  status("Req execution succeeded. Shared semantic kernel; no Nod source generation or parsing.");
}));
$("compare").addEventListener("click", () => action(async () => {
  const { "main.nod": source, ...sources } = files;
  const result = await request("/api/compare", { req: $("req").value, source, sources });
  $("output").textContent = [
    result.matches ? "MATCH" : "MISMATCH",
    "Req output:", ...result.req.output, "", "Original Nod output:", ...result.nodOutput,
  ].join("\n");
  $("state").textContent = JSON.stringify(result.comparisons, null, 2);
  status(result.matches ? "Req output, variables and objects match original Nod." : "Req and original Nod differ.", !result.matches);
}));
$("download").addEventListener("click", () => {
  if (!$("req").value) { status("Convert or open a Req graph before downloading.", true); return; }
  const url = URL.createObjectURL(new Blob([$("req").value], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "program.req";
  link.click();
  URL.revokeObjectURL(url);
});
$("upload").addEventListener("change", () => action(async () => {
  const file = $("upload").files[0];
  if (!file) return;
  if (file.size > 12000000) throw new Error("Req file exceeds 12 MB.");
  $("req").value = await file.text();
  $("upload").value = "";
  invalidate("Req file opened. Check or run it without an original Nod source.");
}));

$("example").value = "counter";
options($("source-file"), Object.keys(files));
$("source").value = files[selectedFile];
