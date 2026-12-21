// @ts-check
// Demandes connues, états et notifications (specification-extension.md §5) :
// T-EXT-7, T-EXT-8, T-EXT-6 pour les caractères cachés.

const assert = require("node:assert/strict");
const { test } = require("node:test");
const {
  confirmCancel,
  notify,
  showCounts,
  showUnreachable,
} = require("../src/notify.js");
const {
  STATES,
  Store,
  checkRequest,
  remaining,
  stateOf,
  visible,
} = require("../src/store.js");
const { IDS, fakeVscode, request } = require("./support.js");

/**
 * @param {Record<string, unknown>} [fields] champs remplacés
 * @returns {import("../src/store.js").Request} une demande contrôlée
 */
function checked(fields) {
  return /** @type {import("../src/store.js").Request} */ (
    checkRequest(request(fields))
  );
}

const GROUPS = {
  preparing: ["active", "en préparation", "loading~spin"],
  refused: ["finished", "dépôt impossible", "error"],
  pending: ["pending", "à signer", "key"],
  approved: ["active", "signée", "check"],
  running: ["active", "en cours", "sync~spin"],
  done: ["finished", "terminée", "pass"],
  failed: ["finished", "échec", "error"],
  unknown: ["finished", "à vérifier", "question"],
  rejected: ["finished", "refusée", "circle-slash"],
  cancelled: ["finished", "annulée", "circle-slash"],
  expired: ["finished", "expirée", "clock"],
  stale: ["finished", "périmée", "history"],
  invente: ["finished", "invente", "circle-outline"],
};

for (const [status, [group, label, icon]] of Object.entries(GROUPS)) {
  test(`T-EXT-8, R-EXT-14 : état ${status}, groupe ${group}, libellé « ${label} »`, () => {
    const state = stateOf(status);
    assert.deepEqual([state.group, state.label, state.icon], [group, label, icon]);
    const store = new Store();
    store.update([checked({ status })]);
    assert.deepEqual(
      store.group(group).map((r) => r.status),
      [status],
    );
  });
}

test("T-EXT-8 : un état hérité d'Object n'est pas pris pour un état connu", () => {
  assert.equal(stateOf("constructor").group, "finished");
  assert.equal(stateOf("toString").label, "toString");
  assert.equal(Object.keys(STATES).length, 12);
});

test("R-EXT-26 : demande contrôlée champ par champ", () => {
  const good = checked({
    status: "failed",
    approved_by: "alice",
    error: { code: "svn_error", message: "svn a échoué" },
    result: { warnings: [{ code: "w", message: "révision 12 exécutée" }] },
  });
  assert.equal(good.error, "svn a échoué");
  assert.deepEqual(good.warnings, ["révision 12 exécutée"]);
  assert.deepEqual(checked({ result: { task_id: 1 } }).warnings, []);
  for (const fields of [
    { id: "018F3C1E-7B2A-7C4D-9E5F-0123456789AB" },
    { kind: "deploy" },
    { task: "#1400" },
    { task: "12345678901" },
    { summary: 12 },
    { summary: "x".repeat(5000) },
    { status: "Pending" },
    { url: null },
    { created_at: 0 },
    { expires_at: 1 },
    { approved_by: 3 },
    { error: "texte" },
    { error: { code: "x" } },
    { result: "texte" },
    { result: { warnings: "texte" } },
    { result: { warnings: [{ code: "w" }] } },
  ]) {
    assert.equal(checkRequest(request(fields)), null, JSON.stringify(fields));
  }
  for (const item of [null, "texte", 3, []]) {
    assert.equal(checkRequest(item), null);
  }
});

test("T-EXT-6, R-EXT-30 : caractères cachés remplacés", () => {
  assert.equal(
    visible("a\u202eb\u200bc\u0007d\tf\ng"),
    "a⟨U+202E⟩b⟨U+200B⟩c⟨U+0007⟩d\tf\ng",
  );
  assert.equal(visible("\ufeff\u2066\u0085"), "⟨U+FEFF⟩⟨U+2066⟩⟨U+0085⟩");
  assert.equal(visible("é 🙂"), "é 🙂");
});

test("temps restant d'une demande à signer", () => {
  const now = Date.parse("2026-01-15T10:00:00Z");
  assert.equal(remaining("2026-01-15T10:12:30Z", now), "12 min");
  assert.equal(remaining("2026-01-15T10:00:30Z", now), "moins d'1 min");
  assert.equal(remaining("2026-01-15T09:59:00Z", now), "expire");
  assert.equal(remaining("2026-01-15T11:05:00Z", now), "1 h 05");
  assert.equal(remaining(null, now), "à signer");
  assert.equal(remaining("pas une date", now), "à signer");
});

test("T-EXT-7, R-EXT-17 : démarrage avec deux demandes à signer, une seule notification", () => {
  const store = new Store();
  const events = store.update([
    checked({ id: IDS[0] }),
    checked({ id: IDS[1] }),
    checked({ id: IDS[2], status: "failed" }),
  ]);
  assert.deepEqual(events, [{ event: "startup", count: 2 }]);
  assert.deepEqual(store.update(store.requests), []);
});

test("T-EXT-7 : aucune notification au démarrage sans demande à signer", () => {
  assert.deepEqual(new Store().update([checked({ status: "unknown" })]), []);
});

