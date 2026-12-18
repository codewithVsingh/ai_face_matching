'use strict'
// EventLens desktop: a small page, no framework, no build step. Text is always set with textContent
// (file names are untrusted), never innerHTML.

const $ = (s, r = document) => r.querySelector(s)
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag)
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue
    if (k === 'class') el.className = v
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v)
    else if (k === 'value') el.value = v
    else el.setAttribute(k, v === true ? '' : v)
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)))
  return el
}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined })
  if (r.status === 204) return null
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong.')
  return data
}
const fmtBytes = (n) => { if (n == null) return ''; const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; while (n >= 1024 && i < 4) { n /= 1024; i++ } return `${n < 10 && i ? n.toFixed(1) : Math.round(n)} ${u[i]}` }
const when = (t) => (t ? new Date(t * 1000).toLocaleString() : '')

let state = null
let tab = 'link'
const TABS = [['link', 'Connection'], ['folders', 'Watched folders'], ['queue', 'Upload queue'], ['history', 'History'], ['cull', 'Cull photos']]
const msg = (text, bad = false) => h('p', { class: bad ? 'err' : 'okc', role: 'status' }, text)

// ---- shell ------------------------------------------------------------------------------------
function renderShell() {
  const tabs = $('#tabs')
  tabs.replaceChildren(...TABS.map(([id, label]) => h('button', { type: 'button', 'aria-current': id === tab ? 'page' : false, onclick: () => { tab = id; renderShell(); show() } }, label)))
  const s = state
  const pill = $('#pill')
  let text = 'Not linked', cls = 'warn'
  if (s) {
    if (s.needs_reconnect) { text = 'Link lost: link again'; cls = 'bad' }
    else if (!s.linked) { text = 'Not linked'; cls = 'warn' }
    else if (s.offline) { text = 'Offline: will retry'; cls = 'warn' }
    else if (s.paused) { text = 'Paused'; cls = 'warn' }
    else { const q = s.counts.queued + s.counts.uploading; text = q ? `Uploading: ${q} waiting` : 'Up to date'; cls = 'ok' }
  }
  pill.className = 'pill ' + cls
  pill.textContent = text
  const b = $('#banner')
  const note = s && (s.needs_reconnect ? 'This computer is no longer linked to your workspace (it may have been removed in the portal). Link it again on the Connection tab; nothing in the queue was lost.' : s.last_error)
  b.hidden = !note
  b.textContent = note || ''
}
async function poll() {
  const before = state && `${state.linked}|${state.needs_reconnect}`
  try { state = await api('GET', '/api/state') } catch (e) { state = null; $('#pill').textContent = 'Not connected to the app'; return }
  renderShell()
  if (before && before !== `${state.linked}|${state.needs_reconnect}` && tab === 'link') show()
  if (tab === 'queue') refreshQueue()
  if (tab === 'link') refreshLinkLive()
}

