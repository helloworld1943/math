"use strict";

class FrozenGraphViewer {
  constructor({svg, status, details, count, onSelect,
    relationKind = "requirement", relationLabel = "Req", graphLabel = "frozen"}) {
    this.svg = svg; this.status = status; this.details = details; this.count = count;
    this.onSelect = onSelect; this.data = null; this.selected = null;
    this.relationKind = relationKind; this.relationLabel = relationLabel; this.graphLabel = graphLabel;
    this.isStale = false;
    this.byId = new Map(); this.incoming = new Map(); this.focused = false;
    this.view = {x: 0, y: 0, width: 1100, height: 500}; this.bounds = {...this.view};
    this.drag = null;
    svg.addEventListener("wheel", event => {
      if (!this.data) return;
      event.preventDefault();
      this.zoom(event.deltaY < 0 ? 1.2 : 1 / 1.2, event.clientX, event.clientY);
    }, {passive: false});
    svg.addEventListener("pointerdown", event => {
      if (!this.data || event.button !== 0 || event.target.closest("[data-graph-node]")) return;
      this.drag = {x: event.clientX, y: event.clientY, view: {...this.view}, moved: false};
      svg.setPointerCapture(event.pointerId);
    });
    svg.addEventListener("pointermove", event => {
      if (!this.drag) return;
      const rect = svg.getBoundingClientRect();
      this.drag.moved = true;
      this.view.x = this.drag.view.x - (event.clientX - this.drag.x) * this.drag.view.width / rect.width;
      this.view.y = this.drag.view.y - (event.clientY - this.drag.y) * this.drag.view.height / rect.height;
      this.applyView();
    });
    const release = () => { this.drag = null; };
    svg.addEventListener("pointerup", release); svg.addEventListener("pointercancel", release);
    svg.addEventListener("keydown", event => {
      if (!this.data || event.target !== svg) return;
      if (["+", "=", "-"].includes(event.key)) {
        event.preventDefault(); this.zoom(event.key === "-" ? 1 / 1.3 : 1.3);
      } else if (event.key === "0") { event.preventDefault(); this.fit(); }
      else if (event.key.startsWith("Arrow")) {
        event.preventDefault();
        this.view.x += event.key === "ArrowRight" ? this.view.width / 8 : event.key === "ArrowLeft" ? -this.view.width / 8 : 0;
        this.view.y += event.key === "ArrowDown" ? this.view.height / 8 : event.key === "ArrowUp" ? -this.view.height / 8 : 0;
        this.applyView();
      }
    });
  }

