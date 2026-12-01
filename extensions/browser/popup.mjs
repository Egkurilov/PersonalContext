const origin = document.getElementById("origin"), input = document.getElementById("code");
const status = document.getElementById("status"), controls = [...document.querySelectorAll("button")];
origin.textContent = `chrome-extension://${chrome.runtime.id}`;

async function perform(message, success, failure) {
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
document.getElementById("disconnect").addEventListener("click", () => {
  void perform({ action: "disconnect" }, "Подключение забыто на этом браузере; доступ на сервере не отозван.", "Не удалось забыть подключение.");
});