// ---- connection ---------------------------------------------------------------------------------
let current = null
function show() {
  // every screen gets its own container: a slow earlier screen can never append into a newer one
  const v = h('div')
  current = v
  $('#view').replaceChildren(v)
  ;({ link: viewLink, folders: viewFolders, queue: viewQueue, history: viewHistory, cull: viewCull })[tab](v)
}
let linkLive = null
function viewLink(v) {
  const s = state || {}
  const out = h('div', { id: 'link-msg' })
  const server = h('input', { id: 'srv', value: s.server || '', placeholder: 'https://your-eventlens-server', autocomplete: 'off' })
  const code = h('input', { id: 'code', placeholder: 'XXXXX-XXXXX', autocomplete: 'off', size: 14 })
  const label = h('input', { id: 'lbl', value: 'Studio computer', maxlength: 60 })
  const form = h('div', { class: 'card' },
    h('h1', {}, s.linked && !s.needs_reconnect ? 'Linked' : 'Link this computer'),
    s.linked && !s.needs_reconnect
      ? [h('p', {}, `Linked to the workspace “${s.workspace || ''}” as ${s.user || ''}. Server: ${s.server}.`),
         h('p', { class: 'muted small' }, `The link key is kept in ${s.token_store}. You can remove this computer any time in the portal under Connected computers.`),
         h('button', { class: 'btn danger', type: 'button', onclick: async () => { if (confirm('Disconnect this computer? Photos already uploaded stay in the event.')) { await api('POST', '/api/disconnect'); await poll(); show() } } }, 'Disconnect')]
      : [h('p', { class: 'muted' }, 'In the portal open Connected computers, choose “Link a computer” and type the code here. Codes work once and expire after ten minutes.'),
         h('div', { class: 'row' }, h('label', {}, 'Server address', server), h('label', {}, 'Code', code), h('label', {}, 'Name for this computer', label),
           h('button', { class: 'btn primary', type: 'button', onclick: async (e) => {
             e.target.disabled = true
             try { await api('POST', '/api/connect', { server: server.value, code: code.value, label: label.value }); out.replaceChildren(msg('Linked.')); await poll(); show() }
             catch (err) { out.replaceChildren(msg(err.message, true)) } finally { e.target.disabled = false }
           } }, 'Link')),
         out])
  v.append(form)
  if (s.linked) {
    const bw = h('input', { id: 'bw', type: 'number', min: 0, value: s.bandwidth_kbps, 'aria-describedby': 'bwhelp' })
    const ah = s.active_hours
    const en = h('input', { id: 'ah-en', type: 'checkbox', checked: ah.enabled })
    const st = h('input', { id: 'ah-st', type: 'time', value: ah.start }), ed = h('input', { id: 'ah-ed', type: 'time', value: ah.end })
    const sm = h('div', { id: 'set-msg' })
    v.append(h('div', { class: 'card' },
      h('h1', {}, 'Uploading'),
      h('div', { class: 'row' },
        h('button', { class: 'btn', id: 'pausebtn', type: 'button', onclick: async () => { await api('POST', '/api/queue/pause', { paused: !state.paused }); await poll(); show() } }, s.paused ? 'Resume uploading' : 'Pause uploading'),
        h('label', {}, 'Speed limit (KB per second, 0 = no limit)', bw),
        h('label', { class: 'inline' }, en, 'Only upload between'), st, h('span', {}, 'and'), ed,
        h('button', { class: 'btn', type: 'button', onclick: async () => {
          try { await api('POST', '/api/settings', { bandwidth_kbps: Number(bw.value || 0), active_hours: { enabled: en.checked, start: st.value || '22:00', end: ed.value || '06:00' } }); sm.replaceChildren(msg('Saved.')) } catch (e) { sm.replaceChildren(msg(e.message, true)) }
        } }, 'Save')),
      h('p', { class: 'muted small', id: 'bwhelp' }, 'A speed limit applies at once, even to a file that is already uploading.'), sm))
    linkLive = h('div', { class: 'card', id: 'live' }); v.append(linkLive); refreshLinkLive()
  }
  v.append(h('div', { id: 'app-card' }))
  viewApp($('#app-card', v))
  v.append(h('div', { class: 'card muted small' },
    h('p', {}, s.raw_full ? 'RAW files: developed to a full-size JPEG on this computer before upload; the RAW file itself is not uploaded.' : 'RAW files: the preview image stored inside the file is uploaded (smaller than the full sensor image); the RAW itself is not.'),
    h('p', {}, s.heic_decoder ? 'HEIC photos are converted to JPEG on this computer before upload.' : 'HEIC photos cannot be read on this computer (no decoder is installed), so they are skipped with a note. Export them as JPEG first.'),
    h('p', {}, `Version ${s.version || ''}. Your original photos are only ever read: this app never deletes, moves or renames them.`)))
}
// ---- this app: start with Windows, icon, updates ------------------------------------------------
async function viewApp(box) {
  const note = h('div', { id: 'app-msg' })
  let u
  try { u = await api('GET', '/api/update') } catch (e) { return }
  const s = state || {}
  const body = [h('h1', {}, 'This app')]
  body.push(u.startup.supported
    ? h('label', { class: 'inline' }, h('input', { id: 'startup', type: 'checkbox', checked: u.startup.enabled, onchange: async (e) => {
        try { await api('POST', '/api/startup', { enabled: e.target.checked }); note.replaceChildren(msg('Saved.')) } catch (err) { e.target.checked = !e.target.checked; note.replaceChildren(msg(err.message, true)) }
      } }), 'Start EventLens when I sign in to Windows')
    : h('p', { class: 'muted small' }, 'Starting with Windows is only available on Windows.'))
  body.push(h('p', { class: 'muted small' }, u.tray.running ? 'An EventLens icon is in the notification area (near the clock). Closing this page does not stop uploads; choose Quit from the icon to stop.' : 'No notification-area icon is shown in this run, so the app stops when its window or program is closed.'))
  if (s.raw_decoder) {
    body.push(h('label', { class: 'inline' }, h('input', { id: 'rawfull', type: 'checkbox', checked: s.raw_full, onchange: async (e) => {
      try { await api('POST', '/api/settings', { raw_full: e.target.checked }); await poll() } catch (err) { note.replaceChildren(msg(err.message, true)) }
    } }), 'Upload RAW photos as full-size JPEG (slower, bigger; off = the preview inside the file)'))
  }
  const found = u.found
  body.push(h('p', {}, found ? `Version ${found.version} is available${u.ready ? ' and downloaded' : ''}. ${found.notes || ''}` : `Version ${s.version || ''}. ${u.checked_at ? 'You have the newest version.' : ''}`))
  if (u.error) body.push(msg(u.error, true))
  const act = async (path, okText) => {
    try { await api('POST', path); note.replaceChildren(msg(okText)); box.replaceChildren(); viewApp(box) } catch (err) { note.replaceChildren(msg(err.message, true)) }
  }
  body.push(h('div', { class: 'row' },
    h('button', { class: 'btn', type: 'button', id: 'chk', onclick: () => act('/api/update/check', 'Checked.') }, 'Check for updates'),
    found && !u.ready ? h('button', { class: 'btn primary', type: 'button', id: 'dl', onclick: () => act('/api/update/download', 'Downloaded and checked against the signed update information.') }, 'Download update') : null,
    found && u.ready ? h('button', { class: 'btn primary', type: 'button', id: 'inst', disabled: !u.installed_app, onclick: () => { if (confirm('Install now? EventLens closes, updates and starts again. Uploads that are in progress resume.')) act('/api/update/install', 'Installing...') } }, 'Install and restart') : null))
  if (found && u.ready && !u.installed_app) body.push(h('p', { class: 'muted small' }, 'Updates are installed by the installed app; this is a development run.'))
  body.push(note)
  box.className = 'card'
  box.replaceChildren(...body)
}
function refreshLinkLive() {
  if (!linkLive || !state) return
  const c = state.current, n = state.counts
  linkLive.replaceChildren(h('h1', {}, 'Right now'),
    c ? h('div', {}, h('div', {}, `${c.name}`), h('div', { class: 'bar' }, h('i', { style: null })), h('span', { class: 'muted small' }, `${fmtBytes(c.sent)} of ${fmtBytes(c.size)}`)) : h('p', { class: 'muted' }, state.paused ? 'Paused.' : 'Nothing is uploading.'),
    h('p', { class: 'small muted' }, `${n.queued} waiting · ${n.done} done · ${n.failed} failed · ${n.skipped} skipped`))
  const bar = linkLive.querySelector('.bar > i')
  if (bar && c) bar.style.width = `${c.size ? Math.min(100, Math.round((100 * c.sent) / c.size)) : 0}%`
}

