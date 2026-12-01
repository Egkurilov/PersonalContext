import { useEffect, useRef, useState } from "react";
import { pauseCapture, readPauseState } from "./privacyPauseApi";

export function PrivacyPause() {
  const [paused, setPaused] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    try {
      const value = await readPauseState();
      if (current === generation.current) setPaused(value);
    } catch {
      if (current === generation.current) setPaused(null);
    }
  }

  useEffect(() => {
    void refresh();
    return () => { generation.current++; };
  }, []);

  async function pause() {
    const current = ++generation.current;
    setBusy(true);
    setMessage("");
    try {
      await pauseCapture();
      if (current === generation.current) {
        setPaused(true);
        setMessage("Пауза сохранена. Отключённые устройства могут следовать прежней политике до её истечения.");
      }
    } catch {
      if (current === generation.current) {
        setPaused(null);
        setMessage("Не удалось подтвердить сохранение паузы. Проверьте состояние и повторите попытку.");
      }
    } finally {
      if (current === generation.current) setBusy(false);
    }
  }

  return <section aria-labelledby="privacy-pause-title">
    <h2 id="privacy-pause-title">Пауза сбора</h2>
    <p>Глобальная пауза по последней проверке: {paused === null ? "состояние неизвестно" : paused ? "включена" : "выключена"}.</p>
    <p>Пауза не включает источники. Возобновление требует отдельного разрешения владельца.</p>
    <button type="button" disabled={busy} onClick={() => void pause()}>Приостановить сбор</button>{" "}
    <button type="button" disabled={busy} onClick={() => { setMessage(""); void refresh(); }}>Обновить состояние паузы</button>
    {message && <p role="status">{message}</p>}
  </section>;
}
