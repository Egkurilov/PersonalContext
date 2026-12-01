import { useEffect, useRef, useState, type FormEvent } from "react";
import { DeviceAccess } from "./DeviceAccess";
import { PrivateNetwork } from "./PrivateNetwork";
import { ConsentPanel } from "./ConsentPanel";
import { JobStatus } from "./JobStatus";
import { loginOwner, logoutOwner, readOwnerState } from "./ownerAccessApi";

export function OwnerAccess() {
  const [state, setState] = useState<"checking" | "in" | "out" | "unknown">("checking");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const generation = useRef(0);

  async function refresh() {
    const current = ++generation.current;
    setState("checking"); setBusy(true); setError("");
    try {
      const result = await readOwnerState();
      if (current === generation.current) setState(result);
    } catch {
      if (current === generation.current) setState("unknown");
    } finally {
      if (current === generation.current) setBusy(false);
    }
  }

  useEffect(() => { void refresh(); return () => { generation.current++; }; }, []);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const candidate = String(new FormData(form).get("password") ?? "");
    form.reset();
    const current = ++generation.current;
    setState("checking"); setBusy(true); setError("");
    try {
      const result = await loginOwner(candidate);
      if (current !== generation.current) return;
      if (result !== "accepted") {
        setState("out");
        setError(result === "limited" ? "Слишком много попыток. Попробуйте позже." : "Не удалось войти.");
      } else {
        const verified = await readOwnerState();
        if (current === generation.current) {
          setState(verified);
          if (verified === "out") setError("Вход не подтверждён: сеанс недоступен. Повторите вход.");
        }
      }
    } catch {
      if (current === generation.current) setState("unknown");
    } finally {
      if (current === generation.current) setBusy(false);
    }
  }

  async function logout() {
    const current = ++generation.current;
    setState("checking"); setBusy(true); setError("");
    try {
      const result = await logoutOwner();
      if (current === generation.current) setState(result);
    } catch {
      if (current === generation.current) setState("unknown");
    } finally {
      if (current === generation.current) setBusy(false);
    }
  }

  return (
    <section aria-labelledby="owner-access">
      <h2 id="owner-access">Доступ владельца</h2>
      {state === "checking" ? <p>Проверка состояния сеанса…</p> : state === "unknown" ? <>
        <p role="status">Состояние сеанса не подтверждено. Проверьте его перед продолжением.</p>
        <button type="button" disabled={busy} onClick={() => void refresh()}>Проверить сеанс</button>
      </> : state === "in" ? (
        <><p>Вход выполнен.</p><button disabled={busy} onClick={logout}>Выйти</button>
          <ConsentPanel />
          <JobStatus />
          <DeviceAccess />
          {window.location.origin === "http://127.0.0.1:17890" && <PrivateNetwork />}</>
      ) : (
        <>
          <p>Первый раз настройте владельца через значок PersonalContext в системном трее.</p>
          <form onSubmit={login}>
            <label htmlFor="owner-password">Пароль владельца</label>
            <input id="owner-password" name="password" type="password" autoComplete="current-password" required />
            <button disabled={busy} type="submit">Войти</button>
          </form>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
