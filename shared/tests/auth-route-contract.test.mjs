import assert from 'node:assert/strict';
import fs from 'node:fs';

const bridge = fs.readFileSync(new URL('../src/js/shared/django-route-bridge.js', import.meta.url), 'utf8');
const auth = fs.readFileSync(new URL('../src/js/shared/auth.js', import.meta.url), 'utf8');
const router = fs.readFileSync(new URL('../src/js/shared/router.js', import.meta.url), 'utf8');
const loginTemplate = fs.readFileSync(new URL('../../django/templates/accounts/login.html', import.meta.url), 'utf8');
const otpTemplate = fs.readFileSync(new URL('../../django/templates/accounts/otp_verify.html', import.meta.url), 'utf8');
const authLayoutTemplate = fs.readFileSync(new URL('../../django/templates/layouts/auth.html', import.meta.url), 'utf8');
const authFlowCss = fs.readFileSync(new URL('../../django/static/css/auth-flow.css', import.meta.url), 'utf8');
const otpCss = fs.readFileSync(new URL('../../django/static/css/otp-verify.css', import.meta.url), 'utf8');
const otpJs = fs.readFileSync(new URL('../../django/static/js/otp-verify.js', import.meta.url), 'utf8');
const authUiInstaller = fs.readFileSync(new URL('../../deploy/install-auth-ui-cpanel.sh', import.meta.url), 'utf8');

assert.ok(bridge.includes("const backendRole = role === 'club' ? 'gym' : role;"), 'Legacy Preview club role must map to Django gym role');
assert.ok(bridge.includes("if (backendRole && !['student', 'coach', 'gym'].includes(backendRole)) return '';"), 'Only backend-supported roles may be forwarded');
assert.ok(bridge.includes('coach|coaches|gyms'), 'Bridge URL allowlist must include Django gym routes');

assert.match(bridge, /const target = route === 'login' \? '\/auth\/login\/' : '\/auth\/login\/sms\/';/);
assert.match(bridge, /if \(route === 'password-reset'\) return '\/auth\/password\/reset\/';/);
assert.match(bridge, /if \(route === 'set-password'\) return '\/auth\/password\/set\/';/);
assert.ok(router.includes("'password-reset':0,'set-password':0"), 'Preview route guard must allow the password routes');
assert.ok(router.includes("'password-reset','set-password'"), 'Live Preview interception must include the password routes');
assert.ok(bridge.includes("function isSafeBlogSlug(value)"), 'A single strict Unicode slug validator must guard blog routes');
assert.ok(bridge.includes("if (route === 'blog') {"), 'Direct blog routes must be handled explicitly');
assert.ok(bridge.includes("if (!isSafeBlogSlug(slug)) return '/blog/';"), 'Invalid direct blog slugs must safely fall back to the blog list');
assert.ok(bridge.includes("return '/blog/' + encodeURIComponent(slug) + '/';"), 'Valid raw and encoded blog slugs must resolve to the canonical Django URL');
assert.ok(bridge.includes('account|blog|club'), 'Bridge URL allowlist must include the Django blog route');
assert.ok(bridge.includes("case 'blog': {"), 'Safe next paths must handle blog routes explicitly');
assert.ok(bridge.includes("slug = decodeURIComponent(route[1])"), 'Blog return slugs must be decoded before URLSearchParams encodes the next value');
const unicodeSlugValidator = String.raw`return /^[\p{L}\p{M}\p{N}_-]+$/u.test`;
assert.ok(bridge.includes(unicodeSlugValidator), 'Unicode slug validator must allow letters, marks and numbers only');
assert.ok(router.includes("'set-password','blog','store'"), 'Live Preview interception must include Django blog pages');


assert.ok(loginTemplate.includes('{% if mode == "password" %}'), 'Login template must render separate password and SMS modes');
assert.ok(loginTemplate.includes('data-auth-form="password-login"'), 'Password form must be explicitly identified');
assert.ok(loginTemplate.includes('data-auth-form="sms-login"'), 'SMS form must be explicitly identified');
assert.ok(loginTemplate.includes("action=\"{% url 'phone_auth:login' %}\""), 'Password form must POST to the password-login endpoint');
assert.ok(loginTemplate.includes("action=\"{% url 'phone_auth:sms_login' %}\""), 'SMS form must POST to the SMS endpoint');
assert.ok(loginTemplate.includes("{% url 'phone_auth:password_reset' %}"), 'Password login must link to the reset flow');
assert.ok(loginTemplate.includes("{% csrf_token %}"), 'Both login forms must include CSRF protection');
assert.ok(loginTemplate.includes("ورود به حساب") && loginTemplate.includes("ارسال کد تأیید"), 'Each mode must have an accurate action label');