  element(tag, attributes = {}, text) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
    if (text !== undefined) node.textContent = text;
    return node;
  }

  clear(message = "No accepted grammar/build graph yet.") {
    this.data = null; this.selected = null; this.byId.clear(); this.incoming.clear();
    this.drag = null;
    this.svg.dataset.visibleNodes = "0"; this.svg.dataset.totalNodes = "0"; this.svg.dataset.mode = "empty";
    this.svg.replaceChildren(); this.details.textContent = "Select a graph node.";
    this.count.textContent = `No ${this.graphLabel} graph`; this.status.textContent = message;
  }

  stale() {
    this.isStale = true;
    if (this.data) this.status.textContent = "Previous frozen graph — NOT current. Check composition again after your edits.";
  }

  load(data, initialSelection = null) {
    this.data = data; this.byId = new Map(data.nodes.map(node => [node.id, node]));
    this.isStale = false;
    this.incoming = new Map(data.nodes.map(node => [node.id, []]));
    for (const node of data.nodes) for (const target of node.outputs) this.incoming.get(target).push(node.id);
    this.selected = initialSelection ?? data.nodes.find(node => node.kind === "entity")?.id ?? data.root;
    this.focused = data.nodes.length > 300;
    this.status.textContent = `${data.nodes.length} ${this.graphLabel} nodes, ${data.edges} physical links. `
      + (this.focused ? "Large graph: selected-node neighborhood shown; use Show all for the complete graph." : "Complete grammar/build output shown.")
      + " No semantic judgments or runtime calls are included.";
    this.count.textContent = `${data.nodes.filter(node => node.kind === "entity").length} entities / `
      + `${data.nodes.filter(node => node.kind === this.relationKind).length} ${this.relationLabel} facts / 1 root`;
    this.render(); this.inspect(this.selected); this.fit();
  }

  inspect(id) {
    const node = this.byId.get(id);
    if (!node) return;
    this.selected = id;
    this.details.textContent = JSON.stringify({...node, incoming: this.incoming.get(id),
      fingerprint: this.data.fingerprint}, null, 2);
    if (this.focused) { this.render(); this.fit(); }
    else this.highlight();
    this.onSelect?.(node);
  }

  highlight() {
    const node = this.byId.get(this.selected);
    if (!node) return;
    const outputs = new Set(node.outputs), inputs = new Set(this.incoming.get(node.id));
    for (const group of this.svg.querySelectorAll("[data-graph-node]")) {
      const id = Number(group.dataset.graphNode);
      group.setAttribute("aria-pressed", String(id === node.id));
      group.classList.toggle("output-target", id !== node.id && outputs.has(id));
      group.classList.toggle("input-source", id !== node.id && inputs.has(id));
      group.dataset.connection = id === node.id ? "selected" : outputs.has(id) ? "output" : inputs.has(id) ? "input" : "";
    }
    for (const edge of this.svg.querySelectorAll(".grammar-edge")) {
      const outgoing = Number(edge.dataset.source) === node.id;
      const incoming = Number(edge.dataset.target) === node.id;
      edge.classList.toggle("selected-output", outgoing);
      edge.classList.toggle("selected-input", incoming);
      edge.setAttribute("marker-end", `url(#${outgoing ? "grammar-arrow-output" : incoming ? "grammar-arrow-input" : "grammar-arrow"})`);
      if (outgoing || incoming) this.svg.append(edge);
    }
    // Keep colored links behind nodes even when promoted over unrelated links.
    for (const group of this.svg.querySelectorAll("[data-graph-node]")) this.svg.append(group);
  }

  showAll() { if (this.data) { this.focused = false; this.render(); this.fit(); } }
  neighborhood() { if (this.data) { this.focused = true; this.render(); this.fit(); } }

  layout(nodes) {
    const positions = new Map(), boxes = [];
    const relationKind = this.relationKind || "requirement";
    if (!nodes.some(node => node.isContext)) {
      const columns = [["root", 70], ["entity", 360], [relationKind, 850]];
      const height = Math.max(420, ...columns.map(([kind]) =>
        nodes.filter(node => node.kind === kind).length * 64 + 80));
      for (const [kind, x] of columns) {
        const items = nodes.filter(node => node.kind === kind);
        items.forEach((node, index) => positions.set(node.id,
          {x, y: height / 2 + (index - (items.length - 1) / 2) * 64, width: kind === relationKind ? 350 : 230}));
      }
      return {positions, boxes, bounds: {x: 25, y: 0, width: 1210, height}};
    }
    const children = new Map();
    for (const node of nodes) {
      const parent = node.context ?? null;
      if (!children.has(parent)) children.set(parent, []);
      children.get(parent).push(node);
    }
    const measure = id => {
      const members = children.get(id) || [];
      const ordinary = members.filter(node => !node.isContext);
      const left = ordinary.filter(node => node.kind !== relationKind);
      const right = ordinary.filter(node => node.kind === relationKind);
      const nested = members.filter(node => node.isContext).map(node => ({node, size: measure(node.id)}));
      const rows = Math.max(left.length, right.length);
      return {left, right, nested, width: Math.max(740, ...nested.map(child => child.size.width + 48)),
        height: 80 + rows * 64 + nested.reduce((sum, child) => sum + child.size.height + 24, 0)};
    };
    const place = (id, size, x, y) => {
      if (id !== null) {
        boxes.push({id, x, y, width: size.width, height: size.height});
        positions.set(id, {x: x + 20, y: y + 30, width: 270});
      }
      for (const [column, items] of [[0, size.left], [1, size.right]]) {
        items.forEach((node, index) => positions.set(node.id,
          {x: x + 24 + column * 320, y: y + 92 + index * 64, width: column ? 350 : 270}));
      }
      let nextY = y + 80 + Math.max(size.left.length, size.right.length) * 64;
      for (const child of size.nested) {
        place(child.node.id, child.size, x + 24, nextY);
        nextY += child.size.height + 24;
      }
    };
    const size = measure(null);
    place(null, size, 25, 0);
    return {positions, boxes, bounds: {x: 0, y: 0, width: size.width + 50, height: size.height + 35}};
  }

  render() {
    if (!this.data) return;
    const visible = new Set([this.selected]);
    if (this.focused) {
      const node = this.byId.get(this.selected);
      for (const target of node.outputs) visible.add(target);
      for (const source of this.incoming.get(this.selected)) {
        visible.add(source);
        for (const target of this.byId.get(source).outputs) visible.add(target);
      }
      for (const id of [...visible]) {
        let parent = this.byId.get(id).context;
        while (parent !== undefined && parent !== null) {
          visible.add(parent);
          parent = this.byId.get(parent).context;
        }
      }
    }
    const nodes = this.focused ? this.data.nodes.filter(node => visible.has(node.id)) : this.data.nodes;
    this.svg.replaceChildren();
    const defs = this.element("defs");
    for (const [id, color] of [["grammar-arrow", "#829b8c"], ["grammar-arrow-output", "#b87912"], ["grammar-arrow-input", "#8050b5"]]) {
      const marker = this.element("marker",
        {id, markerWidth: 7, markerHeight: 7, refX: 6, refY: 3, orient: "auto"});
      marker.append(this.element("path", {d: "M0 0 L0 6 L6 3 z", fill: color}));
      defs.append(marker);
    }
    this.svg.append(defs);
    const {positions, boxes, bounds} = this.layout(nodes);
    for (const box of boxes) {
      this.svg.append(this.element("rect", {
        x: box.x, y: box.y, width: box.width, height: box.height, rx: 12,
        class: "grammar-context-boundary", "data-context-boundary": box.id,
      }));
    }
    for (const node of nodes) {
      const from = positions.get(node.id);
      node.outputs.forEach((target, slot) => {
        const to = positions.get(target);
        if (!to) return;
        const start = from.x, end = to.x + to.width;
        const path = this.element("path", {
          d: `M${start} ${from.y} C${(start + end) / 2} ${from.y} ${(start + end) / 2} ${to.y} ${end} ${to.y}`,
          class: `grammar-edge ${target === this.data.root ? "root-link" : ""}`,
          "marker-end": "url(#grammar-arrow)", "data-source": node.id, "data-target": target, "data-slot": slot,
        });
        path.append(this.element("title", {}, `n${node.id} slot ${slot} (${node.outputRoles?.[slot] || "output"}) → n${target}`));
        this.svg.append(path);
      });
    }
    for (const node of nodes) {
      const p = positions.get(node.id);
      const group = this.element("g", {class: `grammar-node ${node.kind}${node.isContext ? " context" : ""}${node.entityKind === "ref" ? " reference" : ""}`,
        transform: `translate(${p.x},${p.y - 22})`, "data-graph-node": node.id,
        tabindex: 0, role: "button", "aria-pressed": String(node.id === this.selected),
        "aria-label": `Inspect ${node.kind} n${node.id} ${node.label}`});
      group.append(this.element("rect", {width: p.width, height: 44, rx: 6}));
      const label = node.kind === this.relationKind
        ? `${node.label}(${node.subject})` : node.label;
      group.append(this.element("text", {x: 10, y: 17}, `n${node.id} / ${node.kind}`),
        this.element("text", {x: 10, y: 33}, (node.isContext ? "context " : "") + (label.length > 43 ? label.slice(0, 40) + "..." : label)),
        this.element("title", {}, label));
      group.addEventListener("click", () => this.inspect(node.id));
      group.addEventListener("keydown", event => {
        if (["Enter", " "].includes(event.key)) { event.preventDefault(); this.inspect(node.id); }
      });
      this.svg.append(group);
    }
    this.bounds = bounds;
    this.svg.dataset.visibleNodes = nodes.length; this.svg.dataset.totalNodes = this.data.nodes.length;
    this.svg.dataset.mode = this.focused ? "neighborhood" : "all";
    this.highlight();
    this.status.textContent = `${this.isStale ? "Previous graph — NOT current. " : ""}`
      + `${nodes.length}/${this.data.nodes.length} ${this.graphLabel} nodes displayed (${this.focused ? "selected neighborhood" : "complete graph"}). `
      + `${this.data.edges} physical links in the full snapshot. `
      + (boxes.length ? "Nested boxes are opaque source contexts. " : "")
      + "Arrows are graph links, not checker/RT calls.";
  }

  applyView() { this.svg.setAttribute("viewBox", `${this.view.x} ${this.view.y} ${this.view.width} ${this.view.height}`); }

  fit() {
    if (!this.data) return;
    const rect = this.svg.getBoundingClientRect();
    const ratio = rect.width > 0 && rect.height > 0 ? rect.width / rect.height : 2;
    const width = Math.max(this.bounds.width, this.bounds.height * ratio);
    const height = width / ratio;
    this.view = {x: this.bounds.x - (width - this.bounds.width) / 2,
      y: this.bounds.y - (height - this.bounds.height) / 2, width, height};
    this.applyView();
  }

  zoom(factor, clientX, clientY) {
    if (!this.data) return;
    const rect = this.svg.getBoundingClientRect();
    const px = clientX === undefined ? 0.5 : (clientX - rect.left) / rect.width;
    const py = clientY === undefined ? 0.5 : (clientY - rect.top) / rect.height;
    const maximum = Math.max(this.bounds.width, this.bounds.height * rect.width / rect.height) * 20;
    const width = Math.min(maximum, Math.max(120, this.view.width / factor));
    const scale = width / this.view.width;
    this.view = {x: this.view.x + this.view.width * px * (1 - scale),
      y: this.view.y + this.view.height * py * (1 - scale), width, height: this.view.height * scale};
    this.applyView();
  }

  find(query) {
    if (!this.data) return false;
    const text = query.trim().toLowerCase();
    if (!text) return false;
    const id = /^n?\d+$/.test(text) ? Number(text.replace(/^n/, "")) : null;
    const node = id !== null ? this.byId.get(id) : this.data.nodes.find(item =>
      item.label.toLowerCase() === text || item.symbol?.toLowerCase() === text)
      || this.data.nodes.find(item => `${item.label} ${item.subject || ""}`.toLowerCase().includes(text));
    if (!node) { this.status.textContent = `No graph node matches "${query}".`; return false; }
    this.inspect(node.id);
    if (!this.focused) {
      this.neighborhood();
    }
    this.status.textContent = `${this.isStale ? "Previous graph — NOT current. " : ""}`
      + `Selected n${node.id} / ${node.label}. Showing its actual graph neighborhood.`;
    return true;
  }
}
