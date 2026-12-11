// Shared client-side helpers for the calculation pages (dashboard, edit).
// The server validates everything again; this gives the user fast, clear feedback.
(function () {
  const VALID_TYPES = ['addition', 'subtraction', 'multiplication', 'division'];

  // A plain decimal number, optionally signed, optionally in exponent form.
  // parseFloat alone is too lenient: parseFloat("5abc") === 5.
  const NUMBER_RE = /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i;

  /**
   * Validate an operation type and a comma-separated list of numbers.
   * Returns { values: number[] } on success or { error: string } on failure.
   */
  function validateCalculation(type, rawInputs) {
    if (!VALID_TYPES.includes(type)) {
      return { error: 'Please choose a valid operation type.' };
    }

    const raw = (rawInputs || '').trim();
    if (raw === '') {
      return { error: 'Please enter at least two numbers, separated by commas.' };
    }

    const values = [];
    for (const token of raw.split(',').map(t => t.trim())) {
      if (token === '') {
        return { error: 'Remove the empty value between commas.' };
      }
      if (!NUMBER_RE.test(token) || !Number.isFinite(Number(token))) {
        return { error: `"${token}" is not a valid number.` };
      }
      values.push(Number(token));
    }

    if (values.length < 2) {
      return { error: 'Please enter at least two numbers, separated by commas.' };
    }
    if (type === 'division' && values.slice(1).some(v => v === 0)) {
      return { error: 'Division by zero is not allowed.' };
    }
    return { values };
  }

  /**
   * Turn a FastAPI error body into a readable message. `detail` is a string for
   * HTTPException and a list of {msg, ...} objects for 422 validation errors.
   */
  function apiErrorMessage(body, fallback) {
    const detail = body && body.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail.length) {
      return detail.map(d => (d.msg || '').replace(/^Value error, /, '')).join('; ');
    }
    return fallback;
  }

  window.CalcValidation = { VALID_TYPES, validateCalculation, apiErrorMessage };
})();