// ---- folders ------------------------------------------------------------------------------------
async function pickDir(box, input, path = '') {
  try {
    const d = await api('GET', '/api/browse?path=' + encodeURIComponent(path))
    box.replaceChildren(
      d.path ? h('div', { class: 'small muted' }, d.path) : null,
      d.path ? h('button', { type: 'button', onclick: () => pickDir(box, input, d.parent || '') }, '⬑ Up') : null,
      d.path ? h('button', { type: 'button', onclick: () => { input.value = d.path; box.replaceChildren() } }, '✓ Use this folder') : null,
      ...d.dirs.map((n) => h('button', { type: 'button', onclick: () => pickDir(box, input, d.path ? d.path.replace(/[\\/]$/, '') + '/' + n : n) }, '📁 ' + n)))
    box.className = 'dirs'
  } catch (e) { box.replaceChildren(msg(e.message, true)) }
}
async function eventPickers(withAlbum = true) {
  let events = []
  let err = null
  try { events = await api('GET', '/api/events') } catch (e) { err = e.message }
  const ev = h('select', { id: 'ev' }, ...events.map((e) => h('option', { value: e.id }, e.name + (e.event_date ? ` (${e.event_date})` : ''))))
  const al = h('select', { id: 'al' })
  const fill = () => { const e = events.find((x) => x.id === ev.value); al.replaceChildren(h('option', { value: '' }, '— no album —'), ...((e && e.albums) || []).map((a) => h('option', { value: a.id }, a.title))) }
  ev.addEventListener('change', fill); fill()
  return { ev, al, events, err }
}
async function viewFolders(v) {
  if (!state || !state.linked) { v.append(h('div', { class: 'card' }, 'Link this computer first (Connection tab).')); return }
  const list = h('div', { id: 'folder-list' })
  const rep = h('div', { id: 'rep' })
  const loadList = async () => {
    const fs = await api('GET', '/api/folders')
    list.replaceChildren(fs.length ? h('div', { class: 'tablewrap' }, h('table', {}, h('thead', {}, h('tr', {}, ...['Folder', 'Event', 'Files queued', 'Last looked', ''].map((t) => h('th', {}, t)))),
      h('tbody', {}, ...fs.map((f) => h('tr', {}, h('td', {}, f.path), h('td', {}, f.event_name || f.event_id), h('td', {}, `${f.done} of ${f.queued_total} done`), h('td', {}, when(f.last_scan_at)),
        h('td', {}, h('button', { class: 'btn', type: 'button', onclick: async () => { const r = await api('POST', `/api/folders/${f.id}/scan`); list.prepend(msg(`${r.queued} new file(s) queued.`)); setTimeout(loadList, 800) } }, 'Look now'), ' ',
          h('button', { class: 'btn', type: 'button', onclick: () => compare(f) }, 'Compare with cloud'), ' ',
          h('button', { class: 'btn danger', type: 'button', onclick: async () => { if (confirm('Stop watching this folder? Your photos and what was uploaded are not touched.')) { await api('DELETE', `/api/folders/${f.id}`); loadList() } } }, 'Stop watching'))))))) : h('p', { class: 'muted' }, 'No folder is watched yet. Add one below: new photos in it are uploaded automatically.'))
  }
  const compare = async (f) => {
    rep.replaceChildren(h('p', { class: 'muted' }, 'Comparing… this reads each file once and sends no photo.'))
    try { await api('POST', '/api/reconcile', { folder_id: f.id }) } catch (e) { rep.replaceChildren(msg(e.message, true)); return }
    const t = setInterval(async () => {
      const j = await api('GET', '/api/reconcile')
      if (j.state === 'running') { rep.replaceChildren(h('p', { class: 'muted' }, `Comparing… ${j.done} of ${j.total}`)); return }
      clearInterval(t)
      if (j.state === 'failed') { rep.replaceChildren(msg(j.error, true)); return }
      const r = j.result
      rep.replaceChildren(h('div', { class: 'card' }, h('h2', {}, `Cloud comparison: ${r.folder}`),
        h('div', { class: 'stats' }, ...[['On this computer', r.total], ['Already in the event', r.uploaded], ['Still to upload', r.missing], ['In the event’s trash', r.in_trash], ['Not readable here', r.unsupported]].map(([a, b]) => h('div', { class: 'stat' }, h('b', {}, b), a))),
        r.missing_names.length ? h('details', {}, h('summary', {}, 'Files still to upload'), h('ul', {}, ...r.missing_names.map((n) => h('li', {}, n)))) : null,
        r.unsupported_list.length ? h('details', {}, h('summary', {}, 'Files this app cannot send'), h('ul', {}, ...r.unsupported_list.map((u) => h('li', {}, `${u.name}: ${u.reason}`)))) : null))
    }, 1000)
  }
  const dir = h('input', { id: 'dir', placeholder: 'C:/Photos/Wedding', size: 40 })
  const box = h('div')
  const pk = await eventPickers()
  const sub = h('input', { type: 'checkbox', id: 'sub', checked: true })
  const out = h('div')
  v.append(h('div', { class: 'card' }, h('h1', {}, 'Watched folders'), list, rep),
    h('div', { class: 'card' }, h('h2', {}, 'Watch another folder'),
      pk.err ? msg(pk.err, true) : null,
      h('div', { class: 'row' }, h('label', {}, 'Folder on this computer', dir), h('button', { class: 'btn', type: 'button', onclick: () => pickDir(box, dir, dir.value) }, 'Browse…')), box,
      h('div', { class: 'row' }, h('label', {}, 'Event', pk.ev), h('label', {}, 'Album', pk.al), h('label', { class: 'inline' }, sub, 'Keep sub-folders as folders (needs an album)')),
      h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', onclick: async () => {
        try {
          const e = pk.events.find((x) => x.id === pk.ev.value)
          await api('POST', '/api/folders', { path: dir.value, event_id: pk.ev.value, event_name: e ? e.name : '', album_id: pk.al.value || null, keep_subfolders: sub.checked })
          out.replaceChildren(msg('Watching. New photos are uploaded automatically.')); dir.value = ''; loadList()
        } catch (err) { out.replaceChildren(msg(err.message, true)) }
      } }, 'Start watching')), out))
  loadList()
}

