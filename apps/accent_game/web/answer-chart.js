// Mistaken for: one answer's graph, drawn with TanStack Charts (vendor/tanstack-charts.js), on the card from its
// multi-line chart component: a grid, a spring when the numbers change, and a tooltip on the point you're on.
// At each gain, one red point: how many rounds picked a wrong name there (each round adds one), and one green point
// for the rounds that named the answer there, each joined to 0 by a straight line. Both sit exactly on the gain. On
// the higher one, every name picked at that gain is stacked as its flag (or emoji, from look.js) like dominoes: the
// answer's first, then the wrong names, most picked first. Hover a gain for its names and rounds.

import {
    defineChart, dot, focusGroupX, lineY, motion, mountChartRenderer, scaleLinear, text, tooltip,
} from './vendor/tanstack-charts.js'

const HEIGHT = 300
const MARGIN = { top: 16, right: 24, bottom: 62, left: 62 } // bottom and left: room for the axis names
const PLOT = HEIGHT - MARGIN.top - MARGIN.bottom
const AXIS_NAME = { fontSize: 16, fontWeight: 600 } // 'Gain' under the graph, 'Rounds' beside it
const COLOR = { right: '#10b981', wrong: '#dc3c3d' } // apart for red-green colourblind eyes too
const CARD = '#0c0e14' // the card behind the graph: it rings each point
const FLOOR = 50 // the left side always goes at least this high, so a few rounds never fill the graph
const SPRING = { type: 'spring', stiffness: 170, damping: 18, mass: 1 }
const renderer = motion({ initial: 'always', transition: SPRING })
// A gain's stack of flags: emoji size, px up from the point to the first, px between two (down to `tight` so a tall stack fits).
const FLAG = { size: 14, first: 17, gap: 17, tight: 7 }

// findings sends running totals (rounds that had picked a name by each clue); a point is one gain on its own.
const atEach = (by) => by.map((n, i) => n - (i ? by[i - 1] : 0))

// A gain's points, both at x = the gain: a green one for the rounds that named the answer there, and a red one for
// the rounds that picked a wrong name there, with its names most picked first.
export function points(answer) {
    const named = atEach(answer.named)
    const wrong = answer.mixups.map((m) => ({ label: m.label, flag: m.flag ?? '', values: atEach(m.by) }))
    return answer.gains.flatMap((gain, i) => {
        const names = wrong.filter((w) => w.values[i]).map((w) => ({ label: w.label, flag: w.flag, rounds: w.values[i] }))
            .sort((a, b) => b.rounds - a.rounds)
        const here = [
            ...(named[i] ? [{ kind: 'right', names: [{ label: answer.label, flag: answer.flag ?? '', rounds: named[i] }] }] : []),
            ...(names.length ? [{ kind: 'wrong', names }] : []),
        ]
        return here.map((p) => ({ ...p, i, gain, id: `${p.kind}:${gain}`, x: Number(gain), rounds: p.names.reduce((n, w) => n + w.rounds, 0) }))
    })
}

// The top of the left side: at least FLOOR, and a step of 10 above the highest point.
const axisTop = (all) => Math.max(FLOOR, Math.ceil((Math.max(0, ...all.map((p) => p.rounds)) + 1) / 10) * 10)

// One stack of flags per gain, on its higher point: every name picked there, the answer's first. The flags move
// closer together when the stack wouldn't fit under the top of the graph.
function stacks(all, top) {
    const byGain = new Map()
    for (const p of all) byGain.set(p.i, [...(byGain.get(p.i) ?? []), p])
    return [...byGain.values()].flatMap((here) => {
        const on = Math.max(...here.map((p) => p.rounds))
        const names = here.flatMap((p) => p.names)
        const room = PLOT * (1 - on / top) + MARGIN.top - FLAG.first - FLAG.size / 2
        const gap = names.length > 1 ? Math.max(FLAG.tight, Math.min(FLAG.gap, room / (names.length - 1))) : FLAG.gap
        return names.map((n, k) => ({ id: `${here[0].gain}:${n.label}`, x: here[0].x, y: on, dy: -(FLAG.first + k * gap), flag: n.flag }))
    })
}

// Hover lands on the nearest point, not on a line or a flag.
function onlyPoints(ids) {
    const own = (points) => points.filter((point) => ids.has(point.markId))
    return {
        resolve: (points, context) => focusGroupX.resolve(own(points), context),
        group: (points, context) => focusGroupX.group(own(points), context),
        navigation: (points) => focusGroupX.navigation(own(points)),
    }
}

