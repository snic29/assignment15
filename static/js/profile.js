// Client-side checks for the profile page. They mirror the server's rules
// (app/schemas/user.py) so most mistakes are caught before a request is sent;
// the server still validates everything again.
(function () {
  const SPECIAL_CHARACTERS = '!@#$%^&*()_+-=[]{}|;:,.<>?';
  // Deliberately simple: something@something.tld. The server does the strict check.
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  /**
   * Check the profile form. `values` has username, email, first_name, last_name.
   * Returns { error } or { changes } where `changes` holds only the fields that
   * differ from `original` (the profile as loaded from the server).
   */
  function validateProfile(values, original) {
    const v = {
      username: (values.username || '').trim(),
      email: (values.email || '').trim(),
      first_name: (values.first_name || '').trim(),
      last_name: (values.last_name || '').trim(),
    };

    if (v.username.length < 3 || v.username.length > 50) {
      return { error: 'Username must be between 3 and 50 characters.' };
    }
    if (!EMAIL_RE.test(v.email)) {
      return { error: 'Please enter a valid email address.' };
    }
    if (!v.first_name || v.first_name.length > 50) {
      return { error: 'First name must be between 1 and 50 characters.' };
    }
    if (!v.last_name || v.last_name.length > 50) {
      return { error: 'Last name must be between 1 and 50 characters.' };
    }

    const changes = {};
    for (const key of Object.keys(v)) {
      if (!original || v[key] !== original[key]) changes[key] = v[key];
    }
    if (Object.keys(changes).length === 0) {
      return { error: 'No changes to save.' };
    }
    return { changes };
  }

  /** The first password-strength rule `password` breaks, or null if it passes. */
  function passwordStrengthError(password) {
    if (password.length < 8) return 'Password must be at least 8 characters long.';
    if (!/[A-Z]/.test(password)) return 'Password must contain at least one uppercase letter.';
    if (!/[a-z]/.test(password)) return 'Password must contain at least one lowercase letter.';
    if (!/[0-9]/.test(password)) return 'Password must contain at least one number.';
    if (![...password].some(c => SPECIAL_CHARACTERS.includes(c))) {
      return 'Password must contain at least one special character (e.g. !@#$%).';
    }
    return null;
  }

  /** Check the change-password form. Returns { error } or {}. */
  function validatePasswordChange(current, next, confirm) {
    if (!current) return { error: 'Please enter your current password.' };
    // Every password is at least 8 characters, so a shorter one can't be right.
    // The server would reject it with a 422; say what it actually means instead.
    if (current.length < 8) return { error: 'Current password is incorrect.' };
    const strength = passwordStrengthError(next || '');
    if (strength) return { error: strength };
    if (next !== confirm) return { error: 'New passwords do not match.' };
    if (next === current) return { error: 'New password must be different from your current password.' };
    return {};
  }

  window.ProfileValidation = { validateProfile, validatePasswordChange, passwordStrengthError };
})();
