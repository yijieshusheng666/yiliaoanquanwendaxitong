<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import type * as Three from 'three'

const host = ref<HTMLDivElement>()

let renderer: Three.WebGLRenderer | null = null
let scene: Three.Scene | null = null
let camera: Three.PerspectiveCamera | null = null
let group: Three.Group | null = null
let points: Three.Points | null = null
let orb: Three.Mesh | null = null
let ring: Three.Mesh | null = null
let frameId = 0
let resizeObserver: ResizeObserver | null = null
let disposed = false
let reduceMotion = false
let targetX = 0
let targetY = 0
let pointerX = 0
let pointerY = 0

function onPointerMove(event: PointerEvent) {
  targetX = (event.clientX / Math.max(window.innerWidth, 1) - 0.5) * 0.5
  targetY = (event.clientY / Math.max(window.innerHeight, 1) - 0.5) * 0.35
}

function resize() {
  const el = host.value
  if (!el || !renderer || !camera) return
  const w = Math.max(el.clientWidth, 1)
  const h = Math.max(el.clientHeight, 1)
  renderer.setSize(w, h, false)
  camera.aspect = w / h
  camera.updateProjectionMatrix()
  if (reduceMotion) renderer.render(scene!, camera)
}

function animate() {
  if (disposed || !renderer || !scene || !camera) return
  pointerX += (targetX - pointerX) * 0.035
  pointerY += (targetY - pointerY) * 0.035
  if (group) {
    group.position.x = pointerX * 0.32
    group.position.y = -pointerY * 0.22
  }
  if (points) {
    points.rotation.y += 0.00035
    points.rotation.x += 0.00012
  }
  if (orb) {
    orb.rotation.x += 0.0011
    orb.rotation.y += 0.0016
  }
  if (ring) {
    ring.rotation.z += 0.00045
  }
  renderer.render(scene, camera)
  frameId = requestAnimationFrame(animate)
}

onMounted(async () => {
  const el = host.value
  if (!el) return
  const THREE = await import('three')
  try {
    renderer = new THREE.WebGLRenderer({
      alpha: true,
      antialias: true,
      powerPreference: 'low-power',
    })
  } catch {
    renderer = null
    return
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5))
  renderer.domElement.setAttribute('aria-hidden', 'true')
  el.appendChild(renderer.domElement)

  scene = new THREE.Scene()
  camera = new THREE.PerspectiveCamera(42, 1, 0.1, 30)
  camera.position.set(0, 0, 7)

  group = new THREE.Group()
  scene.add(group)

  const count = 120
  const positions = new Float32Array(count * 3)
  for (let i = 0; i < count; i += 1) {
    positions[i * 3] = (Math.random() - 0.5) * 12
    positions[i * 3 + 1] = (Math.random() - 0.5) * 7
    positions[i * 3 + 2] = (Math.random() - 0.5) * 5 - 1.5
  }
  const particleGeometry = new THREE.BufferGeometry()
  particleGeometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  const particleMaterial = new THREE.PointsMaterial({
    color: 0x5b4be8,
    size: 0.026,
    transparent: true,
    opacity: 0.22,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  })
  points = new THREE.Points(particleGeometry, particleMaterial)
  group.add(points)

  const orbGeometry = new THREE.IcosahedronGeometry(1.0, 2)
  const orbMaterial = new THREE.MeshBasicMaterial({
    color: 0x5b4be8,
    wireframe: true,
    transparent: true,
    opacity: 0.05,
    depthWrite: false,
  })
  orb = new THREE.Mesh(orbGeometry, orbMaterial)
  orb.position.set(5.9, -2.9, -6.2)
  group.add(orb)

  const ringGeometry = new THREE.TorusGeometry(1.5, 0.006, 8, 96)
  const ringMaterial = new THREE.MeshBasicMaterial({
    color: 0x5b4be8,
    transparent: true,
    opacity: 0.045,
    depthWrite: false,
  })
  ring = new THREE.Mesh(ringGeometry, ringMaterial)
  ring.position.copy(orb.position)
  ring.rotation.set(1.15, 0.35, 0.2)
  group.add(ring)

  reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  resize()
  resizeObserver = new ResizeObserver(resize)
  resizeObserver.observe(el)
  window.addEventListener('pointermove', onPointerMove, { passive: true })

  if (reduceMotion) {
    renderer.render(scene, camera)
  } else {
    frameId = requestAnimationFrame(animate)
  }
})

onBeforeUnmount(() => {
  disposed = true
  cancelAnimationFrame(frameId)
  resizeObserver?.disconnect()
  window.removeEventListener('pointermove', onPointerMove)
  if (scene) {
    scene.traverse((obj) => {
      const mesh = obj as Three.Mesh
      mesh.geometry?.dispose?.()
      const material = mesh.material as Three.Material | Three.Material[] | undefined
      if (Array.isArray(material)) material.forEach((m) => m.dispose())
      else material?.dispose?.()
    })
  }
  renderer?.dispose()
  renderer?.domElement.remove()
})
</script>

<template>
  <div ref="host" class="ambient-scene" aria-hidden="true"></div>
</template>

<style scoped>
.ambient-scene {
  position: fixed;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
}

.ambient-scene :deep(canvas) {
  display: block;
  width: 100% !important;
  height: 100% !important;
  opacity: 0.9;
}
</style>
