// The "Hear the dial" page. The server (apps/accent_game/game.py) runs the game; this page shows the clue
// you're on and the request it was made with, takes your guess, recaps each round, and shows what
// everyone's saved guesses add up to.

import * as audio from '../shared/audio.js'
import { Orb } from '../shared/orb.js'
import { look, mood } from '../shared/look.js'
import { $, icon, showStatus, toast } from '../shared/ui.js'

const HEAT = ['#3ddcff', '#6ee7b7', '#ffd43b', '#ff9f1c', '#ff4d4d'] // the orb warms up as the dial gets stronger
const IDLE = '#8f9ac2'
const state = { phase: 'idle', speaking: false, modes: {}, mode: null, shares: [], playable: false, clue: null, text: '', heardClue: false, ready: false }
const RENEW_AFTER = 4 * 60 * 1000 // a hosted server cuts a connection at 5 minutes: swap it before then, at a quiet moment

const orb = new Orb($('#orb'), () => (state.speaking ? audio.voiceLevel() : 0))
const current = () => state.modes[state.mode]
const heat = (level) => HEAT[Math.min(HEAT.length - 1, Math.round((level / Math.max(1, state.shares.length - 1)) * (HEAT.length - 1)))]
const points = (n) => `${n} point${n === 1 ? '' : 's'}`
const fmt = (gain) => { const s = String(Number(gain.toFixed(2))); return s.includes('.') ? s : `${s}.0` } // 1 -> 1.0, 0.15 -> 0.15
const pct = (x) => `${Math.round(x * 100)}%`
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const name = (id, mode = state.mode) => state.modes[mode]?.dials.find((c) => c.id === id)?.label ?? id
const chip = (id) => `<span class="flag">${look(id).emoji}</span>${esc(name(id))}`
const dialsJson = (dials) => `{ ${Object.entries(dials).map(([k, v]) => `"${k}": ${fmt(v)}`).join(', ')} }`

// Connect right away (no mic needed), so the names are on the page before you press play. If the
// connection drops, audio.js reconnects and the server picks the game up where it was (see 'resume').
audio.connect({ withMic: false, reconnect: true }).catch((e) => toast(e.message))
audio.on('close', (reason) => { toast(reason || 'Lost the server. Is it still running?'); state.playable = false; setPhase('idle') })
audio.on('reconnecting', () => {
    state.hint ??= $('#hint').textContent
    state.speaking = false
    orb.mode = 'idle'
    $('#go').disabled = true
    $('#hint').textContent = 'reconnecting…'
})
audio.on('reconnected', () => {
    if (state.phase === 'guessing' && !state.heardClue) audio.send('replay') // the clue was cut off: play it again
})
setInterval(() => {
    if (audio.age() > RENEW_AFTER && !state.speaking && state.phase !== 'writing') audio.renew()
}, 5000)

// One button: start a round, hear the clue again, or go to the next round.
$('#go').onclick = () => {
    audio.resume()
    audio.send(state.phase === 'guessing' ? 'replay' : 'start')
}

$('#choices').onclick = (e) => {
    const button = e.target.closest('.place')
    if (button && !button.disabled) audio.send('guess', { dial: button.dataset.id })
}

$('#modes').onclick = (e) => {
    const button = e.target.closest('button')
    if (button && !button.disabled && button.dataset.mode !== state.mode) audio.send('mode', { mode: button.dataset.mode })
}

// phase: idle (before a round) -> writing -> guessing -> over -> writing ...
function setPhase(phase) {
    state.phase = phase
    const go = $('#go')
    const guessing = phase === 'guessing'
    go.innerHTML = icon(guessing ? 'replay' : 'play')
    go.title = { idle: 'Start', writing: 'Getting a voice ready…', guessing: 'Hear the clue again', over: 'Next round' }[phase]
    go.disabled = phase === 'writing' || !state.playable
    go.classList.toggle('again', guessing)
    go.classList.toggle('idle', (phase === 'idle' || phase === 'over') && state.playable)
    document.querySelectorAll('.place').forEach((b) => { b.disabled = !guessing || b.classList.contains('wrong') })
    document.querySelectorAll('#modes button').forEach((b) => { b.disabled = phase === 'writing' })
    if (phase === 'idle') $('#hint').textContent = 'press play · listen · guess · 🎧'
    if (phase === 'writing') $('#hint').textContent = 'a mystery voice is on its way…'
    if (phase === 'over') $('#hint').textContent = 'press play for the next round'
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
    })
}

