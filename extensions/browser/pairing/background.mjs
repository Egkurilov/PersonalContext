import { createPairing } from "./worker.mjs";

const pairing = createPairing(chrome.storage.session, fetch);
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL("popup.html")
      || !message || typeof message !== "object" || Array.isArray(message)) return false;
  const keys = Object.keys(message).sort().join(",");
  let operation;
  if (message.action === "enroll" && keys === "action,code") operation = pairing.enroll(message.code);
  else if (message.action === "heartbeat" && keys === "action") operation = pairing.heartbeat();
  else if (message.action === "disconnect" && keys === "action") operation = pairing.disconnect();
  else return false;
  void operation.then((ok) => reply({ ok: ok === true }), () => reply({ ok: false }));
  return true;
});
