// Fluid motion for the page. Everything is driven by simple spring physics:
// a value chases a target, and the gap between them decides how fast it moves.
// That's what makes things feel like they float rather than snap.
//
// 1. a canvas of soft blobs drifting behind the page, pushed by the pointer and scroll
// 2. the big heading's words drift up and blur away as you scroll past them
// 3. cards lean a little with scroll speed and settle back (inertia)
// 4. sections rise into view as they come on screen
//
// All of it is skipped when the visitor prefers reduced motion.

const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
const root = document.documentElement

// ---------- reveal on scroll (runs even with reduced motion, just without movement) ----------

root.classList.add('reveal-ready')
const revealer = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        entry.target.classList.add('is-in')
        revealer.unobserve(entry.target)
      }
    }
  },
  { rootMargin: '0px 0px -8% 0px', threshold: 0.12 },
)
document.querySelectorAll('[data-reveal]').forEach((el) => revealer.observe(el))

if (!reduceMotion) {
  root.classList.add('fluid-on')
  startFluid()
}

function startFluid() {
  const canvas = document.getElementById('fluid')
  const ctx = canvas.getContext('2d')
  const isDark = () => root.dataset.theme === 'dark'

  // drawn at a fraction of screen resolution and stretched up: the blobs are soft
  // gradients anyway, so it looks the same and costs a lot less
  const SCALE = 0.25
  let width = 0
  let height = 0

  function resize() {
    width = Math.ceil(window.innerWidth * SCALE)
    height = Math.ceil(window.innerHeight * SCALE)
    canvas.width = width
    canvas.height = height
  }
  resize()
  window.addEventListener('resize', resize)

  // [r, g, b, a] per blob colour; the canvas blends between the two sets when the theme
  // changes, so the background shifts at the same pace as the rest of the page
  const palettes = {
    light: [
      [169, 196, 226, 0.85],
      [207, 224, 241, 0.95],
      [44, 74, 124, 0.32],
      [122, 160, 212, 0.55],
    ],
    dark: [
      [44, 74, 124, 0.75],
      [95, 131, 184, 0.35],
      [15, 27, 51, 0.9],
      [169, 196, 226, 0.18],
    ],
  }
  let mix = isDark() ? 1 : 0 // 0 = light, 1 = dark

  function blobColor(i) {
    const a = palettes.light[i]
    const b = palettes.dark[i]
    const c = a.map((v, k) => v + (b[k] - v) * mix)
    return `rgba(${c[0] | 0}, ${c[1] | 0}, ${c[2] | 0}, ${c[3].toFixed(3)})`
  }

  // each blob orbits its home position on its own slow rhythm
  const blobs = Array.from({ length: 6 }, (_, i) => ({
    homeX: [0.15, 0.85, 0.7, 0.25, 0.5, 0.9][i],
    homeY: [0.2, 0.15, 0.75, 0.85, 0.45, 0.55][i],
    radius: [0.42, 0.36, 0.48, 0.4, 0.3, 0.28][i],
    speed: 0.00012 + i * 0.000035,
    phase: i * 1.7,
    color: i % 4,
    x: 0,
    y: 0,
    vx: 0,
    vy: 0,
  }))

  const pointer = { x: 0.5, y: 0.5, active: false }
  window.addEventListener(
    'pointermove',
    (e) => {
      pointer.x = e.clientX / window.innerWidth
      pointer.y = e.clientY / window.innerHeight
      pointer.active = true
    },
    { passive: true },
  )
  window.addEventListener('pointerleave', () => (pointer.active = false))

  // scroll speed, smoothed with a spring so it rises and falls gently
  let lastScroll = window.scrollY
  let velocity = 0
  let smoothVelocity = 0

  // heading words: number them so each one can drift at a different pace
  const heroes = [...document.querySelectorAll('.hero')]
  for (const hero of heroes) {
    hero.querySelectorAll('.w').forEach((word, i) => word.style.setProperty('--k', i))
  }

  function frame(time) {
    // --- scroll inertia ---
    const scroll = window.scrollY
    velocity += (scroll - lastScroll) * 0.6
    lastScroll = scroll
    velocity *= 0.82 // friction
    smoothVelocity += (velocity - smoothVelocity) * 0.14 // spring towards the raw speed
    const lean = Math.max(-1, Math.min(1, smoothVelocity / 40))
    root.style.setProperty('--lean', lean.toFixed(4))

    // --- heading: each word drifts at its own pace as the hero scrolls away ---
    for (const hero of heroes) {
      if (!hero.offsetParent) continue // the tab it's on is hidden
      const rect = hero.getBoundingClientRect()
      const progress = Math.max(0, Math.min(1, (90 - rect.top) / (rect.height + 160)))
      hero.style.setProperty('--p', progress.toFixed(4))
    }

    // --- blobs ---
    mix += ((isDark() ? 1 : 0) - mix) * 0.08
    ctx.clearRect(0, 0, width, height)
    ctx.globalCompositeOperation = 'source-over'
    const scrollShift = (scroll * SCALE) / 3

    for (const b of blobs) {
      const t = time * b.speed + b.phase
      // a slow figure-of-eight around home, like something floating in water
      let tx = (b.homeX + Math.sin(t) * 0.08 + Math.sin(t * 0.37) * 0.05) * width
      let ty = (b.homeY + Math.cos(t * 0.8) * 0.07) * height - scrollShift * (0.3 + b.radius)

      if (pointer.active) {
        // blobs lean towards the pointer, closer ones more
        const dx = pointer.x * width - tx
        const dy = pointer.y * height - ty
        const pull = 0.18 / (1 + Math.hypot(dx, dy) / (width * 0.4))
        tx += dx * pull
        ty += dy * pull
      }

      // spring + damping: velocity chases the target, then bleeds off
      b.vx += (tx - b.x) * 0.012
      b.vy += (ty - b.y) * 0.012
      b.vx *= 0.9
      b.vy *= 0.9
      if (b.x === 0 && b.y === 0) {
        b.x = tx
        b.y = ty
      }
      b.x += b.vx
      b.y += b.vy

      // stretch a little in the direction it's moving
      const speed = Math.hypot(b.vx, b.vy)
      const stretch = 1 + Math.min(speed / 8, 0.35)
      const angle = Math.atan2(b.vy, b.vx)
      const r = b.radius * Math.max(width, height) * 0.55

      ctx.save()
      ctx.translate(b.x, b.y)
      ctx.rotate(angle)
      ctx.scale(stretch, 1 / stretch)
      const g = ctx.createRadialGradient(0, 0, 0, 0, 0, r)
      g.addColorStop(0, blobColor(b.color))
      g.addColorStop(1, 'rgba(0, 0, 0, 0)')
      ctx.fillStyle = g
      ctx.beginPath()
      ctx.arc(0, 0, r, 0, Math.PI * 2)
      ctx.fill()
      ctx.restore()
    }

    requestAnimationFrame(frame)
  }

  // requestAnimationFrame stops on its own while the tab is in the background
  requestAnimationFrame(frame)
}
