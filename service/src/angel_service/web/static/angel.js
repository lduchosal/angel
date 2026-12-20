// angel: the only script of the signature page (§3.1). No framework, no build.
// Every value is written with textContent, never innerHTML (R-UI-2).

const REFRESH_MS = 5000;

function toBase64url(buffer) {
  const bytes = new Uint8Array(buffer);
  let text = "";
  for (const byte of bytes) {
    text += String.fromCodePoint(byte);
  }
  return btoa(text).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

function fromBase64url(text) {
  const base64 = text.replaceAll("-", "+").replaceAll("_", "/");
  const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
  return Uint8Array.from(atob(padded), (c) => c.codePointAt(0));
}

function say(text) {
  document.getElementById("message").textContent = text;
}

async function postJson(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error ? data.error.message : `erreur ${response.status}`);
  }
  return data;
}

function credentialJson(credential) {
  const response = credential.response;
  return {
    id: credential.id,
    rawId: toBase64url(credential.rawId),
    type: credential.type,
    response: {
      clientDataJSON: toBase64url(response.clientDataJSON),
      authenticatorData: toBase64url(response.authenticatorData),
      signature: toBase64url(response.signature),
    },
  };
}

async function getAssertion(options) {
  const credential = await navigator.credentials.get({
    publicKey: {
      challenge: fromBase64url(options.challenge),
      rpId: options.rpId,
      timeout: options.timeout,
      userVerification: options.userVerification,
      allowCredentials: options.allowCredentials.map((item) => ({
        type: item.type,
        id: fromBase64url(item.id),
      })),
    },
  });
  return credentialJson(credential);
}

function remainingText(seconds) {
  if (seconds === null || seconds === undefined || seconds === "") {
    return "";
  }
  const value = Number(seconds);
  const minutes = Math.floor(value / 60);
  return `${minutes} min ${String(value % 60).padStart(2, "0")} s`;
}

function cell(row, text) {
  const td = document.createElement("td");
  td.textContent = text;
  row.appendChild(td);
  return td;
}

function listRow(item) {
  const row = document.createElement("tr");
  row.className = `status-${item.status}`;
  cell(row, item.kind);
  cell(row, item.agent);
  cell(row, item.task);
  const link = document.createElement("a");
  link.href = `/requests/${encodeURIComponent(item.id)}`;
  link.textContent = item.summary;
  cell(row, "").appendChild(link);
  cell(row, item.status_label);
  cell(row, remainingText(item.remaining));
  return row;
}

async function refreshList() {
  try {
    const response = await fetch("/", {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });
    if (!response.ok) {
      say("Session expirée : rechargez la page.");
      return;
    }
    const data = await response.json();
    document.getElementById("requests").replaceChildren(...data.requests.map(listRow));
  } catch {
    say("Liste non mise à jour : service injoignable.");
  }
}

function setupList() {
  for (const td of document.querySelectorAll("td[data-remaining]")) {
    td.textContent = remainingText(td.dataset.remaining);
  }
  setInterval(refreshList, REFRESH_MS);
}

function setupLogin() {
  document.getElementById("login").addEventListener("click", async () => {
    try {
      const options = await postJson("/api/login/options", {});
      await postJson("/api/login", await getAssertion(options));
      window.location.assign("/");
    } catch (error) {
      say(`Connexion refusée : ${error.message}`);
    }
  });
}

async function sign(article, button) {
  button.disabled = true;
  const id = article.dataset.id;
  try {
    const options = await postJson(`/api/requests/${id}/challenge`, {
      payload_sha256: article.dataset.payloadSha256,
    });
    await postJson(`/api/requests/${id}/approve`, await getAssertion(options));
    say("Demande signée.");
    window.location.reload();
  } catch (error) {
    say(`Signature refusée : ${error.message}`);
    button.disabled = article.dataset.status !== "pending";
  }
}

async function reject(article) {
  const comment = document.getElementById("comment").value;
  try {
    await postJson(`/api/requests/${article.dataset.id}/reject`, {
      comment: comment === "" ? null : comment,
    });
    window.location.reload();
  } catch (error) {
    say(`Refus impossible : ${error.message}`);
  }
}

async function followStatus(article, button) {
  try {
    const response = await fetch("/", {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });
    if (!response.ok) {
      return;
    }
    const data = await response.json();
    const item = data.requests.find((r) => r.id === article.dataset.id);
    if (item === undefined || item.status !== "pending") {
      article.dataset.status = item === undefined ? "" : item.status;
      button.disabled = true;
      document.getElementById("reject").disabled = true;
      say("La demande n'est plus en attente de signature : rechargez la page.");
    }
  } catch {
    say("État non mis à jour : service injoignable.");
  }
}

function setupDetail() {
  const article = document.getElementById("request");
  const button = document.getElementById("sign");
  if (button === null) {
    return;
  }
  // R-UI-5: inactive until the page is fully loaded, and as soon as the
  // request is no longer pending.
  window.addEventListener("load", () => {
    button.disabled = article.dataset.status !== "pending";
  });
  setInterval(() => followStatus(article, button), REFRESH_MS);
  button.addEventListener("click", () => sign(article, button));
  document.getElementById("reject").addEventListener("click", () => reject(article));
}

function credentialBlock(label, created) {
  const data = new Uint8Array(created.response.getAuthenticatorData());
  const flags = data[32];
  const idLength = (data[53] << 8) | data[54];
  const idEnd = 55 + idLength;
  if ((flags & 0x80) !== 0) {
    throw new Error("extensions dans la réponse de la clé : non prises en charge");
  }
  const lines = [
    "[[users.credentials]]",
    `label = ${JSON.stringify(label)}`,
    `id = "${toBase64url(data.slice(55, idEnd))}"`,
    `public_key = "${toBase64url(data.slice(idEnd))}"`,
  ];
  return { toml: lines.join("\n"), backup: (flags & 0x08) !== 0 };
}

function setupEnroll() {
  document.getElementById("enroll").addEventListener("click", async () => {
    try {
      const user = document.getElementById("enroll-user").value;
      const options = await postJson("/api/enroll/options", { user });
      const created = await navigator.credentials.create({
        publicKey: {
          ...options,
          challenge: fromBase64url(options.challenge),
          user: { ...options.user, id: fromBase64url(options.user.id) },
          excludeCredentials: options.excludeCredentials.map((item) => ({
            type: item.type,
            id: fromBase64url(item.id),
          })),
        },
      });
      const block = credentialBlock(
        document.getElementById("enroll-label").value,
        created,
      );
      document.getElementById("toml").textContent = block.toml;
      document.getElementById("backup").textContent = block.backup
        ? "Clé synchronisable (copiée par un trousseau en ligne)."
        : "Clé non synchronisable : elle reste sur cet appareil.";
    } catch (error) {
      say(`Enregistrement impossible : ${error.message}`);
    }
  });
}

function setupLogout() {
  const button = document.getElementById("logout");
  if (button === null) {
    return;
  }
  button.addEventListener("click", async () => {
    await postJson("/api/logout", {});
    window.location.assign("/login");
  });
}

const PAGES = {
  login: setupLogin,
  list: setupList,
  detail: setupDetail,
  enroll: setupEnroll,
};

document.addEventListener("DOMContentLoaded", () => {
  setupLogout();
  const setup = PAGES[document.body.dataset.page];
  if (setup !== undefined) {
    setup();
  }
});
