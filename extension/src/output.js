// @ts-check
// Journal d'une tâche, en lecture seule (specification-extension.md §5.5, R-EXT-19).

const { visible } = require("./store.js");

const SCHEME = "angel-output";
const MAX_BYTES = 2 * 1024 * 1024;
const MISSING = "[début du journal omis : plus de 2 Mio]\n";

/**
 * @typedef {object} Output
 * @property {string} text partie du journal
 * @property {number} next_offset position suivante
 * @property {boolean} complete vrai quand la tâche est finie
 */

/**
 * @param {unknown} body corps reçu
 * @returns {Output | null} le journal, ou null s'il est mal formé
 */
function checkOutput(body) {
  const value = /** @type {Record<string, unknown>} */ (body);
  if (
    typeof value !== "object" ||
    value === null ||
    typeof value.text !== "string" ||
    !Number.isSafeInteger(value.next_offset) ||
    /** @type {number} */ (value.next_offset) < 0 ||
    typeof value.complete !== "boolean"
  ) {
    return null;
  }
  return {
    text: value.text,
    next_offset: /** @type {number} */ (value.next_offset),
    complete: value.complete,
  };
}

/**
 * Garde la fin d'un journal trop long, et le dit en première ligne.
 * @param {string} text journal reçu jusqu'ici
 * @returns {string} au plus 2 Mio
 */
function keepEnd(text) {
  const bytes = Buffer.from(text, "utf8");
  if (bytes.byteLength <= MAX_BYTES) {
    return text;
  }
  const keep = MAX_BYTES - Buffer.byteLength(MISSING, "utf8");
  const end = bytes.subarray(bytes.byteLength - keep);
  return MISSING + end.toString("utf8");
}

/**
 * @typedef {object} Log
 * @property {string} text texte lu
 * @property {number} offset position suivante
 * @property {boolean} complete fin de la tâche
 * @property {boolean} following lecture en cours
 */

class OutputProvider {
  /**
   * @param {typeof import("vscode")} vscode API de l'éditeur
   * @param {{output: (id: string, offset: number) => Promise<Output>}} api appels
   *   à angel-mcp
   * @param {() => number} delayMs attente entre deux lectures
   */
  constructor(vscode, api, delayMs) {
    this.vscode = vscode;
    this.api = api;
    this.delayMs = delayMs;
    /** @type {Map<string, Log>} */
    this.logs = new Map();
    /** @type {Set<ReturnType<typeof setTimeout>>} */
    this.timers = new Set();
    this.stopped = false;
    /** @type {import("vscode").EventEmitter<import("vscode").Uri>} */
    this.changed = new vscode.EventEmitter();
    this.onDidChange = this.changed.event;
  }

  /**
   * @param {string} id identifiant de la demande
   * @returns {import("vscode").Uri} le document de son journal
   */
  uri(id) {
    return this.vscode.Uri.from({ scheme: SCHEME, path: `/${id}.log` });
  }

  /**
   * @param {import("vscode").Uri} uri document demandé
   * @returns {string} le journal lu jusqu'ici
   */
  provideTextDocumentContent(uri) {
    const id = uri.path.replace(/^\//, "").replace(/\.log$/, "");
    return this.logs.get(id)?.text ?? "";
  }

  /**
   * Ouvre le journal et le complète tant que la tâche tourne.
   * @param {string} id identifiant de la demande
   * @returns {Promise<void>}
   */
  async open(id) {
    if (!this.logs.has(id)) {
      this.logs.set(id, { text: "", offset: 0, complete: false, following: false });
    }
    const document = await this.vscode.workspace.openTextDocument(this.uri(id));
    await this.vscode.window.showTextDocument(document, { preview: false });
    await this.follow(id);
  }

  /**
   * Lit la suite du journal, puis recommence après `delayMs` s'il n'est pas fini.
   * @param {string} id identifiant de la demande
   * @returns {Promise<void>}
   */
  async follow(id) {
    const log = /** @type {Log} */ (this.logs.get(id));
    if (log.following || log.complete || this.stopped) {
      return;
    }
    log.following = true;
    try {
      const part = await this.api.output(id, log.offset);
      log.text = keepEnd(log.text + visible(part.text));
      log.offset = part.next_offset;
      log.complete = part.complete;
      this.changed.fire(this.uri(id));
    } catch {
      // Panne ou erreur : la suite sera lue au prochain tour.
    } finally {
      log.following = false;
    }
    if (!log.complete && !this.stopped) {
      const timer = setTimeout(() => {
        this.timers.delete(timer);
        this.follow(id);
      }, this.delayMs());
      this.timers.add(timer);
    }
  }

  /** Arrête toutes les lectures (R-EXT-28). */
  dispose() {
    this.stopped = true;
    for (const timer of this.timers) {
      clearTimeout(timer);
    }
    this.timers.clear();
  }
}

module.exports = { MAX_BYTES, MISSING, OutputProvider, SCHEME, checkOutput, keepEnd };
