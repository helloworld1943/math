const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {test} = require("node:test");
const {runInNewContext} = require("node:vm");
const {join} = require("node:path");

const Viewer = runInNewContext(
  readFileSync(join(__dirname, "grammar_graph.js"), "utf8") + "\nFrozenGraphViewer",
);

function element(dataset) {
  const classes = new Set(), attributes = {};
  return {
    dataset, classes, attributes,
    classList: {toggle(name, active) { if (active) classes.add(name); else classes.delete(name); }},
    setAttribute(name, value) { attributes[name] = value; },
  };
}

function graph() {
  const nodes = [0, 1, 2, 3].map(id => element({graphNode: String(id)}));
  const edges = [[1, 0], [2, 1], [3, 1]].map(([source, target]) =>
    element({source: String(source), target: String(target)}));
  const viewer = {
    selected: 1,
    byId: new Map([[0, {id: 0, outputs: []}], [1, {id: 1, outputs: [0]}],
      [2, {id: 2, outputs: [1]}], [3, {id: 3, outputs: [1]}]]),
    incoming: new Map([[0, [1]], [1, [2, 3]], [2, []], [3, []]]),
    svg: {querySelectorAll(selector) { return selector === ".grammar-edge" ? edges : nodes; }, append() {}},
  };
  return {viewer, nodes, edges};
}

test("selection marks every direct output and input with different roles", () => {
  const {viewer, nodes, edges} = graph();
  Viewer.prototype.highlight.call(viewer);
  assert.equal(nodes[1].dataset.connection, "selected");
  assert.equal(nodes[0].dataset.connection, "output");
  assert.equal(nodes[2].dataset.connection, "input");
  assert.equal(nodes[3].dataset.connection, "input");
  assert.ok(edges[0].classes.has("selected-output"));
  assert.ok(edges[1].classes.has("selected-input"));
  assert.ok(edges[2].classes.has("selected-input"));
  assert.equal(edges[0].attributes["marker-end"], "url(#grammar-arrow-output)");
  assert.equal(edges[1].attributes["marker-end"], "url(#grammar-arrow-input)");
});

test("changing selection clears old colors and uses the new physical adjacency", () => {
  const {viewer, nodes, edges} = graph();
  Viewer.prototype.highlight.call(viewer);
  viewer.selected = 2;
  Viewer.prototype.highlight.call(viewer);
  assert.equal(nodes[2].dataset.connection, "selected");
  assert.equal(nodes[1].dataset.connection, "output");
  assert.equal(nodes[0].dataset.connection, "");
  assert.equal(nodes[3].dataset.connection, "");
  assert.ok(!nodes[3].classes.has("input-source"));
  assert.ok(!edges[2].classes.has("selected-input"));
  assert.equal(edges[2].attributes["marker-end"], "url(#grammar-arrow)");
});

test("root selection highlights all incoming entities and no output targets", () => {
  const {viewer, nodes, edges} = graph();
  viewer.selected = 0;
  Viewer.prototype.highlight.call(viewer);
  assert.equal(nodes[0].dataset.connection, "selected");
  assert.equal(nodes[1].dataset.connection, "input");
  assert.ok(nodes.every(node => !node.classes.has("output-target")));
  assert.ok(edges[0].classes.has("selected-input"));
});

test("nested layout places every entity and fact inside its actual context boundary", () => {
  const nodes = [
    {id: 0, kind: "root"},
    {id: 1, kind: "entity", isContext: true, context: null},
    {id: 2, kind: "entity", context: 1},
    {id: 3, kind: "requirement", context: 1},
    {id: 4, kind: "entity", isContext: true, context: 1},
    {id: 5, kind: "entity", context: 4},
    {id: 6, kind: "requirement", context: 4},
  ];
  const layout = Viewer.prototype.layout.call({}, nodes);
  assert.equal(layout.positions.size, nodes.length);
  assert.equal(layout.boxes.length, 2);
  for (const node of nodes.filter(node => node.context)) {
    const box = layout.boxes.find(box => box.id === node.context);
    const position = layout.positions.get(node.id);
    assert.ok(position.x >= box.x && position.x + position.width <= box.x + box.width);
    assert.ok(position.y - 22 >= box.y && position.y + 22 <= box.y + box.height);
  }
  const [outer, inner] = layout.boxes;
  assert.ok(inner.x > outer.x && inner.x + inner.width < outer.x + outer.width);
  assert.ok(inner.y > outer.y && inner.y + inner.height < outer.y + outer.height);
});

test("flat graphs retain the existing column layout without synthetic contexts", () => {
  const layout = Viewer.prototype.layout.call({}, [
    {id: 0, kind: "root"}, {id: 1, kind: "entity"}, {id: 2, kind: "requirement"},
  ]);
  assert.equal(layout.boxes.length, 0);
  assert.equal(layout.positions.get(0).x, 70);
  assert.equal(layout.positions.get(1).x, 360);
  assert.equal(layout.positions.get(2).x, 850);
});
