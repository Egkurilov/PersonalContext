const origin = document.getElementById("origin"), input = document.getElementById("code");
const status = document.getElementById("status"), controls = [...document.querySelectorAll("button")];
origin.textContent = `chrome-extension://${chrome.runtime.id}`;
let generation = 0;

async function showLocalState() {
  const observed = generation;
  try {
    const result = await chrome.runtime.sendMessage({ action: "state" });
    if (observed !== generation) return;
    status.textContent = result?.state === "paired" ? "Сопряжение сохранено в текущем сеансе. Связь с сервером не проверена."
      : result?.state === "unpaired" ? "Сопряжение в текущем сеансе не настроено."
      : "Не удалось проверить локальное состояние сопряжения.";
  } catch { if (observed === generation) status.textContent = "Не удалось проверить локальное состояние сопряжения."; }
}
void showLocalState();

async function perform(message, success, failure) {
  generation++;
  controls.forEach((button) => { button.disabled = true; });
  status.textContent = "Выполняется…";
  try {
    const result = await chrome.runtime.sendMessage(message);
    status.textContent = result?.ok === true ? success : failure;
  } catch { status.textContent = failure; }
  finally { controls.forEach((button) => { button.disabled = false; }); }
}

document.getElementById("pair").addEventListener("submit", (event) => {
  event.preventDefault();
  const code = input.value;
  input.value = "";
  void perform({ action: "enroll", code }, "Подключено на время сеанса браузера.",
    "Подключение не подтверждено. Проверьте список устройств перед повтором.");
});
document.getElementById("heartbeat").addEventListener("click", () => {
  void perform({ action: "heartbeat" }, "Связь подтверждена.", "Связь не подтверждена. Проверьте приложение и права устройства.");
});
document.getElementById("configuration").addEventListener("click", () => {
  void perform({ action: "configuration" }, "На момент проверки сервер сообщает: сбор выключен.",
    "Не удалось подтвердить настройки сбора. Проверьте приложение и права устройства.");
});
const confirmation = document.getElementById("revoke-confirmation");
document.getElementById("revoke").addEventListener("click", () => { confirmation.hidden = false; });
document.getElementById("revoke-cancel").addEventListener("click", () => { confirmation.hidden = true; });
document.getElementById("revoke-confirm").addEventListener("click", () => {
  confirmation.hidden = true;
  void perform({ action: "revoke" }, "Доступ устройства отозван, локальное сопряжение удалено.",
    "Отзыв не подтверждён. Повторите попытку или проверьте список устройств в PersonalContext.");
});
document.getElementById("disconnect").addEventListener("click", () => {
  void perform({ action: "disconnect" }, "Подключение забыто на этом браузере; доступ на сервере не отозван.", "Не удалось забыть подключение.");
});
