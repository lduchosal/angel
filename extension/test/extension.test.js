// @ts-check
// L'extension activée avec un faux `vscode` et un faux angel-mcp (§10) : T-EXT-1, 3,
// 4, 9, 11, 13, 14, 15.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const {
  IDS,
  ORIGIN,
  TOKEN,
  fakeVscode,
  json,
  loadExtension,
  request,
  serve,
  tokenFile,
} = require("./support.js");

/**
 * @typedef {object} Running
 * @property {any} vscode faux module, avec ce qui a été montré
 * @property {import("../src/extension.js").Controller} controller l'extension
 * @property {typeof import("../src/extension.js")} extension son module
 * @property {import("./support.js").Served} served faux angel-mcp
 * @property {{subscriptions: {dispose: () => void}[]}} context contexte
 */

/**
 * Active l'extension contre un faux angel-mcp.
 * @param {(req: any, res: any) => void} handler réponses d'angel-mcp
 * @param {{answers?: (string | undefined)[], global?: Record<string, unknown>,
 *   workspace?: Record<string, unknown>}} [options] réglages et réponses de l'humain
 * @returns {Promise<Running>} l'extension active
 */
async function running(handler, options = {}) {
  const served = await serve(handler);
  const vscode = fakeVscode({
    answers: options.answers,
    workspace: options.workspace,
    global: {
      url: served.url,
      tokenFile: tokenFile(),
      approveOrigin: ORIGIN,
      ...options.global,
    },
  });
  const extension = loadExtension(vscode);
  const context = { subscriptions: /** @type {{dispose: () => void}[]} */ ([]) };
  const controller = extension.activate(/** @type {any} */ (context));
  await controller.started;
  return { vscode, controller, extension, served, context };
}

/**
 * @param {Running} run extension active
 * @returns {Promise<void>}
 */
async function stop(run) {
  run.extension.deactivate();
  for (const subscription of run.context.subscriptions) {
    subscription.dispose();
  }
  await run.served.close();
}

/**
 * Tout ce que l'extension a montré, en un texte.
 * @param {Running} run extension active
 * @returns {string} messages, journal, vue, barre d'état, ouvertures
 */
function everything(run) {
  const shown = run.vscode.shown;
  const tree = run.controller.tree;
  const lines = tree
    .getChildren()
    .flatMap((/** @type {any} */ group) => [
      tree.getTreeItem(group),
      ...tree.getChildren(group).map((/** @type {any} */ n) => tree.getTreeItem(n)),
    ]);
  return JSON.stringify([
    shown.messages,
    shown.log,
    shown.opened,
    shown.clipboard,
    shown.view.message,
    shown.status.text,
    lines.map((i) => [i.label, i.description, i.tooltip]),
  ]);
}

test("activation : liste lue, badge, barre d'état, notification groupée", async () => {
  const run = await running(json({ requests: [request(), request({ id: IDS[1] })] }));
  try {
    const shown = run.vscode.shown;
    assert.equal(run.served.calls[0].authorization, `Bearer ${TOKEN}`);
    assert.deepEqual(shown.view.badge, { value: 2, tooltip: "2 à signer" });
    assert.equal(shown.status.text, "$(key) 2 à signer");
    assert.deepEqual(
      shown.messages.map((/** @type {any} */ m) => m.text),
      ["2 demandes à signer"],
    );
    assert.deepEqual([...shown.commands.keys()].sort(), [
      "angel.cancel",
      "angel.copyId",
      "angel.open",
      "angel.openNext",
      "angel.output",
      "angel.refresh",
      "angel.settings",
    ]);
    assert.equal(run.context.subscriptions.length, 12);
  } finally {
    await stop(run);
  }
});

