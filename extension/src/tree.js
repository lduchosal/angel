// @ts-check
// Vue « Demandes » (specification-extension.md §5.1). Toute donnée est du texte
// simple : libellés, descriptions et infobulles, jamais de Markdown (R-EXT-29).

const { remaining, stateOf, visible } = require("./store.js");

const GROUPS = [
  { group: "pending", label: "À signer", open: true },
  { group: "active", label: "En cours", open: true },
  { group: "finished", label: "Terminées", open: false },
];

/**
 * @typedef {{kind: "group", group: string, label: string, open: boolean}
 *   | {kind: "request", request: import("./store.js").Request}
 *   | {kind: "text", label: string, command?: string}} Node
 */

/**
 * L'infobulle d'une demande, en texte simple.
 * @param {import("./store.js").Request} request demande
 * @returns {string} une ligne par information
 */
function tooltip(request) {
  const lines = [
    `Type : ${request.kind}`,
    `Tâche : #${request.task}`,
    `Résumé : ${request.summary}`,
    `État : ${stateOf(request.status).label}`,
    `Déposée : ${request.created_at}`,
  ];
  if (request.expires_at !== null) {
    lines.push(`Expire : ${request.expires_at}`);
  }
  if (request.approved_by !== null) {
    lines.push(`Signée par : ${request.approved_by}`);
  }
  if (request.error !== null) {
    lines.push(`Erreur : ${request.error}`);
  }
  for (const warning of request.warnings) {
    lines.push(`Avertissement : ${warning}`);
  }
  return visible(lines.join("\n"));
}

class RequestTree {
  /**
   * @param {typeof import("vscode")} vscode API de l'éditeur
   * @param {import("./store.js").Store} store demandes connues
   * @param {() => number} now maintenant, en millisecondes
   */
  constructor(vscode, store, now) {
    this.vscode = vscode;
    this.store = store;
    this.now = now;
    /** @type {string[] | null} */
    this.problems = null;
    /** @type {import("vscode").EventEmitter<Node | undefined>} */
    this.changed = new vscode.EventEmitter();
    this.onDidChangeTreeData = this.changed.event;
  }

  /**
   * Montre ce qui manque dans les réglages, ou la liste si `problems` est null.
   * @param {string[] | null} problems réglages manquants ou invalides
   * @returns {void}
   */
  show(problems) {
    this.problems = problems;
    this.changed.fire(undefined);
  }

  /**
   * @param {Node} [node] parent, ou rien pour la racine
   * @returns {Node[]} les enfants
   */
  getChildren(node) {
    if (node === undefined) {
      return this.roots();
    }
    if (node.kind !== "group") {
      return [];
    }
    return this.store
      .group(node.group)
      .map((request) => ({ kind: "request", request }));
  }

  /** @returns {Node[]} groupes non vides, ou un message (R-EXT-11, R-EXT-13) */
  roots() {
    if (this.problems !== null) {
      return [
        ...this.problems.map((label) => /** @type {Node} */ ({ kind: "text", label })),
        { kind: "text", label: "Ouvrir les réglages", command: "angel.settings" },
      ];
    }
    /** @type {Node[]} */
    const groups = GROUPS.filter((g) => this.store.group(g.group).length > 0).map(
      (g) => ({ kind: "group", ...g }),
    );
    return groups.length > 0 ? groups : [{ kind: "text", label: "Aucune demande" }];
  }

  /**
   * @param {Node} node élément de l'arbre
   * @returns {import("vscode").TreeItem} son affichage
   */
  getTreeItem(node) {
    const { TreeItem, TreeItemCollapsibleState, ThemeIcon } = this.vscode;
    if (node.kind === "group") {
      const state = node.open
        ? TreeItemCollapsibleState.Expanded
        : TreeItemCollapsibleState.Collapsed;
      const item = new TreeItem(node.label, state);
      item.id = `group:${node.group}`;
      return item;
    }
    if (node.kind === "text") {
      const item = new TreeItem(node.label, TreeItemCollapsibleState.None);
      if (node.command !== undefined) {
        item.command = { command: node.command, title: node.label };
        item.iconPath = new ThemeIcon("gear");
      }
      return item;
    }
    return this.requestItem(node.request);
  }

  /**
   * @param {import("./store.js").Request} request demande
   * @returns {import("vscode").TreeItem} sa ligne
   */
  requestItem(request) {
    const { TreeItem, TreeItemCollapsibleState, ThemeIcon } = this.vscode;
    const state = stateOf(request.status);
    const label = visible(`#${request.task} ${request.summary}`);
    const item = new TreeItem(label, TreeItemCollapsibleState.None);
    item.id = request.id;
    item.description =
      request.status === "pending"
        ? remaining(request.expires_at, this.now())
        : state.label;
    item.iconPath = new ThemeIcon(state.icon);
    item.tooltip = tooltip(request);
    item.contextValue = `request:${request.status}:${request.kind}`;
    if (request.status === "pending") {
      item.command = {
        command: "angel.open",
        title: "Ouvrir",
        arguments: [request.id],
      };
    }
    return item;
  }
}

module.exports = { RequestTree, tooltip };
