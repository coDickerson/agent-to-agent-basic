// The "Hear the dial" page. The server (apps/accent_game/game.py) runs the game; this page shows the clue
// you're on, takes your guess (with confetti when it's right), and shows the
// leaderboard and what everyone's saved guesses add up to.

import * as audio from '../shared/audio.js'
import { Orb } from '../shared/orb.js'
import { look, mood } from '../shared/look.js'
import { $, icon, showStatus, toast } from '../shared/ui.js'
import { attachGlassDrag } from './glass-drag.js'
import { confetti } from './confetti.js'
import { drawAnswer } from './answer-chart.js'
import { signIn, showGate } from './sign-in.js'

const HEAT = ['#3ddcff', '#6ee7b7', '#ffd43b', '#ff9f1c', '#ff4d4d'] // the orb warms up as the dial gets stronger
const IDLE = '#8f9ac2'
const state = { phase: 'idle', speaking: false, modes: {}, mode: null, shares: [], playable: false, clue: null, heardClue: false, ready: false }
const RENEW_AFTER = 4 * 60 * 1000 // a hosted server cuts a connection at 5 minutes: swap it before then, at a quiet moment
const BOARD_EVERY = 20 * 1000 // other players' scores only reach this page when it asks
const HARDER = 'harder' // the harder level's mode: an accent, an emotion and a character at once (harder.py)
const KIND = { accent: 'accent', emotion: 'emotion', character: 'character' }

const orb = new Orb($('#orb'), () => (state.speaking ? audio.voiceLevel() : 0))
// The tab's icon is the orb: a picture of it once it's drawn and its color has settled.
setTimeout(() => orb.snapshot().then((png) => { $('#tab-icon').href = png }), 1500)
const current = () => state.modes[state.mode]
const heat = (level) => HEAT[Math.min(HEAT.length - 1, Math.round((level / Math.max(1, state.shares.length - 1)) * (HEAT.length - 1)))]
const points = (n) => `${n} point${n === 1 ? '' : 's'}`
const fmt = (gain) => { const s = String(Number(gain.toFixed(2))); return s.includes('.') ? s : `${s}.0` } // 1 -> 1.0, 0.15 -> 0.15
const pct = (x) => `${Math.round(x * 100)}%`
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const name = (id, mode = state.mode) => state.modes[mode]?.dials.find((c) => c.id === id)?.label ?? id
const chip = (id) => `<span class="flag">${look(id).emoji}</span>${esc(name(id))}`
const and = (words) => (words.length > 1 ? `${words.slice(0, -1).join(', ')} and ${words.at(-1)}` : words.join(''))

// Sign in first (if the server asks: see sign-in.js), then connect right away (no mic needed), so the names
// are on the page before you press play. If the connection drops, audio.js reconnects and the server picks
// the game up where it was (see 'resume').
const me = await signIn()
if (me) audio.connect({ withMic: false, reconnect: true, token: me.token }).catch((e) => toast(e.message))
// The game area stays hidden until the server has filled it in ('resume'), so a reload never flashes the
// empty layout. A connection problem shows it anyway, with the hint saying what's going on.
const reveal = () => document.body.classList.add('loaded')
audio.on('close', (reason) => {
    if (reason === 'Sign in to play') return showGate() // the sign-in ran out and couldn't be renewed
    reveal(); toast(reason || 'Lost the server. Is it still running?'); state.playable = false; setPhase('idle')
})
audio.on('reconnecting', () => {
    requestedMode = null
    selectMode(state.mode)
    reveal()
    if (state.ready) state.hint ??= $('#hint').textContent // put back on 'resume' (before 'ready', setPhase writes it)
    state.speaking = false
    orb.mode = 'idle'
    $('#go').disabled = $('#replay').disabled = true
    $('#hint').textContent = 'reconnecting…'
})
audio.on('replaced', () => { // the game is being played in another tab: coming back here takes it back (audio.js)
    if (state.ready) state.hint ??= $('#hint').textContent
    state.speaking = false
    orb.mode = 'idle'
    $('#go').disabled = $('#replay').disabled = true
    $('#hint').textContent = 'You’re playing in another tab. Click here to play here.'
})
audio.on('reconnected', () => {
    if (state.phase === 'guessing' && !state.heardClue) audio.send('replay') // the clue was cut off: play it again
})
setInterval(() => {
    if (audio.age() > RENEW_AFTER && !state.speaking && state.phase !== 'writing') audio.renew()
}, 5000)
setInterval(() => { if (!document.hidden) audio.send('leaderboard') }, BOARD_EVERY)
document.addEventListener('visibilitychange', () => { if (!document.hidden) audio.send('leaderboard') })

