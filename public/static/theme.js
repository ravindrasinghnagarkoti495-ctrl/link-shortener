// Day / night toggle. The starting theme is set by a small script in <head>;
// this file handles the switch, remembers the choice, and animates the change.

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

  if (reduceMotion) {
    apply(next)
    return
  }
  wipe(next)
})

// A circle in the new background colour grows out of the switch, the theme changes
// underneath it, then the circle fades away. Only transform and opacity animate, which
// the browser does on the GPU, and the theme flips while the screen is covered.
function wipe(next) {
  const rect = toggle.parentElement.getBoundingClientRect()
  const x = rect.left + rect.width / 2
  const y = rect.top + rect.height / 2
  const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))

  document.querySelectorAll('.theme-wipe').forEach((old) => old.remove())
  const circle = document.createElement('div')
  circle.className = 'theme-wipe'
  circle.style.left = `${x - radius}px`
  circle.style.top = `${y - radius}px`
  circle.style.width = circle.style.height = `${radius * 2}px`
  circle.style.background = next === 'dark' ? '#0b1426' : '#f5f9fd'
  document.body.append(circle)
  root.classList.add('theme-switching')

  const grow = circle.animate([{ transform: 'scale(0)' }, { transform: 'scale(1)' }], {
    duration: 300,
    easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
    fill: 'forwards',
  })
  grow.finished.then(() => {
    apply(next)
    requestAnimationFrame(() => {
      const fade = circle.animate([{ opacity: 1 }, { opacity: 0 }], {
        duration: 260,
        easing: 'ease-out',
        fill: 'forwards',
      })
      fade.finished.then(() => {
        circle.remove()
        root.classList.remove('theme-switching')
      })
    })
  })
}

// follow the system setting until the visitor picks one themselves
system.addEventListener('change', (e) => {
  if (!saved()) apply(e.matches ? 'dark' : 'light')
})
