// Click feedback for every button-like thing on the page:
// - a ripple that spreads from exactly where you clicked
// - a sliding highlight under the active tab
//
// The press-and-bounce itself is pure CSS (see "click feedback" in style.css).

const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches

const PRESSABLE = '.btn, .tab, .icon-btn, .chip, .swatch, .pill, .options summary'

// ---------- ripple ----------

document.addEventListener('pointerdown', (e) => {
  if (reduceMotion || e.button !== 0) return
  const target = e.target.closest(PRESSABLE)
  if (!target || target.disabled) return
  // pills ripple inside their visible span, not the invisible label around it
  const host = target.classList.contains('pill') ? target.querySelector('span') : target

  const rect = host.getBoundingClientRect()
  const size = Math.max(rect.width, rect.height) * 2.4
  const ripple = document.createElement('span')
  ripple.className = 'ripple'
  ripple.style.width = ripple.style.height = `${size}px`
  ripple.style.left = `${e.clientX - rect.left}px`
  ripple.style.top = `${e.clientY - rect.top}px`
  host.append(ripple)
  ripple.addEventListener('animationend', () => ripple.remove())
})

// ---------- sliding tab highlight ----------

const tabs = document.querySelector('.tabs')
if (tabs) {
  const indicator = document.createElement('span')
  indicator.className = 'tabs__indicator'
  indicator.setAttribute('aria-hidden', 'true')
  tabs.prepend(indicator)

  const place = (animate) => {
    const active = tabs.querySelector('.tab--active')
    if (!active) return
    indicator.classList.toggle('tabs__indicator--instant', !animate)
    indicator.style.width = `${active.offsetWidth}px`
    indicator.style.transform = `translateX(${active.offsetLeft - 4}px)`
  }

  place(false)
  // the web font changes button widths once it loads
  document.fonts?.ready.then(() => place(false))
  window.addEventListener('resize', () => place(false))
  tabs.addEventListener('click', () => requestAnimationFrame(() => place(true)))
}

// ---------- small helpers used by app.js ----------

// briefly mark an element as successful (e.g. after copying)
export function flashSuccess(el, label) {
  if (!el) return
  el.classList.remove('is-success')
  void el.offsetWidth // restart the animation if clicked twice quickly
  el.classList.add('is-success')
  const original = label && !el.dataset.label ? el.textContent : null
  if (label) {
    el.dataset.label = el.dataset.label || original
    el.textContent = label
  }
  clearTimeout(el._successTimer)
  el._successTimer = setTimeout(() => {
    el.classList.remove('is-success')
    if (el.dataset.label) {
      el.textContent = el.dataset.label
      delete el.dataset.label
    }
  }, 1400)
}
