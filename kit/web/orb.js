// The orb: a glowing WebGL shader orb that reacts to the voice. Its size, brightness, surface and
// spin follow the audio level, it's tinted with the current emotion's color, and its motion shows
// the mode: idle (slow), listening, thinking (fast), speaking.
//
//   const orb = new Orb(canvas, () => voiceLevel())   // the level is 0..1, read every frame
//   orb.color = '#ffcc00'; orb.mode = 'speaking'; orb.dim = true
//
// The shader is "Gradient Orb" by UI Capsule (MIT, https://21st.dev/community/components/uicapsule/gradient-orb),
// ported from React + three.js to plain WebGL, with the voice level, tint and fade added.

const VERTEX = `
attribute vec2 position;
varying vec2 vUv;
void main() {
    vUv = position * 0.5 + 0.5;
    gl_Position = vec4(position, 0.0, 1.0);
}`

const FRAGMENT = `
precision highp float;
uniform float iTime;      // animation time: runs faster when thinking or loud
uniform vec2 iResolution;
uniform float rot;        // spin, in radians
uniform float level;      // the voice, smoothed, 0..1
uniform vec3 tint;        // the emotion's color
uniform float fade;       // 1, or less when dimmed
varying vec2 vUv;

vec3 hash33(vec3 p3) {
    p3 = fract(p3 * vec3(0.1031, 0.11369, 0.13787));
    p3 += dot(p3, p3.yxz + 19.19);
    return -1.0 + 2.0 * fract(vec3(p3.x + p3.y, p3.x + p3.z, p3.y + p3.z) * p3.zyx);
}

float snoise3(vec3 p) {
    const float K1 = 0.333333333;
    const float K2 = 0.166666667;
    vec3 i = floor(p + (p.x + p.y + p.z) * K1);
    vec3 d0 = p - (i - (i.x + i.y + i.z) * K2);
    vec3 e = step(vec3(0.0), d0 - d0.yzx);
    vec3 i1 = e * (1.0 - e.zxy);
    vec3 i2 = 1.0 - e.zxy * (1.0 - e);
    vec3 d1 = d0 - (i1 - K2);
    vec3 d2 = d0 - (i2 - K1);
    vec3 d3 = d0 - 0.5;
    vec4 h = max(0.6 - vec4(dot(d0, d0), dot(d1, d1), dot(d2, d2), dot(d3, d3)), 0.0);
    vec4 n = h * h * h * h * vec4(dot(d0, hash33(i)), dot(d1, hash33(i + i1)),
                                  dot(d2, hash33(i + i2)), dot(d3, hash33(i + 1.0)));
    return dot(vec4(31.316), n);
}

vec4 extractAlpha(vec3 c) {
    float a = max(max(c.r, c.g), c.b);
    return vec4(c / (a + 1e-5), a);
}

float light1(float intensity, float attenuation, float dist) { return intensity / (1.0 + dist * attenuation); }
float light2(float intensity, float attenuation, float dist) { return intensity / (1.0 + dist * dist * attenuation); }

const float innerRadius = 0.1;
const float noiseScale = 0.65;

vec4 draw(vec2 uv) {
    // The original blue, purple and orange, pulled toward the emotion's color.
    vec3 color0 = mix(vec3(0.239, 0.353, 1.0), tint, 0.55);
    vec3 color1 = mix(vec3(0.616, 0.0, 1.0), tint, 0.45);
    vec3 color2 = mix(vec3(1.0, 0.373, 0.122), tint, 0.6);
    vec3 color3 = vec3(0.0);

    float len = length(uv);
    float invLen = len > 0.0 ? 1.0 / len : 0.0;

    // Breathing, plus the voice pushing the glow outward.
    float pulse = sin(iTime * 1.5) * 0.02 + level * 0.12;
    float n0 = snoise3(vec3(uv * noiseScale, iTime * 0.5)) * 0.5 + 0.5;
    // A louder voice makes the surface wobble more.
    float r0 = mix(mix(innerRadius + pulse, 1.0, 0.4), mix(innerRadius + pulse, 1.0, 0.6 + level * 0.15), n0);

    float d0 = distance(uv, (r0 * invLen) * uv);
    float v0 = light1(1.0, 10.0, d0);
    v0 *= smoothstep(r0 * 1.05, r0, len);
    float cl = cos(atan(uv.y, uv.x) + iTime * 2.0) * 0.5 + 0.5;

    float a = iTime * -1.0;
    vec2 pos = vec2(cos(a), sin(a)) * r0;
    float d = distance(uv, pos);
    float v1 = light2(1.5 + level * 1.5, 5.0, d);  // the orbiting highlight flares with the voice
    v1 *= light1(1.0, 50.0, d0);

    float v2 = smoothstep(1.0, mix(innerRadius, 1.0, n0 * 0.5), len);
    float v3 = smoothstep(innerRadius, mix(innerRadius, 1.0, 0.5), len);

    vec3 col = mix(color1, color2, cl);
    col = mix(col, color0, n0);
    col = mix(color3, col, v0);
    col = (col + v1) * v2 * v3;
    col = clamp(col * (0.85 + level * 0.35), 0.0, 1.0);
    return extractAlpha(col);
}

void main() {
    vec2 center = iResolution * 0.5;
    float size = min(iResolution.x, iResolution.y);
    // 1.15 leaves room to grow: at full voice the glow just reaches the canvas edge.
    vec2 uv = (vUv * iResolution - center) / size * 2.0 * 1.15 / (1.0 + level * 0.15);
    float s = sin(rot), c = cos(rot);
    uv = vec2(c * uv.x - s * uv.y, s * uv.x + c * uv.y);
    vec4 col = draw(uv);
    col.a *= fade;
    gl_FragColor = vec4(col.rgb * col.a, col.a);
}`

