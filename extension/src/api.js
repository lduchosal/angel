// @ts-check
// Appels HTTP vers angel-mcp (specification-extension.md §7). Sans `vscode`
// (R-EXT-8). Le jeton ne quitte jamais l'en-tête Authorization (R-EXT-10).

const { checkOutput } = require("./output.js");
const { ID, checkRequest } = require("./store.js");

const TIMEOUT_MS = 10_000;
const MAX_BYTES = 1024 * 1024;
const MAX_WAIT_MS = 300_000;

/** Une erreur d'appel, sans donnée secrète. */
class ApiError extends Error {
  /**
   * @param {"network" | "http" | "format"} kind nature de l'erreur
   * @param {string} message texte fixe, en français
   * @param {number} [status] code HTTP
   * @param {string} [code] code d'erreur du service
   */
  constructor(kind, message, status = 0, code = "") {
    super(message);
    this.kind = kind;
    this.status = status;
    this.code = code;
  }
}

/**
 * @typedef {object} Options
 * @property {string} base origine d'angel-mcp
 * @property {() => Promise<string | null>} readToken lit le jeton sur disque
 * @property {(message: string) => void} log canal de sortie « angel »
 * @property {typeof fetch} [fetch] pour les tests
 * @property {number} [timeoutMs] délai d'un appel
 */

class Api {
  /** @param {Options} options réglages des appels */
  constructor(options) {
    this.base = options.base;
    this.readToken = options.readToken;
    this.log = options.log;
    this.fetch = options.fetch ?? fetch;
    this.timeoutMs = options.timeoutMs ?? TIMEOUT_MS;
    /** @type {string | null} */
    this.token = null;
    /** @type {Set<AbortController>} */
    this.running = new Set();
  }

  /**
   * La liste des demandes ; une demande mal formée est ignorée et signalée.
   * @returns {Promise<import("./store.js").Request[]>} les demandes valables
   */
  async list() {
    const body = await this.call("GET", "/client/v1/requests", true);
    const items = /** @type {{requests?: unknown}} */ (body).requests;
    if (!Array.isArray(items)) {
      throw new ApiError("format", "liste des demandes mal formée");
    }
    /** @type {import("./store.js").Request[]} */
    const requests = [];
    for (const item of items) {
      const request = checkRequest(item);
      if (request === null) {
        this.log("demande mal formée ignorée");
      } else {
        requests.push(request);
      }
    }
    return requests;
  }

  /**
   * Une partie du journal d'une tâche.
   * @param {string} id identifiant de la demande
   * @param {number} offset position déjà lue
   * @returns {Promise<import("./output.js").Output>} texte, suite, fin
   */
  async output(id, offset) {
    const path = `/client/v1/requests/${checkedId(id)}/output?offset=${offset}`;
    const output = checkOutput(await this.call("GET", path, true));
    if (output === null) {
      throw new ApiError("format", "journal mal formé");
    }
    return output;
  }

  /**
   * Annule une demande. Jamais réessayé (R-EXT-27).
   * @param {string} id identifiant de la demande
   * @returns {Promise<void>}
   */
  async cancel(id) {
    await this.call("POST", `/client/v1/requests/${checkedId(id)}/cancel`, false);
  }

  /** Arrête tous les appels en cours (R-EXT-28). */
  abortAll() {
    for (const controller of this.running) {
      controller.abort();
    }
    this.running.clear();
  }

  /**
   * Un appel ; après un 401, le jeton est relu et un GET refait une fois.
   * @param {string} method GET ou POST
   * @param {string} path chemin et paramètres
   * @param {boolean} again vrai si l'appel peut être refait après un 401
   * @returns {Promise<unknown>} le corps JSON
   */
  async call(method, path, again) {
    if (this.token === null) {
      this.token = await this.readToken();
    }
    let response = await this.send(method, path);
    if (response.status === 401) {
      this.token = await this.readToken();
      if (again) {
        response = await this.send(method, path);
      }
    }
    return this.body(response);
  }

