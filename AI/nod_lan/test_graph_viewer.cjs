"use strict";
const assert = require("node:assert/strict");
const { test } = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "../../bridges_layers/grammar_graph.js"), "utf8");
const Viewer = vm.runInNewContext(source + "\nFrozenGraphViewer;");
function viewer() {
  const attributes = new Map();
  return new Viewer({
    svg: {
      dataset: {},
      addEventListener() {},
      replaceChildren() {},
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
    { id: 2, kind: "entity", context: 1, entityKind: "ref" },
    { id: 3, kind: "relation", context: 0 },
  ];
  const layout = v.layout(nodes);
  assert.equal(layout.positions.size, nodes.length);
  assert.equal(layout.boxes.length, 2);
  for (const point of layout.positions.values()) {
    assert.ok(Number.isFinite(point.x) && Number.isFinite(point.y));
  }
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