// The leaderboard drops down from the header; a click anywhere else or Escape puts it away.
function openBoard(open) {
    $('#board').hidden = !open
    $('#board-toggle').setAttribute('aria-expanded', open)
    if (open) audio.send('leaderboard')
}
attachGlassDrag($('#board-toggle'), $('#board-lens-map'))
// Sign out, left of it: the same liquid glass, with its own refraction map (it's a different width).
const signOutLens = $('#board-lens').cloneNode(true)
signOutLens.id = 'sign-out-lens'
const signOutMap = signOutLens.querySelector('feImage')
signOutMap.removeAttribute('id')
$('#board-lens').after(signOutLens)
attachGlassDrag($('#sign-out'), signOutMap)
$('#board-toggle').onclick = (e) => { e.stopPropagation(); openBoard($('#board').hidden) }
document.addEventListener('click', (e) => { if (!e.target.closest('#board')) openBoard(false) })
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') openBoard(false) })

function showBoard(players) {
    const row = (p) => `<tr class="${p.me ? 'me' : ''}"><td class="rank">${p.rank}</td>` +
        `<td class="player">${esc(p.name)}${p.me ? ' <span class="you">you</span>' : ''}</td>` +
        `<td class="num">${p.points}</td><td class="num">${p.rounds}</td><td class="num">${p.per_round.toFixed(1)}</td></tr>`
    const rows = players.map((p, i) => (i && p.rank > players[i - 1].rank + 1 ? '<tr class="gap"><td colspan="5">⋯</td></tr>' : '') + row(p))
    const me = players.find((p) => p.me)
    $('#my-rank').textContent = me ? `#${me.rank}` : ''
    $('#board').innerHTML = '<h2>Leaderboard</h2>' + (players.length
        ? '<table><thead><tr><th class="rank">#</th><th>Player</th><th class="num">Points</th><th class="num">Rounds</th>' +
          `<th class="num">Per round</th></tr></thead><tbody>${rows.join('')}</tbody></table>`
        : '')
}

// Under the meter between rounds: start a round, or the next one. Beside the meter during one: hear the clue again.
$('#go').onclick = () => { audio.resume(); audio.send('start') }
$('#replay').innerHTML = icon('replay')
$('#replay').onclick = () => { audio.resume(); audio.send('replay') }

$('#choices').onclick = (e) => {
    const button = e.target.closest('.place')
    if (!button || button.disabled || audio.send('guess', { dial: button.dataset.id }) === false) return
    const kind = button.closest('.kind') // the harder level: one pick per kind on each clue
    if (kind) { kind.classList.add('picked'); kind.querySelectorAll('.place').forEach((b) => { b.disabled = true }) }
}

// The wider selector needs its own capsule-shaped refraction map.
const modeLens = $('#board-lens').cloneNode(true)
modeLens.id = 'mode-lens'
const modeMap = modeLens.querySelector('feImage')
modeMap.removeAttribute('id')
$('#board-lens').after(modeLens)
const modes = $('#modes')
attachGlassDrag(modes, modeMap, { growOnPress: false })
let requestedMode = null

// The harder level: a red glass button over the modes, with its own refraction map. Once you're on it, pressing
// it again does nothing: the mode buttons take you back.
const harderLens = $('#board-lens').cloneNode(true)
harderLens.id = 'harder-lens'
const harderMap = harderLens.querySelector('feImage')
harderMap.removeAttribute('id')
$('#board-lens').after(harderLens)
attachGlassDrag($('#harder'), harderMap)
$('#harder').onclick = () => {
    if ($('#harder').disabled || (requestedMode ?? state.mode) === HARDER) return
    if (audio.send('mode', { mode: HARDER }) === false) return
    requestedMode = HARDER
    selectMode(HARDER)
}

