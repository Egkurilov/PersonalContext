import { useCallback, useEffect, useRef, useState } from "react";
import { PrivateNetworkForm } from "./PrivateNetworkForm";
import { mutate, readConfig, type Config, type Settings } from "./privateNetworkApi";

export function PrivateNetwork() {
  const [config, setConfig] = useState<Config | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const operation = useRef(0);
  const pendingStart = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    try { setConfig(await readConfig()); }
    catch { setConfig(null); setMessage("Не удалось получить состояние. Проверьте вход и повторите попытку."); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

  async function action(kind: string, body?: unknown) {
    if (kind === "stop") pendingStart.current?.abort();
    const controller = kind === "start" ? new AbortController() : null;
    if (controller) pendingStart.current = controller;
    const attempt = ++operation.current;
    setBusy(kind);
    setMessage(kind === "start" ? "Проверка сети и сертификата может занять больше минуты." : "");
    try {
      const response = await mutate(kind === "firewall" ? "firewall/check" : kind, body, controller?.signal);
      if (attempt !== operation.current) return;
      if (!response.ok) {
        setMessage(response.status === 409 ? "Настройки изменились или доступ уже запущен. Обновите состояние."
          : response.status === 400 ? "Проверьте настройки, сертификат и пароль ключа."
          : response.status === 403 || response.status === 401 ? "Требуется действующий вход владельца."
          : "Операция не выполнена. Проверьте сертификат, сеть и firewall.");
      } else if (kind === "firewall") {
        const value = await response.json() as { firewall: string };
        setMessage(value.firewall === "restricted" ? "Проверка firewall пройдена на этот момент."
          : value.firewall === "not_restricted" ? "Правила firewall не ограничивают доступ нужной подсетью."
          : "Не удалось проверить firewall.");
      } else {
        setMessage(kind === "config" ? "Настройки сохранены; доступ остаётся выключенным."
          : kind === "start" ? "Доступ в локальной сети запущен." : "Остановка запрошена.");
      }
      await refresh();
    } catch { if (attempt === operation.current) setMessage("Не удалось связаться с приложением. Повторите попытку."); }
    finally {
      if (pendingStart.current === controller) pendingStart.current = null;
      if (attempt === operation.current) setBusy("");
    }
  }

  function save(settings: Settings, passphrase: string) {
    if (config) void action("config", { revision: config.revision, ...settings, passphrase });
  }

  return <section aria-labelledby="lan-title">
    <h2 id="lan-title">Доступ в локальной сети</h2>
    <p>По умолчанию доступен только этот компьютер. Сетевой доступ запускается вручную и выключается при перезапуске.</p>
    <p>Нужны доверенный сертификат и зашифрованный ключ в папке %LOCALAPPDATA%\PersonalContext\data\tls
      (в демо — PersonalContext\demo\tls), а также подходящие правила Windows Firewall. Имя в сертификате должно
      указывать на этот компьютер и быть доверенным на подключаемом устройстве.</p>
    <p>Разрешены только подсети физического сетевого интерфейса. Firewall проверяется периодически.</p>
    <p>Состояние при последней проверке: {config ? config.enabled ? "запущен" : "выключен" : "неизвестно"}.</p>
    {config?.enabled && config.settings && <p>Адрес: <code>https://{config.settings.hostname}:{config.settings.port}/</code></p>}
    <button type="button" onClick={() => void refresh()}>Обновить состояние</button>
    {config && <>
      <PrivateNetworkForm config={config} busy={!!busy} save={save} />
      <div className="network-actions">
        <button type="button" disabled={!!busy || !config.configured} onClick={() => void action("firewall")}>Проверить firewall</button>
        <button type="button" disabled={!!busy || !config.configured || config.enabled}
          onClick={() => void action("start", { revision: config.revision })}>Включить доступ</button>
        <button type="button" disabled={(!!busy && busy !== "start") || (!config.enabled && busy !== "start")}
          onClick={() => void action("stop")}>Выключить доступ</button>
      </div>
    </>}
    {message && <p role="status">{message}</p>}
  </section>;
}
