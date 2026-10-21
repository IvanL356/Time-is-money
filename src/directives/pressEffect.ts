import type { App } from 'vue'

interface SpringState {
    value: number
    velocity: number
    target: number
    pointerId: number | null
    keyboard: boolean
}

const SPRING = { stiffness: 400, damping: 25, pressedScale: 0.98 }
const springs = new Map<HTMLElement, SpringState>()
let rafId = 0
let prevTime = 0

const reducedMotion =
    typeof window !== 'undefined' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null

function render(el: HTMLElement, s: SpringState): void {
    el.style.setProperty('--press-scale', s.value.toFixed(5))
}

function animate(time: number): void {
    const elapsed = Math.min(Math.max((time - prevTime) / 1000, 0), 0.032)
    prevTime = time
    let moving = false

    for (const [el, state] of springs) {
        if (!el.isConnected) {
            springs.delete(el)
            continue
        }

        const steps = Math.max(1, Math.ceil(elapsed / 0.008))
        for (let i = 0; i < steps; i++) {
            state.velocity +=
                (((state.target - state.value) * SPRING.stiffness -
                    state.velocity * SPRING.damping) *
                    elapsed) /
                steps
            state.value += (state.velocity * elapsed) / steps
        }

        if (Math.abs(state.value - state.target) < 0.0001 && Math.abs(state.velocity) < 0.001) {
            state.value = state.target
            state.velocity = 0
            render(el, state)
            if (state.target === 1) {
                el.classList.remove('press-feedback')
                el.style.removeProperty('--press-scale')
                springs.delete(el)
            }
        } else {
            render(el, state)
            moving = true
        }
    }

    rafId = moving ? requestAnimationFrame(animate) : 0
}

function setPressed(el: HTMLElement | null, down: boolean): SpringState | null {
    if (reducedMotion?.matches || !el) return null
    if (el instanceof HTMLButtonElement && el.disabled) return null

    let state = springs.get(el)
    if (!state) {
        state = { value: 1, velocity: 0, target: 1, pointerId: null, keyboard: false }
        springs.set(el, state)
    }

    state.target = down ? SPRING.pressedScale : 1
    if (down && state.value === 1 && state.velocity === 0) state.value = 0.996

    el.classList.add('press-feedback')
    render(el, state)

    if (!rafId) {
        prevTime = performance.now()
        rafId = requestAnimationFrame(animate)
    }
    return state
}

function findControl(target: EventTarget | null): HTMLElement | null {
    if (!(target instanceof Element)) return null
    const el = target.closest('button, a.btn, .btn') as HTMLElement | null
    if (!el) return null
    if (el.hasAttribute('data-press-off')) return null
    return el
}

function installGlobalHandlers(): void {
    if (typeof document === 'undefined') return

    document.addEventListener(
        'pointerdown',
        (e) => {
            if (e.button !== 0) return
            const el = findControl(e.target)
            const state = setPressed(el, true)
            if (state) state.pointerId = (e as PointerEvent).pointerId
        },
        { passive: true },
    )

    const release = (e: PointerEvent) => {
        for (const [el, state] of springs) {
            if (state.pointerId === e.pointerId) {
                state.pointerId = null
                if (!state.keyboard) setPressed(el, false)
            }
        }
    }
    document.addEventListener('pointerup', release, { passive: true })
    document.addEventListener('pointercancel', release, { passive: true })

    document.addEventListener('keydown', (e) => {
        if (e.key !== ' ' && e.key !== 'Enter') return
        const el = findControl(e.target)
        const state = setPressed(el, true)
        if (state) state.keyboard = true
    })

    document.addEventListener('keyup', (e) => {
        if (e.key !== ' ' && e.key !== 'Enter') return
        for (const [el, state] of springs) {
            if (state.keyboard) {
                state.keyboard = false
                if (state.pointerId === null) setPressed(el, false)
            }
        }
    })

    const resetAll = (): void => {
        cancelAnimationFrame(rafId)
        rafId = 0
        for (const el of springs.keys()) {
            el.classList.remove('press-feedback')
            el.style.removeProperty('--press-scale')
        }
        springs.clear()
    }
    window.addEventListener('blur', resetAll)
    reducedMotion?.addEventListener('change', resetAll)
}

let installed = false

export const PressEffectPlugin = {
    install(_app: App): void {
        if (installed) return
        installed = true
        installGlobalHandlers()
    },
}