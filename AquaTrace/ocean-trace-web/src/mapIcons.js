/**
 * Custom crisp vector icons rendered to Canvas ImageData for MapLibre GL symbol layers.
 * Replaces ALL plain circle dots with meaningful maritime, satellite & spill iconography.
 */

function mkCanvas(size = 64) {
  const c = document.createElement('canvas')
  c.width = size
  c.height = size
  return { c, ctx: c.getContext('2d'), size }
}

function drawVesselHull(ctx, fill, stroke, cabin = '#082f49', beacon = '#fef08a') {
  ctx.beginPath()
  ctx.moveTo(0, -24)
  ctx.quadraticCurveTo(11, -10, 10, 9)
  ctx.lineTo(8, 22)
  ctx.lineTo(-8, 22)
  ctx.lineTo(-10, 9)
  ctx.quadraticCurveTo(-11, -10, 0, -24)
  ctx.closePath()
  ctx.fillStyle = fill
  ctx.fill()
  ctx.lineWidth = 2.4
  ctx.strokeStyle = stroke
  ctx.stroke()

  ctx.shadowBlur = 0
  ctx.fillStyle = cabin
  ctx.fillRect(-5, 6, 10, 8)
  ctx.fillStyle = beacon
  ctx.fillRect(-2, -6, 4, 4)
}

function drawDroplet(ctx, fill, stroke, glow, innerDot = null) {
  ctx.shadowColor = glow
  ctx.shadowBlur = 10
  ctx.beginPath()
  ctx.moveTo(0, -23)
  ctx.bezierCurveTo(10, -8, 17, 2, 17, 10)
  ctx.arc(0, 10, 17, 0, Math.PI, false)
  ctx.bezierCurveTo(-17, 2, -10, -8, 0, -23)
  ctx.closePath()
  ctx.fillStyle = fill
  ctx.fill()
  ctx.lineWidth = 2.5
  ctx.strokeStyle = stroke
  ctx.stroke()

  ctx.shadowBlur = 0
  // Gloss highlight
  ctx.beginPath()
  ctx.ellipse(-6, 7, 3.2, 6.2, -0.3, 0, Math.PI * 2)
  ctx.fillStyle = 'rgba(255,255,255,0.45)'
  ctx.fill()

  if (innerDot) {
    ctx.beginPath()
    ctx.arc(0, 10, 4.5, 0, Math.PI * 2)
    ctx.fillStyle = innerDot
    ctx.fill()
  }
}

