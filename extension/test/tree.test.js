// @ts-check
// Vue « Demandes » et journal (specification-extension.md §5.1, §5.5) : T-EXT-6,
// T-EXT-12, R-EXT-13.

const assert = require("node:assert/strict");
const { test } = require("node:test");
const {
  MAX_BYTES,
  MISSING,
  OutputProvider,
  checkOutput,
  keepEnd,
} = require("../src/output.js");
const { Store, checkRequest } = require("../src/store.js");
const { RequestTree, tooltip } = require("../src/tree.js");
const { IDS, fakeVscode, request } = require("./support.js");

const NOW = Date.parse("2026-01-15T10:00:00Z");

/**
 * @param {Record<string, unknown>[]} items demandes reçues
 * @returns {{vscode: any, tree: RequestTree}} la vue, avec ces demandes
 */
function treeOf(items) {
  const vscode = fakeVscode();
  const store = new Store();
  store.update(items.map((item) => /** @type {any} */ (checkRequest(request(item)))));
  return { vscode, tree: new RequestTree(vscode, store, () => NOW) };
}

test("R-EXT-13 : aucune demande", () => {
  const { tree } = treeOf([]);
  const roots = tree.getChildren();
  assert.deepEqual(
    roots.map((n) => tree.getTreeItem(n).label),
    ["Aucune demande"],
  );
  assert.deepEqual(tree.getChildren(roots[0]), []);
});

test("R-EXT-13 : groupes vides masqués ; ouverts sauf « Terminées »", () => {
  const { tree } = treeOf([{ id: IDS[0] }, { id: IDS[1], status: "done" }]);
  const roots = tree.getChildren();
  const items = roots.map((n) => tree.getTreeItem(n));
  assert.deepEqual(
    items.map((i) => [i.label, i.collapsibleState]),
    [
      ["À signer", 2],
      ["Terminées", 1],
    ],
  );
  const [line] = tree.getChildren(roots[0]).map((n) => tree.getTreeItem(n));
  assert.equal(line.label, "#1400 deploy-web, web1.example.org, simulation");
  assert.equal(line.description, "30 min");
  assert.equal(/** @type {any} */ (line.iconPath).id, "key");
  assert.equal(line.contextValue, "request:pending:run");
  assert.deepEqual(line.command, {
    command: "angel.open",
    title: "Ouvrir",
    arguments: [IDS[0]],
  });
  const [done] = tree.getChildren(roots[1]).map((n) => tree.getTreeItem(n));
  assert.equal(done.description, "terminée");
  assert.equal(done.command, undefined);
});

test("R-EXT-11 : réglages manquants montrés, avec un bouton vers les réglages", () => {
  const { vscode, tree } = treeOf([{}]);
  tree.show(["angel.tokenFile : chemin absolu du fichier du jeton"]);
  const items = tree.getChildren().map((n) => tree.getTreeItem(n));
  assert.deepEqual(
    items.map((i) => [i.label, i.command?.command]),
    [
      ["angel.tokenFile : chemin absolu du fichier du jeton", undefined],
      ["Ouvrir les réglages", "angel.settings"],
    ],
  );
  assert.equal(vscode.EventEmitter === tree.changed.constructor, true);
});

test("T-EXT-6 : résumé avec lien Markdown, $(key), HTML et caractères bidirectionnels", () => {
  const summary = "[clic](https://example.net) $(key) <b>gras</b> a\u202eb";
  const { tree } = treeOf([
    {
      summary,
      status: "failed",
      error: { code: "x", message: "<i>e</i>" },
      approved_by: "alice",
    },
  ]);
  const [group] = tree.getChildren();
  const [line] = tree.getChildren(group).map((n) => tree.getTreeItem(n));
  assert.equal(
    line.label,
    "#1400 [clic](https://example.net) $(key) <b>gras</b> a⟨U+202E⟩b",
  );
  assert.equal(typeof line.tooltip, "string");
  assert.match(String(line.tooltip), /Résumé : \[clic\]\(https:\/\/example\.net\)/);
  assert.match(String(line.tooltip), /Erreur : <i>e<\/i>/);
  assert.match(String(line.tooltip), /Signée par : alice/);
});

