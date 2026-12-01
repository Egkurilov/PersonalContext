import { useEffect, useRef, useState } from "react";
import { RetentionClockRecovery } from "./RetentionClockRecovery";
import { initializeDeletionJournal, readJournalEligibility, readRetentionStatus,
  type JournalEligibility, type RetentionStatus as Status } from "./retentionStatusApi";

export function RetentionStatus({ onJournalAttempt }: { onJournalAttempt: () => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [eligibility, setEligibility] = useState<JournalEligibility | null | undefined>(undefined);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [message, setMessage] = useState("");
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    setRefreshing(true);
    setEligibility(undefined);
    setConfirm(false);
    try {
      const value = await readRetentionStatus();
      let eligible: JournalEligibility | null = null;
      if (value === "unconfigured") {
        try { eligible = await readJournalEligibility(); } catch { /* do not offer setup without a valid check */ }
      }
      if (current === generation.current) { setStatus(value); setEligibility(eligible); }
    } catch {
      if (current === generation.current) setStatus(null);
    } finally {
      if (current === generation.current) setRefreshing(false);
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
    {status === "unconfigured" && eligibility === undefined && <p>Проверка возможности настройки журнала…</p>}
    {status === "unconfigured" && eligibility === null && <p>Не удалось проверить возможность настройки журнала.</p>}
    {status === "unconfigured" && eligibility === "not_fresh" && <p>Настройка доступна только в первом запуске нового профиля.</p>}
    {status === "unconfigured" && eligibility === "nonempty" && <p>Профиль не проходит проверку пустого хранилища.</p>}
    {status === "unconfigured" && eligibility === "occupied" && <p>Каталог журнала уже существует; требуется проверка и восстановление.</p>}
    {status === "unconfigured" && eligibility === "ready" && <>
      <p>Журнал можно создать только для нового пустого профиля в том же запуске приложения. Сбор останется на паузе.</p>
      <p>Это предварительная проверка; приложение повторит её при создании.</p>
      <button type="button" disabled={busy} onClick={() => setConfirm(true)}>Подготовить журнал удаления</button>
      {confirm && <div><p>Создать и привязать защищённый журнал для этого профиля?</p>
        <button type="button" disabled={busy} onClick={() => void initialize()}>Создать журнал</button>{" "}
        <button type="button" disabled={busy} onClick={() => setConfirm(false)}>Отмена</button></div>}
    </>}
    {message && <p role="status">{message}</p>}
    {window.location.origin === "http://127.0.0.1:17890" && <RetentionClockRecovery />}
    <button type="button" disabled={busy || refreshing} onClick={() => void refresh()}>Обновить состояние очистки</button>
  </section>;
}
