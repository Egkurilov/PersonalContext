import { useEffect, useRef, useState } from "react";
import { readRetentionStatus, type RetentionStatus as Status } from "./retentionStatusApi";

export function RetentionStatus() {
  const [status, setStatus] = useState<Status | null>(null);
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

  return <section aria-labelledby="retention-status-title">
    <h3 id="retention-status-title">Автоматическая очистка</h3>
    {status === null ? <p>Не удалось проверить состояние очистки.</p>
      : status === "unconfigured" ? <p>Журнал удаления не привязан; автоматическая очистка не запланирована.</p>
      : status === "deferred" ? <p>По последней проверке очистка откладывается: есть задание в состоянии выполнения.
        Оно может быть зависшим.</p>
      : <p>По последней проверке заданий в состоянии выполнения, задерживающих очистку, нет.</p>}
    <p>Это снимок состояния. Он не подтверждает завершение очистки или срок удаления данных.</p>
    <button type="button" onClick={() => void refresh()}>Обновить состояние очистки</button>
  </section>;
}
