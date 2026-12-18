import * as THREE from 'three'

/**
 * Jack's 3D core: a glossy obsidian-slate geometric visor orb surrounded by two
 * tilted orbital rings and a glowing electric-teal inner core.
 */
export function buildJackCore(): {
  core: THREE.Group
  ringA: THREE.Mesh
  ringB: THREE.Mesh
  eye: THREE.Mesh
  dispose: () => void
} {
  const shellMat = new THREE.MeshPhysicalMaterial({
    color: '#1b2430',
    roughness: 0.25,
    metalness: 0.2,
    clearcoat: 1,
    clearcoatRoughness: 0.08,
  })
  const tealMat = new THREE.MeshPhysicalMaterial({
    color: '#00b4a0',
    emissive: '#006b5e',
    emissiveIntensity: 0.55,
    roughness: 0.2,
    clearcoat: 0.9,
  })
  const ringMat = new THREE.MeshStandardMaterial({
    color: '#0e141b',
    roughness: 0.4,
    metalness: 0.5,
  })
  const signalMat = new THREE.MeshStandardMaterial({
    color: '#f5b700',
    emissive: '#c48a00',
    emissiveIntensity: 0.45,
    roughness: 0.3,
  })

  const bodyG = new THREE.IcosahedronGeometry(0.86, 1)
  const visorG = new THREE.TorusGeometry(0.62, 0.085, 16, 48)
  const eyeG = new THREE.OctahedronGeometry(0.28, 0)
  const ringAG = new THREE.TorusGeometry(1.25, 0.045, 12, 64)
  const ringBG = new THREE.TorusGeometry(1.48, 0.032, 12, 64)

  const body = new THREE.Mesh(bodyG, shellMat)
  const visor = new THREE.Mesh(visorG, tealMat)
  visor.position.z = 0.56

  const eye = new THREE.Mesh(eyeG, signalMat)
  eye.position.z = 0.72

  const ringA = new THREE.Mesh(ringAG, ringMat)
  ringA.rotation.x = 1.15
  ringA.rotation.y = 0.35

  const ringB = new THREE.Mesh(ringBG, tealMat)
  ringB.rotation.x = -0.95
  ringB.rotation.y = -0.55

  const core = new THREE.Group()
  core.add(body, visor, eye, ringA, ringB)

  return {
    core,
    ringA,
    ringB,
    eye,
    dispose() {
      ;[bodyG, visorG, eyeG, ringAG, ringBG].forEach((g) => g.dispose())
      ;[shellMat, tealMat, ringMat, signalMat].forEach((m) => m.dispose())
    },
  }
}
