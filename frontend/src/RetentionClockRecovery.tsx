import { useEffect, useRef, useState } from "react";
import { readRetentionClockStatus, recoverRetentionClock, type ClockStatus } from "./retentionClockApi";

export function RetentionClockRecovery() {
  const [status, setStatus] = useState<ClockStatus | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    try {
      const value = await readRetentionClockStatus();
      if (current === generation.current) setStatus(value);
    } catch {
      if (current === generation.current) setStatus(null);
    }
  }
  useEffect(() => {
    void refresh();
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => { generation.current++; clearInterval(timer); };
  }, []);

  async function recover() {
    setBusy(true);
    setMessage("");
    try {
      await recoverRetentionClock();
      setMessage("Настройка часов сохранена. Перезапустите приложение и проверьте состояние очистки. Сбор остаётся на паузе.");
    } catch {
      setMessage("Результат не подтверждён. Проверьте системное время, перезапустите приложение и проверьте состояние очистки.");
    } finally {
      setConfirm(false);
      await refresh();
      setBusy(false);
    }
  }

  if ((status === null || status === "unavailable") && !message) return null;
  return <section aria-labelledby="retention-clock-title">
    <h4 id="retention-clock-title">Восстановление часов очистки</h4>
    {status === "restart_required" ? <p>Попытка выполнена или ещё завершается. Перезапустите приложение и проверьте очистку.</p> : status === "clock_error" && <>
      <p>Очистка остановлена из-за несогласованных часов. Время этого компьютера: {new Date(now).toLocaleString("ru-RU")}.</p>
      <p>Проверьте системное время и дату. Неверное время может привести к преждевременному удалению данных.</p>
      <button type="button" disabled={busy} onClick={() => setConfirm(true)}>Я проверил системное время</button>
      {confirm && <div><p>Подтвердить восстановление часов очистки? После этого потребуется перезапуск.</p>
        <button type="button" disabled={busy} onClick={() => void recover()}>Подтвердить восстановление</button>{" "}
        <button type="button" disabled={busy} onClick={() => setConfirm(false)}>Отмена</button></div>}
    </>}
    {message && <p role="status">{message}</p>}
  </section>;
}
