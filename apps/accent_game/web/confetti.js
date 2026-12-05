// A burst of confetti from an element: for a right guess.
//
//   confetti(button)                       // from the middle of the button
//   confetti(button, { particleCount: 90 })
//
// Ported from "Motion Confetti" (React + motion) to the browser's own Web Animations API: each piece
// gets its whole flight (velocity, decay, gravity, wobble, tilt) worked out up front as keyframes.

const COLORS = ['#26ccff', '#a25afd', '#ff5e7e', '#88ff5a', '#fcff42', '#ffa62d', '#ff36ff']
const SHAPES = ['circle', 'rect', 'rect', 'strip', 'strip']
const KEYFRAMES = 40
const POP = 0.08 // the first 8% of the flight: the piece pops in, overshooting a little

function flight({ angle, velocity, decay, gravity, drift, wobbleSpeed, wobble, size, ticks, tilts, rotation }) {
    const frames = []
    let x = 0, y = 0, tick = 0
    for (let i = 0; i <= KEYFRAMES; i++) {
        const t = i / KEYFRAMES
        for (const target = Math.round((i * ticks) / KEYFRAMES); tick < target; tick++) {
            x += Math.cos(angle) * velocity + drift
            y += Math.sin(angle) * velocity + gravity * 3
            velocity *= decay
            wobble += wobbleSpeed
        }
        const dx = i === 0 ? 0 : x + Math.cos(wobble) * 15 * size
        const scale = t < POP * 0.6 ? (t / (POP * 0.6)) * 1.15 : t < POP ? 1.15 - ((t - POP * 0.6) / (POP * 0.4)) * 0.15 : 1
        const opacity = t <= 0.5 ? 1 : t <= 0.8 ? 1 - ((t - 0.5) / 0.3) * 0.5 : 0.5 - ((t - 0.8) / 0.2) * 0.5
        frames.push({
            transform: `translate(${dx}px, ${y}px) scale(${scale}) rotateY(${tilts * 360 * t}deg) rotate(${rotation}deg)`,
            opacity,
        })
    }
    return frames
}

export function confetti(from, {
    particleCount = 60, startVelocity = 25, spread = 100, decay = 0.91, gravity = 1, drift = 0, duration = 2.5, size = 1,
} = {}) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const box = from.getBoundingClientRect()
    const burst = document.createElement('div')
    burst.className = 'confetti'
    burst.style.left = `${box.left + box.width / 2}px`
    burst.style.top = `${box.top + box.height / 2}px`
    document.body.append(burst)

    const spreadRad = (spread * Math.PI) / 180
    for (let i = 0; i < particleCount; i++) {
        const shape = SHAPES[Math.floor(Math.random() * SHAPES.length)]
        const px = 6 * size + Math.random() * 6 * size
        const piece = document.createElement('i')
        piece.style.width = `${shape === 'strip' ? px * 0.3 : shape === 'rect' ? px * 0.7 : px}px`
        piece.style.height = `${shape === 'strip' ? px * 2 : px}px`
        piece.style.borderRadius = shape === 'circle' ? '50%' : shape === 'strip' ? `${px * 0.12}px` : '2px'
        piece.style.background = COLORS[Math.floor(Math.random() * COLORS.length)]
        burst.append(piece)
        piece.animate(flight({
            angle: -Math.PI / 2 + (0.5 * spreadRad - Math.random() * spreadRad), // upward, within the spread
            velocity: startVelocity * 0.5 + Math.random() * startVelocity,
            decay, gravity, drift, size,
            wobbleSpeed: Math.min(0.11, Math.random() * 0.1 + 0.05),
            wobble: Math.random() * 10,
            ticks: Math.round(duration * 60),
            tilts: 2 + Math.random() * 4,
            rotation: Math.random() * 360,
        }), { duration: duration * 1000, easing: 'linear', fill: 'forwards' })
    }
    setTimeout(() => burst.remove(), (duration + 0.5) * 1000)
}
