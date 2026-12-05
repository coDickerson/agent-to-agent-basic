// Signing in with Google before you play (Neon Auth), when the server asks for it: /status says where.
//
// signIn() resolves to:
//   { token }  signed in (or nobody signs in on this server): token() is a fresh sign-in token for the WebSocket
//   null       not signed in: the page shows the "Sign in with Google" button instead of the game
//
// Neon's client (vendor/neon-auth.js) keeps the session, so a reload, a closed tab or a week away finds
// you still signed in. Coming back from Google, it swaps the one-time code in the URL for that session.

import { $ } from '../shared/ui.js'

const VERIFIER = 'neon_auth_session_verifier' // the one-time code Neon puts on the URL on the way back from Google
const isJwt = (t) => typeof t === 'string' && t.split('.').length === 3
let client = null

export async function signIn() {
    const { auth } = await fetch(`/${location.pathname.split('/')[1]}/status`).then((r) => r.json()).catch(() => ({}))
    if (!auth) return { token: null } // this server doesn't ask anyone to sign in
    const { createAuthClient } = await import('./vendor/neon-auth.js')
    client = createAuthClient(auth)
    const { data } = await client.getSession().catch(() => ({}))
    const url = new URL(location.href)
    if (url.searchParams.has(VERIFIER)) { url.searchParams.delete(VERIFIER); history.replaceState(null, '', url) }
    if (!data?.user) { showGate(); return null }
    $('#sign-out').hidden = false
    $('#sign-out').onclick = async () => { await client.signOut().catch(() => {}); location.reload() }
    return { token: () => token(auth) }
}

// A fresh token for the server. The session usually carries one; when it has the plain session ID instead
// (on the way back from Google it can), Neon's /token swaps the signed-in session for one.
async function token(auth) {
    const t = (await client.getSession().catch(() => ({}))).data?.session?.token
    if (isJwt(t)) return t
    const r = await fetch(`${auth}/token`, { credentials: 'include' }).then((r) => r.json()).catch(() => ({}))
    return r.token ?? ''
}

// The game hides; the button takes you to Google and back here.
export function showGate() {
    document.body.classList.add('signed-out', 'loaded')
    $('#sign-in').hidden = false
    $('#google').onclick = async () => {
        $('#google').disabled = true
        const { error } = await client.signIn.social({ provider: 'google', callbackURL: location.href })
            .catch((e) => ({ error: e }))
        if (error) { $('#google').disabled = false; $('#sign-in-note').textContent = error.message || "Couldn't reach Google. Try again." }
    }
}
