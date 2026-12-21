// @ts-check
// Réglages et jeton (specification-extension.md §4) : T-EXT-1 à T-EXT-4.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const { test } = require("node:test");
const {
  checkSettings,
  machineSetting,
  pageUrl,
  readToken,
} = require("../src/config.js");
const { IDS, ORIGIN, TOKEN, tokenFile } = require("./support.js");

const GOOD = {
  url: "http://127.0.0.1:8750",
  tokenFile: "/usr/local/etc/angel/token",
  approveOrigin: ORIGIN,
  refreshSeconds: 10,
  notifications: true,
};

/**
 * @param {Record<string, unknown>} changes réglages modifiés
 * @returns {import("../src/config.js").Checked} le résultat du contrôle
 */
function check(changes) {
  /** @type {Record<string, unknown>} */
  const values = { ...GOOD, ...changes };
  return checkSettings((key) => values[key]);
}

test("réglages valables", () => {
  assert.deepEqual(check({}), { ok: true, settings: GOOD });
  const ipv6 = check({ url: "http://[::1]:8750/" });
  assert.equal(ipv6.ok && ipv6.settings.url, "http://[::1]:8750");
});

for (const url of [
  "https://127.0.0.1:8750",
  "http://localhost:8750",
  "http://10.0.0.1:8750",
  "http://127.0.0.1.example.org:8750",
  "http://user:pass@127.0.0.1:8750",
  "http://127.0.0.1:8750/client",
  "http://127.0.0.1:8750/?a=1",
  "",
  42,
]) {
  test(`T-EXT-2 : angel.url ${JSON.stringify(url)} refusé`, () => {
    const checked = check({ url });
    assert.equal(checked.ok, false);
    assert.match(checked.ok ? "" : checked.problems.join(), /angel\.url/);
  });
}

test("R-EXT-11 : chaque réglage invalide est nommé", () => {
  const checked = check({
    tokenFile: "token",
    approveOrigin: "http://approve.example.org",
    refreshSeconds: 4,
    notifications: "oui",
  });
  assert.equal(checked.ok, false);
  const problems = checked.ok ? [] : checked.problems;
  for (const key of ["tokenFile", "approveOrigin", "refreshSeconds", "notifications"]) {
    assert.ok(
      problems.some((p) => p.startsWith(`angel.${key}`)),
      key,
    );
  }
  for (const refreshSeconds of [301, 7.5, "10"]) {
    assert.equal(check({ refreshSeconds }).ok, false);
  }
  assert.equal(check({ refreshSeconds: 300 }).ok, true);
  assert.equal(check({ refreshSeconds: 5 }).ok, true);
});

for (const approveOrigin of [
  `${ORIGIN}/`,
  `${ORIGIN}/requests`,
  `${ORIGIN}?a`,
  "https://APPROVE.example.org",
  "javascript:alert(1)",
]) {
  test(`angel.approveOrigin ${approveOrigin} refusée`, () => {
    assert.equal(check({ approveOrigin }).ok, false);
  });
}

test("T-EXT-3 : un réglage du projet est ignoré", () => {
  const section = {
    inspect: () => ({
      defaultValue: "http://127.0.0.1:8750",
      globalValue: undefined,
      workspaceValue: "http://127.0.0.1:9999",
      workspaceFolderValue: "http://127.0.0.1:9999",
    }),
  };
  assert.equal(machineSetting(section, "url"), "http://127.0.0.1:8750");
  const machine = { inspect: () => ({ defaultValue: 10, globalValue: 30 }) };
  assert.equal(machineSetting(machine, "refreshSeconds"), 30);
  assert.equal(machineSetting({ inspect: () => undefined }, "url"), undefined);
});

for (const [name, url] of [
  ["autre origine", `https://approve.example.net/requests/${IDS[0]}`],
  ["http", `http://approve.example.org/requests/${IDS[0]}`],
  ["autre identifiant", `${ORIGIN}/requests/${IDS[1]}`],
  ["paramètre", `${ORIGIN}/requests/${IDS[0]}?next=1`],
  ["fragment", `${ORIGIN}/requests/${IDS[0]}#x`],
  ["javascript:", `javascript:alert("${ORIGIN}/requests/${IDS[0]}")`],
  ["chemin détourné", `${ORIGIN}/requests/../${IDS[0]}`],
  ["identifiants", `https://a@approve.example.org/requests/${IDS[0]}`],
]) {
  test(`T-EXT-1 : page refusée, ${name}`, () => {
    assert.equal(pageUrl(url, ORIGIN, IDS[0]), null);
  });
}

test("T-EXT-1 : la page attendue est acceptée", () => {
  const url = `${ORIGIN}/requests/${IDS[0]}`;
  assert.equal(pageUrl(url, ORIGIN, IDS[0]), url);
});

test("T-EXT-4 : jeton lu", async () => {
  assert.deepEqual(await readToken(tokenFile()), { ok: true, token: TOKEN });
});

for (const [name, file, problem] of [
  ["absent", () => "/nonexistent/angel/token", /illisible ou absent/],
  ["vide", () => tokenFile(""), /vide ou mal formé/],
  ["mal formé", () => tokenFile("a b c d e f g h i j k l m n"), /vide ou mal formé/],
  [
    "lisible par le groupe",
    () => tokenFile(`${TOKEN}\n`, 0o640),
    /groupe ou les autres/,
  ],
  [
    "lisible par les autres",
    () => tokenFile(`${TOKEN}\n`, 0o604),
    /groupe ou les autres/,
  ],
  [
    "un dossier",
    () => fs.mkdtempSync("/tmp/angel-ext-"),
    /illisible ou absent|pas un fichier/,
  ],
]) {
  test(`T-EXT-4 : jeton ${name}, refusé sans le montrer`, async () => {
    const read = await readToken(/** @type {() => string} */ (file)());
    assert.equal(read.ok, false);
    const text = read.ok ? "" : read.problem;
    assert.match(text, /** @type {RegExp} */ (problem));
    assert.equal(text.includes(TOKEN), false);
  });
}

test("T-EXT-4 : un lien symbolique n'est pas suivi", async () => {
  const target = tokenFile();
  const link = `${target}.lien`;
  fs.symlinkSync(target, link);
  const read = await readToken(link);
  assert.equal(read.ok, false);
});
