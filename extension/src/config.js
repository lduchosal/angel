// @ts-check
// Lecture et contrôle des réglages (specification-extension.md §4). Sans `vscode`
// (R-EXT-8) : la lecture des valeurs est passée en paramètre.

const fs = require("node:fs/promises");
const path = require("node:path");

const LOOPBACK = new Set(["127.0.0.1", "[::1]"]);
const MIN_REFRESH = 5;
const MAX_REFRESH = 300;
const TOKEN = /^[A-Za-z0-9_-]{16,256}$/;

/**
 * @typedef {object} Settings
 * @property {string} url origine d'angel-mcp, sans barre finale
 * @property {string} tokenFile chemin absolu du fichier du jeton
 * @property {string} approveOrigin origine de la page de signature
 * @property {number} refreshSeconds intervalle d'interrogation
 * @property {boolean} notifications notifications actives
 */

/**
 * @typedef {{ok: true, settings: Settings} | {ok: false, problems: string[]}} Checked
 */

/**
 * L'origine d'une URL `http` vers la boucle locale, sinon null.
 * @param {unknown} value valeur du réglage
 * @returns {string | null} l'origine, par exemple `http://127.0.0.1:8750`
 */
function loopbackOrigin(value) {
  const url = parse(value);
  if (url === null || url.protocol !== "http:" || !LOOPBACK.has(url.hostname)) {
    return null;
  }
  return bare(url) ? url.origin : null;
}

/**
 * L'origine `https` sans chemin, écrite exactement, sinon null.
 * @param {unknown} value valeur du réglage
 * @returns {string | null} l'origine, par exemple `https://approve.example.org`
 */
function httpsOrigin(value) {
  const url = parse(value);
  if (url === null || url.protocol !== "https:" || !bare(url)) {
    return null;
  }
  return url.origin === value ? url.origin : null;
}

/**
 * @param {unknown} value texte supposé être une URL
 * @returns {URL | null} l'URL, ou null si ce n'en est pas une
 */
function parse(value) {
  if (typeof value !== "string" || value === "") {
    return null;
  }
  try {
    return new URL(value);
  } catch {
    return null;
  }
}

/**
 * @param {URL} url URL lue
 * @returns {boolean} vrai sans identifiants, chemin, paramètre ni fragment
 */
function bare(url) {
  return (
    url.username === "" &&
    url.password === "" &&
    url.pathname === "/" &&
    url.search === "" &&
    url.hash === ""
  );
}

/**
 * Un réglage `angel.*`, lu seulement dans les réglages de la machine : une valeur
 * du projet est ignorée (R-EXT-9, T-EXT-3).
 * @param {{inspect: (key: string) => {globalValue?: unknown, defaultValue?: unknown}
 *   | undefined}} section `getConfiguration("angel")`
 * @param {string} key nom du réglage
 * @returns {unknown} sa valeur
 */
function machineSetting(section, key) {
  const found = section.inspect(key);
  return found?.globalValue ?? found?.defaultValue;
}

/**
 * Contrôle les réglages (R-EXT-11). Le jeton n'est pas lu ici.
 * @param {(key: string) => unknown} get valeur d'un réglage `angel.*`
 * @returns {Checked} les réglages, ou ce qui manque
 */
function checkSettings(get) {
  /** @type {string[]} */
  const problems = [];
  const url = loopbackOrigin(get("url"));
  if (url === null) {
    problems.push("angel.url : http vers 127.0.0.1 ou [::1], sans chemin");
  }
  const tokenFile = get("tokenFile");
  if (typeof tokenFile !== "string" || !path.isAbsolute(tokenFile)) {
    problems.push("angel.tokenFile : chemin absolu du fichier du jeton");
  }
  const approveOrigin = httpsOrigin(get("approveOrigin"));
  if (approveOrigin === null) {
    problems.push("angel.approveOrigin : origine https de la page, sans chemin");
  }
  const refresh = get("refreshSeconds");
  const refreshOk =
    Number.isInteger(refresh) &&
    /** @type {number} */ (refresh) >= MIN_REFRESH &&
    /** @type {number} */ (refresh) <= MAX_REFRESH;
  if (!refreshOk) {
    problems.push("angel.refreshSeconds : nombre entier de 5 à 300");
  }
  const notifications = get("notifications");
  if (typeof notifications !== "boolean") {
    problems.push("angel.notifications : vrai ou faux");
  }
  if (problems.length > 0) {
    return { ok: false, problems };
  }
  return {
    ok: true,
    settings: /** @type {Settings} */ ({
      url,
      tokenFile,
      approveOrigin,
      refreshSeconds: refresh,
      notifications,
    }),
  };
}

/**
 * L'adresse de la page de signature, si elle est exactement celle attendue
 * (R-EXT-21) : origine de `angel.approveOrigin`, chemin `/requests/<id>`, ni
 * paramètre ni fragment.
 * @param {string} value `url` reçue d'angel-mcp
 * @param {string} origin `angel.approveOrigin`
 * @param {string} id identifiant de la demande
 * @returns {string | null} l'adresse, ou null si elle est refusée
 */
function pageUrl(value, origin, id) {
  const expected = `${origin}/requests/${id}`;
  return value === expected && parse(value)?.href === expected ? expected : null;
}

/**
 * Lit le jeton (R-EXT-10). Le message d'erreur ne contient jamais le jeton.
 * @param {string} file chemin absolu
 * @returns {Promise<{ok: true, token: string} | {ok: false, problem: string}>}
 *   le jeton, ou la raison du refus
 */
async function readToken(file) {
  /** @type {import("node:fs/promises").FileHandle | undefined} */
  let handle;
  try {
    handle = await fs.open(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
    const info = await handle.stat();
    if (!info.isFile()) {
      return { ok: false, problem: "angel.tokenFile : pas un fichier" };
    }
    if ((info.mode & 0o077) !== 0) {
      return {
        ok: false,
        problem: "angel.tokenFile : fichier lisible par le groupe ou les autres",
      };
    }
    const token = (await handle.readFile({ encoding: "utf8" })).trim();
    if (!TOKEN.test(token)) {
      return { ok: false, problem: "angel.tokenFile : jeton vide ou mal formé" };
    }
    return { ok: true, token };
  } catch {
    return { ok: false, problem: "angel.tokenFile : fichier illisible ou absent" };
  } finally {
    await handle?.close();
  }
}

module.exports = {
  checkSettings,
  httpsOrigin,
  loopbackOrigin,
  machineSetting,
  pageUrl,
  readToken,
};