test("infobulle complète, en texte simple", () => {
  const checked = /** @type {any} */ (
    checkRequest(
      request({
        status: "done",
        result: { warnings: [{ code: "w", message: "révision 12" }] },
      }),
    )
  );
  assert.equal(
    tooltip(checked),
    [
      "Type : run",
      "Tâche : #1400",
      "Résumé : deploy-web, web1.example.org, simulation",
      "État : terminée",
      "Déposée : 2026-01-15T10:00:00Z",
      "Expire : 2026-01-15T10:30:00Z",
      "Avertissement : révision 12",
    ].join("\n"),
  );
  assert.equal(tooltip({ ...checked, expires_at: null }).includes("Expire"), false);
});

test("journal reçu contrôlé", () => {
  assert.deepEqual(checkOutput({ text: "a", next_offset: 1, complete: false }), {
    text: "a",
    next_offset: 1,
    complete: false,
  });
  for (const body of [
    null,
    "a",
    { text: 1, next_offset: 1, complete: false },
    { text: "a", next_offset: 1.5, complete: false },
    { text: "a", next_offset: -1, complete: false },
    { text: "a", next_offset: 1, complete: "non" },
  ]) {
    assert.equal(checkOutput(body), null);
  }
});

test("T-EXT-12 : journal de 3 Mio, début signalé absent", () => {
  const text = `${"a".repeat(3 * 1024 * 1024 - 3)}fin`;
  const kept = keepEnd(text);
  assert.ok(kept.startsWith(MISSING));
  assert.ok(kept.endsWith("fin"));
  assert.equal(Buffer.byteLength(kept), MAX_BYTES);
  assert.equal(keepEnd("court"), "court");
});

test("T-EXT-12, R-EXT-19 : journal qui avance, suite ajoutée jusqu'à la fin", async () => {
  const vscode = fakeVscode();
  const parts = [
    { text: "un\n", next_offset: 3, complete: false },
    { text: "deux\u202e\n", next_offset: 8, complete: true },
  ];
  /** @type {number[]} */
  const offsets = [];
  const provider = new OutputProvider(
    vscode,
    {
      output: async (_id, offset) => {
        offsets.push(offset);
        const part = parts.shift();
        if (part === undefined) {
          throw new Error("plus rien");
        }
        return part;
      },
    },
    () => 1,
  );
  await provider.open(IDS[0]);
  const uri = provider.uri(IDS[0]);
  assert.equal(provider.provideTextDocumentContent(uri), "un\n");
  while (!provider.logs.get(IDS[0])?.complete) {
    await new Promise((resolve) => setTimeout(resolve, 2));
  }
  assert.equal(provider.provideTextDocumentContent(uri), "un\ndeux⟨U+202E⟩\n");
  assert.deepEqual(offsets, [0, 3]);
  assert.equal(provider.timers.size, 0);
  await provider.open(IDS[0]);
  assert.deepEqual(offsets, [0, 3]);
  assert.equal(provider.provideTextDocumentContent(provider.uri(IDS[1])), "");
});

test("T-EXT-13 : journal arrêté, aucune lecture ni minuteur ne reste", async () => {
  const vscode = fakeVscode();
  let calls = 0;
  const provider = new OutputProvider(
    vscode,
    {
      output: async () => {
        calls += 1;
        throw new Error("panne");
      },
    },
    () => 60_000,
  );
  await provider.open(IDS[0]);
  assert.equal(provider.timers.size, 1);
  provider.dispose();
  assert.equal(provider.timers.size, 0);
  await provider.follow(IDS[0]);
  assert.equal(calls, 1);
});
