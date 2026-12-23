import {ref} from 'vue'
import {API_BASE} from './store'
export const session=ref(null)
export const connectionError=ref('')
export function errorDetail(detail,fallback){
  if(typeof detail!=='string'||!detail.trim()||/^(?:404[ :–-]*)?not\s+found\.?$/i.test(detail.trim()))return fallback
  if(/strongly colori[sz]ed|too much color for radar analysis/i.test(detail))return 'This doesn’t look like a SAR image. Please upload a grayscale SAR image (JPEG or PNG).'
  return detail
}
export async function request(url,body){
    const r=await fetch(API_BASE+'/api/workspace'+url,{cache:'no-store',credentials:'include',
      ...(body instanceof FormData?{method:'POST',body}:body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})})
    const data=await r.json().catch(()=>({}))
    if(!r.ok)throw Object.assign(Error(errorDetail(data.detail,
      r.status===404?'This feature is unavailable.':'Check the form fields and try again.')),{status:r.status})
    if(!url && !Array.isArray(data.cases))throw Error('Open the full AquaTrace app to sign in.')
    return data
  }
