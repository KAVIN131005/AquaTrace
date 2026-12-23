import { reactive } from 'vue'

export const API_BASE = import.meta.env.VITE_API_BASE || ''

export const store = reactive({
  activeCase: globalThis.OCEAN_CASES ? null : loadCurrentCase(),
  setCase(c) {
    this.activeCase = c
    try {
      if (c) localStorage.setItem('ot_case', JSON.stringify(c))
      else localStorage.removeItem('ot_case')
    } catch { /* session-only when storage is restricted */ }
  }
})

function loadCurrentCase() {
  try {
    const saved = JSON.parse(localStorage.getItem('ot_case') || 'null')
    if (!saved?.model || saved.release_status !== 'research_only') {
      localStorage.removeItem('ot_case')
      return null
    }
    return saved
  } catch {
    return null
  }
}
