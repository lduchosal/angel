// @ts-check
// Demandes connues et changements d'état (specification-extension.md §5). Sans
// `vscode` (R-EXT-8).

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const TASK = /^[0-9]{1,10}$/;
const STATUS = /^[a-z_]{1,32}$/;
const MAX_TEXT = 4096;

/** Libellé et icône de chaque état (§5.1) ; un autre état est montré tel quel. */
const STATES = {
  preparing: { label: "en préparation", icon: "loading~spin", group: "active" },
  refused: { label: "dépôt impossible", icon: "error", group: "finished" },
  pending: { label: "à signer", icon: "key", group: "pending" },
  approved: { label: "signée", icon: "check", group: "active" },
  running: { label: "en cours", icon: "sync~spin", group: "active" },
  done: { label: "terminée", icon: "pass", group: "finished" },
  failed: { label: "échec", icon: "error", group: "finished" },
  unknown: { label: "à vérifier", icon: "question", group: "finished" },
  rejected: { label: "refusée", icon: "circle-slash", group: "finished" },
  cancelled: { label: "annulée", icon: "circle-slash", group: "finished" },
  expired: { label: "expirée", icon: "clock", group: "finished" },
  stale: { label: "périmée", icon: "history", group: "finished" },
};

/** Les états qui donnent une notification (§5.4, R-EXT-18). */
const NOTIFIED = new Set(["pending", "failed", "unknown"]);

/**
 * @typedef {object} Request
 * @property {string} id identifiant
 * @property {"run" | "merge"} kind type
 * @property {string} task numéro de tâche
 * @property {string} summary résumé construit par le service
 * @property {string} status état
 * @property {string} url page de signature
 * @property {string} created_at date de dépôt
 * @property {string | null} expires_at fin de validité
 * @property {string | null} approved_by signataire
 * @property {string | null} error message d'erreur
 * @property {string[]} warnings avertissements
 */

/**
 * @typedef {{event: "pending" | "failed" | "unknown", request: Request}
 *   | {event: "startup", count: number}} Event
 */

/**
 * Remplace les caractères cachés par leur code (R-EXT-30, règle R-UI-3).
 * @param {string} text texte reçu
 * @returns {string} le texte, par exemple `a⟨U+202E⟩b`
 */
function visible(text) {
  let shown = "";
  for (const character of text) {
    const code = /** @type {number} */ (character.codePointAt(0));
    shown += hidden(code)
      ? `⟨U+${code.toString(16).toUpperCase().padStart(4, "0")}⟩`
      : character;
  }
  return shown;
}

/**
 * @param {number} code point de code
 * @returns {boolean} vrai pour un contrôle (sauf tabulation et saut de ligne), un
 *   caractère bidirectionnel ou invisible
 */
function hidden(code) {
  const ranges = [
    [0x00, 0x08],
    [0x0b, 0x1f],
    [0x7f, 0x9f],
    [0x200b, 0x200f],
    [0x202a, 0x202e],
    [0x2060, 0x2069],
    [0xfeff, 0xfeff],
  ];
  return ranges.some(([low, high]) => code >= low && code <= high);
}

/**
 * @param {unknown} value valeur reçue
 * @returns {value is string} vrai pour un texte de taille raisonnable
 */
function text(value) {
  return typeof value === "string" && value.length <= MAX_TEXT;
}

/**
 * @param {unknown} value valeur reçue
 * @returns {value is string | null} vrai pour un texte ou null
 */
function optional(value) {
  return value === null || text(value);
}

/**
 * Le message d'erreur d'une demande, ou undefined s'il est mal formé.
 * @param {unknown} error champ `error` reçu
 * @returns {string | null | undefined} le message
 */
function errorMessage(error) {
  if (error === null) {
    return null;
  }
  const message = /** @type {{message?: unknown} | undefined} */ (error)?.message;
  return typeof error === "object" && text(message) ? message : undefined;
}

/**
 * Les messages d'avertissement du résultat, ou undefined s'ils sont mal formés.
 * @param {unknown} result champ `result` reçu
 * @returns {string[] | undefined} les messages
 */
function warningMessages(result) {
  if (result === null || typeof result !== "object") {
    return result === null ? [] : undefined;
  }
  const warnings = /** @type {{warnings?: unknown}} */ (result).warnings;
  if (warnings === undefined) {
    return [];
  }
  if (!Array.isArray(warnings)) {
    return undefined;
  }
  const messages = warnings.map((warning) => warning?.message);
  return messages.every(text) ? messages : undefined;
}

