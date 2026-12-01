/** Test-driver process exit; a timeout or nonzero exit is never success. */
export const EXIT_TIMEOUT_MS = 20_000;
export const exited = (browser) => browser.exitCode !== null || browser.signalCode !== null;

export async function waitForCleanExit(browser, timeoutMs = EXIT_TIMEOUT_MS) {
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 1) throw new Error("Invalid browser exit timeout");
  if (!exited(browser)) {
    await new Promise((resolve) => {
      const finish = () => { clearTimeout(timer); browser.removeListener("exit", finish); resolve(); };
      const timer = setTimeout(finish, timeoutMs);
      browser.once("exit", finish);
      if (exited(browser)) finish();
    });
  }
  if (!exited(browser)) throw new Error("Synthetic browser failed to exit within deadline");
  if (browser.signalCode !== null || browser.exitCode !== 0) throw new Error("Synthetic browser did not exit cleanly");
}