  /**
   * @param {string} method GET ou POST
   * @param {string} path chemin et paramètres
   * @returns {Promise<Response>} la réponse, sans redirection suivie
   */
  async send(method, path) {
    if (this.token === null) {
      throw new ApiError("network", "jeton illisible");
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    this.running.add(controller);
    try {
      return await this.fetch(this.base + path, {
        method,
        redirect: "manual",
        signal: controller.signal,
        headers: { Authorization: `Bearer ${this.token}`, Accept: "application/json" },
      });
    } catch {
      throw new ApiError("network", "angel-mcp injoignable");
    } finally {
      clearTimeout(timer);
      this.running.delete(controller);
    }
  }

  /**
   * Le corps JSON d'une réponse, limité à 1 Mio (R-EXT-26).
   * @param {Response} response réponse reçue
   * @returns {Promise<unknown>} le JSON lu
   */
  async body(response) {
    if (
      response.type === "opaqueredirect" ||
      (response.status >= 300 && response.status < 400)
    ) {
      throw new ApiError("http", "redirection refusée", response.status);
    }
    const text = await limited(response);
    let body;
    try {
      body = JSON.parse(text);
    } catch {
      throw new ApiError("format", "réponse qui n'est pas du JSON", response.status);
    }
    if (!response.ok) {
      const error = /** @type {{error?: {code?: unknown}}} */ (body)?.error;
      const code = typeof error?.code === "string" ? error.code : "";
      throw new ApiError("http", `erreur ${response.status}`, response.status, code);
    }
    return body;
  }
}

/**
 * Interroge la liste toutes les `intervalMs`, un appel à la fois (R-EXT-23) ; après
 * une erreur, l'attente double jusqu'à 5 min (R-EXT-24).
 */
class Poller {
  /**
   * @param {() => Promise<void>} tick une lecture de la liste ; lève en cas d'échec
   * @param {() => number} intervalMs intervalle normal
   */
  constructor(tick, intervalMs) {
    this.tick = tick;
    this.intervalMs = intervalMs;
    this.failures = 0;
    this.busy = false;
    this.stopped = false;
    /** @type {ReturnType<typeof setTimeout> | null} */
    this.timer = null;
  }

  /** @returns {number} l'attente avant la prochaine lecture */
  waitMs() {
    return Math.min(this.intervalMs() * 2 ** this.failures, MAX_WAIT_MS);
  }

  /** @returns {Promise<void>} une lecture, puis la suivante est prévue */
  async run() {
    if (this.busy || this.stopped) {
      return;
    }
    this.clear(); // la lecture prévue est faite maintenant
    this.busy = true;
    try {
      await this.tick();
      this.failures = 0;
    } catch {
      this.failures += 1;
    } finally {
      this.busy = false;
    }
    if (!this.stopped) {
      this.timer = setTimeout(() => this.run(), this.waitMs());
    }
  }

  /** @returns {Promise<void>} retour au rythme normal et lecture immédiate */
  async now() {
    this.clear();
    this.failures = 0;
    await this.run();
  }

  /** Plus aucune lecture (R-EXT-28). */
  stop() {
    this.stopped = true;
    this.clear();
  }

  clear() {
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
  }
}

/**
 * @param {string} id identifiant reçu
 * @returns {string} le même, s'il a la forme d'un identifiant de demande
 */
function checkedId(id) {
  if (!ID.test(id)) {
    throw new ApiError("format", "identifiant de demande mal formé");
  }
  return id;
}

/**
 * Lit le corps sans dépasser MAX_BYTES.
 * @param {Response} response réponse reçue
 * @returns {Promise<string>} le texte
 */
async function limited(response) {
  if (response.body === null) {
    return "";
  }
  const reader = response.body.getReader();
  /** @type {Uint8Array[]} */
  const chunks = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    size += value.byteLength;
    if (size > MAX_BYTES) {
      await reader.cancel();
      throw new ApiError("format", "réponse de plus de 1 Mio");
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks).toString("utf8");
}

module.exports = { Api, ApiError, MAX_BYTES, MAX_WAIT_MS, Poller };