assert.match(auth, /if\(role==='club'\)\{\s*window\.location\.assign\('\/auth\/login\/sms\/\?role=gym'\);\s*return;\s*\}/, 'Selecting the Preview club role must enter Django gym OTP registration');
assert.ok(auth.includes("const AUTH_ROLES=['student','coach']"), 'Gym accounts must not be stored in the local Preview auth system');
assert.ok(auth.includes("L('tp:me',null)"), 'Existing Preview local account restoration must remain intact');
assert.ok(auth.includes('ثبت‌نام واقعی باشگاه فیزیکی') && auth.includes('ورود و ثبت‌نام در سامانهٔ اصلی'), 'The club role card must describe the real Django registration path');

console.log('Django auth route, gym entry and template contract: PASS');


assert.ok(authLayoutTemplate.includes('data-auth-design="editorial"'), 'Auth layout must opt into the page-scoped editorial design');
assert.ok(authLayoutTemplate.includes("css/auth-flow.css"), 'Auth design stylesheet must load from the shared auth layout');
assert.ok(loginTemplate.includes('id="tp-sms-login-form"'), 'SMS login form must keep its stable identifier');
assert.ok(loginTemplate.includes("phone_auth:sms_login"), 'SMS login must keep its real endpoint');
assert.ok(loginTemplate.includes('name="{{ form.role.html_name }}"'), 'Role cards must preserve Django role field name');
// These role assertions intentionally follow Django's dynamic choice loop; do not hard-code role IDs.
assert.ok(loginTemplate.includes('{% for choice_value, choice_label in form.role.field.choices %}'), 'Role cards must render from Django role choices rather than hard-coded IDs');
assert.ok(loginTemplate.includes('id="tp-auth-role-{{ choice_value }}"') && loginTemplate.includes('for="tp-auth-role-{{ choice_value }}"'), 'Role cards must keep stable radio labels and IDs for each dynamic role value');
assert.ok(loginTemplate.includes('name="{{ form.role.html_name }}"') && loginTemplate.includes('value="{{ choice_value }}"'), 'Role choice values and Django field name must remain unchanged');
assert.ok(loginTemplate.includes('{% for field in form.hidden_fields %}{{ field }}{% endfor %}'), 'SMS form must keep hidden next_url state');
assert.ok(otpTemplate.includes('phone_auth:verify_otp') && otpTemplate.includes('phone_auth:send_otp'), 'OTP verify and resend routes must remain unchanged');
assert.ok(otpTemplate.includes('maxlength="6"') && otpTemplate.includes('pattern="[0-9۰-۹٠-٩]{6}"'), 'OTP must remain exactly six digits with Persian/Arabic numerals');
assert.ok(otpTemplate.includes('autocomplete="one-time-code"') && otpTemplate.includes('data-tp-otp-slot="5"'), 'OTP must retain autofill and six visual slots');
assert.ok(otpTemplate.includes('phone_auth:sms_login'), 'Changing the phone number must return to the SMS login route');
assert.ok(authFlowCss.includes('var(--tp-auth-brand)') && authFlowCss.includes('var(--tp-auth-accent)'), 'Auth styles must use the scoped Tatami brand tokens with safe fallbacks');
assert.ok(otpCss.includes('--tp-otp-ui-ready:1') && otpCss.includes('grid-template-columns:repeat(6,minmax(0,1fr))'), 'OTP CSS must preserve six-slot enhancement contract');

assert.ok(authFlowCss.includes('@media(max-width:359px)'), 'Narrow mobile role cards must switch to the readable stacked layout');
assert.ok(authFlowCss.includes('font-size:.75rem'), 'Role descriptions must retain a readable minimum font size');

