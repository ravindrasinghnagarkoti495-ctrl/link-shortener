// Front end for the shortener. Plain JS, no build step: the API does the real work.

import { flashSuccess } from './press.js'

const $ = (sel) => document.querySelector(sel)
const STORAGE_KEY = 'snip:links'

// ---------- small helpers ----------

function loadSaved() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) ?? []
  } catch {
    return []
  }
}

function save(links) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(links))
  } catch {
    // storage blocked; the list just won't survive a reload
  }
}

let toastTimer
function toast(message) {
  const el = $('#toast')
  el.textContent = message
  el.hidden = false
  el.classList.remove('toast--show')
  void el.offsetWidth // restart the animation
  el.classList.add('toast--show')
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (el.hidden = true), 2200)
}

async function copy(text, button, label) {
  try {
    await navigator.clipboard.writeText(text)
    flashSuccess(button, label)
    toast('Copied to clipboard')
  } catch {
    toast('Copy failed, select the link and copy it manually')
  }
}

function prettyUrl(url) {
  return url.replace(/^https?:\/\//, '').replace(/\/$/, '')
}

function timeAgo(iso) {
  if (!iso) return 'never'
  const seconds = (Date.now() - new Date(iso)) / 1000
  if (seconds < 60) return 'just now'
  const units = [
    [60, 'minute'],
    [3600, 'hour'],
    [86400, 'day'],
  ]
  let label = ''
  for (const [size, name] of units) {
    if (seconds >= size) {
      const n = Math.floor(seconds / size)
      label = `${n} ${name}${n === 1 ? '' : 's'} ago`
    }
  }
  return label
}

function qrUrl(base, params) {
  const q = new URLSearchParams(params)
  return `${base}${base.includes('?') ? '&' : '?'}${q}`
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag)
  for (const [key, value] of Object.entries(attrs)) {
    if (key === 'class') node.className = value
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value)
    else if (value !== undefined && value !== null) node.setAttribute(key, value)
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) node.append(child)
  }
  return node
}

// ---------- tabs ----------

document.querySelectorAll('.tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach((t) => {
      const active = t === tab
      t.classList.toggle('tab--active', active)
      t.setAttribute('aria-selected', String(active))
      document.getElementById(t.getAttribute('aria-controls')).hidden = !active
    })
    if (tab.dataset.tab === 'qr') renderQrTool()
    // keep the open tab in the address, so /#qr can be shared and survives a reload
    history.replaceState(null, '', tab.dataset.tab === 'qr' ? '#qr' : location.pathname)
  })
})

$('#host-prefix').textContent = location.host
$('#alias').addEventListener('input', (e) => {
  $('#alias-echo').textContent = e.target.value.trim() || 'my-cv'
})

// ---------- shorten ----------

const form = $('#shorten-form')
const errorBox = $('#shorten-error')

form.addEventListener('submit', async (e) => {
  e.preventDefault()
  errorBox.hidden = true

  let url = $('#url').value.trim()
  if (!url) {
    showError('Paste a link first')
    return
  }
  // people often paste "example.com" without the scheme
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(url)) url = `https://${url}`

  const body = { url }
  const alias = $('#alias').value.trim()
  if (alias) body.alias = alias
  const expires = form.querySelector('input[name="expires"]:checked')?.value
  if (expires) body.expires_in_days = Number(expires)

  const button = $('#shorten-btn')
  button.disabled = true
  button.classList.add('is-loading')
  button.textContent = 'Shortening…'
  try {
    const res = await fetch('/api/links', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    const data = await res.json()
    if (!res.ok) {
      const detail = Array.isArray(data.detail) ? 'That doesn’t look like a valid link' : data.detail
      showError(detail)
      return
    }
    showResult(data)
    const saved = loadSaved().filter((l) => l.code !== data.code)
    saved.unshift({
      code: data.code,
      url: data.url,
      short_url: data.short_url,
      qr_url: data.qr_url,
      created_at: data.created_at,
      expires_at: data.expires_at,
      token: data.manage_token,
    })
    save(saved)
    renderLinks()
    form.reset()
    $('#alias-echo').textContent = 'my-cv'
  } catch {
    showError('Couldn’t reach the server, try again')
  } finally {
    button.disabled = false
    button.classList.remove('is-loading')
    button.textContent = 'Shorten'
  }
})

function showError(message) {
  errorBox.textContent = message
  errorBox.hidden = false
}

function showResult(link) {
  $('#result').hidden = false
  const short = $('#result-short')
  short.href = link.short_url
  short.textContent = prettyUrl(link.short_url)
  $('#result-long').textContent = link.url
  $('#open-btn').href = link.short_url
  $('#copy-btn').onclick = (e) => copy(link.short_url, e.currentTarget, 'Copied ✓')
  $('#result-meta').textContent = link.expires_at
    ? `Stops working on ${new Date(link.expires_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}`
    : 'Never expires'
  $('#result-qr').src = qrUrl(link.qr_url, { size: 8 })
  $('#qr-png').href = qrUrl(link.qr_url, { size: 16 })
  $('#qr-png').download = `${link.code}.png`
  $('#qr-svg').href = qrUrl(link.qr_url, { format: 'svg' })
  $('#qr-svg').download = `${link.code}.svg`
  $('#result').scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}

