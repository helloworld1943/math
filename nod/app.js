"use strict";
const el = id => document.getElementById(id);
let accepted = null, selected = 0, timer = null, generation = 0, controller = null;
let acceptedProject = "";
let project = new NodProject(), activeFile = "main.nod", selectedPath = "main.nod";
let expandedFolders = new Set(), hasEdits = false, saveTimer = null, dialogRequest = null;
const storageKey = "nod.virtual-project.v1";
const graphData = () => el("file-graph").value
  ? accepted.fileGraphs[el("file-graph").value]
  : accepted.packageGraphs ? accepted.packageGraphs[el("package-graph").value] : accepted;
function status(state, message) {
  el("status").dataset.state = state;
  el("status").textContent = message;
  document.body.dataset.state = state;
}
function provenance() {
  el("provenance").textContent = !accepted ? "No successful proposal has been accepted."
    : project.snapshot() === acceptedProject ? "Graph and output match the current project files."
      : "Showing the previous successful graph and output, NOT the current project.";
}

function persistProject() {
  clearTimeout(saveTimer); saveTimer = null;
  try {
    localStorage.setItem(storageKey, JSON.stringify({
      version: 1, ...project.state(), activeFile, selectedPath, expandedFolders: [...expandedFolders], hasEdits,
    }));
    el("storage-status").dataset.state = "success";
    el("storage-status").textContent = "Saved in this browser. Export project to keep a portable copy.";
  } catch (error) {
    el("storage-status").dataset.state = "error";
    el("storage-status").textContent = `Cannot save in this browser: ${error.message}. Your files are still open; export a copy before leaving.`;
  }
}

function renderFiles() {
  const root = document.createElement("ul"); root.setAttribute("role", "none");
  let groupNumber = 0;
  const children = folder => {
    const prefix = folder ? folder + "/" : "";
    return [...project.folders, ...project.files.keys()]
      .filter(path => path.startsWith(prefix) && !path.slice(prefix.length).includes("/"))
      .sort((a, b) => Number(project.folders.has(b)) - Number(project.folders.has(a)) || (a < b ? -1 : a > b ? 1 : 0));
  };
  const addRows = (list, folder) => {
    for (const path of children(folder)) {
      const isFolder = project.folders.has(path);
      const item = document.createElement("li"), button = document.createElement("button");
      item.setAttribute("role", "none");
      button.type = "button"; button.className = "file-row"; button.dataset.path = path;
      button.setAttribute("role", "treeitem");
      button.setAttribute("aria-level", String(path.split("/").length));
      button.setAttribute("aria-selected", String(path === selectedPath));
      button.tabIndex = path === selectedPath ? 0 : -1;
      button.title = path;
      const icon = document.createElement("span"), name = document.createElement("span");
      icon.className = "file-icon"; icon.setAttribute("aria-hidden", "true");
      icon.textContent = isFolder ? expandedFolders.has(path) ? "v" : ">" : "-";
      name.className = "file-label"; name.textContent = path.split("/").at(-1);
      button.append(icon, name);
      if (path === "main.nod") {
        const tag = document.createElement("span"); tag.className = "entry-label"; tag.textContent = "entry"; button.append(tag);
      }
      if (isFolder) button.setAttribute("aria-expanded", String(expandedFolders.has(path)));
      button.addEventListener("click", () => {
        selectedPath = path;
        if (isFolder) {
          if (expandedFolders.has(path)) expandedFolders.delete(path); else expandedFolders.add(path);
          renderFiles();
        } else openFile(path);
        focusTreePath(path);
        persistProject();
      });
      item.append(button);
      if (isFolder && expandedFolders.has(path)) {
        const group = document.createElement("ul"); group.setAttribute("role", "group");
        group.id = `file-group-${++groupNumber}`; button.setAttribute("aria-owns", group.id);
        addRows(group, path); item.append(group);
      }
      list.append(item);
    }
  };
  addRows(root, "");
  el("file-tree").replaceChildren(root);
  if (!el("file-tree").querySelector('[tabindex="0"]')) el("file-tree").querySelector(".file-row").tabIndex = 0;
  el("file-count").textContent = `${project.files.size} file${project.files.size === 1 ? "" : "s"}`;
  for (const id of ["rename-file", "delete-file"]) el(id).disabled = !selectedPath || selectedPath === "main.nod";
}

