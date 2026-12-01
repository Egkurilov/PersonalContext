import { useEffect, useRef, useState } from "react";
import { readConsent, withdrawConsent, type Consent } from "./consentApi";
import { pauseCapture } from "./privacyPauseApi";
import { SourceConsent } from "./SourceConsent";
import { DeletionCapacity } from "./DeletionCapacity";
import { RetentionStatus } from "./RetentionStatus";

const labels: Record<string, string> = { metadata: "метаданные", text: "текст", ocr: "текст с экрана" };

export function ConsentPanel() {
  const [policy, setPolicy] = useState<Consent | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState("");
  const [journalRevision, setJournalRevision] = useState(0);
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    try {
      const value = await readConsent();
      if (current === generation.current) setPolicy(value);
    } catch {
      if (current === generation.current) setPolicy(null);
    }
  }
  useEffect(() => { void refresh(); return () => { generation.current++; }; }, []);

  async function change(action: "pause" | "withdraw") {
    if (action === "withdraw" && !policy) return;
    generation.current++;
    setBusy(true);
    setMessage("");
    try {
      if (action === "withdraw" && policy) await withdrawConsent(policy);
      else await pauseCapture();
      setConfirm(false);
      setMessage(action === "withdraw" ? "Согласие отозвано, сбор приостановлен. Отключённые устройства могут следовать прежней политике до её истечения."
        : "Пауза сохранена. Отключённые устройства могут следовать прежней политике до её истечения.");
    } catch {
      setMessage("Не удалось подтвердить изменение. Обновите состояние и повторите попытку.");
    } finally {
      await refresh();
      setBusy(false);
    }
  }

  return <section aria-labelledby="consent-title">
    <h2 id="consent-title">Согласие и приватность</h2>
    <p>Реальный сбор активности сейчас недоступен. Вы можете подготовить выбор для источника без включения сбора.</p>
    <p>Данные предназначены для локального хранения. Отзыв запрещает дальнейший сбор, но не удаляет уже сохранённые данные;
      удаление и полная проверка хранения ещё разрабатываются.</p>
    <p>База SQLite сама по себе не шифруется. Для защиты данных на диске рекомендуется BitLocker или шифрование устройства Windows;
      приложение не проверяет, включено ли оно.</p>
    {policy === null ? <p>Состояние согласия неизвестно.</p> : <>
      <p>Пауза по последней проверке: {policy.effective_paused ? "включена" : "выключена"}.</p>
      {policy.grants.length === 0 ? <p>Сохранённых разрешений нет.</p> : <>
        <p>Сохранённые разрешения{policy.effective_paused ? " (сейчас на паузе или истекли)" : ""}:</p>
        <ul>{policy.grants.map((grant) => <li key={`${grant.source}:${grant.scope}`}>
          <code>{grant.source}</code> — {labels[grant.scope]}
        </li>)}</ul>
        {policy.expires_at > 0 && <p>Срок политики: {new Date(policy.expires_at * 1000).toLocaleString("ru-RU")}.</p>}
      </>}
    </>}
    {policy !== null && <SourceConsent policy={policy} busy={busy} onBusy={(value) => { setConfirm(false); setBusy(value); }}
      onRefresh={refresh} />}
    <button type="button" disabled={busy} onClick={() => void change("pause")}>Приостановить сбор</button>{" "}
    <button type="button" disabled={busy || policy === null} onClick={() => setConfirm(true)}>Отозвать согласие</button>{" "}
    <button type="button" disabled={busy} onClick={() => { setMessage(""); void refresh(); }}>Обновить состояние</button>
    {confirm && <div><p>Отозвать все разрешения и приостановить сбор? Сохранённые данные останутся.</p>
      <button type="button" disabled={busy} onClick={() => void change("withdraw")}>Подтвердить отзыв</button>{" "}
      <button type="button" disabled={busy} onClick={() => setConfirm(false)}>Отмена</button></div>}
    {message && <p role="status">{message}</p>}
    <DeletionCapacity revision={journalRevision} />
    <RetentionStatus onJournalAttempt={() => setJournalRevision((value) => value + 1)} />
  </section>;
}