// ---------- your links ----------

async function fetchStats(code) {
  const res = await fetch(`/api/links/${encodeURIComponent(code)}`)
  if (res.status === 404) return null
  if (!res.ok) throw new Error('stats failed')
  return res.json()
}

function sparkline(daily) {
  const max = Math.max(1, ...daily.map((d) => d.clicks))
  return el(
    'div',
    { class: 'spark', 'aria-hidden': 'true' },
    daily.map((d) => el('span', { style: `height:${Math.max(8, (d.clicks / max) * 100)}%`, title: `${d.date}: ${d.clicks}` })),
  )
}

function details(stats) {
  const max = Math.max(1, ...stats.daily.map((d) => d.clicks))
  return el(
    'div',
    { class: 'link__details' },
    el(
      'div',
      { class: 'chart' },
      el('p', { class: 'eyebrow' }, 'Last 7 days'),
      el(
        'div',
        { class: 'bars' },
        stats.daily.map((d) =>
          el(
            'div',
            { class: 'bar' },
            el('span', { class: 'bar__value' }, String(d.clicks)),
            el('span', { class: 'bar__fill', style: `height:${(d.clicks / max) * 100}%` }),
            el('span', { class: 'bar__label' }, new Date(`${d.date}T00:00`).toLocaleDateString('en-GB', { weekday: 'short' })),
          ),
        ),
      ),
    ),
    el(
      'div',
      { class: 'sources' },
      el('p', { class: 'eyebrow' }, 'Where clicks came from'),
      stats.top_referrers.length
        ? el(
            'ul',
            {},
            stats.top_referrers.map((r) => el('li', {}, el('span', {}, r.source), el('strong', {}, String(r.clicks)))),
          )
        : el('p', { class: 'muted small' }, 'No clicks yet. Share the link and come back.'),
      el('p', { class: 'muted small' }, `Last click: ${timeAgo(stats.last_clicked_at)}`),
    ),
  )
}

// Deleting asks for a second tap instead of a browser confirm() popup: those are blocked
// inside frames and by some phone browsers, which made delete silently do nothing.
const DELETE_ARM_MS = 3000

async function removeLink(link, button, row) {
  if (!button.classList.contains('is-armed')) {
    button.classList.add('is-armed')
    button.setAttribute('aria-label', 'Tap again to delete')
    clearTimeout(button._disarm)
    button._disarm = setTimeout(() => {
      button.classList.remove('is-armed')
      button.setAttribute('aria-label', 'Delete link')
    }, DELETE_ARM_MS)
    return
  }
  clearTimeout(button._disarm)
  button.disabled = true

  try {
    const res = await fetch(`/api/links/${encodeURIComponent(link.code)}`, {
      method: 'DELETE',
      headers: { 'X-Manage-Token': link.token },
    })
    if (!res.ok && res.status !== 404) {
      toast(res.status === 403 ? 'This browser doesn\u2019t own that link' : 'Couldn\u2019t delete that link')
      button.disabled = false
      button.classList.remove('is-armed')
      return
    }
  } catch {
    toast('Couldn\u2019t reach the server, try again')
    button.disabled = false
    button.classList.remove('is-armed')
    return
  }

  save(loadSaved().filter((l) => l.code !== link.code))
  row.classList.add('link--leaving')
  let done = false
  const finish = () => {
    if (!done) {
      done = true
      renderLinks()
    }
  }
  // only the row's own animation counts (ripples inside it end too, and bubble up)
  row.addEventListener('animationend', (e) => e.target === row && finish())
  setTimeout(finish, 600) // in case animations are switched off
  toast('Link deleted')
}