test("T-EXT-7 : nouvelle demande, puis trois, puis changements d'état", () => {
  const store = new Store();
  store.update([]);
  const one = store.update([checked({ id: IDS[0] })]);
  assert.deepEqual(
    one.map((e) => e.event),
    ["pending"],
  );
  const three = store.update(IDS.map((id) => checked({ id })));
  assert.deepEqual(
    three.map((e) => e.event),
    ["pending", "pending"],
  );
  const later = store.update([
    checked({ id: IDS[0], status: "running" }),
    checked({ id: IDS[1], status: "failed" }),
    checked({ id: IDS[2], status: "unknown" }),
  ]);
  assert.deepEqual(
    later.map((e) => e.event),
    ["failed", "unknown"],
  );
  assert.deepEqual(store.update(store.requests), []);
});

test("R-EXT-18 : pas de notification pour les autres états", () => {
  const store = new Store();
  store.update([]);
  for (const status of [
    "preparing",
    "refused",
    "done",
    "rejected",
    "cancelled",
    "expired",
    "stale",
  ]) {
    assert.deepEqual(store.update([checked({ status })]), [], status);
  }
});

test("demandes à signer, la plus proche de l'expiration d'abord ; résolution", () => {
  const store = new Store();
  store.update([
    checked({ id: IDS[0], expires_at: "2026-01-15T10:30:00Z" }),
    checked({ id: IDS[1], expires_at: "2026-01-15T10:10:00Z" }),
    checked({ id: IDS[2], expires_at: null }),
  ]);
  assert.deepEqual(
    store.pending().map((r) => r.id),
    [IDS[2], IDS[1], IDS[0]],
  );
  assert.equal(store.resolve(IDS[1])?.id, IDS[1]);
  assert.equal(store.resolve({ kind: "request", request: { id: IDS[0] } })?.id, IDS[0]);
  assert.equal(store.resolve({ kind: "group" }), undefined);
  assert.equal(store.resolve(undefined), undefined);
});

/**
 * @param {import("../src/store.js").Event[]} events événements
 * @param {(string | undefined)[]} answers boutons choisis
 * @returns {Promise<{vscode: any, called: string[]}>} ce qui a été montré et fait
 */
async function shown(events, answers = []) {
  const vscode = fakeVscode({ answers });
  /** @type {string[]} */
  const called = [];
  notify(vscode, events, {
    open: (r) => called.push(`open ${r.task}`),
    output: (r) => called.push(`output ${r.task}`),
    showView: () => called.push("view"),
  });
  await new Promise((resolve) => setImmediate(resolve));
  return { vscode, called };
}

test("T-EXT-7 : textes de 5.4 et boutons", async () => {
  const run = checked({ status: "failed" });
  const merge = checked({ id: IDS[1], kind: "merge", task: "1401", status: "failed" });
  const unknown = checked({ id: IDS[2], task: "1402", status: "unknown" });
  const pending = checked({ task: "1403" });
  const { vscode, called } = await shown(
    [
      { event: "pending", request: pending },
      { event: "failed", request: run },
      { event: "failed", request: merge },
      { event: "unknown", request: unknown },
    ],
    ["Ouvrir", "Journal", "Ouvrir", "Ouvrir"],
  );
  assert.deepEqual(
    vscode.shown.messages.map((/** @type {any} */ m) => [m.level, m.text, m.items]),
    [
      ["information", "Demande à signer, tâche #1403", ["Ouvrir"]],
      ["erreur", "Échec, tâche #1400", ["Journal"]],
      ["erreur", "Échec, tâche #1401", ["Ouvrir"]],
      ["avertissement", "Résultat à vérifier, tâche #1402", ["Ouvrir"]],
    ],
  );
  assert.deepEqual(called, ["open 1403", "output 1400", "open 1401", "open 1402"]);
});

test("T-EXT-7 : trois nouvelles à la fois, et démarrage", async () => {
  const requests = IDS.map((id) => checked({ id }));
  const many = await shown(
    requests.map((r) => ({ event: /** @type {const} */ ("pending"), request: r })),
    ["Afficher"],
  );
  assert.deepEqual(
    many.vscode.shown.messages.map((/** @type {any} */ m) => m.text),
    ["3 demandes à signer"],
  );
  assert.deepEqual(many.called, ["view"]);
  const start = await shown([{ event: "startup", count: 1 }], [undefined]);
  assert.deepEqual(
    start.vscode.shown.messages.map((/** @type {any} */ m) => m.text),
    ["1 demande à signer"],
  );
  assert.deepEqual(start.called, []);
});

test("R-EXT-16 : une notification ne contient aucune donnée libre", async () => {
  const request = checked({ summary: "[clic](https://example.net) $(key)" });
  const { vscode } = await shown([{ event: "pending", request }]);
  assert.equal(vscode.shown.messages[0].text, "Demande à signer, tâche #1400");
});

test("barre d'état et badge (§5.3, R-EXT-12)", () => {
  const vscode = fakeVscode();
  const item = vscode.window.createStatusBarItem();
  const view = vscode.window.createTreeView("angel.requests", {});
  showCounts(view, item, 2);
  assert.deepEqual(
    [item.text, item.command, item.visible],
    ["$(key) 2 à signer", "angel.openNext", true],
  );
  assert.deepEqual(view.badge, { value: 2, tooltip: "2 à signer" });
  showCounts(view, item, 0);
  assert.equal(item.visible, false);
  assert.equal(view.badge, undefined);
  showUnreachable(item);
  assert.deepEqual([item.text, item.visible], ["$(warning) angel injoignable", true]);
});

test("confirmation d'annulation", async () => {
  const yes = fakeVscode({ answers: ["Annuler la demande"] });
  assert.equal(await confirmCancel(yes, "1400"), true);
  assert.deepEqual(yes.shown.messages[0].items, [
    { modal: true },
    "Annuler la demande",
  ]);
  assert.equal(
    await confirmCancel(fakeVscode({ answers: [undefined] }), "1400"),
    false,
  );
});
