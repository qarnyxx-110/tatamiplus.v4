import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

const installerPath = new URL('../../deploy/install-auth-ui-cpanel.sh', import.meta.url);
const installer = fs.readFileSync(installerPath, 'utf8');
const marker = '"$PY" - "$APP" <<\'PY\'\n';
const markerIndex = installer.lastIndexOf(marker);
assert.notEqual(markerIndex, -1, 'Installer must contain the live backend OTP preflight');
const start = markerIndex + marker.length;
const end = installer.indexOf('\nPY\n', start);
assert.notEqual(end, -1, 'Backend OTP preflight must have a closing heredoc');
const preflight = installer.slice(start, end);

const validForms = `import re

class OTPVerifyForm:
    code = forms.CharField(label='کد یک‌بارمصرف', max_length=6)

    def clean_code(self):
        code = self.cleaned_data['code'].translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
        if not re.fullmatch(r'[0-9]{6}', code):
            raise ValueError('invalid')
        return code
`;

const invalidForms = `import re

class OTPVerifyForm:
    code = forms.CharField(label='کد یک‌بارمصرف', max_length=8)

    def clean_code(self):
        code = self.cleaned_data['code'].translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
        if not re.fullmatch(r'\\d{4,8}', code):
            raise ValueError('invalid')
        return code
`;

const validServices = `import re
import secrets

def send_otp(phone, ip_address=None):
    code = f'{secrets.randbelow(1_000_000):06d}'
    delivered_code = backend.send_otp(phone, code)
    if delivered_code is not None:
        code = str(delivered_code).strip()
        if not re.fullmatch(r'[0-9]{6}', code):
            raise ValueError('invalid provider response')
    return code

def consume_otp(phone, code):
    if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
        raise ValueError('invalid code')
    return True

def verify_otp(phone, code, role):
    consume_otp(phone, code)
    return True
`;

const invalidServices = `import re
import secrets

def send_otp(phone, ip_address=None):
    code = f'{secrets.randbelow(100_000):05d}'
    delivered_code = backend.send_otp(phone, code)
    if delivered_code is not None:
        code = str(delivered_code).strip()
    return code

def consume_otp(phone, code):
    return _check_otp(phone, code)

def verify_otp(phone, code, role):
    return _check_otp(phone, code)
`;

function runGate(forms, services) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'tatami-otp-gate-'));
  try {
    fs.mkdirSync(path.join(root, 'accounts'), { recursive: true });
    fs.writeFileSync(path.join(root, 'accounts', 'forms.py'), forms);
    fs.writeFileSync(path.join(root, 'accounts', 'auth_services.py'), services);
    return spawnSync(process.env.PYTHON || 'python3', ['-', root], {
      input: preflight,
      encoding: 'utf8',
      timeout: 10000
    });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

const compatible = runGate(validForms, validServices);
assert.equal(compatible.status, 0, 'Six-digit backend fixture must pass the installer preflight: ' + compatible.stderr + compatible.stdout);
assert.ok(compatible.stdout.includes('OTP_BACKEND_SIX_DIGIT_CONTRACT_OK'));

const incompatible = runGate(invalidForms, invalidServices);
assert.equal(incompatible.status, 1, 'Five-digit/variable-width backend fixture must be rejected');
assert.ok(incompatible.stdout.includes('OTP_BACKEND_NOT_SIX_DIGIT_READY'));
assert.ok(incompatible.stdout.includes('OTPVerifyForm max_length=6'));
assert.ok(incompatible.stdout.includes('send_otp fallback generator creates six digits'));
assert.ok(incompatible.stdout.includes('consume_otp independently rejects non-six-digit input'));
assert.ok(incompatible.stdout.includes('OTPVerifyForm.clean_code normalizes both Persian and Arabic digits'));
assert.ok(incompatible.stdout.includes('verify_otp routes through the exact-six consume_otp guard'));

assert.ok(installer.indexOf('OTP_BACKEND_NOT_SIX_DIGIT_READY') < installer.indexOf('MUTATION_STARTED=1'),
  'Backend preflight must run before the installer mutates any application file');
assert.ok(installer.includes('abort_install "HTTP $status for $url"'),
  'HTTP failures must invoke the explicit rollback path');
assert.ok(installer.includes('abort_install "Public HTTP bytes differ from STATIC_ROOT: $rel"'),
  'Public asset byte mismatches must invoke the explicit rollback path');

console.log('Tatami auth installer backend gate and fail-closed contract: PASS');