function alignCapsule() {
    const selected = modes.querySelector('.on')
    if (!selected) return
    modes.style.setProperty('--capsule-x', selected.offsetLeft + 'px')
    modes.style.setProperty('--capsule-width', selected.offsetWidth + 'px')
}

function selectMode(id) {
    for (const button of modes.querySelectorAll('button')) {
        const selected = button.dataset.mode === id
        button.classList.toggle('on', selected)
        button.setAttribute('aria-pressed', String(selected))
    }
    $('#harder').classList.toggle('on', id === HARDER)
    $('#harder').setAttribute('aria-pressed', String(id === HARDER))
    alignCapsule()
}

const modeSizes = new ResizeObserver(alignCapsule)

$('#modes').onclick = (e) => {
    const button = e.target.closest('button')
    if (!button || button.disabled || button.dataset.mode === (requestedMode ?? state.mode)) return
    const mode = button.dataset.mode
    if (audio.send('mode', { mode }) === false) return
    requestedMode = mode
    selectMode(mode)
}

// The button between rounds: a pill with its label and an arrow. On hover the arrow's circle fills the
// pill (.fill is a second copy of the label in the hover colors, clipped to the circle until then).
const cta = (label) => `<span class="txt">${label}</span><span class="fill" aria-hidden="true"><span class="txt">${label}</span></span>` +
    `<span class="knob" aria-hidden="true">${icon('send', 'in')}${icon('send', 'out')}</span>`

// phase: idle (before a round) -> writing -> guessing -> over -> writing ...
// The button: "Start game" (or "Next round") between rounds, the replay button during one.
function setPhase(phase) {
    state.phase = phase
    const go = $('#go'), replay = $('#replay')
    const guessing = phase === 'guessing'
    const between = phase === 'idle' || phase === 'over'
    const label = phase === 'idle' ? 'Start game' : 'Next round'
    if (between && go.dataset.look !== label) { // only redraw on a change, so a hover isn't cut short
        go.dataset.look = label
        go.innerHTML = cta(label)
    }
    go.title = label
    go.hidden = !between
    go.disabled = !state.playable
    // During a round the replay button sits beside the meter, and the clue's words stream in where Start was.
    replay.classList.toggle('off', between)
    replay.title = phase === 'writing' ? 'Getting a voice ready…' : 'Hear the clue again'
    replay.disabled = !guessing || !state.playable
    $('.play').hidden = guessing
    document.querySelectorAll('.place').forEach((b) => { // the harder level: a kind named, or picked on this clue, waits
        b.disabled = !guessing || b.classList.contains('wrong') || !!b.closest('.kind.named, .kind.picked')
    })
    document.querySelectorAll('#modes button, #harder').forEach((b) => { b.disabled = phase === 'writing' })
    if (phase === 'idle') $('#hint').textContent = state.mode ? offered() : ''
    $('#hint').classList.toggle('offer', phase === 'idle') // Deepgram's Work Sans, on two lines, not the mono hint
    if (phase === 'writing') $('#hint').textContent = ''
    if (phase === 'over') $('#hint').textContent = ''
}

function setColor(color) {
    orb.color = color
    document.documentElement.style.setProperty('--mood', color)
}

function verdict(text, kind = '') {
    $('#verdict').textContent = text
    $('#verdict').className = `verdict ${kind}`
}

function showLevel(level) { // level -1: no clue yet
    document.querySelectorAll('.step.clue').forEach((step, i) => {
        step.classList.toggle('now', i === level)
        step.classList.toggle('past', i < level)
        if (i === level) step.setAttribute('aria-current', 'step')
        else step.removeAttribute('aria-current')
    })
}

// -- a mode: its names, its meter, and an empty stage -------------------------------------------

