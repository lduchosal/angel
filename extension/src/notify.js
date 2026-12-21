// @ts-check
// Notifications et barre d'état (specification-extension.md §5.3, §5.4). Les textes
// sont fixes, avec des nombres et le numéro de tâche seulement (R-EXT-16), car VS
// Code y transforme `[texte](adresse)` en lien.

const { stateOf } = require("./store.js");

/**
 * @typedef {object} Actions
 * @property {(request: import("./store.js").Request) => void} open page de signature
 * @property {(request: import("./store.js").Request) => void} output journal
 * @property {() => void} showView vue « Demandes »
 */

/**
 * @param {number} count nombre de demandes
 * @returns {string} « 3 demandes à signer »
 */
function toSign(count) {
  return count > 1 ? `${count} demandes à signer` : "1 demande à signer";
}

/**
 * Montre les notifications d'une mise à jour (R-EXT-17, R-EXT-18).
 * @param {typeof import("vscode")} vscode API de l'éditeur
 * @param {import("./store.js").Event[]} events événements de la mise à jour
 * @param {Actions} actions ce que font les boutons
 * @returns {void}
 */
function notify(vscode, events, actions) {
  const window = vscode.window;
  const pending = events.flatMap((e) => (e.event === "pending" ? [e.request] : []));
  if (pending.length === 1) {
    const request = pending[0];
    window
      .showInformationMessage(`Demande à signer, tâche #${request.task}`, "Ouvrir")
      .then((choice) => choice && actions.open(request));
  } else if (pending.length > 1) {
    window
      .showInformationMessage(toSign(pending.length), "Afficher")
      .then((choice) => choice && actions.showView());
  }
  for (const event of events) {
    notifyOne(window, event, actions);
  }
}

/**
 * La notification d'un événement autre qu'une nouvelle demande à signer.
 * @param {typeof import("vscode").window} window fenêtre de l'éditeur
 * @param {import("./store.js").Event} event événement
 * @param {Actions} actions ce que font les boutons
 * @returns {void}
 */
function notifyOne(window, event, actions) {
  if (event.event === "startup") {
    window
      .showInformationMessage(toSign(event.count), "Afficher")
      .then((choice) => choice && actions.showView());
  } else if (event.event === "failed") {
    const request = event.request;
    const action = request.kind === "run" ? actions.output : actions.open;
    window
      .showErrorMessage(
        `Échec, tâche #${request.task}`,
        request.kind === "run" ? "Journal" : "Ouvrir",
      )
      .then((choice) => choice && action(request));
  } else if (event.event === "unknown") {
    const request = event.request;
    window
      .showWarningMessage(`Résultat à vérifier, tâche #${request.task}`, "Ouvrir")
      .then((choice) => choice && actions.open(request));
  }
}

/**
 * Badge de la vue (R-EXT-12) et barre d'état.
 * @param {import("vscode").TreeView<unknown>} view vue « Demandes »
 * @param {import("vscode").StatusBarItem} item élément de la barre d'état
 * @param {number} pending nombre de demandes à signer
 * @param {boolean} reachable faux pendant une panne
 * @returns {void}
 */
function showCounts(view, item, pending, reachable) {
  view.badge =
    pending > 0 ? { value: pending, tooltip: `${pending} à signer` } : undefined;
  showStatus(item, pending, reachable);
}

/**
 * Demande confirmation avant d'annuler (§5.2).
 * @param {typeof import("vscode")} vscode API de l'éditeur
 * @param {string} task numéro de tâche
 * @returns {Promise<boolean>} vrai si l'humain confirme
 */
async function confirmCancel(vscode, task) {
  const confirm = "Annuler la demande";
  const choice = await vscode.window.showWarningMessage(
    `Annuler la demande, tâche #${task} ?`,
    { modal: true },
    confirm,
  );
  return choice === confirm;
}

/**
 * Dit pourquoi l'annulation n'a pas eu lieu, avec l'état actualisé (R-EXT-27).
 * @param {typeof import("vscode")} vscode API de l'éditeur
 * @param {boolean} conflict vrai après une réponse 409
 * @param {import("./store.js").Request | undefined} request la demande actualisée
 * @returns {void}
 */
function cancelFailed(vscode, conflict, request) {
  const state = request === undefined ? "inconnu" : stateOf(request.status).label;
  vscode.window.showErrorMessage(
    conflict ? `Demande non annulable, état : ${state}` : "Annulation impossible",
  );
}

/**
 * La barre d'état : visible s'il y a une demande à signer, ou si angel-mcp ne
 * répond pas (§5.3).
 * @param {import("vscode").StatusBarItem} item élément de la barre d'état
 * @param {number} pending nombre de demandes à signer
 * @param {boolean} reachable faux pendant une panne
 * @returns {void}
 */
function showStatus(item, pending, reachable) {
  if (!reachable) {
    item.text = "$(warning) angel injoignable";
    item.command = "angel.refresh";
    item.show();
  } else if (pending > 0) {
    item.text = `$(key) ${pending} à signer`;
    item.command = "angel.openNext";
    item.show();
  } else {
    item.hide();
  }
}

module.exports = { cancelFailed, confirmCancel, notify, showCounts, showStatus };
