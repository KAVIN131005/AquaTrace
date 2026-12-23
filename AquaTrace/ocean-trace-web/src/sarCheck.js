import tileIndex from './tileIndex.json'
export const sarAccept='image/jpeg,image/png,image/tiff,.jpg,.jpeg,.png,.tif,.tiff'
export const isTiff=file=>/\.tiff?$/i.test(file.name)||file.type==='image/tiff'
export function fileProblem(file){
  if(!file.size)return file.name+' is empty. Select a file with image data.'
  if(file.size>25*1024*1024){
    const size=file.size/(1024*1024)
    const label=size>=1024?(size/1024).toFixed(2)+' GB':size.toFixed(2)+' MB'
    return file.name+' is '+label+' and exceeds the 25 MB limit. '+(isTiff(file)
      ?'Choose data/tiles/C.tif (1.7 MB) for the Gulf investigation.'
      :'Choose a smaller radar image.')
  }
  if(!isTiff(file)&&!['image/jpeg','image/png'].includes(file.type)&&!/[.](jpe?g|png)$/i.test(file.name))
    return file.name+' has an unsupported format. Choose a JPEG, PNG or an original Gulf tile from data/tiles.'
  return ''
}
export const tileMessage='Choose an original Gulf GeoTIFF from data/tiles (A.tif through L.tif). Other TIFFs are not supported.'
export async function imageKey(file){
  const hash=await crypto.subtle.digest('SHA-256',await file.arrayBuffer())
  return Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('')
}

// Catch obvious page scans before upload. This is a visual filter, not source verification.
export const documentMessage='This looks like a document. Choose a grayscale satellite radar image (JPEG or PNG) instead.'
export async function looksLikePage(source){
  const image=new Image()
  const local=typeof source!=='string'
  image.src=local?URL.createObjectURL(source):source
  try{
    await image.decode()
    const canvas=document.createElement('canvas')
    canvas.width=canvas.height=192
    const ctx=canvas.getContext('2d')
    ctx.drawImage(image,0,0,192,192)
    const pixels=ctx.getImageData(0,0,192,192).data
    let white=0
    for(let i=0;i<pixels.length;i+=4){
      if(pixels[i]+pixels[i+1]+pixels[i+2]>690)white++
    }
    return white>192*192*.60
  }finally{
    if(local)URL.revokeObjectURL(image.src)
  }
}
export async function checkUpload(file,key){
  if(tileIndex[key])return
  let page
  try{page=await looksLikePage(file)}
  catch{throw Error('We couldn’t read this image. Choose a JPEG or PNG file.')}
  if(page)throw Error(documentMessage)
}