// How fast the orb's time runs in each mode (speaking also speeds up with the voice).
const SPEED = { idle: 0.7, listening: 1, thinking: 2.4, speaking: 1 }
const ATTACK = 0.05, RELEASE = 0.25 // seconds: the orb jumps up with a syllable and settles slowly

const hexToRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)

export class Orb {
    constructor(canvas, getLevel = () => 0) {
        this.canvas = canvas
        this.getLevel = getLevel
        this.mode = 'idle'
        this.dim = false // true: step back (the other agent is talking)
        this.rgb = hexToRgb('#8f9ac2')
        this.target = this.rgb
        this.level = 0
        this.fade = 1
        this.time = Math.random() * 100 // so two orbs on one page don't move in step
        this.rot = 0
        this.last = 0
        this.calm = matchMedia('(prefers-reduced-motion: reduce)').matches
        this.gl = canvas.getContext('webgl', { premultipliedAlpha: true, alpha: true, antialias: true })
        if (!this.gl) return console.warn('No WebGL in this browser: the orb stays hidden.')
        this.setup()
        requestAnimationFrame(this.frame)
    }

    set color(hex) { this.target = hexToRgb(hex) }

    // A picture of the orb as it's drawn next, `size` pixels square, as a PNG data URL (for a tab icon).
    // It's read right after the draw: WebGL clears the canvas once the frame is shown.
    snapshot(size = 64) { return new Promise((resolve) => { this.wanted = { size, resolve } }) }

    setup() {
        const { gl } = this
        const shader = (type, source) => {
            const s = gl.createShader(type)
            gl.shaderSource(s, source)
            gl.compileShader(s)
            if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s))
            return s
        }
        const program = gl.createProgram()
        gl.attachShader(program, shader(gl.VERTEX_SHADER, VERTEX))
        gl.attachShader(program, shader(gl.FRAGMENT_SHADER, FRAGMENT))
        gl.linkProgram(program)
        if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program))
        gl.useProgram(program)
        // One triangle that covers the whole canvas.
        gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)
        const position = gl.getAttribLocation(program, 'position')
        gl.enableVertexAttribArray(position)
        gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0)
        this.u = Object.fromEntries(['iTime', 'iResolution', 'rot', 'level', 'tint', 'fade']
            .map((name) => [name, gl.getUniformLocation(program, name)]))
        gl.clearColor(0, 0, 0, 0)
    }

    frame = (now) => {
        requestAnimationFrame(this.frame)
        const { canvas, gl, u } = this
        if (gl.isContextLost()) return
        const dpr = Math.min(devicePixelRatio || 1, 2)
        const w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr)
        if (!w || !h) return
        if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h }

        const dt = Math.min(0.1, this.last ? (now - this.last) / 1000 : 0)
        this.last = now
        const heard = Math.max(0, Math.min(1, this.getLevel()))
        this.level += (heard - this.level) * (1 - Math.exp(-dt / (heard > this.level ? ATTACK : RELEASE)))
        this.fade += ((this.dim ? 0.45 : 1) - this.fade) * (1 - Math.exp(-dt / 0.2))
        this.rgb = this.rgb.map((v, i) => v + (this.target[i] - v) * (1 - Math.exp(-dt / 0.25)))
        if (!this.calm) {
            const speed = (SPEED[this.mode] ?? 1) + this.level * 1.5
            this.time += dt * speed
            this.rot += dt * 0.3 * speed
        }

        gl.viewport(0, 0, w, h)
        gl.clear(gl.COLOR_BUFFER_BIT)
        gl.uniform1f(u.iTime, this.time)
        gl.uniform2f(u.iResolution, w, h)
        gl.uniform1f(u.rot, this.rot)
        gl.uniform1f(u.level, this.calm ? 0 : this.level)
        gl.uniform3fv(u.tint, this.rgb)
        gl.uniform1f(u.fade, this.fade)
        gl.drawArrays(gl.TRIANGLES, 0, 3)
        if (this.wanted) {
            const { size, resolve } = this.wanted
            this.wanted = null
            const small = Object.assign(document.createElement('canvas'), { width: size, height: size })
            small.getContext('2d').drawImage(canvas, 0, 0, size, size)
            resolve(small.toDataURL('image/png'))
        }
    }
}