test("T-EXT-4, R-EXT-11 : jeton lisible par le groupe, aucun appel", async () => {
  const run = await running(json({ requests: [] }), {
    global: { tokenFile: tokenFile(`${TOKEN}\n`, 0o640) },
  });
  try {
    assert.equal(run.served.calls.length, 0);
    assert.deepEqual(run.controller.tree.problems, [
      "angel.tokenFile : fichier lisible par le groupe ou les autres",
    ]);
    assert.deepEqual(run.vscode.shown.messages, []);
  } finally {
    await stop(run);
  }
});

test("R-EXT-11 : réglage manquant, aucun appel, bouton vers les réglages", async () => {
  const run = await running(json({ requests: [] }), { global: { approveOrigin: "" } });
  try {
    assert.equal(run.served.calls.length, 0);
    assert.match(String(run.controller.tree.problems), /angel\.approveOrigin/);
    await run.vscode.shown.commands.get("angel.settings")();
    assert.deepEqual(run.vscode.shown.executed.at(-1), [
      "workbench.action.openSettings",
      "@ext:lduchosal.angel-code-server",
    ]);
  } finally {
    await stop(run);
  }
});

test("T-EXT-3 : angel.url du projet ignorée", async () => {
  const run = await running(json({ requests: [] }), {
    workspace: { url: "http://127.0.0.1:1", approveOrigin: "https://example.net" },
  });
  try {
    assert.equal(run.served.calls.length, 1);
    assert.equal(run.controller.settings?.approveOrigin, ORIGIN);
  } finally {
    await stop(run);
  }
});

test("T-EXT-1, R-EXT-20, R-EXT-21 : page de signature ouverte seulement si son adresse est exacte", async () => {
  const bad = request({
    id: IDS[1],
    url: `https://approve.example.net/requests/${IDS[1]}`,
  });
  const run = await running(json({ requests: [request(), bad] }));
  try {
    const open = run.vscode.shown.commands.get("angel.open");
    await open({ kind: "request", request: { id: IDS[1] } });
    assert.deepEqual(run.vscode.shown.opened, []);
    assert.equal(run.vscode.shown.messages.at(-1).level, "erreur");
    await open(IDS[0]);
    await open("inconnu");
    assert.deepEqual(run.vscode.shown.opened, [`${ORIGIN}/requests/${IDS[0]}`]);
    await run.vscode.shown.commands.get("angel.openNext")();
    assert.equal(run.vscode.shown.opened.length, 2);
  } finally {
    await stop(run);
  }
});

test("copie de l'identifiant ; journal seulement pour un run qui a tourné", async () => {
  const run = await running(
    json({
      requests: [
        request({ status: "done" }),
        request({ id: IDS[1], kind: "merge", status: "done" }),
        request({ id: IDS[2], status: "pending" }),
      ],
    }),
  );
  try {
    const commands = run.vscode.shown.commands;
    await commands.get("angel.copyId")(IDS[0]);
    await commands.get("angel.copyId")("inconnu");
    assert.deepEqual(run.vscode.shown.clipboard, [IDS[0]]);
    run.served.handler = json({ text: "ok", next_offset: 2, complete: true });
    await commands.get("angel.output")(IDS[1]);
    await commands.get("angel.output")(IDS[2]);
    assert.equal(run.served.calls.length, 1);
    await commands.get("angel.output")(IDS[0]);
    assert.equal(
      run.served.calls.at(-1)?.url,
      `/client/v1/requests/${IDS[0]}/output?offset=0`,
    );
    const uri = run.controller.output.uri(IDS[0]);
    assert.equal(run.vscode.shown.provider.provideTextDocumentContent(uri), "ok");
  } finally {
    await stop(run);
  }
});

/**
 * @param {(string | undefined)[]} answers réponse à la confirmation
 * @param {number} status réponse d'angel-mcp à l'annulation
 * @returns {Promise<{run: Running, cancels: number}>} l'extension et le nombre de POST
 */
