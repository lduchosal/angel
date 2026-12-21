// @ts-check
// Extension angel pour code-server (specification-extension.md) : activation,
// interrogation d'angel-mcp et commandes. Un confort, pas une barrière (§2).

const vscode = require("vscode");
const { Api, ApiError, Poller } = require("./api.js");
const { checkSettings, machineSetting, pageUrl, readToken } = require("./config.js");
const { cancelFailed, confirmCancel, notify, showCounts } = require("./notify.js");
const { OutputProvider, SCHEME } = require("./output.js");
const { Store } = require("./store.js");
const { RequestTree } = require("./tree.js");

const KEYS = ["url", "tokenFile", "approveOrigin", "refreshSeconds", "notifications"];
const WITH_OUTPUT = new Set(["running", "done", "failed", "unknown"]);
const CANCELLABLE = new Set(["preparing", "pending"]);

class Controller {
  /**
   * @param {typeof import("vscode")} api API de l'éditeur
   * @param {{fetch?: typeof fetch, now?: () => number}} [options] pour les tests
   */
  constructor(api, options = {}) {
    this.vscode = api;
    this.fetch = options.fetch;
    this.now = options.now ?? Date.now;
    this.store = new Store();
    this.channel = api.window.createOutputChannel("angel");
    this.tree = new RequestTree(api, this.store, this.now);
    this.view = api.window.createTreeView("angel.requests", {
      treeDataProvider: this.tree,
    });
    this.status = api.window.createStatusBarItem(api.StatusBarAlignment.Left);
    /** @type {import("./config.js").Settings | null} */
    this.settings = null;
    /** @type {Api | null} */
    this.api = null;
    this.output = new OutputProvider(
      api,
      { output: (id, offset) => this.client().output(id, offset) },
      () => this.refreshMs(),
    );
    /** @type {Poller | null} */
    this.poller = null;
    /** @type {number | null} */
    this.fetchedAt = null;
    this.generation = 0;
    /** @type {Promise<void>} premier démarrage, pour les tests */
    this.started = Promise.resolve();
  }

  /** @returns {Api} le client d'angel-mcp, une fois les réglages valables */
  client() {
    if (this.api === null) {
      throw new ApiError("network", "réglages incomplets");
    }
    return this.api;
  }

  /** @returns {number} l'intervalle normal, en millisecondes */
  refreshMs() {
    return (this.settings?.refreshSeconds ?? 10) * 1000;
  }

  /**
   * Lit les réglages et le jeton ; sans eux, aucun appel réseau (R-EXT-11).
   * @returns {Promise<void>}
   */
  async start() {
    this.stop();
    const generation = this.generation;
    const section = this.vscode.workspace.getConfiguration("angel");
    const checked = checkSettings((key) => machineSetting(section, key));
    if (!checked.ok) {
      this.tree.show(checked.problems);
      return;
    }
    const token = await readToken(checked.settings.tokenFile);
    if (generation !== this.generation) {
      return; // arrêtée ou redémarrée pendant la lecture du jeton
    }
    if (!token.ok) {
      this.tree.show([token.problem]);
      return;
    }
    const tokenFile = checked.settings.tokenFile;
    this.settings = checked.settings;
    this.api = new Api({
      base: checked.settings.url,
      readToken: async () => {
        const again = await readToken(tokenFile);
        return again.ok ? again.token : null;
      },
      log: (message) => this.channel.appendLine(message),
      fetch: this.fetch,
    });
    this.api.token = token.token;
    this.tree.show(null);
    this.poller = new Poller(
      () => this.list(),
      () => this.refreshMs(),
    );
    await this.poller.run();
  }

  /** @returns {Promise<void>} une lecture de la liste ; lève en cas d'échec */
  async list() {
    try {
      this.received(await this.client().list());
    } catch (error) {
      this.failed(error);
      throw error;
    }
  }

  /**
   * @param {import("./store.js").Request[]} requests liste reçue
   * @returns {void}
   */
  received(requests) {
    const events = this.store.update(requests);
    this.fetchedAt = this.now();
    this.view.message = undefined;
    if (this.settings?.notifications) {
      notify(this.vscode, events, {
        open: (request) => this.open(request.id),
        output: (request) => this.showOutput(request.id),
        showView: () => this.vscode.commands.executeCommand("angel.requests.focus"),
      });
    }
    showCounts(this.view, this.status, this.store.pending().length, true);
    this.tree.show(null);
  }

