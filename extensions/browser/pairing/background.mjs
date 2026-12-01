import { createPairing } from "./worker.mjs";

const pairing = createPairing(chrome.storage.session, fetch);
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL("popup.html")
      || !message || typeof message !== "object" || Array.isArray(message)) return false;
  const keys = Object.keys(message).sort().join(",");
  if (message.action === "state" && keys === "action") {
    void pairing.state().then((state) => reply({ state }), () => reply({ state: "unavailable" }));
    return true;
  }
  let operation;
  if (message.action === "enroll" && keys === "action,code") operation = pairing.enroll(message.code);
  else if (message.action === "heartbeat" && keys === "action") operation = pairing.heartbeat();
  else if (message.action === "configuration" && keys === "action") operation = pairing.configuration();
  else if (message.action === "revoke" && keys === "action") operation = pairing.revoke();
  else if (message.action === "disconnect" && keys === "action") operation = pairing.disconnect();
  else return false;
  void operation.then((ok) => reply({ ok: ok === true }), () => reply({ ok: false }));
  return true;
});