assert.ok(authLayoutTemplate.includes("css/otp-verify.css"), 'OTP CSS must be linked directly by the auth layout, not loaded by JavaScript');
assert.ok(authLayoutTemplate.includes("v=20261217-auth-ui-reliable-v2"), 'Auth CSS assets must use the new cache version');
assert.ok(!otpTemplate.includes("data-otp-css="), 'OTP JavaScript must not own or dynamically load its stylesheet');
assert.ok(otpTemplate.includes("v=20261217-auth-ui-reliable-v2"), 'OTP JavaScript must use the new cache version');
assert.ok(authFlowCss.includes("display:grid;width:100%;max-width:70rem") && authFlowCss.includes('font-family:"Vazirmatn",Tahoma,"Segoe UI","Noto Sans Arabic","Noto Naskh Arabic",Arial,sans-serif'), 'Auth layout must provide its own structural and Persian-safe system-font fallbacks');
assert.ok(authFlowCss.includes("--tp-auth-text-primary:var(--tp-color-text-primary,#ECE7DF)"), 'Auth design must remain readable when shared theme tokens are unavailable');
assert.ok(otpCss.includes("--tp-otp-ui-ready:1"), 'OTP visual slots must be enabled only when the direct CSS is available');
const otpAuthTokens = [...new Set([...otpCss.matchAll(/var\((--tp-auth-[\w-]+)/g)].map(match => match[1]))];
const declaredAuthTokens = new Set([...authFlowCss.matchAll(/(--tp-auth-[\w-]+)\s*:/g)].map(match => match[1]));
for (const token of otpAuthTokens) {
  assert.ok(declaredAuthTokens.has(token), 'OTP token must be declared by auth-flow.css: ' + token);
}
assert.ok(otpJs.includes("normalizeDigits") && otpJs.includes("٠١٢٣٤٥٦٧٨٩"), 'OTP must normalize Persian and Arabic-Indic numerals');
assert.ok(otpJs.includes("event.clipboardData?.getData('text/plain')"), 'OTP must support pasting a complete code');
assert.ok(otpJs.includes("input.maxLength = 6") && otpJs.includes("input.value.length !== 6"), 'OTP must preserve the exact six-digit client contract');
assert.ok(!otpJs.includes("document.currentScript") && !otpJs.includes("data-otp-css"), 'OTP behavior must not depend on dynamic CSS discovery');
assert.ok(authUiInstaller.includes("abort_install") && authUiInstaller.includes("ROLLBACK_INCOMPLETE") && authUiInstaller.includes("if ! cmp -s"), 'Installer must explicitly rollback on HTTP/source mismatches, not rely on errexit in OR-lists');
assert.ok(authUiInstaller.includes("OTP_BACKEND_NOT_SIX_DIGIT_READY") && authUiInstaller.includes("OTP_BACKEND_SIX_DIGIT_CONTRACT_OK"), 'Installer must refuse an incompatible live OTP backend before mutation');
assert.ok(authUiInstaller.includes("OTPVerifyForm max_length=6") && authUiInstaller.includes("consume_otp independently rejects non-six-digit input"), 'Installer must verify both form and consume-service six-digit checks');
assert.ok(authUiInstaller.includes("manage.py findstatic") && authUiInstaller.includes("sha256sum") && authUiInstaller.includes("curl"), 'cPanel installer must verify source, destination and public HTTP assets');

assert.ok(authFlowCss.includes('font-family:"Vazirmatn",Tahoma,"Segoe UI","Noto Sans Arabic","Noto Naskh Arabic",Arial,sans-serif'), 'Persian text must have explicit system-font fallbacks');
assert.ok(authUiInstaller.includes('install -D -m 0644 "$STATIC_SOURCE/$rel" "$STATIC_ROOT/$rel"'), 'Installer must publish assets from Django STATICFILES_DIRS into STATIC_ROOT');
assert.ok(!authUiInstaller.includes('install -D -m 0644 "$APP/$rel" "$STATIC_ROOT/'), 'Installer must not copy static files from an incorrect app-root path');
assert.ok(authUiInstaller.includes('EXPECTED_STATIC_ROOT') && authUiInstaller.includes('PUBLIC_ROOT'), 'Installer must verify STATIC_ROOT maps to the cPanel document root');
assert.ok(authUiInstaller.includes('findstatic "$rel" --first'), 'Installer must verify Django resolves the expected source file');
