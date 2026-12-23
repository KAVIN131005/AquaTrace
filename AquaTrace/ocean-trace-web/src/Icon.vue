<script setup>
defineProps({name:String})
const paths={
  grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  chat:'M3 4h18v13H9l-6 4zM8 9h8M8 13h4',
  users:'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21a7 7 0 0 1 14 0M16 4a4 4 0 0 1 0 8M18 15q4 1 4 6',
  folder:'M3 6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18',
  bell:'M5 11a7 7 0 1 1 14 0v4l2 3H3l2-3zM10 21h4',
  history:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l4 2',
  gulf:'M12 2v4m0 12v4M2 12h4m12 0h4M12 4a8 8 0 1 0 8 8M12 12l7-7M12 8a4 4 0 1 0 4 4',
  lab:'M8 3H4a1 1 0 0 0-1 1v4m13-5h4a1 1 0 0 1 1 1v4M3 16v4a1 1 0 0 0 1 1h4m8 0h4a1 1 0 0 0 1-1v-4M3 12h18M8 16h8M8 8h8',
  layers:'m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  file:'M14 2H5v20h14V7zM14 2v6h5M9 12h6m-6 4h6',
  book:'M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1v14',
  bin:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  run:'m7 4 12 8-12 8z',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  print:'M6 9V3h12v6M6 17H3V9h18v8h-3M6 14h12v7H6z',
  upload:'M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5'
}
</script>
<template>
  <svg v-if="name==='brand'" class="ot-symbol" viewBox="0 0 40 40" fill="none" aria-hidden="true">
    <rect width="40" height="40" rx="12" fill="#68e3d2"/>
    <path d="M9 21c9 0 13-14 22-9-7 1-6 13-17 14M9 27c8 8 16-5 22-5M10 15c3 0 5-2 7-4" stroke="#062632" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
  </svg>
  <svg v-else class="ot-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="paths[name]"/></svg>
</template>