async function cancelled(answers, status) {
  let state = "pending";
  const run = await running(
    (req, res) => {
      if (req.method === "POST") {
        state = status === 200 ? "cancelled" : "running";
        json(status === 200 ? {} : { error: { code: "conflict" } }, status)(req, res);
      } else {
        json({ requests: [request({ status: state })] })(req, res);
      }
    },
    { answers: [undefined, ...answers] },
  );
  await run.vscode.shown.commands.get("angel.cancel")(IDS[0]);
  const cancels = run.served.calls.filter((c) => c.method === "POST").length;
  return { run, cancels };
}

test("T-EXT-11 : annulation confirmée, un seul appel, état actualisé", async () => {
  const { run, cancels } = await cancelled(["Annuler la demande"], 200);
  try {
    assert.equal(cancels, 1);
    assert.equal(run.controller.store.get(IDS[0])?.status, "cancelled");
  } finally {
    await stop(run);
  }
});

test("T-EXT-11 : annulation abandonnée, aucun appel", async () => {
  const { run, cancels } = await cancelled([undefined], 200);
  try {
    assert.equal(cancels, 0);
  } finally {
    await stop(run);
  }
});

test("T-EXT-11 : réponse 409, état actualisé et affiché", async () => {
  const { run, cancels } = await cancelled(["Annuler la demande"], 409);
  try {
    assert.equal(cancels, 1);
    assert.equal(
      run.vscode.shown.messages.at(-1).text,
      "Demande non annulable, état : en cours",
    );
    await run.vscode.shown.commands.get("angel.cancel")(IDS[0]);
    assert.equal(run.served.calls.filter((c) => c.method === "POST").length, 1);
  } finally {
    await stop(run);
  }
});

test("annulation en échec réseau : pas de nouvel essai", async () => {
  const { run, cancels } = await cancelled(["Annuler la demande"], 500);
  try {
    assert.equal(cancels, 1);
    assert.equal(run.vscode.shown.messages.at(-1).text, "Annulation impossible");
  } finally {
    await stop(run);
  }
});

test("T-EXT-9, R-EXT-25 : panne, liste gardée avec son heure, puis retour", async () => {
  const run = await running(json({ requests: [request()] }));
  try {
    run.served.handler = json({ error: { code: "service_unavailable" } }, 503);
    await run.controller.refresh();
    const shown = run.vscode.shown;
    assert.match(shown.view.message, /^angel injoignable, données de \d\d:\d\d$/);
    assert.equal(shown.status.text, "$(warning) angel injoignable");
    assert.equal(run.controller.store.requests.length, 1);
    assert.equal(run.controller.poller?.failures, 1);
    assert.equal(run.controller.poller?.waitMs(), 20_000);
    await run.controller.poller?.run();
    assert.deepEqual(shown.log, ["liste des demandes : erreur 503"]);
    run.served.handler = json({ requests: [] });
    await run.controller.refresh();
    assert.equal(shown.view.message, undefined);
    assert.equal(shown.status.visible, false);
    assert.equal(run.controller.poller?.waitMs(), 10_000);
  } finally {
    await stop(run);
  }
});

test("première lecture en panne : pas d'heure de données", async () => {
  const run = await running(json({}, 503));
  try {
    assert.equal(run.vscode.shown.view.message, "angel injoignable");
  } finally {
    await stop(run);
  }
});

test("réglages changés : l'extension redémarre", async () => {
  const run = await running(json({ requests: [] }));
  try {
    const [listener] = run.vscode.shown.configListeners;
    listener({
      affectsConfiguration: (/** @type {string} */ key) => key === "editor.fontSize",
    });
    assert.equal(run.served.calls.length, 1);
    listener({
      affectsConfiguration: (/** @type {string} */ key) => key === "angel.url",
    });
    while (run.served.calls.length < 2) {
      await new Promise((resolve) => setTimeout(resolve, 5));
    }
  } finally {
    await stop(run);
  }
});

