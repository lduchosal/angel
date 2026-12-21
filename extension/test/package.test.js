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

const fs = require("node:fs");

/**
 * @param {string} name fichier de src/
 * @returns {string} son contenu
 */
function source(name) {
  return fs.readFileSync(path.join(ROOT, "src", name), "utf8");
}

test("R-EXT-7, R-EXT-15 : côté serveur, démarrage, espace approuvé, aucun raccourci", () => {
  assert.deepEqual(manifest.extensionKind, ["workspace"]);
  assert.deepEqual(manifest.activationEvents, ["onStartupFinished"]);
  assert.deepEqual(manifest.capabilities, {
    untrustedWorkspaces: { supported: false },
    virtualWorkspaces: false,
  });
  assert.equal(Object.hasOwn(manifest.contributes, "keybindings"), false);
  assert.equal(manifest.engines.vscode, "^1.90.0");
});

test("R-EXT-9 : réglages de portée machine", () => {
  const properties = Object.entries(manifest.contributes.configuration.properties);
  assert.deepEqual(
    properties.map(([name]) => name),
    [
      "angel.url",
      "angel.tokenFile",
      "angel.approveOrigin",
      "angel.refreshSeconds",
      "angel.notifications",
    ],
  );
  for (const [name, property] of properties) {
    assert.equal(/** @type {any} */ (property).scope, "machine", name);
  }
});

test("R-EXT-2, R-EXT-5 : ni signer, ni approuver, ni refuser, ni déposer", () => {
  const titles = manifest.contributes.commands.map(
    (/** @type {{title: string}} */ c) => c.title,
  );
  for (const title of titles) {
    assert.doesNotMatch(title, /^(signer|approuver|refuser|déposer)/i, title);
  }
  assert.deepEqual(
    manifest.contributes.commands.map(
      (/** @type {{command: string}} */ c) => c.command,
    ),
    [
      "angel.open",
      "angel.output",
      "angel.cancel",
      "angel.copyId",
      "angel.refresh",
      "angel.openNext",
      "angel.settings",
    ],
  );
});

test("R-EXT-6 : seulement les routes requests du MCP", () => {
  const api = source("api.js");
  const routes = (api.match(/`\/client\/v1\/[^`]*`|"\/client\/v1\/[^"]*"/g) ?? []).map(
    (route) => route.slice(1, -1).replace(/\$\{[^}]*\}/g, "X"),
  );
  assert.deepEqual(routes.sort(), [
    "/client/v1/requests",
    "/client/v1/requests/X/cancel",
    "/client/v1/requests/X/output?offset=X",
  ]);
  assert.equal(api.includes('"POST", "/client/v1/requests"'), false);
});

test("R-EXT-8 : config, api et store n'importent pas vscode", () => {
  for (const name of ["config.js", "api.js", "store.js"]) {
    assert.doesNotMatch(source(name), /require\("vscode"\)/, name);
  }
});

test("R-EXT-4 : ni motif ni diff affichés", () => {
  const { checkRequest } = require("../src/store.js");
  const { request } = require("./support.js");
  const kept = checkRequest(request({ reason: "motif", diff: "--- a" }));
  assert.equal(Object.hasOwn(kept ?? {}, "reason"), false);
  assert.equal(Object.hasOwn(kept ?? {}, "diff"), false);
});

test("R-EXT-22, R-EXT-32, R-EXT-35 : README", () => {
  const readme = fs.readFileSync(path.join(ROOT, "README.md"), "utf8");
  assert.match(readme, /## Vérifiez l'adresse avant de signer/);
  assert.match(readme, /angel-mcp 1\.0\.0 ou plus récent/);
  assert.match(readme, /## Éviter la confirmation de code-server/);
  assert.match(readme, /link-protection-trusted-domains/);
});