function focusTreePath(path) {
  const button = [...el("file-tree").querySelectorAll(".file-row")].find(row => row.dataset.path === path);
  if (button) {
    for (const row of el("file-tree").querySelectorAll(".file-row")) row.tabIndex = row === button ? 0 : -1;
    button.focus();
  }
}

function openFile(path) {
  activeFile = path; selectedPath = path;
  for (const folder of project.parents(path)) expandedFolders.add(folder);
  el("source").value = project.files.get(path);
  el("source").setAttribute("aria-label", `Nod source: ${path}`);
  el("file-path").textContent = path;
  el("file-kind").textContent = path === "main.nod" ? "Entry file" : "Source file";
  renderFiles();
  if (accepted?.fileGraphs?.[path]) {
    el("file-graph").value = path; renderGraph();
  }
}

function installProject(next, {file = "main.nod", selected = file, expanded = [], edited = false} = {}) {
  clearTimeout(timer); controller?.abort(); generation++;
  project = next;
  expandedFolders = new Set(expanded.filter(path => project.folders.has(path)));
  hasEdits = edited;
  openFile(project.files.has(file) ? file : "main.nod");
  selectedPath = project.files.has(selected) || project.folders.has(selected) ? selected : activeFile;
  renderFiles(); provenance();
}

function projectChanged() {
  hasEdits = true;
  clearTimeout(saveTimer); saveTimer = setTimeout(persistProject, 250);
  sourceChanged();
}

function requestDialog({title, description, path, confirm = "Apply", perform}) {
  if (dialogRequest) throw new Error("Finish the current file operation first.");
  el("file-dialog-title").textContent = title;
  el("file-dialog-description").textContent = description;
  el("path-field").hidden = path === undefined;
  el("file-name").value = path ?? "";
  el("file-name").required = path !== undefined;
  el("file-dialog-error").textContent = "";
  el("file-confirm").textContent = confirm;
  return new Promise(resolve => {
    dialogRequest = {perform, resolve};
    el("file-dialog").showModal();
    if (path !== undefined) { el("file-name").focus(); el("file-name").select(); }
    else el("file-cancel").focus();
  });
}

function confirmReplacement() {
  return hasEdits ? requestDialog({
    title: "Replace project?", description: "This replaces all open files. Export a copy first if you want to keep them.",
    confirm: "Replace", perform: () => true,
  }) : Promise.resolve(true);
}

function finishDialog(result) {
  const request = dialogRequest; dialogRequest = null;
  el("file-dialog").close();
  if (request) request.resolve(result);
}