/**
 * Contrôle une demande champ par champ (R-EXT-26).
 * @param {unknown} item élément de la liste
 * @returns {Request | null} la demande, ou null si elle est mal formée
 */
function checkRequest(item) {
  if (typeof item !== "object" || item === null) {
    return null;
  }
  const value = /** @type {Record<string, unknown>} */ (item);
  const error = errorMessage(value.error);
  const warnings = warningMessages(value.result);
  const fields =
    text(value.id) &&
    ID.test(value.id) &&
    (value.kind === "run" || value.kind === "merge") &&
    text(value.task) &&
    TASK.test(value.task) &&
    text(value.summary) &&
    text(value.status) &&
    STATUS.test(value.status) &&
    text(value.url) &&
    text(value.created_at) &&
    optional(value.expires_at) &&
    optional(value.approved_by);
  if (!fields || error === undefined || warnings === undefined) {
    return null;
  }
  return /** @type {Request} */ ({
    id: value.id,
    kind: value.kind,
    task: value.task,
    summary: value.summary,
    status: value.status,
    url: value.url,
    created_at: value.created_at,
    expires_at: value.expires_at,
    approved_by: value.approved_by,
    error,
    warnings,
  });
}

/**
 * @param {string} status état reçu
 * @returns {{label: string, icon: string, group: string}} son affichage ; un état
 *   inconnu est montré tel quel dans « Terminées » (R-EXT-14)
 */
function stateOf(status) {
  return (
    Object.getOwnPropertyDescriptor(STATES, status)?.value ?? {
      label: status,
      icon: "circle-outline",
      group: "finished",
    }
  );
}

/**
 * Temps restant avant l'expiration, par exemple « 12 min ».
 * @param {string | null} expiresAt date d'expiration
 * @param {number} now maintenant, en millisecondes
 * @returns {string} le temps restant
 */
function remaining(expiresAt, now) {
  const end = expiresAt === null ? Number.NaN : Date.parse(expiresAt);
  if (Number.isNaN(end)) {
    return "à signer";
  }
  const minutes = Math.floor((end - now) / 60_000);
  if (minutes < 1) {
    return end > now ? "moins d'1 min" : "expire";
  }
  if (minutes < 60) {
    return `${minutes} min`;
  }
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`;
}

/** Les demandes connues, et ce qui a déjà été notifié (R-EXT-17). */
class Store {
  constructor() {
    /** @type {Request[]} */
    this.requests = [];
    /** @type {Set<string>} */
    this.notified = new Set();
    this.started = false;
  }

  /**
   * Remplace la liste et donne les événements à notifier.
   * @param {Request[]} requests liste reçue
   * @returns {Event[]} une notification par demande et par événement
   */
  update(requests) {
    /** @type {Event[]} */
    const events = [];
    for (const request of requests) {
      const key = `${request.id}:${request.status}`;
      if (!NOTIFIED.has(request.status) || this.notified.has(key)) {
        continue;
      }
      this.notified.add(key);
      if (this.started) {
        events.push(/** @type {Event} */ ({ event: request.status, request }));
      }
    }
    if (!this.started) {
      const count = requests.filter((r) => r.status === "pending").length;
      if (count > 0) {
        events.push({ event: "startup", count });
      }
    }
    this.requests = requests;
    this.started = true;
    return events;
  }

  /** @returns {Request[]} les demandes à signer, la plus proche de l'expiration d'abord */
  pending() {
    return this.requests
      .filter((r) => r.status === "pending")
      .sort((a, b) => (a.expires_at ?? "").localeCompare(b.expires_at ?? ""));
  }

  /**
   * @param {string} group pending, active ou finished
   * @returns {Request[]} les demandes du groupe
   */
  group(group) {
    if (group === "pending") {
      return this.pending();
    }
    return this.requests.filter((r) => stateOf(r.status).group === group);
  }

  /**
   * @param {string} id identifiant
   * @returns {Request | undefined} la demande connue
   */
  get(id) {
    return this.requests.find((r) => r.id === id);
  }

  /**
   * La demande désignée par une commande : un identifiant, ou une ligne de l'arbre.
   * @param {unknown} target argument de la commande
   * @returns {Request | undefined} la demande connue
   */
  resolve(target) {
    const node = /** @type {{request?: {id?: unknown}}} */ (target);
    const id = typeof target === "string" ? target : node?.request?.id;
    return typeof id === "string" ? this.get(id) : undefined;
  }
}

module.exports = { ID, STATES, Store, checkRequest, remaining, stateOf, visible };
