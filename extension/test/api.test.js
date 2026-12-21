// @ts-check
// Appels à angel-mcp (specification-extension.md §7) : T-EXT-5, 9, 10, 13, 14.

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { Api, ApiError, MAX_WAIT_MS, Poller } = require("../src/api.js");
const { IDS, TOKEN, json, request, serve } = require("./support.js");

/**
 * @param {string} base origine du faux angel-mcp
 * @param {string[]} tokens jetons rendus par les lectures successives du fichier
 * @param {string[]} [log] canal de sortie
 * @returns {Api} un client
 */
function client(base, tokens = [TOKEN], log = []) {
  return new Api({
    base,
    readToken: async () => tokens.shift() ?? null,
    log: (line) => log.push(line),
    timeoutMs: 2000,
  });
}

/**
 * @param {() => Promise<unknown>} call appel qui doit échouer
 * @returns {Promise<ApiError>} l'erreur levée
 */
async function failure(call) {
  try {
    await call();
  } catch (error) {
    assert.ok(error instanceof ApiError);
    return error;
  }
  throw new Error("aucune erreur");
}

test("liste lue avec le jeton, demandes mal formées ignorées et signalées", async () => {
  const served = await serve(
    json({
      requests: [request(), request({ id: "x" }), "texte", request({ task: "1 2" })],
    }),
  );
  const log = /** @type {string[]} */ ([]);
  try {
    const requests = await client(served.url, [TOKEN], log).list();
    assert.deepEqual(
      requests.map((r) => r.id),
      [IDS[0]],
    );
    assert.equal(served.calls[0].url, "/client/v1/requests");
    assert.equal(served.calls[0].authorization, `Bearer ${TOKEN}`);
    assert.deepEqual(log, Array(3).fill("demande mal formée ignorée"));
  } finally {
    await served.close();
  }
});

test("T-EXT-5, R-EXT-10 : jeton changé sur disque, relu une fois après un 401", async () => {
  const served = await serve((req, res) => {
    const good = req.headers.authorization === "Bearer nouveau-jeton-0123456789";
    json(
      good ? { requests: [] } : { error: { code: "unauthorized" } },
      good ? 200 : 401,
    )(req, res);
  });
  try {
    const api = client(served.url, [TOKEN, "nouveau-jeton-0123456789"]);
    assert.deepEqual(await api.list(), []);
    assert.equal(served.calls.length, 2);
    const again = client(served.url, [TOKEN, TOKEN]);
    const error = await failure(() => again.list());
    assert.equal(error.status, 401);
    assert.equal(served.calls.length, 4);
  } finally {
    await served.close();
  }
});

test("T-EXT-5 : jeton devenu illisible après un 401", async () => {
  const served = await serve(json({ error: { code: "unauthorized" } }, 401));
  try {
    const error = await failure(() => client(served.url, [TOKEN]).list());
    assert.equal(error.message, "jeton illisible");
    assert.equal(served.calls.length, 1);
  } finally {
    await served.close();
  }
});

test("R-EXT-27 : cancel jamais réessayé, même après un 401", async () => {
  const served = await serve(json({ error: { code: "unauthorized" } }, 401));
  try {
    const error = await failure(() =>
      client(served.url, [TOKEN, TOKEN]).cancel(IDS[0]),
    );
    assert.equal(error.status, 401);
    assert.deepEqual(
      served.calls.map((c) => `${c.method} ${c.url}`),
      [`POST /client/v1/requests/${IDS[0]}/cancel`],
    );
  } finally {
    await served.close();
  }
});

test("409 rendu avec son code", async () => {
  const served = await serve(json({ error: { code: "conflict", message: "m" } }, 409));
  try {
    const error = await failure(() => client(served.url).cancel(IDS[0]));
    assert.deepEqual([error.kind, error.status, error.code], ["http", 409, "conflict"]);
  } finally {
    await served.close();
  }
});

const BROKEN = [
  ["JSON invalide", (/** @type {any} */ _q, /** @type {any} */ s) => s.end("{")],
  ["liste absente", json({ items: [] })],
  [
    "réponse de 2 Mio",
    (/** @type {any} */ _q, /** @type {any} */ s) =>
      s.end(`"${"a".repeat(2 * 1024 * 1024)}"`),
  ],
  [
    "redirection",
    (/** @type {any} */ _q, /** @type {any} */ s) => {
      s.writeHead(302, { Location: "http://example.org/" });
      s.end();
    },
  ],
  [
    "erreur sans corps JSON",
    (/** @type {any} */ _q, /** @type {any} */ s) => {
      s.writeHead(500);
      s.end("<html>");
    },
  ],
];