test("T-EXT-13 : désactivation pendant un appel, aucun minuteur restant", async () => {
  /** @type {any} */
  let waiting = null;
  const run = await running(json({ requests: [] }));
  run.served.handler = (_req, res) => {
    waiting = res;
  };
  const refresh = run.controller.refresh();
  while (waiting === null) {
    await new Promise((resolve) => setTimeout(resolve, 5));
  }
  run.extension.deactivate();
  await refresh;
  assert.equal(run.controller.poller, null);
  assert.equal(run.controller.api, null);
  assert.equal(run.controller.output.stopped, true);
  // Le faux angel-mcp a son propre minuteur : le fermer avant de compter.
  await run.served.close();
  const timers = process.getActiveResourcesInfo().filter((r) => r === "Timeout");
  assert.deepEqual(timers, []);
});

test("T-EXT-14, R-EXT-10 : le jeton n'apparaît dans aucun affichage ni journal", async () => {
  const run = await running(
    json({
      requests: [request({ status: "failed", error: { code: "x", message: "refus" } })],
    }),
  );
  try {
    run.served.handler = json({ error: { code: "unauthorized" } }, 401);
    await run.controller.refresh();
    await run.vscode.shown.commands.get("angel.copyId")(IDS[0]);
    assert.equal(everything(run).includes(TOKEN), false);
    assert.match(everything(run), /angel injoignable/);
  } finally {
    await stop(run);
  }
});

test("T-EXT-15, R-EXT-1, R-EXT-3, R-EXT-29 : ni webview, ni WebAuthn, ni Markdown", () => {
  const folder = path.join(__dirname, "..", "src");
  const sources = fs
    .readdirSync(folder)
    .map((name) => fs.readFileSync(path.join(folder, name), "utf8"))
    .join("\n");
  for (const forbidden of [
    "createWebviewPanel",
    "registerWebviewViewProvider",
    "navigator.credentials",
    "MarkdownString",
    "human.sock",
    "innerHTML",
  ]) {
    assert.equal(sources.includes(forbidden), false, forbidden);
  }
});

test("commande Actualiser ; démarrages simultanés, le dernier seul continue", async () => {
  const run = await running(json({ requests: [] }));
  try {
    await run.vscode.shown.commands.get("angel.refresh")();
    assert.equal(run.served.calls.length, 2);
    const first = run.controller.start();
    const second = run.controller.start();
    await Promise.all([first, second]);
    assert.equal(run.served.calls.length, 3);
    run.vscode.shown.view.dispose();
    run.controller.tree.changed.event(() => {}).dispose();
  } finally {
    await stop(run);
  }
});

test("sans réglages valables, aucun client ni lecture", async () => {
  const run = await running(json({ requests: [] }), {
    global: { url: "pas une adresse" },
  });
  try {
    await assert.rejects(run.controller.list(), /réglages incomplets/);
    await run.vscode.shown.commands.get("angel.openNext")();
    await run.vscode.shown.commands.get("angel.open")(IDS[0]);
    assert.deepEqual(run.vscode.shown.opened, []);
    assert.equal(run.served.calls.length, 0);
  } finally {
    await stop(run);
  }
});

test("boutons des notifications : afficher la vue, ouvrir, journal", async () => {
  let requests = [request()];
  const run = await running(
    (req, res) => {
      const output = req.url?.includes("/output");
      json(output ? { text: "", next_offset: 0, complete: true } : { requests })(
        req,
        res,
      );
    },
    { answers: ["Afficher", "Ouvrir", "Journal"] },
  );
  try {
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(run.vscode.shown.executed, [["angel.requests.focus"]]);
    requests = [request(), request({ id: IDS[1], task: "1401" })];
    await run.controller.refresh();
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(run.vscode.shown.opened, [`${ORIGIN}/requests/${IDS[1]}`]);
    requests = [request({ status: "failed" }), request({ id: IDS[1], task: "1401" })];
    await run.controller.refresh();
    while (!run.served.calls.some((c) => c.url.includes("/output"))) {
      await new Promise((resolve) => setTimeout(resolve, 5));
    }
  } finally {
    await stop(run);
  }
});
