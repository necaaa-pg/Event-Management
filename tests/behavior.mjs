/* Browser-behaviour checks (Alpine + HTMX + necaa.js) in jsdom:  npm run test:behavior
 * Renders the demo page through Flask first, then runs the real scripts against it. */
import { JSDOM } from 'jsdom'
import fs from 'node:fs'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
const root = fileURLToPath(new URL('../static/js/', import.meta.url))
const python = process.platform === 'win32' ? 'python' : 'python3'
const page = execFileSync(python, ['-W', 'ignore', '-c', "from fastapi.testclient import TestClient; from app import app; print(TestClient(app).get('/?tab=checkins').text)"], { cwd: fileURLToPath(new URL('..', import.meta.url)) }).toString()
const html = page.replace(/<script[^>]*src=[^>]*><\/script>/g, '')
const dom = new JSDOM(html, { runScripts: 'outside-only', pretendToBeVisual: true, url: 'http://localhost/' })
const w = dom.window
// jsdom lacks <dialog> methods
w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); }
w.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.dispatchEvent(new w.Event('close')) }
const errors = []; w.addEventListener('error', e => errors.push(e.message))
for (const f of ['necaa.js', 'vendor/htmx.min.js', 'vendor/alpine.min.js']) w.eval(fs.readFileSync(root + f, 'utf8'))
w.htmx.logNone()
await new Promise(r => setTimeout(r, 400))
const d = w.document, ok = (n, c) => console.log(c ? 'PASS' : 'FAIL', n)
const $ = s => d.querySelector(s)
ok('alpine started', !!w.Alpine && !!w.Alpine.store('toasts'))

// toasts
w.document.dispatchEvent(new w.Event('htmx:sendError')); await new Promise(r => setTimeout(r, 50))
ok('offline toast shown when requests fail', w.Alpine.store('toasts').items.some(t => /offline/i.test(t.title)))
w.Alpine.store('toasts').items = []
w.necToast('success', 'Saved', 'All good'); w.necToast('error', 'Oops', 'Bad'); await new Promise(r => setTimeout(r, 50))
const region = $('[role="region"][aria-label="Notifications"]'); const toasts = region.querySelectorAll('[role="status"],[role="alert"]')
ok('2 toasts rendered', toasts.length === 2); ok('error toast uses role=alert', !!region.querySelector('[role="alert"]'))
ok('toast text', region.textContent.includes('Saved') && region.textContent.includes('Bad'))
region.querySelector('button[aria-label="Dismiss notification"]').click(); await new Promise(r => setTimeout(r, 50))
ok('toast dismissed', w.Alpine.store('toasts').items.length === 1)
w.document.dispatchEvent(new w.CustomEvent('nec:toast', { detail: { type: 'info', title: 'From server', message: 'hx' } })); await new Promise(r => setTimeout(r, 50))
ok('nec:toast event -> toast', w.Alpine.store('toasts').items.some(t => t.title === 'From server'))
for (let i = 0; i < 6; i++) w.necToast('info', 'n' + i); ok('max 4 toasts', w.Alpine.store('toasts').items.length === 4)

// modal open / close
const dlg = $('#confirm-cancel-event'); ok('dialog starts closed', !dlg.hasAttribute('open'))
w.dispatchEvent(new w.CustomEvent('nec-modal-open', { detail: 'confirm-cancel-event' })); await new Promise(r => setTimeout(r, 30)); ok('modal opens from trigger', dlg.hasAttribute('open'))
dlg.querySelector('[data-modal-close]').click(); await new Promise(r => setTimeout(r, 30)); ok('modal closes via close button', !dlg.hasAttribute('open'))
w.dispatchEvent(new w.CustomEvent('nec-modal-open', { detail: 'confirm-cancel-event' })); await new Promise(r => setTimeout(r, 30))
w.dispatchEvent(new w.CustomEvent('nec:modal-close', { detail: { value: 'confirm-cancel-event' } })); await new Promise(r => setTimeout(r, 30))
ok('modal closes via server nec:modal-close', !dlg.hasAttribute('open'))

// mobile drawer
const drawer = $('#nec-drawer'); ok('drawer hidden initially', drawer.style.display === 'none')
$('button[aria-label="Open menu"]').click(); await new Promise(r => setTimeout(r, 60)); ok('drawer opens', drawer.style.display !== 'none')
ok('drawer exposes expanded state', $('button[aria-label="Open menu"]').getAttribute('aria-expanded') === 'true')
$('button[aria-label="Open menu"]').click(); await new Promise(r => setTimeout(r, 300)); ok('drawer closes', drawer.style.display === 'none')

// form validation (client side)
const form = $('#register-form'); const email = $('#email')
email.value = 'nope'; email.dispatchEvent(new w.FocusEvent('focusout', { bubbles: true })); await new Promise(r => setTimeout(r, 30))
ok('invalid email shows message', !$('#email-error').hidden && /valid email/i.test($('#email-error').textContent)); ok('aria-invalid set', email.getAttribute('aria-invalid') === 'true')
email.value = 'a@b.co'; email.dispatchEvent(new w.Event('input', { bubbles: true })); await new Promise(r => setTimeout(r, 30))
ok('message clears when fixed', $('#email-error').hidden && !email.hasAttribute('aria-invalid'))
let prevented = false; form.addEventListener('htmx:before-request', e => { prevented = e.defaultPrevented }, { capture: false })
const ev = new w.CustomEvent('htmx:before-request', { bubbles: true, cancelable: true }); form.dispatchEvent(ev)
ok('empty required form blocks request', ev.defaultPrevented); ok('errors on required fields', $('#full_name-error') && !$('#full_name-error').hidden && !$('#consent-error').hidden)
ok('focus moved to first invalid field', d.activeElement && d.activeElement.id === 'full_name')

// HTMX wiring
ok('htmx loaded + processed hx attrs', !!w.htmx && $('#register-form').getAttribute('hx-post') === '/demo/register')
console.log('JS errors:', errors.length ? errors : 'none')
