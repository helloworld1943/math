"use strict";
const assert = require("node:assert/strict");
const { test } = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../bridges_layers/grammar_graph.js"), "utf8");
function element() {
  return {
    attributes: new Map(), children: [], dataset: {},
    setAttribute(key, value) { this.attributes.set(key, value); },
    append(...children) { this.children.push(...children); },
    addEventListener() {},
  };
}
const Viewer = vm.runInNewContext(source + "\nFrozenGraphViewer;", {
  document: { createElementNS() { return element(); } },
});
function viewer() {
  const attributes = new Map();
  return new Viewer({
    svg: {
      dataset: {}, children: [],
      addEventListener() {},
      replaceChildren() { this.children = []; },
      append(...children) { this.children.push(...children); },
      querySelectorAll() { return []; },
      getBoundingClientRect() { return { left: 0, top: 0, width: 900, height: 500 }; },
      setAttribute(key, value) { attributes.set(key, value); },
    },
    relationKind: "relation", relationLabel: "Rel", graphLabel: "source",
    details: {}, status: {}, count: {},
  });
}

test("the existing viewer places Rel applications in the relation column", () => {
  const v = viewer();
  const nodes = [
    { id: 0, kind: "root" }, { id: 1, kind: "entity" }, { id: 2, kind: "relation" },
  ];
  const layout = v.layout(nodes);
  assert.equal(layout.positions.size, 3);
  assert.ok(layout.positions.get(2).x > layout.positions.get(1).x);
});

test("nested ordered contexts retain every node's position", () => {
  const v = viewer();
  const nodes = [
    { id: 0, kind: "root", isContext: true, context: null },
    { id: 1, kind: "entity", isContext: true, context: 0, entityKind: "sequence" },
    { id: 2, kind: "entity", context: 1, entityKind: "node" },
    { id: 3, kind: "relation", context: 0 },
  ];
  const layout = v.layout(nodes);
  assert.equal(layout.positions.size, nodes.length);
  assert.equal(layout.boxes.length, 2);
  for (const point of layout.positions.values()) {
    assert.ok(Number.isFinite(point.x) && Number.isFinite(point.y));
  }
});

test("partial named views render exact bound slots without reference-node metadata", () => {
  const v = viewer();
  const nodes = [
    { id: 0, kind: "root", label: "global", isContext: true, context: null, outputs: [], outputRoles: [] },
    { id: 1, kind: "entity", label: "left", context: 0, outputs: [0], outputRoles: ["owner"] },
    { id: 2, kind: "relation", label: "Core_Add", subject: "left=left", context: 0,
      group: "partial", signatureRoles: ["expression", "left", "right"], boundRoles: ["left"],
      unboundRoles: ["expression", "right"],
      arguments: [{ role: "left", target: 1, path: "global.left" }],
      outputs: [0, 1], outputRoles: ["owner", "left"] },
  ];
  v.load({ root: 0, nodes, edges: 3, fingerprint: "partial" }, 2);
  const details = JSON.parse(v.details.textContent);
  assert.equal(details.group, "partial");
  assert.deepEqual(details.boundRoles, ["left"]);
  assert.deepEqual(details.unboundRoles, ["expression", "right"]);
  assert.deepEqual(details.outputs, [0, 1]);
  const edges = v.svg.children.filter(node => node.attributes.get("class")?.startsWith("grammar-edge"));
  const roleEdge = edges.find(node => node.attributes.get("data-source") === "2"
    && node.attributes.get("data-slot") === "1");
  assert.equal(roleEdge.children[0].textContent, "n2 slot 1 (left) → n1");
  assert.equal(v.svg.dataset.visibleNodes, 3);
  assert.equal(nodes.some(node => Object.hasOwn(node, "referenceTarget")), false);
});

test("Core_Reference applications retain separate ordered occurrences and one shared declaration", () => {
  const v = viewer();
  const nodes = [
    { id: 0, kind: "root", label: "global", isContext: true, context: null, outputs: [] },
    { id: 1, kind: "entity", label: "value", context: 0, outputs: [0] },
    { id: 2, kind: "entity", label: "body []", isContext: true, entityKind: "sequence", context: 0, outputs: [0] },
    { id: 3, kind: "entity", label: "first", context: 2, memberIndex: 0, outputs: [2] },
    { id: 4, kind: "entity", label: "second", context: 2, memberIndex: 1, outputs: [2] },
    ...[3, 4].map((occurrence, index) => ({
      id: 5 + index, kind: "relation", label: "Core_Reference", context: 2,
      group: `read_${index}`, subject: `expression=${occurrence}, declaration=value`,
      boundRoles: ["expression", "declaration"], unboundRoles: [],
      outputs: [2, occurrence, 1], outputRoles: ["owner", "expression", "declaration"],
    })),
  ];
  v.load({ root: 0, nodes, edges: 10, fingerprint: "reads" }, 1);
  assert.deepEqual(Array.from(v.incoming.get(1)), [5, 6]);
  assert.notEqual(v.byId.get(5).outputs[1], v.byId.get(6).outputs[1]);
  assert.equal(v.byId.get(3).memberIndex, 0);
  assert.equal(v.byId.get(4).memberIndex, 1);
  assert.equal(v.layout(nodes).positions.size, nodes.length);
  assert.equal(nodes.some(node => node.entityKind === "ref"), false);
});

test("Nod diagram selection uses a named role and tolerates a diagram with no class arguments", () => {
  const app = fs.readFileSync(path.join(__dirname, "app.js"), "utf8");
  const prefix = app.slice(0, app.indexOf("\nfunction selectView"));
  const context = {
    document: { getElementById() { return {}; } },
    FrozenGraphViewer: class {
      load(data, initial) { this.data = data; this.initial = initial; }
    },
  };
  const { showDiagram, diagram } = vm.runInNewContext(prefix + "\n({showDiagram, diagram});", context);
  showDiagram({ root: 0, nodes: [
    { id: 0, kind: "root" },
    { id: 1, kind: "entity", isContext: true },
    { id: 2, kind: "relation", label: "Core_Class", arguments: [{ role: "class", target: 1 }] },
  ] });
  assert.equal(diagram.initial, 1);
  showDiagram({ root: 0, nodes: [
    { id: 0, kind: "root" },
    { id: 2, kind: "relation", label: "Core_Class", arguments: [] },
  ] });
  assert.equal(diagram.initial, 0);
});

test("zoom preserves its anchor and fit uses viewport aspect ratio", () => {
  const v = viewer();
  v.data = {};
  v.bounds = { x: 0, y: 0, width: 1200, height: 900 };
  v.fit();
  const center = v.view.x + v.view.width / 2;
  const initialWidth = v.view.width;
  v.zoom(2);
  assert.ok(v.view.width < initialWidth);
  assert.equal(v.view.x + v.view.width / 2, center);
  assert.equal(v.view.width / v.view.height, 900 / 500);
});

test("Bridges defaults remain unchanged when no labels are supplied", () => {
  const v = new Viewer({ svg: { addEventListener() {} } });
  assert.equal(v.relationKind, "requirement");
  assert.equal(v.relationLabel, "Req");
  assert.equal(v.graphLabel, "frozen");
});

test("clearing an edited graph removes stale display metadata and selection", () => {
  const v = viewer();
  v.data = {};
  v.selected = 9;
  v.svg.dataset.visibleNodes = "68";
  v.clear("Input changed");
  assert.equal(v.data, null);
  assert.equal(v.selected, null);
  assert.equal(v.svg.dataset.visibleNodes, "0");
  assert.equal(v.svg.dataset.mode, "empty");
  assert.equal(v.status.textContent, "Input changed");
});
