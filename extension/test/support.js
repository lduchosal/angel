// @ts-check
// Faux module `vscode`, faux angel-mcp et réglages de test (specification-extension.md
// §10 : T-EXT-1 à 15 utilisent un faux serveur HTTP et un faux module `vscode`).

const fs = require("node:fs");
const http = require("node:http");
const Module = require("node:module");
const os = require("node:os");
const path = require("node:path");

const TOKEN = "jeton-de-test-0123456789abcdef";
const ORIGIN = "https://approve.example.org";
const IDS = [
  "018f3c1e-7b2a-7c4d-9e5f-0123456789ab",
  "018f3c1e-7b2a-7c4d-9e5f-0123456789ac",
  "018f3c1e-7b2a-7c4d-9e5f-0123456789ad",
];

/**
 * Une demande telle qu'angel-mcp la renvoie.
 * @param {Record<string, unknown>} [fields] champs à remplacer
 * @returns {Record<string, unknown>} la demande
 */
function request(fields = {}) {
  const id = /** @type {string} */ (fields.id ?? IDS[0]);
  return {
    id,
    kind: "run",
    task: "1400",
    summary: "deploy-web, web1.example.org, simulation",
    status: "pending",
    duplicate: false,
    url: `${ORIGIN}/requests/${id}`,
    created_at: "2026-01-15T10:00:00Z",
    expires_at: "2026-01-15T10:30:00Z",
    approved_by: null,
    result: null,
    error: null,
    ...fields,
  };
}

/** Un émetteur d'événements, comme `vscode.EventEmitter`. */
class EventEmitter {
  constructor() {
    /** @type {((value: unknown) => void)[]} */
    this.listeners = [];
    /** @type {unknown[]} */
    this.fired = [];
    this.event = (/** @type {(value: unknown) => void} */ listener) => {
      this.listeners.push(listener);
      return { dispose() {} };
    };
  }

  /** @param {unknown} value valeur émise */
  fire(value) {
    this.fired.push(value);
    for (const listener of this.listeners) {
      listener(value);
    }
  }
}

/**
 * Un faux module `vscode`, qui enregistre ce que l'extension affiche.
 * @param {{global?: Record<string, unknown>, workspace?: Record<string, unknown>,
 *   answers?: (string | undefined)[]}} [options] réglages et réponses de l'humain
 * @returns {any} le module, et ses enregistrements dans `shown`
 */
function fakeVscode(options = {}) {
  const shown = {
    /** @type {{level: string, text: string, items: unknown[]}[]} */
    messages: [],
    /** @type {string[]} */
    opened: [],
    /** @type {string[]} */
    clipboard: [],
    /** @type {string[]} */
    log: [],
    /** @type {unknown[][]} */
    executed: [],
    /** @type {Map<string, (...args: unknown[]) => unknown>} */
    commands: new Map(),
    /** @type {any} */
    view: null,
    /** @type {any} */
    status: null,
    /** @type {((event: {affectsConfiguration: (key: string) => boolean}) => void)[]} */
    configListeners: [],
    /** @type {any} */
    provider: null,
  };
  const answers = [...(options.answers ?? [])];
  /**
   * @param {string} level niveau
   * @returns {(text: string, ...items: unknown[]) => Promise<unknown>} l'affichage
   */
  const message =
    (level) =>
    (text, ...items) => {
      shown.messages.push({ level, text, items });
      return Promise.resolve(answers.shift());
    };
  const defaults = {
    url: "http://127.0.0.1:8750",
    tokenFile: "",
    approveOrigin: "",
    refreshSeconds: 10,
    notifications: true,
  };
  class TreeItem {
    /**
     * @param {string} label libellé
     * @param {number} state état replié
     */
    constructor(label, state) {
      this.label = label;
      this.collapsibleState = state;
    }
  }
  class ThemeIcon {
    /** @param {string} id nom de l'icône */
    constructor(id) {
      this.id = id;
    }
  }
  const uri = (/** @type {string} */ text, /** @type {string} */ uriPath) => ({
    text,
    path: uriPath,
    toString: () => text,
  });
  return {
    shown,
    EventEmitter,
    TreeItem,
    ThemeIcon,
    TreeItemCollapsibleState: { None: 0, Collapsed: 1, Expanded: 2 },
    StatusBarAlignment: { Left: 1, Right: 2 },
    Uri: {
      parse: (/** @type {string} */ text) => uri(text, new URL(text).pathname),
      from: (/** @type {{scheme: string, path: string}} */ parts) =>
        uri(`${parts.scheme}:${parts.path}`, parts.path),
    },
    window: {
      showInformationMessage: message("information"),
      showWarningMessage: message("avertissement"),
      showErrorMessage: message("erreur"),
      createOutputChannel: () => ({
        appendLine: (/** @type {string} */ line) => shown.log.push(line),
        dispose() {},
      }),
      createTreeView: (/** @type {string} */ id, /** @type {any} */ view) => {
        shown.view = {
          id,
          ...view,
          message: undefined,
          badge: undefined,
          dispose() {},
        };
        return shown.view;
      },
      createStatusBarItem: () => {
        shown.status = {
          text: "",
          command: "",
          visible: false,
          show() {
            this.visible = true;
          },
          hide() {
            this.visible = false;
          },
          dispose() {},
        };
        return shown.status;
      },
      showTextDocument: () => Promise.resolve(),
    },
    workspace: {
      getConfiguration: () => ({
        inspect: (/** @type {string} */ key) => ({
          defaultValue: /** @type {Record<string, unknown>} */ (defaults)[key],
          globalValue: options.global?.[key],
          workspaceValue: options.workspace?.[key],
          workspaceFolderValue: options.workspace?.[key],
        }),
      }),
      registerTextDocumentContentProvider: (
        /** @type {string} */ _scheme,
        /** @type {any} */ provider,
      ) => {
        shown.provider = provider;
        return { dispose() {} };
      },
      onDidChangeConfiguration: (/** @type {any} */ listener) => {
        shown.configListeners.push(listener);
        return { dispose() {} };
      },
      openTextDocument: (/** @type {unknown} */ target) =>
        Promise.resolve({ uri: target }),
    },
    commands: {
      registerCommand: (
        /** @type {string} */ name,
        /** @type {(...args: unknown[]) => unknown} */ run,
      ) => {
        shown.commands.set(name, run);
        return { dispose() {} };
      },
      executeCommand: (/** @type {unknown[]} */ ...args) => {
        shown.executed.push(args);
        return Promise.resolve();
      },
    },
    env: {
      openExternal: (/** @type {{text: string}} */ target) => {
        shown.opened.push(target.text);
        return Promise.resolve(true);
      },
      clipboard: {
        writeText: (/** @type {string} */ text) => {
          shown.clipboard.push(text);
          return Promise.resolve();
        },
      },
    },
  };
}

