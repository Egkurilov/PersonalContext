/** Test the extension's explicit two-step self-revocation flow. */
export async function selfRevoke(evaluate) {
  const expression = `(async () => { const status = document.getElementById('status'); status.textContent = '';
    document.getElementById('revoke').click();
    if (document.getElementById('revoke-confirmation').hidden) return 'confirmation_missing';
    document.getElementById('revoke-confirm').click();
    for (let i=0;i<200;i++) {
      if (status.textContent === 'Доступ устройства отозван, локальное сопряжение удалено.') return 'PASS';
      if (status.textContent.includes('Отзыв не подтверждён')) return 'denied';
      await new Promise(r=>setTimeout(r,100));
    } return 'timeout'; })()`;
  if (await evaluate(expression) !== "PASS") throw new Error("Synthetic extension self revocation failed");
}
