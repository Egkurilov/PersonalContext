import { useEffect, useRef, useState } from "react";
import { readJobStatus, type JobStatus as Counts } from "./jobStatusApi";

type State = { kind: "loading" } | { kind: "unavailable" } | { kind: "ready"; counts: Counts };

export function JobStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const active = useRef<AbortController | null>(null);

  async function refresh() {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setState({ kind: "loading" });
    try {
      const counts = await readJobStatus(controller.signal);
      if (!controller.signal.aborted) setState({ kind: "ready", counts });
    } catch {
      if (!controller.signal.aborted) setState({ kind: "unavailable" });
    }
  }

  useEffect(() => { void refresh(); return () => { active.current?.abort(); }; }, []);

  return <section aria-labelledby="job-status-title">
    <h3 id="job-status-title">Обработка событий</h3>
    <p>Счётчики учитывают только неистёкшие события, не исключённые текущими фильтрами и правилами запрета.
      Пауза и отзыв разрешений не удаляют сохранённые события. Часть событий и другие задания не показаны.</p>
    {state.kind === "loading" ? <p role="status">Проверяем состояние обработки…</p>
      : state.kind === "unavailable" ? <p role="status">Не удалось получить состояние обработки.</p>
      : <><p>{state.counts.handler_registered ? "Обработчик заданий зарегистрирован. Это не подтверждает, что он сейчас выполняется."
        : "Обработчик заданий ещё не подключён; автоматическая обработка недоступна."}</p>
        <p>Состояние на момент последней проверки:</p><dl>
        <dt>Ожидают</dt><dd>{state.counts.pending.toLocaleString("ru-RU")}</dd>
        <dt>В работе</dt><dd>{state.counts.running.toLocaleString("ru-RU")}</dd>
        <dt>Завершены</dt><dd>{state.counts.done.toLocaleString("ru-RU")}</dd>
        <dt>Не удалось обработать</dt><dd>{state.counts.failed.toLocaleString("ru-RU")}</dd>
      </dl></>}
    <button type="button" disabled={state.kind === "loading"} onClick={() => void refresh()}>Обновить состояние обработки</button>
  </section>;
}