for (const [name, handler] of BROKEN) {
  test(`T-EXT-10 : ${name}, erreur contrôlée`, async () => {
    const served = await serve(/** @type {any} */ (handler));
    try {
      const error = await failure(() => client(served.url).list());
      assert.equal(error.message.includes(TOKEN), false);
      assert.equal(served.calls.length, 1);
    } finally {
      await served.close();
    }
  });
}

test("T-EXT-10 : angel-mcp arrêté", async () => {
  const served = await serve(json({}));
  await served.close();
  const error = await failure(() => client(served.url).list());
  assert.deepEqual([error.kind, error.message], ["network", "angel-mcp injoignable"]);
});

test("journal d'une tâche, et journal mal formé", async () => {
  const served = await serve((req, res) =>
    json(
      req.url?.endsWith("offset=0")
        ? { text: "ok", next_offset: 2, complete: true }
        : { text: "ok", next_offset: -1, complete: true },
    )(req, res),
  );
  try {
    const api = client(served.url);
    assert.deepEqual(await api.output(IDS[0], 0), {
      text: "ok",
      next_offset: 2,
      complete: true,
    });
    assert.equal((await failure(() => api.output(IDS[0], 2))).kind, "format");
    assert.equal((await failure(() => api.output("../x", 0))).kind, "format");
    assert.equal(served.calls.length, 2);
  } finally {
    await served.close();
  }
});

test("T-EXT-13 : abortAll annule l'appel en cours", async () => {
  const served = await serve(() => {
    // Jamais de réponse : l'appel reste en cours.
  });
  try {
    const api = client(served.url);
    const pending = failure(() => api.list());
    while (api.running.size === 0) {
      await new Promise((resolve) => setImmediate(resolve));
    }
    api.abortAll();
    assert.equal((await pending).kind, "network");
    assert.equal(api.running.size, 0);
  } finally {
    await served.close();
  }
});

test("délai de l'appel dépassé", async () => {
  const served = await serve(() => {
    // Jamais de réponse.
  });
  try {
    const api = new Api({
      base: served.url,
      readToken: async () => TOKEN,
      log: () => {},
      timeoutMs: 50,
    });
    assert.equal((await failure(() => api.list())).kind, "network");
  } finally {
    await served.close();
  }
});

test("T-EXT-9, R-EXT-24 : l'attente double à chaque échec, jusqu'à 5 min, puis revient", async () => {
  const results = [false, false, false, false, false, false, false, false, true];
  /** @type {number[]} */
  const waits = [];
  const poller = new Poller(
    async () => {
      if (!results.shift()) {
        throw new Error("panne");
      }
    },
    () => 10_000,
  );
  try {
    for (let i = 0; i < 9; i += 1) {
      await poller.run();
      waits.push(poller.waitMs());
      poller.clear();
    }
    assert.deepEqual(waits, [
      20_000,
      40_000,
      80_000,
      160_000,
      MAX_WAIT_MS,
      MAX_WAIT_MS,
      MAX_WAIT_MS,
      MAX_WAIT_MS,
      10_000,
    ]);
    poller.failures = 3;
    results.push(true);
    await poller.now();
    assert.equal(poller.failures, 0);
  } finally {
    poller.stop();
  }
});

test("R-EXT-23 : un seul appel de liste à la fois ; rien après stop", async () => {
  let calls = 0;
  /** @type {() => void} */
  let release = () => {};
  const poller = new Poller(
    () =>
      new Promise((resolve) => {
        calls += 1;
        release = () => resolve(undefined);
      }),
    () => 10_000,
  );
  const first = poller.run();
  await poller.run();
  assert.equal(calls, 1);
  release();
  await first;
  assert.notEqual(poller.timer, null);
  poller.stop();
  assert.equal(poller.timer, null);
  await poller.run();
  assert.equal(calls, 1);
});

test("R-EXT-28 : une lecture lancée à la main remplace celle qui était prévue", async () => {
  const poller = new Poller(
    async () => {},
    () => 60_000,
  );
  try {
    await poller.run();
    const first = poller.timer;
    await poller.run();
    assert.notEqual(poller.timer, first);
    assert.equal(
      process.getActiveResourcesInfo().filter((r) => r === "Timeout").length,
      1,
    );
  } finally {
    poller.stop();
  }
});

test("réponse sans corps", async () => {
  const served = await serve((_req, res) => {
    res.writeHead(204);
    res.end();
  });
  try {
    assert.equal((await failure(() => client(served.url).list())).kind, "format");
  } finally {
    await served.close();
  }
});