// What hovering a point shows: one coloured bullet for the point, then each name by its flag.
function hoverRows(p) {
    const name = (n) => `${n.flag} ${n.label}`.trim()
    if (p.names.length === 1) return [{ label: name(p.names[0]), value: String(p.rounds), color: COLOR[p.kind] }]
    return [{ label: 'Wrong names', value: String(p.rounds), color: COLOR[p.kind] },
        ...p.names.map((n) => ({ label: name(n), value: String(n.rounds) }))]
}

// answer: { label, flag, rounds, gains: ['0.2', …], named: [running total by clue], mixups: [{ label, flag, by: [running total] }] }
export function answerDefinition(answer) {
    const all = points(answer)
    const top = axisTop(all)
    const kinds = ['wrong', 'right'] // the answer's line and point on top
    const gains = answer.gains.map(Number)
    const end = gains.at(-1) + gains[0] / 2 // a little room right of the last gain
    const flags = stacks(all, top)
    return defineChart({
        renderer,
        motion: { transition: SPRING },
        margin: MARGIN,
        theme: { foreground: '#ececf3', muted: '#8d90a0', grid: '#ffffff14', background: CARD, palette: Object.values(COLOR) },
        focus: onlyPoints(new Set(kinds.map((kind) => `${kind}-points`))),
        tooltip: {
            use: tooltip,
            motion: { type: 'spring', stiffness: 170, damping: 18 },
            className: 'answer-tooltip',
            content: (focused) => { // both points at the gain you're on: the answer's first
                const here = focused.map((f) => f.datum).filter((d) => d && 'names' in d)
                    .sort((a, b) => (a.kind === b.kind ? 0 : a.kind === 'right' ? -1 : 1))
                return here.length ? { title: `At gain ${here[0].gain}`, rows: here.flatMap(hoverRows) } : { rows: [] }
            },
        },
        marks: [
            ...kinds.flatMap((kind) => all.filter((p) => p.kind === kind)).map((p) => lineY(
                [{ end: 'zero', x: 0, y: 0 }, { end: 'point', x: p.x, y: p.rounds }],
                { id: `line-${p.id}`, key: (d) => d.end, x: (d) => d.x, y: (d) => d.y, stroke: COLOR[p.kind], strokeWidth: 2, lineCap: 'round' },
            )),
            // z: the hover keeps one point per z at a gain, so green and red each need their own
            ...kinds.map((kind) => dot(all.filter((p) => p.kind === kind), { id: `${kind}-points`, key: (d) => d.id, z: (d) => d.kind, x: (d) => d.x, y: (d) => d.rounds, r: 4, fill: COLOR[kind], stroke: CARD, strokeWidth: 2 })),
            text(flags, { id: 'flags', key: (d) => d.id, x: (d) => d.x, y: (d) => d.y, dy: (d) => d.dy, text: (d) => d.flag, anchor: 'middle', fontSize: FLAG.size }),
        ],
        scales: {
            x: { scale: scaleLinear().domain([0, end]), axis: { label: { text: 'Gain', offset: 50, ...AXIS_NAME }, ticks: { values: [0, ...gains], format: (v) => (v ? answer.gains[gains.indexOf(v)] : '0') } } },
            y: { scale: scaleLinear().domain([0, top]), grid: true, axis: { label: { text: 'Rounds', offset: 48, ...AXIS_NAME }, ticks: { values: scaleLinear().domain([0, top]).ticks(5), format: String } } },
        },
    })
}

// What a screen reader says for the graph.
function summary(answer) {
    const rounds = (n) => `${n} round${n === 1 ? '' : 's'}`
    const wrong = points(answer).filter((p) => p.kind === 'wrong')
        .map((p) => `at gain ${p.gain}, ${p.names.map((n) => `${n.label} in ${rounds(n.rounds)}`).join(', ')}`)
    return `${answer.label}: named in ${answer.named.at(-1)} of ${rounds(answer.rounds)}.` + (wrong.length ? ` Picked instead: ${wrong.join('; ')}.` : '')
}

// Draw `answer` in `container`, or move the drawing already there to it (the lines spring to their new place).
export function drawAnswer(container, answer) {
    const options = { definition: answerDefinition(answer), renderer, height: HEIGHT, ariaLabel: summary(answer) }
    if (container.chart) container.chart.update(options)
    else container.chart = mountChartRenderer(container, options)
}
