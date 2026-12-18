import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { OutlineEffect } from 'three/examples/jsm/effects/OutlineEffect.js'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { buildJackCore } from '../three/buildJackCore'
import PulseHalo from './PulseHalo'
import './JackStage.css'

const FPS = 30
const MAX_DPR = 1.5

export default function JackStage({ busy }: { busy: boolean }) {
  const hostRef = useRef<HTMLDivElement>(null)
  const busyRef = useRef(busy)
  busyRef.current = busy

  useEffect(() => {
    const host = hostRef.current
    if (!host) return

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, MAX_DPR))
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.toneMapping = THREE.NeutralToneMapping
    host.appendChild(renderer.domElement)

    const effect = new OutlineEffect(renderer, { defaultThickness: 0.008, defaultColor: [0.05, 0.08, 0.11] })

    const scene = new THREE.Scene()
    const pmrem = new THREE.PMREMGenerator(renderer)
    const envTarget = pmrem.fromScene(new RoomEnvironment(), 0.04)
    pmrem.dispose()
    scene.environment = envTarget.texture
    scene.environmentIntensity = 0.55

    const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 50)
    camera.position.set(0, 0.4, 6.4)
    camera.lookAt(0, -0.05, 0)

    scene.add(new THREE.HemisphereLight('#f2fbfa', '#008c7e', 0.9))
    const key = new THREE.DirectionalLight('#ffffff', 2.2)
    key.position.set(-3.5, 4, 5)
    scene.add(key)
    const rim = new THREE.DirectionalLight('#7efce8', 2.0)
    rim.position.set(4, 2.5, -4)
    scene.add(rim)

    const { core, ringA, ringB, eye, dispose } = buildJackCore()
    const bob = new THREE.Group()
    const turn = new THREE.Group()
    turn.add(core)
    bob.add(turn)
    scene.add(bob)

    const resize = () => {
      const { clientWidth: w, clientHeight: h } = host
      renderer.setSize(w, h, false)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
    }
    const ro = new ResizeObserver(resize)
    ro.observe(host)
    resize()

    const pointer = { x: 0, y: 0 }
    const onPointer = (e: PointerEvent) => {
      pointer.x = (e.clientX / window.innerWidth) * 2 - 1
      pointer.y = (e.clientY / window.innerHeight) * 2 - 1
    }
    window.addEventListener('pointermove', onPointer)

    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const timer = new THREE.Timer()
    timer.connect(document)
    let acc = 0
    let raf = 0
    const frame = (now?: number) => {
      raf = requestAnimationFrame(frame)
      timer.update(now)
      acc += timer.getDelta()
      if (acc < 1 / FPS) return
      acc %= 1 / FPS
      const t = timer.getElapsed()
      const speed = busyRef.current ? 2.4 : 1.0
      const yawTarget = (still ? -0.25 : Math.sin(t * 0.45) * 0.55) + pointer.x * 0.45
      const pitchTarget = pointer.y * 0.2 + 0.05
      turn.rotation.y += (yawTarget - turn.rotation.y) * 0.08
      turn.rotation.x += (pitchTarget - turn.rotation.x) * 0.08
      if (!still) {
        ringA.rotation.z = t * 0.55 * speed
        ringB.rotation.z = -t * 0.42 * speed
        eye.rotation.y = t * 0.9 * speed
        bob.position.y = -0.08 + Math.sin(t * 1.2) * 0.06
      }
      effect.render(scene, camera)
    }
    frame()

    return () => {
      cancelAnimationFrame(raf)
      timer.dispose()
      window.removeEventListener('pointermove', onPointer)
      ro.disconnect()
      envTarget.dispose()
      dispose()
      renderer.dispose()
      renderer.domElement.remove()
    }
  }, [])

  return (
    <div ref={hostRef} className="stage" aria-hidden="true">
      <PulseHalo />
    </div>
  )
}
