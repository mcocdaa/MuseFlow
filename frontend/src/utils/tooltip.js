const SUPPORTS_POPOVER =
  typeof HTMLElement !== 'undefined' &&
  Object.prototype.hasOwnProperty.call(HTMLElement.prototype, 'popover')

let tooltipEl = null
let activeTrigger = null
let hideTimer = null
let initialized = false

function isPopoverOpen(el) {
  if (!el) return false
  if (!SUPPORTS_POPOVER) return el.classList.contains('is-open')
  try {
    return el.matches(':popover-open')
  } catch {
    return false
  }
}

function openPopoverTop(el, forcePromote) {
  if (!el) return
  if (!SUPPORTS_POPOVER) {
    el.classList.add('is-open')
    return
  }
  try {
    if (isPopoverOpen(el) && forcePromote) {
      el.hidePopover()
    }
    if (!isPopoverOpen(el)) {
      el.showPopover()
    }
  } catch {
    el.classList.add('is-open')
  }
}

function closePopover(el) {
  if (!el) return
  if (!SUPPORTS_POPOVER) {
    el.classList.remove('is-open')
    return
  }
  try {
    if (isPopoverOpen(el)) el.hidePopover()
  } catch {
    // ignore
  }
  el.classList.remove('is-open')
}

function ensureTooltipEl() {
  if (typeof document === 'undefined' || !document.body) return null
  if (tooltipEl && document.body.contains(tooltipEl)) return tooltipEl
  tooltipEl = document.createElement('div')
  tooltipEl.id = 'mf-popover-tooltip'
  tooltipEl.className = 'mf-popover-tooltip' + (SUPPORTS_POPOVER ? '' : ' mf-popover-fallback')
  tooltipEl.setAttribute('role', 'tooltip')
  if (SUPPORTS_POPOVER) {
    tooltipEl.setAttribute('popover', 'manual')
  }
  document.body.appendChild(tooltipEl)
  return tooltipEl
}

export function hidePopoverTooltip() {
  clearTimeout(hideTimer)
  if (activeTrigger) {
    activeTrigger.removeAttribute('aria-describedby')
    activeTrigger = null
  }
  if (tooltipEl) closePopover(tooltipEl)
}

function resolveTriggerText(trigger) {
  if (!trigger) return ''
  const rawTitle = trigger.getAttribute('title')
  if (rawTitle && rawTitle.trim()) {
    trigger.setAttribute('data-tooltip', rawTitle.trim())
    trigger.removeAttribute('title')
  }
  return (trigger.getAttribute('data-tooltip') || '').trim()
}

function positionTooltip(trigger) {
  const tip = ensureTooltipEl()
  const text = resolveTriggerText(trigger)
  if (!tip || !text || !document.contains(trigger)) {
    hidePopoverTooltip()
    return
  }

  tip.textContent = text
  tip.style.left = '-9999px'
  tip.style.top = '-9999px'
  openPopoverTop(tip, Boolean(document.querySelector('dialog[open]')))

  const rect = trigger.getBoundingClientRect()
  const tipRect = tip.getBoundingClientRect()
  if (rect.width === 0 && rect.height === 0) return

  const gap = 8
  const pad = 8
  const vw = window.innerWidth
  const vh = window.innerHeight
  const preferBottom = Boolean(trigger.closest('header, .sticky'))

  let top = preferBottom ? rect.bottom + gap : rect.top - tipRect.height - gap
  let placement = preferBottom ? 'bottom' : 'top'

  if (preferBottom && top + tipRect.height > vh - pad && rect.top - tipRect.height - gap >= pad) {
    top = rect.top - tipRect.height - gap
    placement = 'top'
  } else if (!preferBottom && top < pad) {
    const below = rect.bottom + gap
    if (below + tipRect.height <= vh - pad || vh - rect.bottom >= rect.top) {
      top = below
      placement = 'bottom'
    }
  }
  top = Math.max(pad, Math.min(top, Math.max(pad, vh - tipRect.height - pad)))

  const centerX = rect.left + rect.width / 2
  const left = Math.max(pad, Math.min(centerX - tipRect.width / 2, Math.max(pad, vw - tipRect.width - pad)))

  tip.dataset.placement = placement
  tip.style.left = `${Math.round(left)}px`
  tip.style.top = `${Math.round(top)}px`
}

function showTooltipFor(trigger) {
  if (!trigger) return
  clearTimeout(hideTimer)
  const text = resolveTriggerText(trigger)
  if (!text) {
    hidePopoverTooltip()
    return
  }
  if (activeTrigger && activeTrigger !== trigger) {
    activeTrigger.removeAttribute('aria-describedby')
  }
  activeTrigger = trigger
  trigger.setAttribute('aria-describedby', 'mf-popover-tooltip')
  positionTooltip(trigger)
}

function findTooltipTrigger(target) {
  if (!target || !target.closest) return null
  const el = target.closest('[data-tooltip], [title]')
  if (!el || el.tagName === 'IFRAME') return null
  return el
}

export function initPopoverTooltips() {
  if (initialized || typeof document === 'undefined') return
  initialized = true

  document.addEventListener('mouseover', (event) => {
    const trigger = findTooltipTrigger(event.target)
    if (!trigger) return
    showTooltipFor(trigger)
  })

  document.addEventListener('mouseout', (event) => {
    const trigger = findTooltipTrigger(event.target)
    if (!trigger || trigger !== activeTrigger) return
    if (event.relatedTarget && trigger.contains(event.relatedTarget)) return
    clearTimeout(hideTimer)
    hideTimer = setTimeout(hidePopoverTooltip, 80)
  })

  document.addEventListener('focusin', (event) => {
    const trigger = findTooltipTrigger(event.target)
    if (!trigger) return
    showTooltipFor(trigger)
  })

  document.addEventListener('focusout', (event) => {
    const trigger = findTooltipTrigger(event.target)
    if (!trigger || trigger !== activeTrigger) return
    hidePopoverTooltip()
  })

  document.addEventListener(
    'keydown',
    (event) => {
      if (event.key === 'Escape' && tooltipEl && isPopoverOpen(tooltipEl)) {
        event.preventDefault()
        event.stopImmediatePropagation()
        hidePopoverTooltip()
      }
    },
    true
  )

  window.addEventListener('scroll', hidePopoverTooltip, true)
  window.addEventListener('resize', () => {
    if (activeTrigger && tooltipEl && isPopoverOpen(tooltipEl)) {
      positionTooltip(activeTrigger)
    }
  })
}

export const vTooltip = {
  mounted(el, binding) {
    const text = typeof binding.value === 'string' ? binding.value.trim() : ''
    if (text) el.setAttribute('data-tooltip', text)
    el.removeAttribute('title')
  },
  updated(el, binding) {
    const text = typeof binding.value === 'string' ? binding.value.trim() : ''
    if (text) el.setAttribute('data-tooltip', text)
    else el.removeAttribute('data-tooltip')
    el.removeAttribute('title')
    if (activeTrigger === el) {
      if (text) positionTooltip(el)
      else hidePopoverTooltip()
    }
  },
  unmounted(el) {
    if (activeTrigger === el) hidePopoverTooltip()
  },
}