export function registerMapIcons(map) {
  const icons = {
    'ship-hull': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.shadowColor = '#22d3ee'
      ctx.shadowBlur = 9
      drawVesselHull(ctx, '#06b6d4', '#ecfeff', '#083344', '#fef08a')
      return ctx.getImageData(0, 0, size, size)
    },

    'ship-matched': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.beginPath()
      ctx.arc(0, 0, 27, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(16,185,129,0.22)'
      ctx.fill()
      ctx.lineWidth = 2.2
      ctx.strokeStyle = '#10b981'
      ctx.stroke()
      ctx.scale(0.76, 0.76)
      drawVesselHull(ctx, '#2dd4bf', '#ecfeff', '#042f2e', '#fef08a')
      return ctx.getImageData(0, 0, size, size)
    },

    'ship-dark': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.beginPath()
      ctx.setLineDash([5, 4])
      ctx.arc(0, 0, 27, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(244,63,94,0.24)'
      ctx.fill()
      ctx.lineWidth = 2.6
      ctx.strokeStyle = '#fb7185'
      ctx.stroke()
      ctx.setLineDash([])
      ctx.scale(0.76, 0.76)
      drawVesselHull(ctx, '#f43f5e', '#fff1f2', '#4c0519', '#fde047')
      return ctx.getImageData(0, 0, size, size)
    },

    'ship-gfw': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.shadowColor = '#a78bfa'
      ctx.shadowBlur = 8
      ctx.beginPath()
      ctx.arc(0, 0, 24, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(124,58,237,0.22)'
      ctx.fill()
      ctx.lineWidth = 2
      ctx.strokeStyle = '#a78bfa'
      ctx.stroke()
      ctx.scale(0.72, 0.72)
      drawVesselHull(ctx, '#8b5cf6', '#f5f3ff', '#2e1065', '#ddd6fe')
      return ctx.getImageData(0, 0, size, size)
    },

    'ship-suspect': () => {
      const { c, ctx, size } = mkCanvas(72)
      ctx.translate(size / 2, size / 2)
      ctx.shadowColor = '#ef4444'
      ctx.shadowBlur = 12
      ctx.beginPath()
      ctx.arc(0, 0, 30, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(239,68,68,0.25)'
      ctx.fill()
      ctx.lineWidth = 3
      ctx.strokeStyle = '#ff4d4f'
      ctx.stroke()
      ctx.shadowBlur = 0
      // Crosshair ticks
      ctx.strokeStyle = '#fecaca'
      ctx.lineWidth = 2
      for (const [x1, y1, x2, y2] of [[0, -34, 0, -24], [0, 24, 0, 34], [-34, 0, -24, 0], [24, 0, 34, 0]]) {
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke()
      }
      ctx.scale(0.75, 0.75)
      drawVesselHull(ctx, '#ef4444', '#ffffff', '#450a0a', '#fef08a')
      return ctx.getImageData(0, 0, size, size)
    },

    'oil-drop': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      drawDroplet(ctx, '#facc15', '#713f12', '#facc15')
      return ctx.getImageData(0, 0, size, size)
    },

    'oil-drop-saved': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      drawDroplet(ctx, '#22d3ee', '#083344', '#22d3ee', '#f8fafc')
      return ctx.getImageData(0, 0, size, size)
    },

    'anim-droplet': () => {
      const { c, ctx, size } = mkCanvas(72)
      ctx.translate(size / 2, size / 2)
      ctx.beginPath()
      ctx.arc(0, 0, 30, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(250,204,21,0.28)'
      ctx.fill()
      ctx.lineWidth = 2.6
      ctx.strokeStyle = '#ffffff'
      ctx.stroke()
      ctx.scale(0.78, 0.78)
      drawDroplet(ctx, '#facc15', '#0f172a', '#fde047', '#ef4444')
      return ctx.getImageData(0, 0, size, size)
    },

    'origin-pin': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.shadowColor = '#38bdf8'
      ctx.shadowBlur = 10
      ctx.beginPath()
      ctx.arc(0, 0, 21, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(56,189,248,0.24)'
      ctx.fill()
      ctx.lineWidth = 3
      ctx.strokeStyle = '#38bdf8'
      ctx.stroke()
      ctx.shadowBlur = 0
      ctx.beginPath()
      ctx.arc(0, 0, 9, 0, Math.PI * 2)
      ctx.fillStyle = '#e0f2fe'
      ctx.fill()
      ctx.strokeStyle = '#0369a1'
      ctx.lineWidth = 2
      ctx.stroke()
      ctx.strokeStyle = '#7dd3fc'
      ctx.lineWidth = 2.4
      for (const [x1, y1, x2, y2] of [[0, -28, 0, -14], [0, 14, 0, 28], [-28, 0, -14, 0], [14, 0, 28, 0]]) {
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke()
      }
      return ctx.getImageData(0, 0, size, size)
    },

    'forecast-flag': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.shadowColor = '#fb7185'
      ctx.shadowBlur = 9
      ctx.beginPath()
      ctx.arc(0, 0, 19, 0, Math.PI * 2)
      ctx.fillStyle = '#0b1620'
      ctx.fill()
      ctx.lineWidth = 3
      ctx.strokeStyle = '#fb7185'
      ctx.stroke()
      ctx.shadowBlur = 0
      // Flag pole & pennant inside badge
      ctx.strokeStyle = '#fff1f2'
      ctx.lineWidth = 2.5
      ctx.beginPath(); ctx.moveTo(-6, 11); ctx.lineTo(-6, -11); ctx.stroke()
      ctx.beginPath(); ctx.moveTo(-5, -10); ctx.lineTo(10, -4); ctx.lineTo(-5, 2); ctx.closePath()
      ctx.fillStyle = '#fb7185'
      ctx.fill()
      return ctx.getImageData(0, 0, size, size)
    },

    'impact-shield': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.shadowColor = '#10b981'
      ctx.shadowBlur = 8
      ctx.beginPath()
      ctx.moveTo(0, -23)
      ctx.lineTo(18, -14)
      ctx.lineTo(16, 4)
      ctx.quadraticCurveTo(10, 18, 0, 24)
      ctx.quadraticCurveTo(-10, 18, -16, 4)
      ctx.lineTo(-18, -14)
      ctx.closePath()
      ctx.fillStyle = '#059669'
      ctx.fill()
      ctx.lineWidth = 2.5
      ctx.strokeStyle = '#d1fae5'
      ctx.stroke()
      ctx.shadowBlur = 0
      ctx.strokeStyle = '#ffffff'
      ctx.lineWidth = 3
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'
      ctx.beginPath()
      ctx.moveTo(-7, 1); ctx.lineTo(-2, 6); ctx.lineTo(8, -6)
      ctx.stroke()
      return ctx.getImageData(0, 0, size, size)
    },

    'impact-shield-risk': () => {
      const { c, ctx, size } = mkCanvas(64)
      ctx.translate(size / 2, size / 2)
      ctx.shadowColor = '#f43f5e'
      ctx.shadowBlur = 10
      ctx.beginPath()
      ctx.moveTo(0, -23)
      ctx.lineTo(22, 18)
      ctx.lineTo(-22, 18)
      ctx.closePath()
      ctx.fillStyle = '#e11d48'
      ctx.fill()
      ctx.lineWidth = 2.5
      ctx.strokeStyle = '#fff1f2'
      ctx.stroke()
      ctx.shadowBlur = 0
      ctx.fillStyle = '#fef08a'
      ctx.fillRect(-2.5, -8, 5, 13)
      ctx.beginPath()
      ctx.arc(0, 11, 3, 0, Math.PI * 2)
      ctx.fill()
      return ctx.getImageData(0, 0, size, size)
    },

    'vertex-pin': () => {
      const { c, ctx, size } = mkCanvas(40)
      ctx.translate(size / 2, size / 2)
      ctx.rotate(Math.PI / 4)
      ctx.fillStyle = '#2dd4bf'
      ctx.fillRect(-9, -9, 18, 18)
      ctx.lineWidth = 3
      ctx.strokeStyle = '#ffffff'
      ctx.strokeRect(-9, -9, 18, 18)
      return ctx.getImageData(0, 0, size, size)
    },
  }

  for (const [name, render] of Object.entries(icons)) {
    if (!map.hasImage(name)) {
      map.addImage(name, render())
    }
  }
}
