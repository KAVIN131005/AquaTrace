"""Generate a one-page classroom brief from a saved case (requires reportlab)."""
import json, sys, math
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor

root=Path(__file__).resolve().parent
folder=root/'data/cases'
key=sys.argv[1] if len(sys.argv)>1 else 'GULF-C-02H'
c=json.loads((folder/(key+'.json')).read_text())
d=c['detection']
pdf=Canvas(str(root/(key+'.pdf')),pagesize=(595,842))
pdf.setTitle('AquaTrace | '+key)
navy='#12314a'
teal='#006d70'
def text(x,y,s,size=10,bold=False,color=navy):
    pdf.setFillColor(HexColor(color))
    pdf.setFont('Helvetica-Bold' if bold else 'Helvetica',size)
    pdf.drawString(x,y,str(s))
def pos(p):
    return f"{p['lat']:.5f} N, {-p['lon']:.5f} W"
def time(t):
    return t[8:10]+' Jan '+t[11:16]
def xy(p):
    return 428+(p['lon']-d['lon'])*111.32*math.cos(math.radians(d['lat']))*4,589+(p['lat']-d['lat'])*111.32*4
text(40,804,'AquaTrace     /     '+key+'     /     JANUARY 2024     /     UTC',10,True,teal)
text(40,768,'Gulf of Mexico  |  Radar investigation',24,True)
text(40,745,'Unconfirmed dark feature. The release is hypothetical. Track scores cannot establish responsibility.',10,True)
for x,suffix in [(40,''),(308,'-map')]:
    pdf.drawImage(str(folder/(d['id']+suffix+'.jpg')),x,469,240,240)
for path,col in [(c['forward'],'#00efff'),(c['back'],'#ffd242')]:
    pdf.setStrokeColor(HexColor(col))
    pdf.setLineWidth(2)
    for a,b in zip(path,path[1:]):
        pdf.line(*xy(a),*xy(b))
pdf.setDash(3,3)
pdf.setLineWidth(1)
pdf.circle(*xy(c['source']),60)
for row in c['candidates']:
    pdf.setFillColor(HexColor('#ff7ecf'))
    pdf.circle(*xy(row),2,stroke=0,fill=1)
text(40,453,'Radar boundary in yellow, model overlap in cyan',9,True)
text(308,453,'60 km map, north up. Pink dots show AIS matches.',9,True)
text(40,428,f"Observation   /   {time(c['time'])}   /   {pos(d)}   /   {d['area']} km²",12,True,teal)
text(40,410,f"U-Net++ flagged {d['positive']} of {d['pixels']} feature pixels above 0.5. The polygon measures radar contrast, not confirmed oil.")
text(40,385,f"Assumed age   /   {c['age']} h      Source window   /   {time(c['start'])} to {time(c['end'])}",12,True,teal)
text(40,367,f"Estimated source at {pos(c['source'])} (yellow ring, 15 km radius). Forecast at 24 h (cyan) ends at")
text(40,353,f"{pos(c['forward'][-1])}. Varying wind drift from 2% to 5% shifts the source by {c['spread']} km.")
text(40,327,'AIS comparison   /   '+str(len(c['candidates']))+' anonymous tracks',12,True,teal)
for i,r in enumerate([None]+c['candidates']):
    values=['Track','UTC','Distance','Score','Observations'] if not r else [r['id'],r['time'][11:16],str(r['km'])+' km',r['score'],', '.join(r['flags']).replace('≥','>=').replace('≤','<=') or 'None']
    for x,v in zip([40,111,161,226,274],values):
        text(x,307-i*15,v,8.4,i==0)
text(40,133,'Score out of 100 combines distance (55), timing (30) and flags (5 each). Normal activity can trigger flags.',9)
text(40,110,'High uncertainty',11,True,teal)
text(40,94,'Drift uses hourly currents plus 3.5% of wind at representative grid points. No waves or shoreline model.',9)
text(40,80,'The image cannot establish age or distinguish all look-alikes. AIS reports can be incomplete.',9)
text(40,48,'Sources   /   Sentinel-1 VH/VV   ·   NOAA MarineCadastre   ·   ERA5 and SMOC via Open-Meteo',9,True)
pdf.save()
