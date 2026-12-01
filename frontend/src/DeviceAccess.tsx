import { useEffect, useRef, useState } from "react";
import { readDevices, revokeDevice, type Device } from "./deviceAccessApi";

export function DeviceAccess() {
  const [devices, setDevices] = useState<Device[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    try {
      const list = await readDevices();
      if (current === generation.current) { setDevices(list); setSelected(null); }
    } catch {
      if (current === generation.current) { setDevices(null); setSelected(null); }
    }
  }
  useEffect(() => { void refresh(); return () => { generation.current++; }; }, []);

  async function revoke(id: string) {
    const current = ++generation.current;
    setBusy(true);
    setMessage("");
    try {
      await revokeDevice(id);
      if (current === generation.current) {
        setDevices((items) => items?.map((item) => item.device_id === id ? { ...item, revoked: true } : item) ?? null);
        setSelected(null);
        setMessage("Доступ устройства отозван.");
      }
    } catch {
      if (current === generation.current) {
        setDevices(null);
        setSelected(null);
        setMessage("Не удалось подтвердить отзыв. Обновите список и повторите попытку при необходимости.");
      }
    } finally {
      if (current === generation.current) setBusy(false);
    }
  }

  return <section aria-labelledby="device-access-title">
    <h2 id="device-access-title">Устройства</h2>
    <p>Отзыв блокирует дальнейший доступ. Данные на отключённом устройстве автоматически не удаляются.</p>
    <button type="button" disabled={busy} onClick={() => { setMessage(""); void refresh(); }}>Обновить список устройств</button>
    {devices === null ? <p>Состояние устройств неизвестно.</p> : devices.length === 0 ? <p>Устройств пока нет.</p> :
      <ul>{devices.map((device) => <li key={device.device_id}>
        <code>{device.device_id}</code> — {device.revoked ? "доступ отозван" : "доступ не отозван"}{" "}
        {!device.revoked && <button type="button" disabled={busy} onClick={() => setSelected(device.device_id)}>
          Отозвать доступ
        </button>}
      </li>)}</ul>}
    {selected && <div>
      <p>Отозвать доступ устройства <code>{selected}</code>?</p>
      <button type="button" disabled={busy} onClick={() => void revoke(selected)}>Подтвердить отзыв</button>{" "}
      <button type="button" disabled={busy} onClick={() => setSelected(null)}>Отмена</button>
    </div>}
    {message && <p role="status">{message}</p>}
  </section>;
}
