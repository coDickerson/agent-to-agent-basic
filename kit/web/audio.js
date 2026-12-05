// The connection to the server: one WebSocket (/<page>/ws) carries everything.
//
//   up:   your mic as binary PCM16 16 kHz (if `mic` is on), and JSON commands via send()
//   down: the agents' voices as binary PCM16 24 kHz (played here), and JSON events (to on('event'))
//
// No UI in this file. Levels for the orbs: micLevel() and voiceLevel(), both 0..1.
//
// connect({ reconnect: true }) keeps the connection up: a hosted server closes it now and then (on
// Vercel, after 5 minutes at most), so it reopens with growing, jittered waits ('reconnecting', then
// 'reconnected'), and gives up ('close') after RETRIES tries. renew() swaps in a fresh connection on
// purpose, at a quiet moment, before the host cuts the old one. age() is how long this one has been open.
//
// One tab plays at a time: the server keeps one connection per player and closes the older one. So a tab
// in the background never connects: it waits until you look at it. And a tab that another one took over
// ('replaced') takes the game back once you come back to it (look at it, or click it).
//
// For an app you sign in to, pass connect({ token }): an async function that returns a fresh sign-in
// token. Every connection (and reconnection) asks it for one, so a token that ran out is never reused.

const MIC_RATE = 16000
const VOICE_RATE = 24000
const JITTER = 0.06 // start audio this far in the future after a gap, so network jitter doesn't click
const RETRIES = 10 // reconnect tries before giving up: about 2 minutes
const REPLACED = 4000 // another tab took over: this one takes the game back when you come back to it
const FINAL = new Set([4001, 4003]) // closes that reconnecting won't fix: the server lacks keys, sign in

let ctx, socket, mic, voiceGain, voiceMeter, micMeter
let nextTime = 0
let keepUp = false, tries = 0, openedAt = 0, retryTimer = null, getToken = null, replaced = false
const playing = new Set()
const handlers = { event: [], close: [], reconnecting: [], reconnected: [], replaced: [] }
// This page's folder (/voice-agent/...): the server has one /ws per page.
export const page = location.pathname.split('/')[1]
// Who's playing: one ID per browser, kept across visits, so the server can find your game again.
const player = localStorage.getItem('player') || crypto.randomUUID()
localStorage.setItem('player', player)

export const on = (kind, fn) => handlers[kind].push(fn)
const emit = (kind, value) => handlers[kind].forEach((fn) => fn(value))

// Runs on the audio thread: averages the mic down to 16 kHz and posts 20 ms Int16 frames.
const WORKLET = `
class MicToPcm extends AudioWorkletProcessor {
  constructor() { super(); this.ratio = sampleRate / ${MIC_RATE}; this.pos = 0; this.sum = 0; this.n = 0
    this.frame = new Int16Array(320); this.len = 0 }
  process([input]) {
    const ch = input[0]; if (!ch) return true
    for (let i = 0; i < ch.length; i++) {
      this.sum += ch[i]; this.n++; if (++this.pos < this.ratio) continue
      this.pos -= this.ratio
      const s = Math.max(-1, Math.min(1, this.sum / this.n)); this.sum = 0; this.n = 0
      this.frame[this.len++] = s * 32767
      if (this.len === 320) { const out = this.frame.slice(); this.port.postMessage(out.buffer, [out.buffer]); this.len = 0 }
    }
    return true
  }
}
registerProcessor('mic-to-pcm', MicToPcm)`

export async function connect({ withMic = true, reconnect = false, token = null } = {}) {
    keepUp = reconnect
    getToken = token
    ctx = new AudioContext()
    voiceGain = ctx.createGain()
    voiceMeter = meter(voiceGain)
    voiceGain.connect(ctx.destination)
    nextTime = 0
    if (withMic) {
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        })
        const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }))
        await ctx.audioWorklet.addModule(url)
        const source = ctx.createMediaStreamSource(stream)
        const worklet = new AudioWorkletNode(ctx, 'mic-to-pcm')
        worklet.port.onmessage = (e) => socket?.readyState === 1 && socket.send(e.data)
        source.connect(worklet)
        micMeter = meter(source)
        mic = { stream, worklet }
    }
    ctx.resume().catch(() => {}) // browsers only allow sound after a click: call resume() from one
    // With reconnect on, a server that's down when the page loads (say, restarting) is retried like a dropped one.
    await whenSeen()
    await open().catch((e) => { if (!keepUp) throw e; retry() })
}