function editPath(action) {
  const folder = project.folders.has(selectedPath) ? selectedPath : project.parents(selectedPath).at(-1) || "";
  const prefix = folder ? folder + "/" : "";
  const isFolder = project.folders.has(selectedPath);
  const deleting = action === "delete";
  const path = action === "file" ? prefix + "new.nod" : action === "folder" ? prefix + "folder" : selectedPath;
  const label = action === "file" ? "New source file" : action === "folder" ? "New folder" : deleting ? "Delete path?" : "Rename or move path";
  const affected = [...project.files.keys()].filter(name => name === selectedPath || name.startsWith(selectedPath + "/")).length;
  requestDialog({
    title: label,
    description: deleting ? `Delete '${selectedPath}'${isFolder ? ` and its ${affected} source files` : ""}? This cannot be undone.`
      : "Use a relative project path, for example src/helpers.nod. Folders do not determine package names.",
    path: deleting ? undefined : path, confirm: deleting ? "Delete" : "Apply",
    perform: value => {
      if (action === "file") {
        project.addFile(value); openFile(value);
      } else if (action === "folder") {
        project.addFolder(value); selectedPath = value;
        for (const name of [...project.parents(value), value]) expandedFolders.add(name);
      } else if (deleting) {
        project.remove(selectedPath);
        expandedFolders = new Set([...expandedFolders].filter(name => project.folders.has(name)));
        if (!project.files.has(activeFile)) openFile("main.nod");
        selectedPath = activeFile;
      } else {
        const remap = project.rename(selectedPath, value);
        expandedFolders = new Set([...expandedFolders].map(remap));
        openFile(remap(activeFile)); selectedPath = value;
        for (const name of project.parents(value)) expandedFolders.add(name);
      }
      renderFiles(); projectChanged(); persistProject(); focusTreePath(selectedPath);
      return true;
    },
  });
}
function nodeLabel(node) {
  if (node.token) return node.text;
  if (["name", "integer", "boolean", "decimal", "string"].includes(node.kind)) {
    const token = graphData().nodes.find(candidate => candidate.id === node.children[0]);
    return `${node.kind}: ${token.text}`;
  }
  if (node.kind === "binary" || (node.kind === "unary" && node.children.length === 2)) {
    const operator = graphData().nodes.find(candidate => candidate.id === node.children[node.kind === "binary" ? 1 : 0]);
    return `${node.kind}: ${operator.text}`;
  }
  return node.kind;
}
function select(id) {
  selected = id;
  const node = graphData().nodes.find(node => node.id === id);
  if (!node) throw new Error("Missing selected graph node");
  el("inspector-title").textContent = `n${node.id} / ${node.kind} / position ${node.position}`;
  el("kind").textContent = node.token ? `Token.${node.kind}` : `Composer.${node.kind}`;
  el("location").textContent = `${node.file || "generated"} / ${node.package || "root"} / ${node.line}:${node.column}`;
  el("value").textContent = node.text === null ? "vacant (None)" : JSON.stringify(node.text);
  el("bytes").textContent = node.value === null ? "None" : JSON.stringify(node.value);
  el("type").textContent = node.type || "Not a typed expression";
  el("semantic-type").textContent = node.semanticType || "Not a typed expression";
  el("layout").textContent = node.layout || "Type-only / no class layout";
  el("constraints").textContent = [
    node.const ? "const" : "", node.constructor === true ? `${node.unnamed === true ? "unnamed " : ""}constructor` : "",
    node.sort !== undefined ? `Sort(${node.sort})` : "", node.dependent ? "dependent fields" : "",
    node.generator === true ? "proposition generator -> Prop" : "",
    node.evidenceTarget ? `evidence target: ${node.evidenceTarget}` : "",
    node.static === true ? "class static function" : "",
    node.contract === true ? "named TypeAlias contract implementation" : "",
    node.alias === true ? `TypeAlias ${node.name} = ${node.definition} (no runtime storage)` : "",
    node.semanticDefinition ? `fresh semantic type ${node.semanticDefinition}` : "",
    node.caseLayout ? `case ${node.caseLayout} / refined ${node.caseBinding}` : "",
    node.exhaustive ? `exhaustive cases: ${node.caseLayouts.join(", ")}` : "",
    node.formalCheck === true ? "formally checked without execution" : "",
    node.abstract === true ? "structural method contract" : "",
  ].filter(Boolean).join(" / ") || "None";
  el("binding").textContent = node.binding === null ? "None" : `n${node.binding} (semantic annotation)`;
  el("child-slots").textContent = JSON.stringify(node.childSlots);
  el("links").replaceChildren();
  if (!node.outputs.length) el("links").textContent = "No output slots";
  node.outputs.forEach((target, slot) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${slot} -> ${target === null ? "None" : `n${target}`}`;
    button.disabled = target === null;
    button.addEventListener("click", () => select(target));
    el("links").append(button);
  });
  for (const group of el("graph").querySelectorAll("[data-node]"))
    group.classList.toggle("selected", Number(group.dataset.node) === id);
}
function draw() {
  if (!accepted) return;
  const all = el("show-tokens").checked;
  const data = graphData();
  const nodes = data.nodes.filter(node => all || (!node.token && node.kind !== "TokenSequence"));
  drawNodGraph(el("graph"), nodes, {
    label: nodeLabel, final: data.final, selected, onSelect: select,
  });
  select(selected);
}
function render() {
  el("result-heading").textContent = accepted.theory ? "Type-theory judgments" : "Execution output";
  el("output").textContent = accepted.output.length ? accepted.output.join("\n") : "(no print output)";
  el("variables").replaceChildren();
  for (const [name, value] of Object.entries(accepted.variables)) {
    const span = document.createElement("span"); span.textContent = `${name} = ${typeof value === "object" && value !== null ? value.nil ? `${value.type}(nil) [object ${value.object}]` : JSON.stringify(value) : value}`; el("variables").append(span);
  }
  if (!Object.keys(accepted.variables).length) el("variables").textContent = "None";
  el("functions").replaceChildren();
  for (const fn of accepted.functions) {
    const span = document.createElement("span");
    const result = fn.procedure === true ? "[no result]" : fn.returns;
    const role = fn.generator === true ? `${fn.unnamed === true ? "unnamed " : ""}proposition generator`
      : fn.constructor === true ? `${fn.unnamed === true ? "unnamed " : ""}constructor`
        : fn.required === true ? "required abstract method" : fn.contract === true ? "named TypeAlias contract" : fn.procedure === true ? `${fn.static ? "static " : ""}procedure` : fn.static === true ? "class static function" : fn.implicit ? "implicit shallow copy" : "instance method";
    span.textContent = `${fn.name}(${fn.parameters.map(([name, type]) => `${name}:${type}`).join(", ")}) ${result} [${role}]`;
    el("functions").append(span);
  }
  if (!accepted.functions.length) el("functions").textContent = "None";
  el("classes").replaceChildren();
  for (const classInfo of accepted.classes || []) {
    const span = document.createElement("span");
    span.textContent = `${classInfo.name}${classInfo.evidenceTarget ? ` -> ${classInfo.evidenceTarget} [evidence specification]` : `:Sort(${classInfo.sort})`} { ${classInfo.fields.map(field => `${field.const ? "const " : ""}${field.name}:${field.type}`).join("; ")} }${classInfo.constructors.length ? ` / constructors: ${classInfo.constructors.join(", ")}` : ""}`;
    if (classInfo.familyInstanceLayout)
      span.textContent += ` / family class context; instance layout: ${classInfo.familyInstanceLayout}`;
    if (classInfo.familySchema)
      span.textContent += ` / instance context of ${classInfo.familySchema}`;
    if (classInfo.aliases?.length)
      span.textContent += ` / checked aliases (no storage): ${classInfo.aliases.map(alias => `${alias.public ? "public " : ""}TypeAlias ${alias.name}=${alias.type}`).join("; ")}`;
    if (classInfo.resultContract)
      span.textContent += ` / common result contract: ${classInfo.resultContract}`;
    if (classInfo.abstract)
      span.textContent += ` / abstract required methods: ${classInfo.requiredMethods.map(method => `${method.name}(${method.parameters.map(([name, type]) => `${name}:${type}`).join(", ")}) ${method.returns || "[no result]"}`).join("; ")}`;
    el("classes").append(span);
  }
  for (const family of accepted.families || []) {
    const span = document.createElement("span");
    span.textContent = `${family.name}: ${family.parameterized ? `family formed by ${family.formation}` : "parameterless family"} / cases: `
      + family.cases.map(item => `${item.name} { ${item.fields.map(field =>
        `${field.const ? "const " : ""}${field.name}:${field.type}`).join("; ")} }`).join(" | ");
    el("classes").append(span);
  }
  if (!accepted.classes?.length) el("classes").textContent = "None";
  el("semantic-types").replaceChildren();
  for (const type of accepted.semanticTypes || []) {
    const span = document.createElement("span");
    span.textContent = `${type.name}:Sort(${type.sort}) / registered introductions: ${type.builders.join(", ") || "None"}`;
    el("semantic-types").append(span);
  }
  if (!accepted.semanticTypes?.length) el("semantic-types").textContent = "None";
  el("propositions").replaceChildren();
  for (const proposition of accepted.generatedPropositions || []) {
    const span = document.createElement("span");
    const fields = Object.entries(proposition.fields).map(([name, value]) => `${name}:${value}`).join("; ");
    span.textContent = `${proposition.type}:Sort(${proposition.sort}) / schema: ${proposition.schema} { ${fields} } / construction specifications: ${proposition.evidenceSpecifications.join(", ") || "None"}`;
    if (proposition.aliases?.length)
      span.textContent += ` / specialized type aliases (not values): ${proposition.aliases.map(alias => `${alias.name}:${alias.type}`).join("; ")}`;
    el("propositions").append(span);
  }
  if (!accepted.generatedPropositions?.length) el("propositions").textContent = "None";
  renderProofs();
  el("objects").textContent = accepted.objects?.length ? JSON.stringify(accepted.objects, null, 2) : "No runtime class objects.";
  el("execution-order").textContent = accepted.executionOrder?.length
    ? accepted.executionOrder.map(step => `${step.phase}: ${step.package}.${step.name || "statement"} / ${step.file}:${step.line} / n${step.node}`).join("\n")
    : "No execution.";
  el("package-graph").replaceChildren();
  for (const name of Object.keys(accepted.packageGraphs || {"": accepted})) {
    const option = document.createElement("option"); option.value = name; option.textContent = name || "(default)";
    el("package-graph").append(option);
  }
  function renderProofs() {
    const graph = accepted.proofGraph, reports = accepted.proofReports || [];
    el("proof-reports").replaceChildren();
    el("proof-details").textContent = reports.length
      ? "Select a proof or a dependency to inspect its checked description."
      : "No completed constructor derivations in this run.";
    for (const report of reports) {
      const button = document.createElement("button");
      button.type = "button";
      const endpoints = Object.entries(report.fields).map(([name, field]) =>
        `${name}=${field.numeral ?? field.term}`).join(", ");
      button.textContent = `${report.names.join(" / ")}: ${endpoints || report.proposition} by ${report.rule}`;
      button.addEventListener("click", () => {
        el("proof-details").textContent = JSON.stringify(report, null, 2);
      });
      el("proof-reports").append(button);
      for (const view of report.definitionallyEqual || []) {
        const line = document.createElement("span");
        line.textContent = `${view.alias} := ${view.expression} (same checked proposition)`;
        el("proof-reports").append(line);
      }
    }
    el("proof-graph").replaceChildren();
    if (reports.length && graph) {
      drawNodGraph(el("proof-graph"), graph.nodes, {
        label: node => node.label, final: graph.final, selected: graph.final,
        onSelect: id => {
          const node = graph.nodes.find(item => item.id === id);
          el("proof-details").textContent = JSON.stringify(node, null, 2);
        },
      });
    }
  }
  el("package-graph").value = accepted.package || "";
  el("file-graph").replaceChildren();
  const merged = document.createElement("option"); merged.value = ""; merged.textContent = "Merged package";
  el("file-graph").append(merged);
  for (const filename of Object.keys(accepted.fileGraphs || {})) {
    const option = document.createElement("option"); option.value = filename; option.textContent = filename;
    el("file-graph").append(option);
  }
  el("file-graph").value = accepted.fileGraphs?.[activeFile] ? activeFile : "main.nod";
  renderGraph(); provenance();
}
function renderGraph() {
  const data = graphData();
  selected = data.final;
  el("metrics").textContent = `${data.tokens.length} token occurrences / ${data.nodes.length} source graph nodes / ${accepted.theory ? `${accepted.theory.nodes.length} type-expression nodes` : `${accepted.steps} execution steps`} / final n${data.final}`;
  el("tokens").replaceChildren(); el("array").replaceChildren();
  for (const node of data.nodes) {
    const cell = document.createElement("li"), position = document.createElement("span"), button = document.createElement("button");
    cell.dataset.node = node.id; position.textContent = node.position; button.type = "button";
    button.textContent = node.id === 0 ? "root" : `n${node.id}`; button.className = node.id === data.final ? "final" : "";
    button.addEventListener("click", () => select(node.id)); cell.append(position, button); el("array").append(cell);
  }
  for (const [index, id] of data.tokens.entries()) {
      const node = data.nodes.find(node => node.id === id), position = data.occurrences[index];
      const occurrence = document.createElement("li"), tokenButton = document.createElement("button"), category = document.createElement("b"), text = document.createElement("span");
      occurrence.dataset.node = node.id; occurrence.dataset.occurrence = index; tokenButton.type = "button"; category.textContent = node.kind; text.textContent = node.text;
      tokenButton.append(category, text); tokenButton.title = `Occurrence ${index}: n${id} at ${position.line}:${position.column}`;
      tokenButton.addEventListener("click", () => select(node.id)); occurrence.append(tokenButton); el("tokens").append(occurrence);
  }
  el("graph-empty").hidden = true; draw(); provenance();
}
async function build() {
  clearTimeout(timer);
  controller?.abort();
  controller = new AbortController();
  const own = ++generation, snapshot = project.snapshot(), payload = project.payload();
  status("pending", "Tokenize -> compose -> check -> execute...");
  provenance();
  try {
    const response = await fetch("/api/run", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload), signal: controller.signal});
    const result = await response.json();
    if (own !== generation || snapshot !== project.snapshot()) return;
    if (!response.ok || !result.ok) {
      const error = result.error;
      status("error", `${error.stage || "request"}${error.file ? ` in ${error.file}` : ""}${error.line ? ` at ${error.line}:${error.column}` : ""}: ${error.message}\nProposal rejected. Previous successful results are unchanged.`);
      provenance(); return;
    }
    accepted = result; acceptedProject = snapshot; selected = result.final;
    render(); status("success", result.theory
      ? "Accepted: type-theory declarations and annotations checked. No imperative execution was performed."
      : "Accepted: syntax, semantic checks, and execution succeeded.");
  } catch (error) {
    if (error.name === "AbortError" || own !== generation) return;
    status("error", `Cannot complete the request: ${error.message}. Check that the local Nod server is running.`);
    provenance();
  }
}
function sourceChanged() {
  clearTimeout(timer); controller?.abort(); generation++; provenance();
  status("pending", el("auto").checked ? "Project changed; waiting to build..." : "Project changed. Click Build & run.");
  if (el("auto").checked) timer = setTimeout(build, 500);
}
el("source").addEventListener("input", () => {
  project.setFile(activeFile, el("source").value);
  projectChanged();
});
el("source").addEventListener("keydown", event => { if ((event.ctrlKey || event.metaKey) && event.key === "Enter") { event.preventDefault(); build(); } });
el("run").addEventListener("click", build);
el("show-tokens").addEventListener("change", draw);
el("auto").addEventListener("change", () => { clearTimeout(timer); if (el("auto").checked) build(); });
el("package-graph").addEventListener("change", () => {el("file-graph").value = ""; renderGraph();});
el("file-graph").addEventListener("change", renderGraph);
async function loadExample(path = "/example.nod", json = false) {
  try {
    const response = await fetch(path);
    if (!response.ok) throw new Error(`Example request failed (${response.status})`);
    const example = json ? await response.json() : {source: await response.text(), sources: {}};
    if (!example || typeof example.source !== "string" || !example.sources
        || typeof example.sources !== "object" || Array.isArray(example.sources)
        || Object.hasOwn(example.sources, "main.nod"))
      throw new Error("Example must contain an entry source and additional source files.");
    const next = new NodProject({"main.nod": example.source, ...example.sources});
    if (!await confirmReplacement()) return;
    installProject(next, {expanded: [...next.folders]});
    persistProject(); await build();
  } catch (error) { status("error", `Cannot load example: ${error.message}`); }
}
for (const [id, path, json] of [
  ["example", "/example.nod", false],
  ["dependent-example", "/dependent_example.nod", false],
  ["proposition-example", "/proposition_example.nod", false],
  ["layout-example", "/layout_example.nod", false],
  ["package-example", "/package_example.json", true],
  ["nat-example", "/nat_example.nod", false],
  ["nat-order-example", "/nat_order_example.nod", false],
  ["nat-bound-example", "/nat_bound_example.nod", false],
  ["string-example", "/string_example.nod", false],
  ["any-evidence-example", "/any_evidence_example.nod", false],
  ["family-example", "/family_example.nod", false],
  ["named-family-example", "/named_family_example.nod", false],
  ["abstract-example", "/abstract_example.nod", false],
  ["dependency-example", "/package_dependency_example.json", true],
]) {
  el(id).addEventListener("click", () => loadExample(path, json));
}
el("project-root").addEventListener("click", () => { selectedPath = ""; renderFiles(); persistProject(); });
for (const [id, action] of [["new-file", "file"], ["new-folder", "folder"], ["rename-file", "rename"], ["delete-file", "delete"]])
  el(id).addEventListener("click", () => editPath(action));
el("file-cancel").addEventListener("click", () => finishDialog(false));
el("file-dialog").addEventListener("cancel", event => {
  event.preventDefault(); finishDialog(false);
});
el("file-form").addEventListener("submit", event => {
  event.preventDefault();
  try {
    const result = dialogRequest.perform(el("file-name").value);
    finishDialog(result);
  } catch (error) { el("file-dialog-error").textContent = error.message; }
});
el("new-project").addEventListener("click", async () => {
  if (!await confirmReplacement()) return;
  installProject(new NodProject()); persistProject(); await build();
});
el("export-project").addEventListener("click", () => {
  el("project-json").value = JSON.stringify({version: 1, ...project.state()}, null, 2) + "\n";
  el("export-dialog").showModal();
});
el("close-export").addEventListener("click", () => el("export-dialog").close());
el("select-project-json").addEventListener("click", () => { el("project-json").focus(); el("project-json").select(); });
el("download-project").addEventListener("click", () => {
  const blob = new Blob([el("project-json").value], {type: "application/json"});
  const url = URL.createObjectURL(blob), link = document.createElement("a");
  link.href = url; link.download = "nod-project.json"; document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
el("import-project").addEventListener("click", () => el("project-upload").click());
el("project-upload").addEventListener("change", async () => {
  const file = el("project-upload").files[0]; el("project-upload").value = "";
  if (!file) return;
  try {
    if (file.size > 1_000_000) throw new Error("Project JSON exceeds 1 MB.");
    const state = JSON.parse(await file.text());
    const next = NodProject.fromState(state);
    if (!await confirmReplacement()) return;
    installProject(next, {expanded: [...next.folders]}); persistProject(); await build();
  } catch (error) { status("error", `Cannot import project: ${error.message}. Existing files are unchanged.`); }
});
el("file-tree").addEventListener("keydown", event => {
  const current = event.target.closest(".file-row");
  if (!current) return;
  const rows = [...el("file-tree").querySelectorAll(".file-row")], index = rows.indexOf(current), path = current.dataset.path;
  let target = null;
  if (event.key === "ArrowDown") target = rows[Math.min(index + 1, rows.length - 1)].dataset.path;
  else if (event.key === "ArrowUp") target = rows[Math.max(index - 1, 0)].dataset.path;
  else if (event.key === "Home") target = rows[0].dataset.path;
  else if (event.key === "End") target = rows.at(-1).dataset.path;
  else if (event.key === "ArrowRight" && project.folders.has(path)) {
    if (!expandedFolders.has(path)) { expandedFolders.add(path); renderFiles(); target = path; }
    else target = rows[index + 1]?.dataset.path || path;
  } else if (event.key === "ArrowLeft") {
    if (project.folders.has(path) && expandedFolders.has(path)) { expandedFolders.delete(path); renderFiles(); target = path; }
    else target = project.parents(path).at(-1) || path;
  }
  if (target !== null) { event.preventDefault(); focusTreePath(target); persistProject(); }
});
window.addEventListener("pagehide", () => { if (saveTimer !== null) persistProject(); });

function restoreProject() {
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved === null) return "missing";
    const state = JSON.parse(saved);
    if (!state || !Array.isArray(state.expandedFolders)) throw new Error("Unsupported saved project format.");
    installProject(NodProject.fromState(state), {
      file: state.activeFile, selected: state.selectedPath, expanded: state.expandedFolders, edited: state.hasEdits === true,
    });
    el("storage-status").textContent = "Restored this browser's project. Export project to keep a portable copy.";
    return "loaded";
  } catch (error) {
    el("storage-status").dataset.state = "error";
    el("storage-status").textContent = `Cannot restore saved project: ${error.message}. Saved data was not overwritten.`;
    status("error", "Load an example, import a project, or start a new project to continue.");
    return "error";
  }
}
openFile("main.nod");
const restored = restoreProject();
if (restored === "missing") loadExample();
else if (restored === "loaded") build();