// ---- queue --------------------------------------------------------------------------------------
let queueBox = null, queueFilter = ''
function viewQueue(v) {
  const sel = h('select', { id: 'qf', onchange: () => { queueFilter = sel.value; refreshQueue() } }, ...[['', 'Everything'], ['queued', 'Waiting'], ['uploading', 'Uploading'], ['done', 'Done'], ['failed', 'Failed'], ['skipped', 'Skipped'], ['cancelled', 'Cancelled']].map(([a, b]) => h('option', { value: a, selected: a === queueFilter }, b)))
  queueBox = h('div', { id: 'qbox' })
  v.append(h('div', { class: 'card' }, h('h1', {}, 'Upload queue'), h('label', {}, 'Show', sel), ' ', h('button', { class: 'btn', type: 'button', onclick: async () => { await api('POST', '/api/jobs/retry-failed'); refreshQueue() } }, 'Try all failed again'), queueBox)); refreshQueue()
}
async function refreshQueue() {
  if (!queueBox) return
  const rows = await api('GET', '/api/queue' + (queueFilter ? `?state=${queueFilter}` : '')).catch(() => [])
  const word = { queued: 'Waiting', uploading: 'Uploading', done: 'Done', failed: 'Failed', skipped: 'Skipped', cancelled: 'Cancelled' }
  queueBox.replaceChildren(rows.length ? h('div', { class: 'tablewrap' }, h('table', {}, h('thead', {}, h('tr', {}, ...['File', 'State', 'Progress', 'Note', ''].map((t) => h('th', {}, t)))),
    h('tbody', {}, ...rows.map((r) => {
      const pct = r.state === 'done' ? 100 : r.size ? Math.min(100, Math.round((100 * r.sent) / r.size)) : 0
      const bar = h('div', { class: 'bar' }, h('i', {})); bar.firstChild.style.width = pct + '%'
      return h('tr', {}, h('td', {}, r.name, h('div', { class: 'muted small' }, fmtBytes(r.size))), h('td', {}, word[r.state] || r.state), h('td', {}, bar), h('td', { class: 'small' }, r.note || ''),
        h('td', {}, ['queued', 'uploading'].includes(r.state) ? h('button', { class: 'btn', type: 'button', onclick: async () => { await api('POST', `/api/jobs/${r.id}/cancel`); refreshQueue() } }, 'Cancel') : null,
          ['failed', 'cancelled', 'skipped'].includes(r.state) ? h('button', { class: 'btn', type: 'button', onclick: async () => { await api('POST', `/api/jobs/${r.id}/retry`); refreshQueue() } }, 'Try again') : null))
    })))) : h('p', { class: 'muted' }, 'Nothing here.'))
}

