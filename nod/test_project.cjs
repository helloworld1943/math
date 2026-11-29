const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

const context = vm.createContext({});
vm.runInContext(readFileSync(join(__dirname, "project.js"), "utf8"), context);
const Project = vm.runInContext("NodProject", context);
const plain = value => JSON.parse(JSON.stringify(value));

test("projects keep a fixed entry file and preserve source text", () => {
  const project = new Project();
  project.addFile("src/helpers.nod", "package helpers {}");
  project.setFile("main.nod", "package main {import helpers;}");
  assert.deepEqual(plain(project.payload()), {
    source: "package main {import helpers;}", sources: {"src/helpers.nod": "package helpers {}"},
  });
  assert.deepEqual(plain(project.state().folders), ["src"]);
  assert.throws(() => project.remove("main.nod"), /entry file/);
  assert.throws(() => project.rename("main.nod", "other.nod"), /entry file/);
});

test("relative path validation rejects traversal, absolute paths and ambiguous separators", () => {
  for (const path of ["", "../a.nod", "/a.nod", "a//b.nod", "a/./b.nod", "a/../b.nod",
    "C:/a.nod", "a\\b.nod", "a\nb.nod", "a\u007fb.nod", " a.nod", "a.nod "])
    assert.throws(() => Project.path(path), /relative path/);
  assert.equal(Project.path("src/my file.nod"), "src/my file.nod");
});

test("file/folder collisions are rejected before modifying the project", () => {
  const project = new Project();
  project.addFile("a.nod", "package a {}");
  project.addFile("nested/b.nod", "package b {}");
  const state = JSON.stringify(project.state());
  for (const action of [
    () => project.addFolder("a.nod"),
    () => project.addFile("a.nod/b.nod"),
    () => project.addFile("nested"),
    () => project.addFile("nested/b.nod"),
    () => project.rename("a.nod", "nested"),
    () => project.rename("nested", "nested/child"),
    () => project.rename("a.nod", "no-extension"),
  ]) {
    assert.throws(action);
    assert.equal(JSON.stringify(project.state()), state);
  }
});

test("folder rename moves its descendants and preserves source and sibling files", () => {
  const project = new Project();
  project.addFolder("src/empty");
  project.addFile("src/a.nod", "package a {}");
  project.addFile("src/nested/b.nod", "package b {}");
  project.addFile("src-other/c.nod", "package c {}");
  const remap = project.rename("src", "lib/code");
  assert.equal(remap("src/nested/b.nod"), "lib/code/nested/b.nod");
  assert.equal(remap("src-other/c.nod"), "src-other/c.nod");
  assert.equal(project.files.get("lib/code/a.nod"), "package a {}");
  assert.ok(project.folders.has("lib/code/empty"));
  assert.ok(project.folders.has("lib"));
  assert.ok(project.files.has("src-other/c.nod"));
  assert.ok(!project.folders.has("src"));
});

test("deleting a folder removes only its exact descendants", () => {
  const project = new Project();
  project.addFile("lib/a.nod", "package a {}");
  project.addFile("library/b.nod", "package b {}");
  project.remove("lib");
  assert.ok(!project.files.has("lib/a.nod"));
  assert.ok(project.files.has("library/b.nod"));
  assert.ok(project.files.has("main.nod"));
});

test("project state restores nested and empty folders regardless of their input order", () => {
  const original = new Project();
  original.addFolder("src/nested/empty");
  original.addFile("src/a.nod", "package a {}");
  const state = plain(original.state());
  const restored = Project.fromState({...state, version: 1, folders: state.folders.reverse()});
  assert.deepEqual(plain(restored.state()), plain(original.state()));
});

test("invalid project imports do not invent a main file or accept non-text contents", () => {
  for (const state of [null, {}, {version: 2, files: {}, folders: []},
    {version: 1, folders: []}, {version: 1, files: {}},
    {version: 1, files: {}, folders: []}, {version: 1, files: {"main.nod": 4}, folders: []},
    {version: 1, files: {"main.nod": ""}, folders: [".."]}])
    assert.throws(() => Project.fromState(state));
});

test("source file capacity matches the existing API limit", () => {
  const project = new Project();
  for (let index = 0; index < 32; index++) project.addFile(`src/${index}.nod`, "package extra {}");
  assert.throws(() => project.addFile("overflow.nod"), /32 additional/);
  assert.equal(project.files.size, 33);
});

test("snapshots are independent of selection, folders, and file insertion order", () => {
  const first = new Project();
  first.addFile("b.nod", "package b {}"); first.addFile("a.nod", "package a {}");
  const second = new Project();
  second.addFile("a.nod", "package a {}"); second.addFile("b.nod", "package b {}");
  second.addFolder("empty");
  assert.equal(first.snapshot(), second.snapshot());
  second.setFile("b.nod", "package b {Int n=1;}");
  assert.notEqual(first.snapshot(), second.snapshot());
});

test("filenames are map keys and never inherited object properties", () => {
  const project = new Project();
  project.addFile("__proto__.nod", "package proto {}");
  assert.equal(plain(project.payload()).sources["__proto__.nod"], "package proto {}");
});