function showMode(id) {
    state.mode = id
    const m = current()
    if (requestedMode === id) requestedMode = null
    selectMode(requestedMode ?? id)
    // Accents and emotions all top out at 1.0, so the meter shows real gains. Characters don't (phone and
    // underwater top out at 0.5), so it shows the share of each dial's top: a real gain would hint at the answer.
    const target = { accent: 'accent', emotion: 'emotion', character: 'character', effect: 'voice effect' }[id] ?? 'voice setting'
    $('#meter-guide').textContent = m.kinds
        ? 'Listen and name the accent, the emotion and the character.\nName each one earlier (at a lower gain) to earn more points for it.'
        : `Listen and guess the ${target}. Each clue makes it stronger.\nGuess earlier (at a lower gain) to earn more points.`
    sync($('#meter'), state.shares.map((share, i) => ({ share, i })), ({ i }) => i,
        () => el('li', 'step clue', '<b></b><div class="bar" aria-hidden="true"><i></i></div><span></span>'),
        (step, { share, i }) => {
            const score = state.shares.length - i
            const strength = m.uniform ? fmt(m.top * share) : pct(share)
            const description = `Clue ${i + 1}, ${points(score)}${m.kinds ? ' for each one you name' : ''}, ${strength} ${m.uniform ? 'gain' : 'of top'}`
            step.style.setProperty('--c', heat(i))
            step.style.setProperty('--h', `${share * 100}%`)
            step.setAttribute('aria-label', description)
            step.title = description
            setText(step.querySelector('b'), String(score))
            setText(step.querySelector('span'), strength)
        })
    resetStage('') // the question shows once a round starts (see 'round')
    // the results stay up: the new mode's findings come right after, and showResults patches them in.
    // The harder level has none of its own (each pick counts in its kind's results), so they go away.
    if (m.kinds) $('#results').hidden = true
    setPhase(state.phase === 'writing' ? 'writing' : 'idle')
}

// Under "Start game": how many of the mode's names a round offers.
function offered() {
    const m = current()
    if (m.kinds) return `One voice plays an accent, an emotion and a character at once.\nName one of each from the ${and(m.kinds.map((k) => `${k.offered} ${k.label.toLowerCase()}`))} on offer.`
    return `Each round offers ${m.offered} of the ${m.dials.length} ${m.label.toLowerCase()}\nfrom the API, picked at random.`
}

// The names on offer this round (the server picks them: the secret and others of its kind), or none between rounds.
// The harder level sends them by kind (`kinds`), and each kind gets its own box: one pick in each.
function showChoices(ids, kinds = null) {
    const key = ids ? ids.join() : ''
    if (key && key === state.offered) return // the same clue again: keep what's crossed off
    state.offered = key
    const button = (id) => `<button class="place" data-id="${id}">${chip(id)}</button>`
    $('#choices').classList.toggle('harder', !!kinds)
    $('#choices').innerHTML = kinds
        ? kinds.map((k) => `<div class="kind" data-kind="${k.id}"><h3>${esc(KIND[k.id] ?? k.label)}</h3>` +
            `<div class="kind-names">${k.choices.map(button).join('')}</div></div>`).join('')
        : (ids ?? []).map(button).join('')
}

// The harder level: a kind that's named shows its answer and waits out the round; one picked on this clue waits for the next.
function showKinds(clue) {
    for (const box of document.querySelectorAll('#choices .kind')) {
        const answer = clue.named?.[box.dataset.kind]
        box.classList.toggle('named', !!answer)
        box.classList.toggle('picked', !answer && !!clue.picked?.[box.dataset.kind])
        if (answer) place(answer)?.classList.add('answer')
    }
}

function resetStage(question) {
    showChoices(null)
    $('#caption').textContent = ''
    state.clue = null
    verdict(question)
    showLevel(-1)
    setColor(IDLE)
}

// -- what everyone's guesses add up to ----------------------------------------------------------------

// Scrub the same keyframes manually in browsers without view timelines.
if (!(CSS.supports('animation-timeline: view()') && CSS.supports('animation-range: cover 15dvh cover 68dvh'))) {
    const track = $('.results-scroll')
    let frame
    function syncResultsScroll() {
        if (frame) return
        frame = requestAnimationFrame(() => {
            frame = 0
            if (!track.clientHeight) return
            // as in style.css: grown from the track's top at 85% of the screen to its top at 32%
            const progress = (innerHeight * .85 - track.getBoundingClientRect().top) / (innerHeight * .53)
            track.style.setProperty('--results-delay', `-${Math.max(0, Math.min(1, progress))}s`)
        })
    }
    addEventListener('scroll', syncResultsScroll, { passive: true })
    addEventListener('resize', syncResultsScroll)
    new ResizeObserver(syncResultsScroll).observe(document.querySelector('main'))
}
let latestFindings

