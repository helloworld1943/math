"use strict";

class NodProject {
  constructor(files = {"main.nod": "package main {\n}\n"}, folders = []) {
    if (!files || typeof files !== "object" || Array.isArray(files) || !Array.isArray(folders))
      throw new Error("A project needs a file-to-source map and a folder list.");
    this.files = new Map();
    this.folders = new Set();
    for (const folder of [...folders].sort()) this.addFolder(folder);
    for (const [path, source] of Object.entries(files)) this.addFile(path, source);
    if (!this.files.has("main.nod")) throw new Error("A project must contain main.nod.");
  }

  static path(value) {
    if (typeof value !== "string" || !value || value.length > 255 || value !== value.trim()
        || /[\\:\x00-\x1f\x7f]/.test(value)
        || value.split("/").some(part => !part || part === "." || part === ".."))
      throw new Error("Use a relative path without empty segments, '..', backslashes, or colons.");
    return value;
  }

  static fromState(state) {
    if (!state || typeof state !== "object" || state.version !== 1
        || !Object.hasOwn(state, "files") || !Object.hasOwn(state, "folders")
        || !state.files || typeof state.files !== "object" || Array.isArray(state.files)
        || !Array.isArray(state.folders))
      throw new Error("Unsupported project format: expected version 1, files, and folders.");
    return new NodProject(state.files, state.folders);
  }

  parents(path) {
    const parts = path.split("/");
    return parts.slice(0, -1).map((_, index) => parts.slice(0, index + 1).join("/"));
  }

  validateTarget(path) {
    NodProject.path(path);
    if (this.files.has(path) || this.folders.has(path)) throw new Error(`'${path}' already exists.`);
    for (const parent of this.parents(path))
      if (this.files.has(parent)) throw new Error(`'${parent}' is a file, not a folder.`);
  }

  addFile(path, source = "package library {\n}\n") {
    this.validateTarget(path);
    if (!path.endsWith(".nod")) throw new Error("Source filenames must end in .nod.");
    if (typeof source !== "string") throw new Error("File contents must be source text.");
    if (this.files.size >= 33) throw new Error("A project supports main.nod and up to 32 additional files.");
    for (const parent of this.parents(path)) this.folders.add(parent);
    this.files.set(path, source);
  }

  addFolder(path) {
    this.validateTarget(path);
    for (const parent of this.parents(path)) this.folders.add(parent);
    this.folders.add(path);
  }

  setFile(path, source) {
    if (!this.files.has(path)) throw new Error(`Unknown source file '${path}'.`);
    if (typeof source !== "string") throw new Error("File contents must be source text.");
    this.files.set(path, source);
  }

  rename(path, target) {
    if (path === "main.nod") throw new Error("main.nod is the fixed entry file and cannot be renamed.");
    if (!this.files.has(path) && !this.folders.has(path)) throw new Error(`Unknown path '${path}'.`);
    this.validateTarget(target);
    if (this.files.has(path) && !target.endsWith(".nod")) throw new Error("Source filenames must end in .nod.");
    if (target.startsWith(path + "/")) throw new Error("A folder cannot be moved inside itself.");
    const remap = name => name === path || name.startsWith(path + "/") ? target + name.slice(path.length) : name;
    const next = new NodProject(
      Object.fromEntries([...this.files].map(([name, source]) => [remap(name), source])),
      [...this.folders].map(remap),
    );
    this.files = next.files;
    this.folders = next.folders;
    return remap;
  }

  remove(path) {
    if (path === "main.nod") throw new Error("main.nod is the fixed entry file and cannot be deleted.");
    if (!this.files.has(path) && !this.folders.has(path)) throw new Error(`Unknown path '${path}'.`);
    const inside = name => name === path || name.startsWith(path + "/");
    for (const name of this.files.keys()) if (inside(name)) this.files.delete(name);
    for (const name of this.folders) if (inside(name)) this.folders.delete(name);
  }

  state() {
    return {files: Object.fromEntries([...this.files].sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)),
      folders: [...this.folders].sort()};
  }

  payload() {
    const {files} = this.state();
    return {source: files["main.nod"], sources: Object.fromEntries(Object.entries(files).filter(([name]) => name !== "main.nod"))};
  }

  snapshot() {
    return JSON.stringify(this.payload());
  }
}
