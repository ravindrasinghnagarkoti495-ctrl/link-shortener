// Day / night toggle. The starting theme is set by a small script in <head>;
// this file handles the button, remembers the choice, and animates the switch.

const root = document.documentElement
const toggle = document.getElementById('theme-toggle') // checkbox: checked = night
const system = window.matchMedia('(prefers-color-scheme: dark)')
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
const KEY = 'snip:theme'

function saved() {
  try {
    return localStorage.getItem(KEY)
  } catch {
    return null
  }
}

function apply(theme) {
  root.dataset.theme = theme
  toggle.checked = theme === 'dark'
}

apply(root.dataset.theme === 'dark' ? 'dark' : 'light')

toggle.addEventListener('change', () => {
  const next = toggle.checked ? 'dark' : 'light'
  try {
    localStorage.setItem(KEY, next)
  } catch {
    // not saved; the toggle still works for this visit
  }

  // the new theme spreads out in a circle from the switch, where the browser supports it
  if (!document.startViewTransition || reduceMotion) {
    apply(next)
    return
  }
  const rect = toggle.parentElement.getBoundingClientRect()
  const x = rect.left + rect.width / 2
  const y = rect.top + rect.height / 2
  const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))
  const transition = document.startViewTransition(() => apply(next))
  transition.ready.then(() => {
    root.animate(
      { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
      { duration: 650, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', pseudoElement: '::view-transition-new(root)' },
    )
  })
})

// follow the system setting until the visitor picks one themselves
system.addEventListener('change', (e) => {
  if (!saved()) apply(e.matches ? 'dark' : 'light')
})
