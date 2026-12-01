import { useEffect, useState } from "react";
import type { Consent } from "./consentApi";
import { readSources, savePausedSourcesConsent, type ConsentSource, type Scope } from "./sourceConsentApi";

const choices: { value: Scope; label: string }[] = [
  { value: "metadata", label: "Метаданные активности" },
  { value: "text", label: "Текст из разрешённых источников" },
  { value: "ocr", label: "Текст с экрана (OCR)" },
];

export function SourceConsent({ policy, busy, onBusy, onRefresh }: {
  policy: Consent; busy: boolean; onBusy: (value: boolean) => void; onRefresh: () => Promise<void>;
}) {
  const [sources, setSources] = useState<ConsentSource[] | null | undefined>(undefined);
  const [id, setId] = useState("");
  const [selection, setSelection] = useState<Record<string, Scope[]>>({});
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    let active = true;
    readSources().then((items) => { if (active) setSources(items); }).catch(() => { if (active) setSources(null); });
    return () => { active = false; };
  }, []);
  useEffect(() => { setConfirm(false); setSelection({}); }, [policy.version]);
  const source = sources?.find((item) => item.source_id === id);
  const blocked = !source || source.revoked || policy.denied.includes(source.source_id);
  const selected = selection[id] ?? [];
  const chosen = (sources ?? []).filter((item) => (selection[item.source_id]?.length ?? 0) > 0);

  async function save() {
    if (!chosen.length || chosen.length > 64) return;
    onBusy(true);
    setMessage("");
    try {
      const latest = await readSources();
      setSources(latest);
      const current = chosen.map((item) => {
        const found = latest.find((entry) => entry.source_id === item.source_id);
        if (!found || found.device_id !== item.device_id || found.kind !== item.kind) throw new Error("unavailable");
        return { source: found, scopes: selection[item.source_id] };
      });
      await savePausedSourcesConsent(policy, current);
      setConfirm(false);
      setSelection({});
      setMessage("Выбор сохранён; сбор на паузе. Состояние источника не изменено.");
    } catch {
      setConfirm(false);
      setMessage("Не удалось подтвердить сохранение. Состояние обновлено; проверьте выбор.");
    } finally {
      await onRefresh();
      onBusy(false);
    }
  }

  return <section aria-labelledby="source-consent-title">
    <h3 id="source-consent-title">Подготовить согласие для источников</h3>
    <p>Источник остаётся непроверенным; выбор действует до 24 часов. Сохранение включает глобальную паузу и не запускает сбор.</p>
    {sources === undefined ? <p>Загрузка источников…</p> : sources === null ?
      <p>Не удалось загрузить список источников. Обновите страницу.</p> : sources.length === 0 ?
      <p>Зарегистрированных источников пока нет.</p> : <>
        <label htmlFor="consent-source">Источник</label>{" "}
        <select id="consent-source" value={id} disabled={busy} onChange={(event) => {
          setId(event.target.value); setConfirm(false); setMessage("");
        }}>
          <option value="">Выберите источник</option>
          {sources.map((item) => <option key={item.source_id} value={item.source_id}>
            {item.kind === "browser" ? "Браузер" : "Windows"} · {item.source_id}{item.revoked ? " · устройство отозвано" : ""}
          </option>)}
        </select>
        {source && blocked && <p>Источник запрещён или устройство отозвано.</p>}
        {source && !blocked && <fieldset className="source-scopes" disabled={busy}>
          <legend>Что разрешить</legend>
          {choices.map((choice) => <label key={choice.value}>
            <input type="checkbox" checked={selected.includes(choice.value)} onChange={(event) => {
              const checked = event.currentTarget.checked;
              setSelection((current) => ({ ...current, [id]: checked
                ? [...(current[id] ?? []), choice.value] : (current[id] ?? []).filter((s) => s !== choice.value) }));
              setConfirm(false);
            }} /> {choice.label}
          </label>)}
        </fieldset>}
        <p>Выбрано источников: {chosen.length} из 64.</p>
        <button type="button" disabled={busy || chosen.length === 0 || chosen.length > 64} onClick={() => setConfirm(true)}>
          Подготовить выбор
        </button>
        {confirm && <div><p>Выбор заменит все ранее сохранённые разрешения. Запреты сохранятся; сбор останется на паузе.</p>
          <ul>{chosen.map((item) => <li key={item.source_id}><code>{item.source_id}</code> — {selection[item.source_id]
            .map((scope) => choices.find((choice) => choice.value === scope)?.label).join(", ")}</li>)}</ul>
          <button type="button" disabled={busy} onClick={() => void save()}>Подтвердить и сохранить на паузе</button>{" "}
          <button type="button" disabled={busy} onClick={() => setConfirm(false)}>Отмена</button></div>}
      </>}
    {message && <p role="status">{message}</p>}
  </section>;
}
