// Encode the inward-facing normal of the capsule rim in the red and green channels.
function updateLens(button, image) {
    const canvas = document.createElement('canvas')
    const width = canvas.width = button.offsetWidth * 2
    const height = canvas.height = button.offsetHeight * 2
    const ctx = canvas.getContext('2d')
    if (!ctx || !width || !height) return
    const pixels = ctx.createImageData(width, height)
    const radius = height / 2
    for (let y = 0; y < height; y++) {
        for (let x = 0; x < width; x++) {
            const nx = x - Math.max(radius, Math.min(width - radius, x))
            const ny = y - radius
            const distance = Math.hypot(nx, ny)
            const depth = radius - distance
            const curve = depth < 0 ? 0 : Math.max(0, 1 - depth / (radius * .4)) ** 2.3
            const strength = 124 * curve / (distance || 1)
            pixels.data.set([128 - nx * strength, 128 - ny * strength, 128, 255], (y * width + x) * 4)
        }
    }
    ctx.putImageData(pixels, 0, 0)
    image.setAttribute('href', canvas.toDataURL())
    button.classList.add('has-lens')
}

export function attachGlassDrag(button, image, { growOnPress = true } = {}) {
    new ResizeObserver(() => updateLens(button, image)).observe(button)
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)')
    const rubber = (distance, limit, resistance) =>
        Math.sign(distance) * limit * (1 - Math.exp(-Math.abs(distance) / resistance))
    // Spring axes are translation in pixels followed by horizontal and vertical scale.
    const position = [0, 0, 1, 1]
    const velocity = [0, 0, 0, 0]
    let target = [...position]
    let origin = null
    let dragged = false
    let frame = 0
    let previous = 0

    function step(now) {
        const dt = Math.min(.032, (now - previous) / 1000)
        previous = now
        let moving = false
        for (let i = 0; i < position.length; i++) {
            const error = target[i] - position[i]
            velocity[i] += (error * (origin ? 420 : 260) - velocity[i] * (origin ? 28 : 16.5)) * dt
            position[i] += velocity[i] * dt
            if (Math.abs(error) + Math.abs(velocity[i]) > .001) moving = true
        }
        if (!moving || reducedMotion.matches) {
            position.splice(0, 4, ...target)
            velocity.fill(0)
            moving = false
        }
        const [x, y, sx, sy] = position
        button.style.transform = `translate(${x}px, ${y}px) scale(${sx}, ${sy})`
        frame = moving ? requestAnimationFrame(step) : 0
    }

    function aim(x, y, sx, sy) {
        target = [x, y, sx, sy]
        if (!frame) {
            previous = performance.now()
            frame = requestAnimationFrame(step)
        }
    }

    button.addEventListener('pointerdown', e => {
        if (!e.isPrimary || e.button !== 0) return
        origin = { x: e.clientX, y: e.clientY, id: e.pointerId }
        dragged = false
        // Keep a segmented control's click on the segment where the press began.
        const captureTarget = e.target.closest('button') || button
        captureTarget.setPointerCapture(e.pointerId)
        if (growOnPress) aim(0, 0, 1.07, 1.07)
    })
    button.addEventListener('pointermove', e => {
        if (!e.isPrimary) return
        const rect = button.getBoundingClientRect()
        button.style.setProperty('--spot-x', `${100 * (e.clientX - rect.left) / rect.width}%`)
        button.style.setProperty('--spot-y', `${100 * (e.clientY - rect.top) / rect.height}%`)
        if (origin?.id !== e.pointerId) return
        const dx = e.clientX - origin.x
        const dy = e.clientY - origin.y
        dragged ||= Math.hypot(dx, dy) > 5
        if (!growOnPress && !dragged) return
        const pullX = rubber(Math.max(0, Math.abs(dx) - 5), .22, 46)
        const pullY = rubber(Math.max(0, Math.abs(dy) - 5), .28, 46)
        aim(rubber(dx, 16, 34), rubber(dy, 16, 34),
            1.07 * Math.exp(pullX - .82 * pullY), 1.07 * Math.exp(pullY - .88 * pullX))
    })
    function release(e) {
        if (origin?.id !== e.pointerId) return
        origin = null
        aim(0, 0, 1, 1)
    }
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
        button.addEventListener(type, release)
    }
    button.addEventListener('click', e => {
        if (dragged && e.detail > 0) e.stopImmediatePropagation()
        dragged = false
    }, true)
}
