import { useEffect, useRef, useState } from "react";
import { initializeDeletionJournal, readRetentionStatus, type RetentionStatus as Status } from "./retentionStatusApi";

export function RetentionStatus({ onJournalAttempt }: { onJournalAttempt: () => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    try {
      const value = await readRetentionStatus();
      if (current === generation.current) setStatus(value);
    } catch {
      if (current === generation.current) setStatus(null);
    }
  }
  useEffect(() => { void refresh(); return () => { generation.current++; }; }, []);

  async function initialize() {
    setBusy(true);
    setMessage("");
    try {
      await initializeDeletionJournal();
      setMessage("Журнал создан и привязан. Сбор остаётся на паузе.");
    } catch {
      setMessage("Не удалось подтвердить создание журнала. Проверьте состояние: старый или непустой профиль не подходит; при частичной настройке требуется восстановление.");
    } finally {
      setConfirm(false);
      onJournalAttempt();
      await refresh();
      setBusy(false);
    }
  }

  return <section aria-labelledby="retention-status-title">
    <h3 id="retention-status-title">Автоматическая очистка</h3>
    {status === null ? <p>Не удалось проверить состояние очистки.</p>
      : status === "unconfigured" ? <p>Журнал удаления не привязан; автоматическая очистка не запланирована.</p>
      : status === "deferred" ? <p>По последней проверке очистка откладывается: есть задание в состоянии выполнения.
        Оно может быть зависшим.</p>
      : <p>По последней проверке заданий в состоянии выполнения, задерживающих очистку, нет.</p>}
    <p>Это снимок состояния. Он не подтверждает завершение очистки или срок удаления данных.</p>
    {status === "unconfigured" && <>
      <p>Журнал можно создать только для нового пустого профиля в том же запуске приложения. Сбор останется на паузе.</p>
      <button type="button" disabled={busy} onClick={() => setConfirm(true)}>Подготовить журнал удаления</button>
      {confirm && <div><p>Создать и привязать защищённый журнал для этого профиля?</p>
        <button type="button" disabled={busy} onClick={() => void initialize()}>Создать журнал</button>{" "}
        <button type="button" disabled={busy} onClick={() => setConfirm(false)}>Отмена</button></div>}
    </>}
    {message && <p role="status">{message}</p>}
    <button type="button" disabled={busy} onClick={() => void refresh()}>Обновить состояние очистки</button>
  </section>;
}