async function renderLinks() {
  const saved = loadSaved()
  const list = $('#links')
  $('#links-empty').hidden = saved.length > 0
  list.replaceChildren()

  for (const link of saved) {
    const clicks = el('span', { class: 'link__clicks' }, '…')
    const spark = el('div', { class: 'spark spark--loading' })
    const row = el(
      'li',
      { class: 'link' },
      el(
        'button',
        { class: 'link__summary', type: 'button', 'aria-expanded': 'false' },
        el(
          'span',
          { class: 'link__text' },
          el('span', { class: 'link__short' }, prettyUrl(link.short_url)),
          el('span', { class: 'link__long' }, prettyUrl(link.url)),
        ),
        spark,
        clicks,
      ),
      el(
        'div',
        { class: 'link__actions' },
        el('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Copy short link', onclick: (e) => copy(link.short_url, e.currentTarget) }, iconCopy()),
        el(
          'a',
          { class: 'icon-btn', href: qrUrl(link.qr_url, { size: 16 }), download: `${link.code}.png`, 'aria-label': 'Download QR code' },
          iconQr(),
        ),
        link.token &&
          el('button', { class: 'icon-btn icon-btn--danger', type: 'button', 'aria-label': 'Delete link', onclick: (e) => removeLink(link, e.currentTarget, e.currentTarget.closest('.link')) }, iconTrash()),
      ),
    )
    list.append(row)

    fetchStats(link.code)
      .then((stats) => {
        if (!stats) {
          clicks.textContent = 'deleted'
          row.classList.add('link--gone')
          return
        }
        clicks.replaceChildren(el('strong', {}, String(stats.clicks)), ` click${stats.clicks === 1 ? '' : 's'}`)
        if (stats.expired) row.classList.add('link--expired')
        spark.replaceWith(sparkline(stats.daily))
        const summary = row.querySelector('.link__summary')
        let panel = null
        summary.addEventListener('click', () => {
          const open = summary.getAttribute('aria-expanded') === 'true'
          summary.setAttribute('aria-expanded', String(!open))
          if (open) {
            panel?.remove()
            panel = null
          } else {
            panel = details(stats)
            row.append(panel)
          }
        })
      })
      .catch(() => {
        clicks.textContent = '–'
      })
  }
}

function svgIcon(d) {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('aria-hidden', 'true')
  const path = document.createElementNS(ns, 'path')
  path.setAttribute('d', d)
  svg.append(path)
  return svg
}
const iconCopy = () => svgIcon('M9 9h10v10H9zM5 15V5h10')
const iconQr = () => svgIcon('M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 18h2v2h-2zM14 18h2M18 14h2')
const iconTrash = () => svgIcon('M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12')

// ---------- QR tool ----------

const PRESETS = [
  ['Midnight on white', '#13213f', '#ffffff'],
  ['Navy on powder blue', '#1b2a4a', '#e3edf8'],
  ['Powder blue on midnight', '#e3edf8', '#0f1b33'],
  ['Classic', '#000000', '#ffffff'],
]

const swatches = $('#swatches')
PRESETS.forEach(([name, fg, bg], i) => {
  swatches.append(
    el(
      'button',
      {
        class: `swatch${i === 0 ? ' swatch--active' : ''}`,
        type: 'button',
        role: 'radio',
        'aria-checked': String(i === 0),
        'aria-label': name,
        title: name,
        style: `--sw-fg:${fg};--sw-bg:${bg}`,
        onclick: (e) => {
          $('#qr-fg').value = fg
          $('#qr-bg').value = bg
          swatches.querySelectorAll('.swatch').forEach((s) => {
            s.classList.toggle('swatch--active', s === e.currentTarget)
            s.setAttribute('aria-checked', String(s === e.currentTarget))
          })
          renderQrTool()
        },
      },
      el('span'),
    ),
  )
})

let qrTimer
function renderQrTool() {
  clearTimeout(qrTimer)
  qrTimer = setTimeout(() => {
    const data = $('#qr-data').value.trim()
    const empty = !data
    // nothing typed yet: show a hint instead of a QR for an empty string
    $('#qr-preview').hidden = empty
    $('#qr-empty').hidden = !empty
    ;['#qr-dl-png', '#qr-dl-svg'].forEach((sel) => {
      $(sel).classList.toggle('is-disabled', empty)
      $(sel).setAttribute('aria-disabled', String(empty))
    })
    if (empty) {
      $('#qr-size-out').textContent = '—'
      return
    }
    const params = { data, fg: $('#qr-fg').value.slice(1), bg: $('#qr-bg').value.slice(1) }
    const size = Number($('#qr-size').value)
    const slider = $('#qr-size')
    const min = Number(slider.min)
    const max = Number(slider.max)
    // the preview is the real download, shown bigger or smaller with the slider
    const preview = $('#qr-preview')
    preview.style.width = `${32 + ((size - min) / (max - min)) * 68}%`
    preview.src = qrUrl('/api/qr', { ...params, size })
    $('#qr-dl-png').href = qrUrl('/api/qr', { ...params, size })
    $('#qr-dl-svg').href = qrUrl('/api/qr', { ...params, format: 'svg' })
  }, 150)
}

;['#qr-data', '#qr-fg', '#qr-bg', '#qr-size'].forEach((sel) => $(sel).addEventListener('input', renderQrTool))

// show the real pixel size of the PNG once the preview has loaded
$('#qr-preview').addEventListener('load', (e) => {
  const { naturalWidth: w, naturalHeight: h } = e.target
  $('#qr-size-out').textContent = `${w} × ${h} px`
})

renderLinks()

// open the QR tool straight away when the link ends in #qr
if (location.hash === '#qr') {
  document.getElementById('tab-qr').click()
}
