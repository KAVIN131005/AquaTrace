import {build} from 'vite'
import {readFileSync,writeFileSync,readdirSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
process.chdir(fileURLToPath(new URL('.',import.meta.url)))
const files={}
for(const name of readdirSync('../data/cases')){
  const data=readFileSync('../data/cases/'+name)
  if(name.endsWith('.jpg'))files[name]='data:image/jpeg;base64,'+data.toString('base64')
}
for (const name of ['features','weather','tracks']){
  files[name]=JSON.parse(readFileSync('observations/'+name+'.json'))
}
const [bundle]=await build({define:{'process.env.NODE_ENV':'"production"'},build:{
  write:false,rollupOptions:{output:{inlineDynamicImports:true}},lib:{entry:'src/offline.js',formats:['iife'],name:'AquaTrace'}
}})
const css=bundle.output.find(f=>f.fileName.endsWith('.css')).source
const js=bundle.output.find(f=>f.type==='chunk').code
writeFileSync('../AquaTrace.html',`<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AquaTrace | Gulf investigation</title><style>
*{box-sizing:border-box}body{background:#090d13;font-family:system-ui,sans-serif;margin:auto;max-width:1120px;padding:3vw}
@media print{body{padding:0;background:white}}
${css}</style><div id="app"></div>
<script>globalThis.OCEAN_CASES=${JSON.stringify(files).replaceAll('<','\\u003c')};</script>
<script>${js.replaceAll('</script','<\\/script')}</script></html>`)