// Switching modes, or a new finished round, changes the numbers, not the page: the nodes are made once and
// then patched (text, styles, attributes), so the graph moves to its new numbers and the scroll position holds. Lists are keyed by what each row is about (sync, below), the way D3's
// enter/update/exit join works: a row that's still there keeps its node, new rows are made, gone rows removed.
function el(tag, className = '', html = '') {
    const node = document.createElement(tag)
    if (className) node.className = className
    if (html) node.innerHTML = html
    return node
}
const setText = (node, text) => { if (node.textContent !== text) node.textContent = text }

function sync(parent, items, key, create, update) {
    const old = new Map([...parent.children].map((node) => [node.dataset.key, node]))
    let at = parent.firstElementChild
    for (const item of items) {
        const k = String(key(item))
        let node = old.get(k)
        if (node) old.delete(k)
        else { node = create(item); node.dataset.key = k }
        if (node === at) at = at.nextElementSibling
        else parent.insertBefore(node, at) // only moves rows that are out of place
        update(node, item)
    }
    old.forEach((node) => node.remove())
}

// One of the panes in #result-table (the graph, or a note while there are no rounds), the other hidden.
function resultPane(name, build) {
    const table = $('#result-table')
    let pane = table.querySelector(`:scope > [data-pane="${name}"]`)
    if (!pane) { pane = build(); pane.dataset.pane = name; table.append(pane) }
    for (const other of table.children) other.hidden = other !== pane
    return pane
}

// Mistaken for: one answer at a time on a card (shadcn's Card, in style.css). The picker is the card's title.
const answersPane = () => el('div', 'chart-card', `<div class="chart-card-header">
        <div class="answer-head"><select class="answer-pick" aria-label="Answer to show"></select><p class="chart-card-description"></p></div>
        <div class="answer-key" aria-hidden="true"><span class="right">ANSWER ✓</span><span class="wrong">WRONG NAME ✗</span></div></div>
    <div class="chart-card-content">
        <div class="answer-plot"></div>
        <p class="answer-none"></p></div>`)

const picked = {} // mode -> the answer on the card, kept while you look at another mode
const roundsText = (n) => `${n} round${n === 1 ? '' : 's'}`

// The picker lists the mode's answers in the order findings sends them: the most often missed first, the
// ones nobody has played yet last. Picking one redraws the same graph, so its lines move to the new numbers.
function showAnswers(pane, f) {
    const d = f.dials.find((x) => x.id === picked[f.mode]) ?? f.dials[0]
    picked[f.mode] = d.id
    const pick = pane.querySelector('.answer-pick')
    // A customizable <select> (appearance: base-select): the flag is its own element, so it can be sized and lined up,
    // in the list and in the picker (<selectedcontent> copies the picked option). Older browsers show the plain text.
    const option = (x) => `<option value="${esc(x.id)}"><span class="flag">${look(x.id).emoji}</span> <span>${esc(name(x.id))}</span></option>`
    const html = '<button><selectedcontent></selectedcontent></button>' + [['Most missed first', f.dials.filter((x) => x.rounds)], ['No rounds yet', f.dials.filter((x) => !x.rounds)]]
        .filter(([, list]) => list.length)
        .map(([label, list]) => `<optgroup label="${label}">${list.map(option).join('')}</optgroup>`).join('')
    if (pick.built !== html) { pick.innerHTML = html; pick.built = html } // unchanged: leave an open list alone
    pick.value = d.id
    pick.onchange = () => { picked[latestFindings.mode] = pick.value; showAnswers(pane, latestFindings) }

    const gains = state.shares.map((share) => fmt(d.top * share))
    setText(pane.querySelector('.chart-card-description'), d.rounds ? `Total of ${roundsText(d.rounds)}` : 'No rounds yet')
    pane.classList.toggle('unplayed', !d.rounds)
    setText(pane.querySelector('.answer-none'), d.rounds ? '' : `Nobody has played a round with ${name(d.id)} as the answer yet.`)
    if (!d.rounds) return
    drawAnswer(pane.querySelector('.answer-plot'), {
        label: name(d.id), flag: look(d.id).emoji, rounds: d.rounds, named: d.named, gains,
        mixups: d.mixups.map((x) => ({ label: name(x.guess), flag: look(x.guess).emoji, by: x.by })),
    })
}

