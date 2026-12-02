/**
 * Helpers compartilhados pelas telas de autenticação (login, cadastro, recuperação).
 */

function showAuthMessage(text, type) {
  const el = document.getElementById('auth-message');
  if (!el) return;
  el.textContent = text;
  el.className = `auth-message show ${type}`;
}

function clearAuthMessage() {
  const el = document.getElementById('auth-message');
  if (!el) return;
  el.className = 'auth-message';
}

/**
 * Configura um formulário de autenticação genérico.
 * @param {Object} options
 * @param {string} options.formId
 * @param {string} options.submitBtnId
 * @param {string} options.endpoint
 * @param {(data: Record<string, string>) => Object} options.buildPayload
 * @param {(result: any) => void} options.onSuccess
 * @param {string} options.submitLabel
 * @param {string} options.loadingLabel
 */
function setupAuthForm(options) {
  const form = document.getElementById(options.formId);
  const submitBtn = document.getElementById(options.submitBtnId);
  if (!form) return;

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    clearAuthMessage();

    const formData = new FormData(form);
    const data = Object.fromEntries(formData.entries());
    const payload = options.buildPayload(data);

    submitBtn.disabled = true;
    submitBtn.textContent = options.loadingLabel;

    fetch(options.endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify(payload),
    })
      .then(async (response) => {
        const result = await response.json().catch(() => ({}));
        if (!response.ok) {
          throw new Error(result.detail || 'Ocorreu um erro. Tente novamente.');
        }
        options.onSuccess(result);
      })
      .catch((error) => {
        showAuthMessage(error.message, 'error');
      })
      .finally(() => {
        submitBtn.disabled = false;
        submitBtn.textContent = options.submitLabel;
      });
  });
}
