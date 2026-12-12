// Shared client-side helpers for the calculation pages (dashboard, view, edit).
// The server validates everything again; this gives the user fast, clear feedback.
(function () {
  const VALID_TYPES = [
    'addition', 'subtraction', 'multiplication', 'division', 'exponentiation', 'modulus',
  ];

  // How each type is shown between its inputs, e.g. "2 ^ 10".
  const OPERATOR_SYMBOLS = {
    addition: '+',
    subtraction: '-',
    multiplication: '×',
    division: '÷',
    exponentiation: '^',
    modulus: '%',
  };

  /**
   * base ^ exponent with the same rules as the server (app/operations power()).
   * Returns { value: number } or { error: string }.
   */
  function power(base, exponent) {
    if (base === 0 && exponent < 0) {
      return { error: 'Cannot raise zero to a negative power.' };
    }
    if (base < 0 && !Number.isInteger(exponent)) {
      return { error: 'Cannot raise a negative number to a fractional power.' };
    }
    const value = Math.pow(base, exponent);
    if (!Number.isFinite(value)) {
      return { error: 'Result is too large.' };
    }
    return { value };
  }

  /**
   * a % b with the same result as the server (Python's %, app/operations modulo()).
   * JavaScript's % keeps the sign of `a` (-7 % 3 === -1); Python's takes the sign
   * of `b` (-7 % 3 == 2). Shifting by `b` when the signs differ gives Python's answer.
   * Returns { value: number } or { error: string }.
   */
  function modulo(a, b) {
    if (b === 0) {
      return { error: 'Cannot take the modulus by zero.' };
    }
    let value = a % b;
    if (value !== 0 && (value < 0) !== (b < 0)) {
      value += b;
    }
    return { value };
  }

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
    if (type === 'modulus' && values.slice(1).some(v => v === 0)) {
      return { error: 'Cannot take the modulus by zero.' };
    }
    if (type === 'exponentiation') {
      // Exactly [base, exponent]: with more numbers the order would be ambiguous.
      if (values.length !== 2) {
        return { error: 'Exponentiation takes exactly two numbers: a base and an exponent.' };
      }
      const { error } = power(values[0], values[1]);
      if (error) return { error };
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

  window.CalcValidation = {
    VALID_TYPES, OPERATOR_SYMBOLS, power, modulo, validateCalculation, apiErrorMessage,
  };
})();