function showResults(f) {
    latestFindings = f
    setText($('#result-mode'), current().label) // 'Listening results' sits under it (index.html)
    const kind = { accent: 'accent', emotion: 'emotion', character: 'character' }[f.mode] ?? 'voice'
    setText($('#result-description'), `For every wrong answer at a specific gain, plot a point on the graph. This lets us see how well users can acknowledge the ${kind} at every gain, and which ${kind}s need better steering dial performance.`)
    if (!f.rounds) setText(resultPane('note', () => el('p')), 'No qualifying finished rounds yet.')
    else showAnswers(resultPane('answers', answersPane), f)
    $('#results').hidden = false
}

const place = (id) => document.querySelector(`.place[data-id="${id}"]`)

function appendCaption(text) {
    const part = document.createElement('span')
    part.className = 'caption-part'
    part.textContent = text
    $('#caption').append(part)
}


// The harder level: each pick is judged on its own, and the clue plays on until every kind still to name has its pick.
function pickResult(r) {
    const chosen = place(r.guess), box = chosen?.closest('.kind')
    chosen?.classList.add(r.correct ? 'answer' : 'wrong')
    box?.classList.toggle('named', r.correct)
    box?.classList.toggle('picked', !r.correct)
    if (r.correct) confetti(chosen, { particleCount: 40 + r.points * 12 }) // more for an early pick
    $('#score').textContent = r.score
    if (r.over) return harderOver(r)
    const said = r.correct ? `${name(r.guess)}! +${points(r.points)}.` : `Not ${name(r.guess)}.`
    if (r.waiting.length) {
        verdict(`${said} Now the ${and(r.waiting.map((k) => KIND[k] ?? k))}.`, r.correct ? 'good' : 'bad')
        return setPhase('guessing')
    }
    state.speaking = false
    orb.mode = 'idle'
    $('#caption').textContent = '' // the clue's last pick cut it off
    const left = [...document.querySelectorAll('#choices .kind:not(.named)')].map((b) => KIND[b.dataset.kind] ?? b.dataset.kind)
    verdict(`${said} Listen again: ${left.length === 1 ? `the ${left[0]} is` : "they're"} stronger now.`, r.correct ? 'good' : 'bad')
}

function harderOver(r) {
    state.speaking = false
    orb.mode = 'idle'
    $('#caption').textContent = ''
    for (const [kind, answer] of Object.entries(r.answers)) {
        place(answer)?.classList.add('answer')
        place(answer)?.classList.toggle('missed', !(kind in r.named))
    }
    const named = Object.keys(r.named).length, all = Object.keys(r.answers).length
    const answers = and(Object.values(r.answers).map((id) => name(id)))
    verdict(named === all ? `All three! +${points(r.total)}`
        : named ? `It was ${answers}. You named ${named} of ${all}: +${points(r.total)}` : `It was ${answers}. No points this round.`,
    named ? 'good' : 'bad')
    state.clue = null
    setPhase('over')
}