// Resolves at once if you can see this tab, else once you can.
const whenSeen = () => new Promise((resolve) => {
    if (!document.hidden) return resolve()
    document.addEventListener('visibilitychange', function seen() {
        if (document.hidden) return
        document.removeEventListener('visibilitychange', seen)
        resolve()
    })
})

// You came back to a tab another one took over: it takes the game back.
function takeBack() {
    if (!replaced || !keepUp || document.hidden) return
    replaced = false
    emit('reconnecting')
    open().then(() => emit('reconnected'), retry)
}
document.addEventListener('visibilitychange', takeBack)
addEventListener('focus', takeBack)
addEventListener('pointerdown', takeBack)

// One WebSocket. Resolves once it's open (and is then the live one), rejects if it never opens.
async function open() {
    const signedIn = getToken ? `&token=${encodeURIComponent((await getToken()) ?? '')}` : ''
    return new Promise((resolve, reject) => {
        const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/${page}/ws?player=${player}${signedIn}`)
        ws.binaryType = 'arraybuffer'
        ws.onopen = () => { socket = ws; openedAt = Date.now(); tries = 0; resolve(ws) }
        ws.onerror = () => reject(new Error("Couldn't reach the server. Is it running?"))
        ws.onmessage = ({ data }) => {
            if (ws !== socket) return
            if (typeof data !== 'string') return play(new Int16Array(data))
            const event = JSON.parse(data)
            if (event.type === 'flush') stopAudio()
            emit('event', event)
        }
        ws.onclose = (e) => {
            if (ws !== socket) return // an old connection we already let go of
            socket = null
            stopAudio()
            if (keepUp && e.code === REPLACED) { replaced = true; emit('replaced') }
            else if (keepUp && !FINAL.has(e.code)) retry()
            else emit('close', e.reason)
        }
    })
}

function retry() {
    if (tries >= RETRIES) return emit('close', "Can't reach the server. Reload the page to try again.")
    emit('reconnecting')
    const wait = Math.min(30000, 500 * 2 ** tries++) * (0.5 + Math.random() / 2) // 0.25-0.5 s, 0.5-1 s, ... up to 30 s
    // A tab in the background waits until you look at it: else it would take the game from the tab you're in.
    retryTimer = setTimeout(async () => {
        await whenSeen()
        if (keepUp && !socket) open().then(() => emit('reconnected'), retry)
    }, wait)
}

// A fresh connection now, on purpose: call it at a quiet moment, before the host cuts this one.
export function renew() {
    if (!socket || !keepUp || document.hidden) return // a tab in the background doesn't connect
    const old = socket
    socket = null
    old.close(1000, 'renewing')
    open().then(() => emit('reconnected'), retry)
}

export const age = () => (socket ? Date.now() - openedAt : 0)

export function disconnect() {
    const ws = socket
    socket = null
    keepUp = false
    clearTimeout(retryTimer)
    ws?.close()
    mic?.stream.getTracks().forEach((t) => t.stop())
    mic = micMeter = null
    stopAudio()
    ctx?.close()
}

export const resume = () => ctx?.resume()

export const send = (type, data = {}) => socket?.readyState === 1 && socket.send(JSON.stringify({ type, ...data }))

// -- playback: chunks scheduled back to back --------------------------------------------------------

function play(pcm) {
    const buffer = ctx.createBuffer(1, pcm.length, VOICE_RATE)
    const out = buffer.getChannelData(0)
    for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 32768
    const node = ctx.createBufferSource()
    node.buffer = buffer
    node.connect(voiceGain)
    nextTime = Math.max(nextTime, ctx.currentTime + JITTER)
    node.start(nextTime)
    nextTime += buffer.duration
    playing.add(node)
    node.onended = () => playing.delete(node)
}

function stopAudio() {
    playing.forEach((node) => { node.onended = null; try { node.stop() } catch {} })
    playing.clear()
    nextTime = 0
}

// -- levels -----------------------------------------------------------------------------------------

function meter(node) {
    const analyser = ctx.createAnalyser()
    analyser.fftSize = 512
    node.connect(analyser)
    return analyser
}

const buf = new Float32Array(512)
function level(analyser) {
    if (!analyser) return 0
    analyser.getFloatTimeDomainData(buf)
    let sum = 0
    for (const x of buf) sum += x * x
    return Math.min(1, Math.sqrt(sum / buf.length) * 6)
}

export const micLevel = () => level(micMeter)
export const voiceLevel = () => (playing.size ? level(voiceMeter) : 0)