// ---- history ------------------------------------------------------------------------------------
async function viewHistory(v) {
  const rows = await api('GET', '/api/history')
  const word = { uploaded: 'Uploaded', already_there: 'Already in the event', failed: 'Failed', skipped: 'Skipped' }
  v.append(h('div', { class: 'card' }, h('h1', {}, 'Upload history'), rows.length ? h('div', { class: 'tablewrap' }, h('table', {}, h('thead', {}, h('tr', {}, ...['When', 'File', 'Event', 'Result', 'Note'].map((t) => h('th', {}, t)))),
    h('tbody', {}, ...rows.map((r) => h('tr', {}, h('td', {}, when(r.at)), h('td', {}, r.path), h('td', {}, r.event_name), h('td', {}, word[r.outcome] || r.outcome), h('td', { class: 'small' }, r.note || '')))))) : h('p', { class: 'muted' }, 'Nothing has been uploaded yet.')))
}

// ---- culling ------------------------------------------------------------------------------------
let cull = null // { id, data, filter, reason, shown, undo[], picked:Set }
async function viewCull(v) {
  if (cull) return cullScreen(v)
  const dir = h('input', { id: 'cdir', placeholder: 'C:/Photos/Wedding/Raw', size: 40 }), box = h('div'), out = h('div')
  const sets = await api('GET', '/api/cull')
  v.append(h('div', { class: 'card' }, h('h1', {}, 'Cull photos on this computer'),
    h('p', { class: 'muted' }, 'Finds blurry shots, exact duplicates, bursts of near-identical frames, possible closed eyes and exposure problems, all on this computer. It only suggests: nothing is deleted, moved or uploaded unless you choose it.'),
    h('div', { class: 'row' }, h('label', {}, 'Folder to look through', dir), h('button', { class: 'btn', type: 'button', onclick: () => pickDir(box, dir, dir.value) }, 'Browse…'),
      h('button', { class: 'btn primary', type: 'button', onclick: async () => { try { const r = await api('POST', '/api/cull', { path: dir.value }); openCull(r.id) } catch (e) { out.replaceChildren(msg(e.message, true)) } } }, 'Start')), box, out),
    sets.length ? h('div', { class: 'card' }, h('h2', {}, 'Earlier runs'), ...sets.map((s) => h('div', { class: 'row' }, h('span', {}, `${s.path} — ${s.state}, ${s.total} photos`), h('button', { class: 'btn', type: 'button', onclick: () => openCull(s.id) }, 'Open')))) : '')
}
function openCull(id) { cull = { id, data: null, filter: 'all', reason: '', shown: 150, undo: [], picked: new Set(), focus: null }; show() }
async function loadCull() { cull.data = await api('GET', `/api/cull/${cull.id}`) }
async function cullScreen(v) {
  v.append(h('p', {}, 'Loading…'))
  await loadCull()
  paintCull()
}
function paintCull() {
  if (!cull || tab !== 'cull') return
  const v = current; const d = cull.data
  if (d.set.state === 'analysing' || d.set.state === 'scanning') {
    v.replaceChildren(h('div', { class: 'card' }, h('h1', {}, 'Looking through your photos…'), h('p', {}, `${d.set.done} of ${d.set.total} done. Nothing is changed or sent anywhere.`), h('div', { class: 'bar' }, h('i', {}))))
    v.querySelector('.bar > i').style.width = (d.set.total ? Math.round((100 * d.set.done) / d.set.total) : 0) + '%'
    setTimeout(async () => { if (cull && tab === 'cull') { await loadCull(); paintCull() } }, 1200); return
  }
  const s = d.summary
  const items = d.items.filter((i) => !i.error && (cull.filter === 'all' || i.choice === cull.filter) && (!cull.reason || i.reasons.includes(cull.reason)))
  const summary = h('div', { class: 'sticky' }, h('div', { class: 'stats' },
    h('div', { class: 'stat' }, h('b', { id: 'sel' }, `${s.selected} of ${s.total}`), 'selected to keep'),
    h('div', { class: 'stat' }, h('b', {}, `${s.percent_fewer}%`), 'fewer to upload'),
    h('div', { class: 'stat' }, h('b', {}, s.rejected), 'rejected'),
    h('div', { class: 'stat' }, h('b', {}, s.undecided), 'undecided (not included)'),
    h('div', { class: 'stat' }, h('b', {}, fmtBytes(s.bytes_not_uploaded)), 'not uploaded')),
    h('p', { class: 'muted small' }, 'These numbers are computed from this folder and your current settings. Undecided photos are not included until you decide.'))
  const filt = h('div', { class: 'row' },
    h('label', {}, 'Show', h('select', { id: 'cf', onchange: (e) => { cull.filter = e.target.value; cull.shown = 150; paintCull() } }, ...[['all', 'All'], ['keep', 'Kept'], ['reject', 'Rejected'], ['undecided', 'Undecided']].map(([a, b]) => h('option', { value: a, selected: a === cull.filter }, b)))),
    h('label', {}, 'Reason', h('select', { id: 'cr', onchange: (e) => { cull.reason = e.target.value; cull.shown = 150; paintCull() } }, h('option', { value: '' }, 'Any'), ...Object.entries(d.labels).map(([k, t]) => h('option', { value: k, selected: k === cull.reason }, t)))),
    h('button', { class: 'btn', type: 'button', id: 'undo', disabled: !cull.undo.length, onclick: undo }, 'Undo last change'),
    h('button', { class: 'btn', type: 'button', id: 'cmp', disabled: cull.picked.size < 2 || cull.picked.size > 4, onclick: () => compareView([...cull.picked]) }, `Compare (${cull.picked.size})`),
    h('button', { class: 'btn', type: 'button', onclick: () => setMany(items.filter((i) => i.choice === 'undecided').map((i) => i.id), 'keep') }, 'Keep all undecided shown'))
  const grid = h('div', { class: 'photos', id: 'photos' }, ...items.slice(0, cull.shown).map(card))
  const more = items.length > cull.shown ? h('p', {}, h('button', { class: 'btn', type: 'button', onclick: () => { cull.shown += 300; paintCull() } }, `Show more (${items.length - cull.shown} left)`)) : null
  v.replaceChildren(h('div', { class: 'card' }, h('div', { class: 'row' }, h('h1', {}, 'Cull: ' + d.set.path.split('/').slice(-2).join('/')), h('button', { class: 'btn', type: 'button', onclick: () => { cull = null; show() } }, '← Other folder'))),
    summary, prefsPanel(d), filt, h('p', { class: 'small muted' }, `${items.length} shown. Keys on a focused photo: K keep, R reject, U clear your choice.`), grid, more || '', actionsPanel(d))
}
function card(i) {
  const word = { keep: '✓ Kept', reject: '✗ Rejected', undecided: '? Undecided' }[i.choice]
  const img = h('img', { src: `/api/cull/${cull.id}/thumb/${i.id}`, alt: i.rel, loading: 'lazy' })
  const tags = [...i.reasons.map((r) => h('span', { class: 'tag ' + (i.suggestion === 'reject' ? 'bad' : 'warn') }, cull.data.labels[r])), i.best ? h('span', { class: 'tag ok' }, 'Best of ' + i.group_size) : null, i.group && !i.best && !i.reasons.includes('similar') ? h('span', { class: 'tag' }, 'Group ' + i.group) : null]
  const pick = h('input', { type: 'checkbox', checked: cull.picked.has(i.id), 'aria-label': 'Select ' + i.rel + ' for comparing', onchange: (e) => { e.target.checked ? cull.picked.add(i.id) : cull.picked.delete(i.id); $('#cmp').disabled = cull.picked.size < 2 || cull.picked.size > 4; $('#cmp').textContent = `Compare (${cull.picked.size})` } })
  return h('div', { class: 'photo', tabindex: 0, 'data-choice': i.choice, 'data-id': i.id, onkeydown: (e) => { const k = e.key.toLowerCase(); if (k === 'k') setMany([i.id], 'keep'); else if (k === 'r') setMany([i.id], 'reject'); else if (k === 'u') setMany([i.id], null) } },
    img, h('div', { class: 'meta' }, h('div', { class: 'name', title: i.rel }, i.rel), h('div', { class: 'muted' }, `${i.w}×${i.h} · ${fmtBytes(i.size)}`), h('div', {}, word + (i.override ? ' (your choice)' : '')), h('div', {}, tags)),
    h('div', { class: 'acts' }, h('label', { class: 'inline' }, pick, 'Compare'), h('button', { class: 'btn', type: 'button', onclick: () => setMany([i.id], 'keep') }, 'Keep'), h('button', { class: 'btn', type: 'button', onclick: () => setMany([i.id], 'reject') }, 'Reject'), i.override ? h('button', { class: 'btn', type: 'button', onclick: () => setMany([i.id], null) }, 'Clear') : null))
}
async function setMany(ids, choice, record = true) {
  if (!ids.length) return
  if (record) cull.undo.push(ids.map((id) => [id, cull.data.items.find((x) => x.id === id).override]))
  await api('POST', `/api/cull/${cull.id}/override`, { ids, choice })
  await loadCull(); paintCull()
}
async function undo() {
  const last = cull.undo.pop(); if (!last) return
  for (const choice of ['keep', 'reject', null]) { const ids = last.filter(([, o]) => (o || null) === choice).map(([id]) => id); if (ids.length) await api('POST', `/api/cull/${cull.id}/override`, { ids, choice }) }
  await loadCull(); paintCull()
}
function prefsPanel(d) {
  const p = d.prefs
  const num = (path, label, step = 1, min = 0, max = 100000) => { const [a, b] = path.split('.'); return h('label', {}, label, h('input', { type: 'number', step, min, max, value: p[a][b], 'data-pref': path })) }
  const mode = (a, label) => h('label', {}, label, h('select', { 'data-pref': a + '.mode' }, ...[['off', 'Ignore'], ['flag', 'Flag for me to decide'], ['reject', 'Suggest rejecting']].map(([v, t]) => h('option', { value: v, selected: p[a].mode === v }, t))))
  const save = h('div')
  return h('details', { class: 'card', id: 'prefs' }, h('summary', {}, 'Settings: what counts as blurry, similar, closed eyes…'),
    h('p', { class: 'muted small' }, 'The starting numbers are untuned guesses. Adjust until the suggestions look right for your camera and style. Nothing is deleted whatever you choose.'),
    h('div', { class: 'grid2' },
      h('div', { class: 'row' }, mode('blur', 'Blurry photos'), num('blur.threshold', 'Blur threshold (higher = stricter)', 1, 0, 100000)),
      h('div', { class: 'row' }, mode('exact_duplicate', 'Exact duplicates')),
      h('div', { class: 'row' }, mode('similar', 'Similar photos (bursts)'), num('similar.distance', 'How alike (0–32 bits apart)', 1, 0, 32), num('similar.window_seconds', 'Within seconds (0 = any time)', 10, 0, 100000), num('similar.keep', 'Keep per group', 1, 1, 10)),
      h('div', { class: 'row' }, mode('closed_eyes', 'Possible closed eyes'), num('closed_eyes.threshold', 'Eye openness below (0–2)', 0.05, 0, 2)),
      h('div', { class: 'row' }, mode('exposure', 'Too dark / too bright'), num('exposure.dark_fraction', 'Dark share (0–1)', 0.05, 0, 1), num('exposure.bright_fraction', 'Bright share (0–1)', 0.05, 0, 1)),
      h('div', { class: 'row' }, mode('low_res', 'Low resolution'), num('low_res.min_side', 'Shorter side under (px)', 100, 0, 100000))),
    h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', id: 'applyprefs', onclick: async () => {
      const next = JSON.parse(JSON.stringify(p))
      document.querySelectorAll('#prefs [data-pref]').forEach((el) => { const [a, b] = el.dataset.pref.split('.'); next[a][b] = el.tagName === 'SELECT' ? el.value : Number(el.value) })
      await api('POST', `/api/cull/${cull.id}/prefs`, { prefs: next }); await loadCull(); paintCull(); $('#prefs').open = true
    } }, 'Apply settings'), save),
    d.items.some((i) => i.faces) ? null : h('p', { class: 'small muted' }, 'No faces were assessed in this folder, so the closed-eye setting has nothing to work on.'))
}
function actionsPanel(d) {
  const dest = h('input', { id: 'dest', placeholder: 'C:/Photos/Wedding/Selected', size: 40 }), out = h('div'), up = h('div')
  const exportBtn = h('button', { class: 'btn', type: 'button', id: 'exportbtn', onclick: async () => {
    try {
      const r = await api('POST', `/api/cull/${cull.id}/export`, { destination: dest.value })
      out.replaceChildren(msg(`Copying ${r.count} photo(s)…`))
      const t = setInterval(async () => { const j = await api('GET', `/api/cull/${cull.id}/export`); if (j.state === 'running') { out.replaceChildren(msg(`Copying… ${j.done} of ${j.total}`)); return }; clearInterval(t); out.replaceChildren(j.state === 'done' ? msg(`Copied ${j.result.copied} photo(s) to ${j.result.destination}${j.result.skipped.length ? `; ${j.result.skipped.length} could not be copied` : ''}. The originals were not touched.`) : msg(j.error, true)) }, 800)
    } catch (e) { out.replaceChildren(msg(e.message, true)) }
  } }, 'Copy selected to this folder')
  const holder = h('div')
  eventPickers().then((pk) => {
    holder.replaceChildren(pk.err ? h('p', { class: 'muted small' }, 'To upload, link this computer first: ' + pk.err) : h('div', { class: 'row' }, h('label', {}, 'Event', pk.ev), h('label', {}, 'Album', pk.al),
      h('button', { class: 'btn primary', type: 'button', id: 'uploadbtn', onclick: async () => {
        try { const e = pk.events.find((x) => x.id === pk.ev.value); const r = await api('POST', `/api/cull/${cull.id}/upload`, { event_id: pk.ev.value, event_name: e ? e.name : '', album_id: pk.al.value || null }); up.replaceChildren(msg(`${r.queued} selected photo(s) are in the upload queue (see the Upload queue tab). Photos the event already has are not sent again. The rest stay on this computer.`)) } catch (er) { up.replaceChildren(msg(er.message, true)) }
      } }, 'Upload selected only')))
  })
  return h('div', { class: 'card' }, h('h2', {}, 'What to do with the selection'),
    h('div', { class: 'row' }, h('label', {}, 'Copy to a folder (originals stay where they are)', dest), h('button', { class: 'btn', type: 'button', onclick: () => pickDir(out, dest, dest.value) }, 'Browse…'), exportBtn), out,
    h('p', { class: 'small muted' }, `Only photos you kept are copied or uploaded (${d.summary.selected} now). Undecided and rejected photos are not.`), holder, up)
}
function compareView(ids) {
  const items = ids.map((id) => cull.data.items.find((x) => x.id === id))
  const panes = h('div', { class: 'panes' }), root = h('div', { class: 'modal', role: 'dialog', 'aria-label': 'Compare photos side by side' })
  panes.style.setProperty('--cols', items.length)
  let zoom = false
  const views = []
  const syncing = { on: false }
  const paint = () => {
    panes.replaceChildren(); views.length = 0
    items.forEach((i, n) => {
      const view = h('div', { class: 'view' + (zoom ? ' zoom' : '') }, h('img', { src: `/api/cull/${cull.id}/image/${i.id}?side=${zoom ? 3600 : 1600}`, alt: i.rel }))
      view.addEventListener('scroll', () => { if (syncing.on) return; syncing.on = true; views.forEach((o) => { if (o !== view) { o.scrollLeft = view.scrollLeft; o.scrollTop = view.scrollTop } }); syncing.on = false })
      views.push(view)
      const cur = cull.data.items.find((x) => x.id === i.id)
      panes.append(h('div', { class: 'pane' }, view, h('div', { class: 'info' }, h('b', {}, `${n + 1}. ${i.rel}`), h('span', {}, `${i.w}×${i.h}`), h('span', {}, `sharpness ${Math.round(i.sharp)}`), i.eye_open != null ? h('span', {}, `eyes ${i.eye_open.toFixed(2)}`) : null, h('span', {}, { keep: '✓ Kept', reject: '✗ Rejected', undecided: '? Undecided' }[cur.choice]),
        h('button', { class: 'btn', type: 'button', onclick: async () => { await setMany([i.id], 'keep'); paint() } }, `Keep (${n + 1})`), h('button', { class: 'btn', type: 'button', onclick: async () => { await setMany([i.id], 'reject'); paint() } }, 'Reject'))))
    })
  }
  const close = () => { document.removeEventListener('keydown', key); root.remove(); paintCull() }
  const key = async (e) => { if (e.key === 'Escape') close(); else if (/^[1-4]$/.test(e.key) && items[+e.key - 1]) { await setMany([items[+e.key - 1].id], 'keep'); paint() } else if (e.key.toLowerCase() === 'z') { zoom = !zoom; paint() } }
  document.addEventListener('keydown', key)
  root.append(h('div', { class: 'bar2' }, h('b', {}, 'Compare'), h('button', { class: 'btn', type: 'button', id: 'zoombtn', onclick: () => { zoom = !zoom; paint() } }, 'Toggle 100% view (Z)'), h('span', { class: 'small' }, 'Press 1–4 to keep that photo. Panes scroll together.'), h('button', { class: 'btn', type: 'button', id: 'closecmp', onclick: close }, 'Close (Esc)')), panes)
  document.body.append(root); paint(); root.querySelector('#closecmp').focus()
}

// ---- start --------------------------------------------------------------------------------------
;(async () => { await poll(); if (state && state.linked && !state.needs_reconnect) tab = 'link'; renderShell(); show(); setInterval(poll, 1500) })()
