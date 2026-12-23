/*
 * NEC AA components: Alpine data/stores + small HTMX glue. Loaded BEFORE alpine.min.js (both with `defer`).
 *  - $store.toasts ............ toast queue (see notifications.html)
 *  - necSidebar ............... mobile drawer
 *  - necDialog(id) ............ native <dialog> open/close (events: nec-modal-open, nec:modal-close)
 *  - necForm .................. client-side validation (Constraint Validation API) for forms.html
 *  - [data-clear-filter] ...... "clear filters" buttons for filters.html
 * Tailwind scans this file, so the class names in the toast maps below are generated.
 */
(function () {
  'use strict'

  var BOX = {
    success: 'border-emerald-200 bg-emerald-50 text-emerald-950',
    error: 'border-red-200 bg-red-50 text-red-950',
    warning: 'border-amber-200 bg-amber-50 text-amber-950',
    info: 'border-cyan-200 bg-cyan-50 text-cyan-950',
  }
  var TINT = { success: 'text-emerald-700', error: 'text-red-700', warning: 'text-amber-700', info: 'text-cyan-700' }
  var SLOW = { error: 8000, warning: 8000 }

  document.addEventListener('alpine:init', function () {
    var Alpine = window.Alpine

    Alpine.store('toasts', {
      items: [], seq: 0, timers: {},
      box: function (t) { return BOX[t] || BOX.info },
      tint: function (t) { return TINT[t] || TINT.info },
      add: function (t) {
        var type = BOX[t.type] ? t.type : 'info'
        var item = { id: ++this.seq, type: type, title: t.title || '', message: t.message || '', actionLabel: t.actionLabel || '', actionHref: t.actionHref || '', timeout: t.timeout === undefined ? (SLOW[type] || 5000) : t.timeout }
        this.items.push(item)
        if (this.items.length > 4) this.remove(this.items[0].id)
        if (item.timeout) this.start(item.id, item.timeout)
        return item.id
      },
      start: function (id, ms) { var self = this; this.pause(id); this.timers[id] = setTimeout(function () { self.remove(id) }, ms) },
      pause: function (id) { clearTimeout(this.timers[id]); delete this.timers[id] },
      resume: function (id) { var t = this.items.find(function (i) { return i.id === id }); if (t && t.timeout) this.start(id, 2500) },
      remove: function (id) { this.pause(id); this.items = this.items.filter(function (i) { return i.id !== id }) },
    })
    window.necToast = function (type, title, message, extra) { return Alpine.store('toasts').add(Object.assign({ type: type, title: title, message: message }, extra)) }

    Alpine.data('necSidebar', function () {
      return {
        open: false, opener: null,
        show: function () { this.opener = document.activeElement; this.open = true; var self = this; this.$nextTick(function () { if (self.$refs.close) self.$refs.close.focus() }) },
        hide: function () { if (!this.open) return; this.open = false; if (this.opener && this.opener.focus) this.opener.focus() },
      }
    })

    Alpine.data('necDialog', function (id) {
      return {
        opener: null,
        init: function () {
          var self = this
          window.addEventListener('nec-modal-open', function (e) { if (e.detail === id) self.open() })
          window.addEventListener('nec:modal-close', function (e) { var d = e.detail; if (d === id || (d && d.value === id)) self.close() })
        },
        open: function () { if (!this.$el.open) { this.opener = document.activeElement; this.$el.showModal() } },
        close: function () { if (this.$el.open) this.$el.close() },
        closed: function () { document.body.classList.remove('overflow-hidden'); if (this.opener && this.opener.focus) this.opener.focus(); this.opener = null },
        backdrop: function (e) {
          if (e.target.closest('[data-modal-close]')) return this.close()
          if (e.target === this.$el) { // click on the ::backdrop area (outside the box)
            var r = this.$el.getBoundingClientRect()
            if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) this.close()
          }
        },
      }
    })

    Alpine.data('necForm', function () {
      return {
        message: function (el) {
          var v = el.validity
          if (v.valid) return ''
          var label = el.dataset.label || el.name
          if (v.valueMissing) return el.type === 'checkbox' ? 'Please tick \u201c' + label + '\u201d to continue.' : el.tagName === 'SELECT' ? 'Select ' + label.toLowerCase() + '.' : label + ' is required.'
          if (v.typeMismatch) return el.type === 'email' ? 'Enter a valid email address, like name@example.com.' : 'Enter a valid value.'
          if (v.patternMismatch) return el.dataset.patternMsg || 'Check the format and try again.'
          if (v.rangeUnderflow) return label + ' must be at least ' + el.min + '.'
          if (v.rangeOverflow) return label + ' must be ' + el.max + ' or less.'
          return el.validationMessage
        },
        show: function (el, msg) {
          var wrap = el.closest('[data-nec-field]'); if (!wrap) return
          var box = wrap.querySelector('[data-nec-error]'), txt = wrap.querySelector('[data-nec-error-text]')
          if (msg) { txt.textContent = msg; box.hidden = false; el.setAttribute('aria-invalid', 'true') }
          else { txt.textContent = ''; box.hidden = true; el.removeAttribute('aria-invalid') }
        },
        check: function (e) { var el = e.target; if (el.matches && el.matches('input, select, textarea') && el.closest('[data-nec-field]')) this.show(el, this.message(el)) },
        validateAll: function () {
          var first = null, self = this
          this.$el.querySelectorAll('[data-nec-field] input, [data-nec-field] select, [data-nec-field] textarea').forEach(function (el) {
            var m = self.message(el); self.show(el, m); if (m && !first) first = el
          })
          if (first) { first.focus(); return false }
          return true
        },
      }
    })
  })

  // Clear-filters buttons: <button data-clear-filter="chapter|*" data-clear-form="form-id">
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-clear-filter]'); if (!b) return
    var form = document.getElementById(b.getAttribute('data-clear-form')); if (!form) return
    var name = b.getAttribute('data-clear-filter')
    var reset = function (el) { if (el.tagName === 'SELECT') el.selectedIndex = 0; else el.value = '' }
    if (name === '*') form.querySelectorAll('input:not([type=hidden]), select').forEach(reset); else if (form.elements[name]) reset(form.elements[name])
    window.htmx.trigger(form, 'submit')
    var q = form.querySelector('[type=search]'); if (q && name === '*') q.focus()
  })

  // HTMX glue
  document.addEventListener('htmx:beforeSwap', function (e) { // let validation (422) and "unavailable" (503) partials render
    var s = e.detail.xhr && e.detail.xhr.status
    if (s === 422 || s === 503) { e.detail.shouldSwap = true; e.detail.isError = false }
  })
  document.addEventListener('htmx:afterSettle', function () { // move focus to a fresh error summary (screen readers + keyboard users)
    var s = document.querySelector('[data-nec-summary]:not([data-seen])'); if (s) { s.setAttribute('data-seen', ''); s.focus() }
  })
  document.addEventListener('nec:toast', function (e) { if (window.necToast) window.necToast(e.detail.type, e.detail.title, e.detail.message, { timeout: e.detail.timeout, actionLabel: e.detail.actionLabel, actionHref: e.detail.actionHref }) })
  document.addEventListener('htmx:responseError', function (e) {
    if (!window.necToast) return
    var trigger = e.detail.xhr && e.detail.xhr.getResponseHeader && e.detail.xhr.getResponseHeader('HX-Trigger')
    if (trigger && trigger.indexOf('nec:toast') !== -1) return
    var st = e.detail.xhr && e.detail.xhr.status
    if (st === 403) window.necToast('error', 'Permission denied', 'You do not have permission to perform this action.')
    else window.necToast('error', 'Something went wrong', 'The server responded with ' + st + '. Please try again.')
  })
  document.addEventListener('htmx:sendError', function () { if (window.necToast) window.necToast('error', 'You appear to be offline', 'Check your connection and try again.') })
})()
