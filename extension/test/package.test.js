// @ts-check
// Le .vsix livré (R-EXT-33, R-EXT-34) : seulement les fichiers de la section 3.1.

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { test } = require("node:test");
const manifest = require("../package.json");

const ROOT = path.join(__dirname, "..");
const ALLOWED =
  /^(package\.json|README\.md|LICENSE|media\/angel\.svg|src\/[a-z]+\.js)$/;

test("R-EXT-34 : le .vsix ne contient que les fichiers de la section 3.1", () => {
  const vsce = path.join(ROOT, "node_modules", ".bin", "vsce");
  const listed = execFileSync(vsce, ["ls", "--no-dependencies"], {
    cwd: ROOT,
    encoding: "utf8",
  })
    .split("\n")
    .filter((line) => line !== "");
  assert.deepEqual(
    listed.filter((file) => !ALLOWED.test(file)),
    [],
  );
  for (const required of ["package.json", "README.md", "LICENSE", "src/extension.js"]) {
    assert.ok(listed.includes(required), required);
  }
});

test("R-EXT-33 : publisher du commanditaire, aucune place de marché", () => {
  assert.equal(manifest.publisher, "lduchosal");
  assert.equal(manifest.private, true);
  assert.equal(manifest.scripts.package.includes("publish"), false);
});
