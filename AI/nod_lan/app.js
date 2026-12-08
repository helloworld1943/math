"use strict";

const $ = (id) => document.getElementById(id);
const examples = {
  class: { "main.nod": "class Counter { Int value; }" },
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

let files = { ...examples.class };
let results = {};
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
  results = {};
  options($("result-file"), []);
  $("regenerated").value = "";
  $("output").textContent = "Previous results invalidated. No current run.";
  $("reductions").textContent = "No current Nod reduction trace.";
  $("inferences").textContent = "No current inference results.";
  $("decorated").value = "";
  status(message);
}

function showResults(result) {
  results = { "main.nod": result.source, ...result.sources };
  options($("result-file"), Object.keys(results));
  $("regenerated").value = results["main.nod"];
  $("decorated").value = result.decorated;
  $("reductions").textContent = result.reductions
    ? [...new Set(result.reductions.map((row) => `${row.file}: ${row.production} → ${row.meaning}`))].join("\n")
    : "Handwritten Req → Nod: no source parser reductions were used for this direction.";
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
    results = {};
    options($("result-file"), []);
    $("regenerated").value = "";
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
  invalidate("Nod changed. Convert again to create a current Req graph.");
});
$("req").addEventListener("input", () => invalidate("Req changed. Convert back to validate the edited graph."));
$("source-file").addEventListener("change", () => {
  selectedFile = $("source-file").value;
  $("source").value = files[selectedFile];
});
$("result-file").addEventListener("change", () => {
  $("regenerated").value = results[$("result-file").value] || "";
});
$("load").addEventListener("click", () => {
  files = { ...examples[$("example").value] };
  selectedFile = "main.nod";
  options($("source-file"), Object.keys(files));
  $("source").value = files[selectedFile];
  $("req").value = "";
  invalidate("Example loaded. Convert Nod to start.");
});
$("to-req").addEventListener("click", () => action(async () => {
  const { "main.nod": source, ...sources } = files;
  const result = await request("/api/to-req", { source, sources });
  $("req").value = result.req;
  showResults(result);
  $("output").textContent = `Semantic conversion round trip passed. ${result.inferences.length} facts derived by <= rules.\nType/proof checking has not run.`;
  status(`${result.validation} ${result.files} file(s), ${result.reqCharacters.toLocaleString()} Req characters; ${result.inferences.length} inferences.`);
}));
$("from-req").addEventListener("click", () => action(async () => {
  const result = await request("/api/from-req", { req: $("req").value });
  showResults(result);
  $("output").textContent = "Req → Nod semantic roles validated and <= rules applied. No source effects executed.";
  status(result.validation);
}));
$("run").addEventListener("click", () => action(async () => {
  const result = await request("/api/reference", { req: $("req").value });
  $("output").textContent = [
    result.engine,
    result.execution,
    `Formal judgments: ${result.formalReports}`,
    "",
    ...result.output,
  ].join("\n");
  status("Reference check/run succeeded. This does not certify an independent Req runtime.");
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
  invalidate("Req file opened. Convert back to validate it without an original Nod source.");
}));

options($("source-file"), Object.keys(files));
$("source").value = files[selectedFile];
