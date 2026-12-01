/** Test the extension's explicit two-step self-revocation flow. */
export async function selfRevoke(evaluate) {
  const expression = `(async () => { const status = document.getElementById('status'); status.textContent = '';
    const act = async (expected) => { document.getElementById('revoke').click();
      if (document.getElementById('revoke-confirmation').hidden) return false;
      document.getElementById('revoke-confirm').click();
      for (let i=0;i<200;i++) { if (status.textContent.includes(expected)) return true;
        await new Promise(r=>setTimeout(r,100)); } return false; };
    if (!await act('Отзыв не подтверждён')) return 'first_response_not_uncertain';
    if ((await chrome.runtime.sendMessage({action:'state'})).state !== 'paired') return 'credential_missing';
    if (!await act('Доступ устройства отозван')) return 'retry_failed';
    return (await chrome.runtime.sendMessage({action:'state'})).state === 'unpaired' ? 'PASS' : 'credential_retained'; })()`;
  if (await evaluate(expression) !== "PASS") throw new Error("Synthetic extension self revocation failed");
}