  /**
   * Garde la dernière liste et dit de quand elle date (R-EXT-25).
   * @param {unknown} error erreur de l'appel
   * @returns {void}
   */
  failed(error) {
    if (this.poller?.failures === 0) {
      const message = error instanceof ApiError ? error.message : "erreur inattendue";
      this.channel.appendLine(`liste des demandes : ${message}`);
    }
    const since =
      this.fetchedAt === null
        ? ""
        : `, données de ${new Date(this.fetchedAt).toTimeString().slice(0, 5)}`;
    this.view.message = `angel injoignable${since}`;
    showCounts(this.view, this.status, this.store.pending().length, false);
    this.tree.show(null);
  }

  /** @returns {Promise<void>} retour au rythme normal et lecture (R-EXT-24) */
  async refresh() {
    await this.poller?.now();
  }

  /**
   * Ouvre la page de signature, après un clic seulement (R-EXT-20, R-EXT-21).
   * @param {unknown} target demande
   * @returns {Promise<void>}
   */
  async open(target) {
    const request = this.store.resolve(target);
    if (request === undefined || this.settings === null) {
      return;
    }
    const url = pageUrl(request.url, this.settings.approveOrigin, request.id);
    if (url === null) {
      this.vscode.window.showErrorMessage(
        "Adresse de la page refusée : elle ne correspond pas à angel.approveOrigin.",
      );
      return;
    }
    await this.vscode.env.openExternal(this.vscode.Uri.parse(url, true));
  }

  /** @returns {Promise<void>} ouvre la demande qui expire en premier */
  async openNext() {
    const next = this.store.pending()[0];
    if (next !== undefined) {
      await this.open(next.id);
    }
  }

  /** @param {unknown} target demande */
  async showOutput(target) {
    const request = this.store.resolve(target);
    if (request?.kind === "run" && WITH_OUTPUT.has(request.status)) {
      await this.output.open(request.id);
    }
  }

  /**
   * Annule après confirmation ; jamais réessayé (R-EXT-27).
   * @param {unknown} target demande
   * @returns {Promise<void>}
   */
  async cancel(target) {
    const request = this.store.resolve(target);
    if (request === undefined || !CANCELLABLE.has(request.status)) {
      return;
    }
    if (!(await confirmCancel(this.vscode, request.task))) {
      return;
    }
    /** @type {boolean | null} */
    let conflict = null;
    try {
      await this.client().cancel(request.id);
    } catch (error) {
      conflict = error instanceof ApiError && error.status === 409;
    }
    await this.refresh();
    if (conflict !== null) {
      cancelFailed(this.vscode, conflict, this.store.get(request.id));
    }
  }

  /** @param {unknown} target demande */
  async copyId(target) {
    const request = this.store.resolve(target);
    if (request !== undefined) {
      await this.vscode.env.clipboard.writeText(request.id);
    }
  }

  /** Arrête le minuteur et les appels en cours (R-EXT-28). */
  stop() {
    this.generation += 1;
    this.poller?.stop();
    this.poller = null;
    this.api?.abortAll();
    this.api = null;
    this.settings = null;
  }

  /** Arrête tout, à la désactivation. */
  dispose() {
    this.stop();
    this.output.dispose();
  }
}

/** @type {Controller | null} */
let controller = null;

/**
 * Active l'extension.
 * @param {import("vscode").ExtensionContext} context contexte fourni par l'éditeur
 * @param {{fetch?: typeof fetch, now?: () => number}} [options] pour les tests
 * @returns {Controller} le contrôleur, pour les tests
 */
function activate(context, options) {
  const current = new Controller(vscode, options);
  controller = current;
  const commands = {
    "angel.open": (/** @type {unknown} */ t) => current.open(t),
    "angel.output": (/** @type {unknown} */ t) => current.showOutput(t),
    "angel.cancel": (/** @type {unknown} */ t) => current.cancel(t),
    "angel.copyId": (/** @type {unknown} */ t) => current.copyId(t),
    "angel.refresh": () => current.refresh(),
    "angel.openNext": () => current.openNext(),
    "angel.settings": () =>
      vscode.commands.executeCommand(
        "workbench.action.openSettings",
        "@ext:lduchosal.angel-code-server",
      ),
  };
  for (const [name, run] of Object.entries(commands)) {
    context.subscriptions.push(vscode.commands.registerCommand(name, run));
  }
  context.subscriptions.push(
    vscode.workspace.registerTextDocumentContentProvider(SCHEME, current.output),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (KEYS.some((key) => event.affectsConfiguration(`angel.${key}`))) {
        current.start();
      }
    }),
    current.view,
    current.status,
    current.channel,
  );
  current.started = current.start();
  return current;
}

/**
 * Désactive l'extension : aucun minuteur ni appel ne reste (R-EXT-28).
 * @returns {void}
 */
function deactivate() {
  controller?.dispose();
  controller = null;
}

module.exports = { Controller, activate, deactivate };
