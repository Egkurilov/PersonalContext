import { useEffect, useRef, useState } from "react";
import { readDeletionCapacity, type DeletionCapacity as Capacity } from "./deletionCapacityApi";

export function DeletionCapacity({ revision }: { revision: number }) {
  const [capacity, setCapacity] = useState<Capacity | null>(null);
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    try {
      const result = await readDeletionCapacity();
      if (current === generation.current) setCapacity(result);
    } catch {
      if (current === generation.current) setCapacity(null);
    }
  }
  useEffect(() => { setCapacity(null); void refresh(); return () => { generation.current++; }; }, [revision]);

  return <section aria-labelledby="deletion-capacity-title">
    <h3 id="deletion-capacity-title">Журнал удаления</h3>
    {capacity === null ? <p>Не удалось проверить состояние журнала.</p>
      : capacity.state === "unconfigured" ? <p>Журнал удаления ещё не настроен.</p>
      : capacity.state === "full" ? <p>По последней проверке резерв журнала исчерпан. Пока резерв не восстановлен,
        новые события защищённым приёмом не сохраняются; очистка журнала пока недоступна.</p>
      : <p>Свободный резерв по последней проверке: {capacity.remaining.toLocaleString("ru-RU")} маркеров.
        Резерв для уже сохранённых событий и текста учтён.</p>}
    <button type="button" onClick={() => void refresh()}>Обновить состояние журнала</button>
  </section>;
}