const HANDLERS = {
    ready({ steering, llm, modes, mode, shares }) {
        showStatus({ steering, llm })
        if (state.ready && mode === state.mode && state.playable) return // a reconnect: the page is already set up
        state.ready = true
        state.shares = shares
        state.modes = Object.fromEntries(modes.map((m) => [m.id, m]))
        state.playable = modes.length > 0
        modeSizes.disconnect()
        const plain = modes.filter((m) => !m.kinds) // the harder level has its own button, over these
        $('#modes').innerHTML = plain.map((m) => `<button data-mode="${m.id}">${m.label}</button>`).join('')
        $('#modes').querySelectorAll('button').forEach(button => modeSizes.observe(button))
        $('#harder').hidden = !state.modes[HARDER]
        if (!state.playable) {
            verdict('This game needs steering: set STEER_URL and STEER_TOKEN and restart.', 'bad')
            return setPhase('idle')
        }
        state.phase = 'idle'
        showMode(mode)
    },
    mode({ mode }) { state.phase = 'idle'; showMode(mode) },
    // Sent on every connect: this player's score, and the round in progress, if there is one.
    resume({ round, score, clue, wrong }) {
        requestAnimationFrame(reveal) // after this handler has drawn the round, if there is one
        if (state.hint) { $('#hint').textContent = state.hint; state.hint = null }
        $('#round').textContent = round ?? 0
        $('#score').textContent = score
        if (!state.playable) return
        if (!clue) {
            if (state.phase === 'guessing' || state.phase === 'writing') { resetStage(''); setPhase('idle') }
            else setPhase(state.phase)
            return
        }
        if (state.phase === 'guessing' && state.clue?.level === clue.level) { // same clue: only picks may be new (harder level)
            wrong.forEach((id) => place(id)?.classList.add('wrong'))
            showKinds(clue)
            return setPhase('guessing')
        }
        resetStage(current().question)
        showChoices(clue.choices, clue.kinds)
        wrong.forEach((id) => place(id)?.classList.add('wrong'))
        HANDLERS.clue(clue)
        $('#choices').classList.remove('waiting') // it may have played before the reconnect: the server says if not
        if (clue.line) { $('#caption').textContent = clue.line; $('#caption').classList.add('faded') } // the words, already heard
        state.heardClue = true // heard before the reconnect; the replay button plays it again
    },
    findings(f) { if (f.mode === state.mode) showResults(f) },
    leaderboard({ players }) { showBoard(players) },

    round({ round, score }) {
        $('#round').textContent = round
        $('#score').textContent = score
        resetStage(current().question)
        setPhase('writing')
    },
    thinking() { orb.mode = 'thinking' },
    no_round({ round, message }) { // the LLM didn't write the lines: back to where you were
        $('#round').textContent = round ?? 0
        orb.mode = 'idle'
        toast(message)
        verdict('')
        setPhase('idle')
    },
    llm_done() { orb.mode = 'idle' },

    clue(clue) {
        state.clue = clue
        state.heardClue = false
        showChoices(clue.choices, clue.kinds)
        showKinds(clue)
        showLevel(clue.level)
        setColor(heat(clue.level))
        setPhase('guessing')
        $('#caption').textContent = ''
        $('#hint').textContent = ''
        $('#choices').classList.add('waiting') // no guessing until the clue starts playing (the server won't take one)
    },
    speak({ text, dials }) {
        if (state.phase === 'guessing') $('#choices').classList.remove('waiting')
        if (state.clueFailed) { state.clueFailed = false; verdict('') } // the replay played
        state.speaking = true
        orb.mode = 'speaking'
        if (state.phase === 'over') setColor(mood(dials).color)
        $('#caption').className = 'caption'
        // each sentence shows whole as it starts playing; a clue's or the answer's sentences build up one line
        if ($('#caption').childNodes.length) $('#caption').append(' ')
        appendCaption(text)
    },
    caption_delta({ text }) { appendCaption(text) },
    turn_done() {
        state.speaking = false
        state.heardClue = true
        orb.mode = 'idle'
        $('#caption').classList.add('faded')
    },

    result(r) {
        if (r.kind) return pickResult(r) // the harder level
        state.speaking = false
        orb.mode = 'idle'
        $('#caption').textContent = '' // your guess cut the clue off
        if (!r.over) {
            place(r.guess).classList.add('wrong')
            place(r.guess).disabled = true
            return verdict(`Not ${name(r.guess)}. Listen again: it's stronger now.`, 'bad')
        }
        if (!r.correct) place(r.guess).classList.add('wrong')
        place(r.answer).classList.add('answer')
        place(r.answer).classList.toggle('missed', !r.correct)
        if (r.correct) confetti(place(r.answer), { particleCount: 40 + r.points * 12 }) // more for an early guess
        $('#score').textContent = r.score
        verdict(r.correct ? `${name(r.answer)}! +${points(r.points)}` : `It was ${name(r.answer)}. No points this round.`, r.correct ? 'good' : 'bad')
        state.clue = null
        setPhase('over')
    },

    // the clue's voice failed, even after retrying: nothing to guess from until a replay plays it
    clue_failed() {
        state.speaking = false
        state.clueFailed = true
        orb.mode = 'idle'
        verdict("Couldn't play this clue. Press replay to hear it.", 'bad')
    },
    unheard() { verdict("Hear the clue first. Press replay if it didn't play.", 'bad') },
    error({ message }) { toast(message) },
}

audio.on('event', (event) => HANDLERS[event.type]?.(event))
