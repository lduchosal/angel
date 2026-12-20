// @ts-check
// Extension angel pour code-server (specification-extension.md).
// Squelette du lot 1 : la vue, les commandes et les appels arrivent au lot 7.

/**
 * Active l'extension.
 * @param {import("vscode").ExtensionContext} _context contexte fourni par l'éditeur
 * @returns {void}
 */
function activate(_context) {
  // Rien à installer avant le lot 7 : ni vue, ni commande, ni minuteur.
}

/**
 * Désactive l'extension. Rien à arrêter tant qu'aucun minuteur n'existe.
 * @returns {void}
 */
function deactivate() {
  // Rien à arrêter : activate() ne crée encore aucun minuteur ni appel.
}

module.exports = { activate, deactivate };