// -- a mode: its names, its meter, and an empty stage -------------------------------------------

function showMode(id) {
    state.mode = id
    const m = current()
    document.title = `${m.question} · Hear the dial`
    document.querySelectorAll('#modes button').forEach((b) => b.classList.toggle('on', b.dataset.mode === id))
    // Accents and emotions all top out at 1.0, so the meter shows real gains. Characters don't (phone and
    // underwater top out at 0.5), so it shows the share of each dial's top: a real gain would hint at the answer.
    const unit = m.uniform ? 'gain' : 'of top'
    $('#meter').innerHTML = `<div class="step legend"><b>points</b><div class="bar"></div><span>${unit}</span></div>` +
        state.shares.map((share, i) => `
            <div class="step clue" style="--c:${heat(i)}" title="Clue ${i + 1}: ${m.uniform ? `gain ${fmt(m.top * share)}` : `${pct(share)} of the dial's top gain`}, worth ${points(state.shares.length - i)}">
                <b>${state.shares.length - i}</b>
                <div class="bar"><i style="--h:${Math.round(share * 100)}%"></i></div>
                <span>${m.uniform ? fmt(m.top * share) : pct(share)}</span>
            </div>`).join('')
    resetStage(m.question)
    $('#results').innerHTML = ''
    setPhase(state.phase === 'writing' ? 'writing' : 'idle')
}

// The names on offer this round (the server picks them: the secret and others of its kind), or none between rounds.
function showChoices(ids) {
    const key = ids ? ids.join() : ''
    if (key && key === state.offered) return // the same clue again: keep what's crossed off
    state.offered = key
    const m = current()
    $('#choices').innerHTML = ids
        ? ids.map((id) => `<button class="place" data-id="${id}">${chip(id)}</button>`).join('')
        : `<p class="waiting">Each round offers ${m.offered} of the ${m.dials.length} ${m.label.toLowerCase()}, picked at random.</p>`
}

function resetStage(question) {
    showChoices(null)
    $('#caption').textContent = ''
    $('#recap').hidden = true
    state.clue = null
    state.text = ''
    verdict(question)
    showLevel(-1)
    setColor(IDLE)
    showRequest()
}

// -- the request this clue was made with: everything but the dial's name ------------------------

function showRequest() {
    const m = current()
    const c = state.clue
    if (!c) {
        $('#request').innerHTML = `<b>POST</b> /speak\n{\n  "voice": "…",\n  "text": "…",\n  "dials": { "${m.hidden}": … }\n}` +
            `<span class="note">Every clue is one request like this. Only the gain changes.</span>`
        return
    }
    const text = state.text.length > 70 ? `${state.text.slice(0, 68)}…` : state.text || '…'
    const gain = m.uniform ? fmt(c.gain) : `${fmt(c.share)} × its top`
    $('#request').innerHTML = `<b>POST</b> /speak\n{\n  "voice": "${esc(c.voice)}",\n  "text": "${esc(text)}",\n` +
        `  "dials": { <mark>"${m.hidden}": ${gain}</mark> }\n}` +
        `<span class="note">clue ${c.level + 1} of ${state.shares.length} · same voice every clue · the name stays hidden until the round ends</span>`
}

// -- what you just heard: every clue's real dials, and the reveal ---------------------------------

function showRecap({ answer, clues, reveal, voice, top }) {
    const m = current()
    const rows = clues.map((c, i) => `<tr>
            <td class="dim">clue ${i + 1}</td>
            <td><code>${dialsJson({ [answer]: c.gain })}</code></td>
            <td>${c.correct ? '<span class="ok">✓</span>' : '<span class="no">✗</span>'} ${esc(name(c.guess))}</td></tr>`)
    const stacked = reveal.some((d) => Object.keys(d).length > 1)
    rows.push(...reveal.map((d) => `<tr class="reveal">
            <td>reveal</td>
            <td><code>${dialsJson(d)}</code></td>
            <td>${Object.keys(d).length > 1 ? 'an emotion stacked on top' : 'top gain'}</td></tr>`))
    $('#recap').innerHTML = `
        <h2>What you just heard</h2>
        <p class="sub">The real dials behind each clue. Voice <code>${esc(voice)}</code> every time, and each clue was its own
            request with no <code>context_id</code>, so nothing carried over from the clue before.</p>
        <table><thead><tr><th></th><th>dials sent to /speak</th><th>your guess</th></tr></thead><tbody>${rows.join('')}</tbody></table>
        <p class="foot">${esc(name(answer))}'s top gain is ${fmt(top)}${m.uniform ? '' : ', its suggested gain from GET /dials'}.
            ${stacked ? 'The reveal stacks two dials in one request: they combine, they don\'t replace each other.' : ''}</p>`
    $('#recap').hidden = false
}

// -- what everyone's guesses add up to ----------------------------------------------------------------

function showResults(f) {
    const m = state.modes[f.mode]
    const head = `<h2>What the guesses say: ${m.label.toLowerCase()}</h2>`
    if (!f.rounds) {
        $('#results').innerHTML = `${head}<p class="empty">No finished rounds yet. Play a few and the results fill in here:
            how strong each dial has to be before people name it, and what it gets mistaken for.</p>`
        return
    }
    const x = (s) => (m.uniform ? fmt(s.gain) : pct(s.share))
    const half = f.by_step.find((s) => s.rate >= 0.5)
    const headline = half
        ? `Half the rounds were solved by <b>${m.uniform ? `gain ${x(half)}` : `${x(half)} of the top gain`}</b>, where random guessing would solve ${pct(half.chance)}.`
        : `Fewer than half the rounds were solved, even at full strength (${pct(f.by_step.at(-1).rate)}).`
    const bars = f.by_step.map((s, i) => `
        <div class="col" title="Clue ${i + 1} (${m.uniform ? `gain ${x(s)}` : `${x(s)} of top`}): ${s.found} of ${f.rounds} rounds solved by here. Random guessing: ${pct(s.chance)}.">
            <i class="chance" style="--c:${s.chance * 100}%"></i>
            <i class="bar" style="--h:${s.rate * 100}%"></i>
            <span class="val" style="--h:${s.rate * 100}%">${pct(s.rate)}</span>
        </div>`).join('')
    const untested = f.dials.filter((d) => !d.rounds).length
    const rows = f.dials.filter((d) => d.rounds)
        .sort((a, b) => b.found / b.rounds - a.found / a.rounds || (a.gain ?? 9) - (b.gain ?? 9))
        .map((d) => `<tr>
            <td>${chip(d.id)}</td>
            <td class="num">${d.rounds}</td>
            <td class="num">${d.found}/${d.rounds}</td>
            <td class="num">${d.gain == null ? '<span class="dim">–</span>' : fmt(d.gain)}</td>
            <td class="num dim">${fmt(d.top)}</td>
            <td>${d.mistaken ? chip(d.mistaken) : '<span class="dim">–</span>'}</td></tr>`).join('')
    $('#results').innerHTML = `${head}
        <p class="sub">${f.rounds} finished round${f.rounds === 1 ? '' : 's'} from ${f.sessions} player${f.sessions === 1 ? '' : 's'}.
            Rounds where a clue didn't play are left out. Early data, not a study.</p>
        <p class="headline">${headline}</p>
        <div class="chart" role="img" aria-label="Share of rounds solved by each clue">${bars}</div>
        <div class="axis">${f.by_step.map((s) => `<span>${x(s)}</span>`).join('')}</div>
        <div class="key"><span><i class="sw"></i>solved by this clue</span><span><i class="ln"></i>random guessing</span></div>
        <table><thead><tr><th>${m.label.toLowerCase().replace(/s$/, '')}</th><th class="num">rounds</th><th class="num">named</th>
            <th class="num">typical gain when named</th><th class="num" title="This dial's suggested gain from GET /dials">service suggests</th><th>most often mistaken for</th></tr></thead><tbody>${rows}</tbody></table>
        <p class="foot">Each round offers ${m.offered} of the ${m.dials.length} ${m.label.toLowerCase()}, so a wrong guess is one of the
            ${m.offered - 1} others on offer that round.${untested ? ` ${untested} of the ${m.dials.length} haven't come up as the secret yet.` : ''}</p>`
}

const place = (id) => document.querySelector(`.place[data-id="${id}"]`)

const HANDLERS = {
    ready({ steering, llm, modes, mode, shares }) {
        showStatus({ steering, llm })
        if (state.ready && mode === state.mode && state.playable) return // a reconnect: the page is already set up
        state.ready = true
        state.shares = shares
        state.modes = Object.fromEntries(modes.map((m) => [m.id, m]))
        state.playable = modes.length > 0
        $('#modes').innerHTML = modes.map((m) => `<button data-mode="${m.id}">${m.label}</button>`).join('')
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
        if (state.hint) { $('#hint').textContent = state.hint; state.hint = null }
        $('#round').textContent = round || '-'
        $('#score').textContent = score
        if (!state.playable) return
        if (!clue) {
            if (state.phase === 'guessing' || state.phase === 'writing') { resetStage(current().question); setPhase('idle') }
            else setPhase(state.phase)
            return
        }
        if (state.phase === 'guessing' && state.clue?.level === clue.level) return setPhase('guessing') // same clue: nothing missed
        resetStage(current().question)
        showChoices(clue.choices)
        wrong.forEach((id) => place(id)?.classList.add('wrong'))
        HANDLERS.clue(clue)
        state.heardClue = true // heard before the reconnect; the replay button plays it again
    },
    findings(f) { if (f.mode === state.mode) showResults(f) },

    round({ round, score }) {
        $('#round').textContent = round
        $('#score').textContent = score
        resetStage(current().question)
        setPhase('writing')
    },
    thinking() { orb.mode = 'thinking' },
    no_round({ round, message }) { // the LLM didn't write the lines: back to where you were
        $('#round').textContent = round || '–'
        orb.mode = 'idle'
        toast(message)
        setPhase('idle')
    },
    llm_done() { orb.mode = 'idle' },

    clue(clue) {
        state.clue = clue
        state.heardClue = false
        state.text = ''
        showChoices(clue.choices)
        showLevel(clue.level)
        setColor(heat(clue.level))
        setPhase('guessing')
        $('#caption').textContent = ''
        showRequest()
        const strength = current().uniform ? `gain ${fmt(clue.gain)}` : `${pct(clue.share)} of the dial's top gain`
        $('#hint').textContent = `clue ${clue.level + 1} of ${state.shares.length} · ${strength} · a right guess is worth ${points(clue.points)}`
    },
    speak({ text, dials }) {
        state.speaking = true
        orb.mode = 'speaking'
        if (state.phase === 'over') setColor(mood(dials).color)
        $('#caption').textContent = text
        $('#caption').className = 'caption'
        if (state.phase === 'guessing') { state.text = text; showRequest() }
    },
    turn_done() {
        state.speaking = false
        state.heardClue = true
        orb.mode = 'idle'
        $('#caption').classList.add('faded')
    },

    result(r) {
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
        $('#score').textContent = r.score
        verdict(r.correct ? `${name(r.answer)}! +${points(r.points)}` : `It was ${name(r.answer)}. No points this round.`, r.correct ? 'good' : 'bad')
        state.clue = null
        showRequest()
        showRecap(r)
        setPhase('over')
    },

    error({ message }) { toast(message) },
}

audio.on('event', (event) => HANDLERS[event.type]?.(event))