/**
 * Charge `src/extension.js` avec le faux module `vscode`.
 * @param {any} vscode faux module
 * @returns {typeof import("../src/extension.js")} le module de l'extension
 */
function loadExtension(vscode) {
  const file = require.resolve("../src/extension.js");
  delete require.cache[file];
  const load = /** @type {any} */ (Module)._load;
  /** @type {any} */ (Module)._load = (
    /** @type {string} */ name,
    /** @type {unknown[]} */ ...rest
  ) => (name === "vscode" ? vscode : load(name, ...rest));
  try {
    return require(file);
  } finally {
    /** @type {any} */ (Module)._load = load;
  }
}

/**
 * Un fichier de jeton, lisible par son seul propriétaire.
 * @param {string} [content] contenu
 * @param {number} [mode] droits
 * @returns {string} son chemin
 */
function tokenFile(content = `${TOKEN}\n`, mode = 0o600) {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "angel-ext-"));
  const file = path.join(folder, "token");
  fs.writeFileSync(file, content, { mode });
  fs.chmodSync(file, mode);
  return file;
}

/**
 * @typedef {object} Served
 * @property {string} url origine du faux angel-mcp
 * @property {{method: string, url: string, authorization: string}[]} calls appels reçus
 * @property {(req: http.IncomingMessage, res: http.ServerResponse) => void} handler
 *   réponse à donner, modifiable par le test
 * @property {() => Promise<void>} close arrêt
 */

/**
 * Un faux angel-mcp sur 127.0.0.1.
 * @param {(req: http.IncomingMessage, res: http.ServerResponse) => void} handler
 *   réponse à chaque appel
 * @returns {Promise<Served>} le serveur
 */
async function serve(handler) {
  /** @type {Served} */
  const served = {
    url: "",
    calls: [],
    handler,
    close: () => Promise.resolve(),
  };
  const server = http.createServer((req, res) => {
    served.calls.push({
      method: req.method ?? "",
      url: req.url ?? "",
      authorization: req.headers.authorization ?? "",
    });
    served.handler(req, res);
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(null)));
  const address = /** @type {import("node:net").AddressInfo} */ (server.address());
  served.url = `http://127.0.0.1:${address.port}`;
  served.close = () =>
    new Promise((resolve) => {
      server.closeAllConnections();
      server.close(() => resolve());
    });
  return served;
}

/**
 * Répond du JSON.
 * @param {unknown} body corps
 * @param {number} [status] code HTTP
 * @returns {(req: http.IncomingMessage, res: http.ServerResponse) => void} la réponse
 */
function json(body, status = 200) {
  return (_req, res) => {
    res.writeHead(status, { "Content-Type": "application/json" });
    res.end(JSON.stringify(body));
  };
}

module.exports = {
  IDS,
  ORIGIN,
  TOKEN,
  fakeVscode,
  json,
  loadExtension,
  request,
  serve,
  tokenFile,
};
