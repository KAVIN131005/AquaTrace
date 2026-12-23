"""Printable A4 snapshots of the Gulf analysis, using the existing Pillow dependency."""
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
NAVY, TEAL, MUTED = '#102b43', '#006e70', '#435c70'


@lru_cache(maxsize=32)
def font(size, bold=False):
    for name in (('Arial Bold.ttf','arialbd.ttf','DejaVuSans-Bold.ttf') if bold
                 else ('Arial.ttf','arial.ttf','DejaVuSans.ttf')):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def generate(case, record=None):
    pages = []
    key = case['case_id']
    if record:
        key = f"#{record['id']}   /   {key}"

    def text(x, y, value, size=26, bold=False, color=NAVY):
        draw.text((x,y), str(value), font=font(size,bold), fill=color)

    def page(title):
        nonlocal draw
        pages.append(Image.new('RGB',(1240,1754),'white'))
        draw = ImageDraw.Draw(pages[-1])
        draw.rectangle((0,0,1240,164),fill=NAVY)
        text(70,32,'AquaTrace     /     '+key,24,True,'#83ecdc')
        text(70,75,title,46,True,'white')
        draw.line((70,1640,1170,1640),fill='#c4d8df',width=2)
        text(70,1662,'Sentinel-1   /   NOAA AIS   /   ERA5 and SMOC via Open-Meteo   •   UTC',22,False,MUTED)
        text(1100,1662,f'{len(pages):02}',24,True,TEAL)

    def block(y, value, size=26, bold=False):
        line = ''
        for char in str(value):
            if char=='\n' or draw.textlength(line+char,font=font(size,bold))>1090:
                text(70,y,line,size,bold)
                line = ''
                y += size+10
            if char!='\n':
                line += char
        text(70,y,line,size,bold)
        return y+size+10

    def position(p):
        return f"{p['lat']:.5f}° N, {-p['lon']:.5f}° W"

    def stamp(value):
        return value[:16].replace('T',' ')

    draw = None
    page('Gulf of Mexico investigation')
    d = case['detection']
    y = 197
    if record:
        y = block(y,record['name'],32,True)
        y = block(y,f"Filed by {record['owner']}   /   {record['region']}   /   {stamp(record['observed'])}",23)
    text(70,y+10,'SATELLITE OBSERVATION    /    '+stamp(case['time']),25,True,TEAL)
    y += 65
    for x,suffix in [(70,''),(640,'-map')]:
        with Image.open(ROOT/'data/cases'/(d['id']+suffix+'.jpg')) as photo:
            pages[-1].paste(photo.resize((530,530)),(x,y))
    text(70,y+540,'Radar boundary and model overlap',22,True,MUTED)
    text(640,y+540,'Regional radar scene  /  60 km wide',22,True,MUTED)
    y += 600
    for line in [
        f"Feature area   {d['area']} km²     /     {position(d)}",
        f"U-Net++ overlap   {d['positive']} of {d['pixels']} feature pixels above 0.5",
        f"Wind   {case['forward'][0]['wind']:.2f} m/s     /     Current   {case['forward'][0]['current']:.2f} m/s",
        f"Assumed age   {case['age']} h     /     Search radius   {case['radius']} km",
        f"Release window   {stamp(case['start'])} to {stamp(case['end'])}",
        'Estimated source   '+position(case['source']),
        '24 h forecast   '+position(case['forward'][-1])]:
        text(70,y,line)
        y += 48
    text(70,y+8,'HIGH UNCERTAINTY',24,True,TEAL)
    block(y+52,f"Oil is unconfirmed. Drift uses currents plus 3.5% of wind. Changing wind drift from 2% to 5% shifts the source by {case['spread']} km. Incident notes do not change the satellite scene.",23)

    names = json.loads((ROOT/'ocean-trace-web/src/gulfVessels.json').read_text())
    rows = case['candidates']
    for start in range(0,max(1,len(rows)),11):
        page(f"Vessel ranking   /   {len(rows)} tracks")
        text(70,205,'Scores prioritize review. They cannot establish responsibility.',27,True,TEAL)
        text(70,253,'Distance contributes 55 points, timing 30 and observed flags up to 15.',24)
        y = 325
        if not rows:
            text(70,y,'No matching AIS reports within the selected radius and time window.')
        for rank,r in enumerate(rows[start:start+11],start+1):
            draw.rounded_rectangle((70,y,1170,y+103),radius=10,fill='#edf5f7')
            label = names.get(r['id'],'Name unavailable')
            text(90,y+11,f"{rank:02}   {label}   /   {r['id']}",24,True)
            text(950,y+11,f"{r['score']} / 100",24,True,TEAL)
            text(90,y+55,f"{stamp(r['time'])}   •   {r['km']} km   •   "+(' / '.join(r['flags']) or 'No flags'),20,False,MUTED)
            y += 114
    if record and record['description']:
        page('Investigation notes')
        block(220,' '.join(record['description'].split()))
    output = BytesIO()
    pages[0].save(output,'PDF',save_all=True,append_images=pages[1:],resolution=150,quality=90,title='AquaTrace '+key)
    return output.getvalue()


def image_report(result, overlay):
    """Preserve the segmentation and its measurements at analysis time."""
    page = Image.new('RGB',(1240,1754),'white')
    draw = ImageDraw.Draw(page)
    draw.rectangle((0,0,1240,166),fill=NAVY)
    draw.text((70,30),'AquaTrace    /    '+result['case_id'],font=font(25,True),fill='#83ecdc')
    draw.text((70,78),'Radar image analysis',font=font(46,True),fill='white')
    page.paste(overlay.resize((1024,768)),(108,225))
    d = result['detection']
    geo = d['geolocation'] or {}
    dim = result['source_dimensions']
    lines = [
        'Yellow outline   /   Predicted U-Net mask',
        f"File   {result['source_filename'][:44]}   ·   {dim['width']} x {dim['height']} px",
        'Checkpoint   '+result['model']['checkpoint'],
        f"Positive pixels   {d['positive_pixels']} of {d['mask_pixels']}",
        f"Mean score on positive pixels   {d['mean_positive_probability']:.1%}" if d['positive_pixels'] else 'No positive pixels']
    if geo:
        lines.extend([f"{geo['tile']}   /   {geo['date']}   /   {geo['split']} split",
                      f"Estimated area   {d['area_sq_km']} km²"])
        if geo.get('centroid'):
            lines.append('Mask centroid   '+str(geo['centroid']))
    if d['iou'] is not None:
        lines.append(f"Mask IoU   {d['iou']:.2%}")
    for i,line in enumerate(lines):
        draw.text((70,1030+i*56),line,font=font(26,i==0),fill=TEAL if not i else NAVY)
    draw.text((70,1620),'Oil is unconfirmed. See the following page for scenario inputs.' if result.get('context') else 'Oil is unconfirmed. No matching context available.',font=font(24),fill=MUTED)
    buf=BytesIO()
    extra=[]
    if result.get('context'):
        ctx=result['context']
        src=ctx['sources']
        first=ctx['forward'][0]
        end=ctx['forward'][-1]
        sheet=Image.new('RGB',page.size,'white')
        extra.append(sheet)
        pen=ImageDraw.Draw(sheet)
        title='Classroom simulation' if ctx['simulation'] else 'Imported observations'
        rows=[title, 'Cantarell   /   '+ctx['time'], 'Origin   /   '+ctx['origin'],
              f"Wind   {first['wind']:.2f} m/s   ({src['wind']})",
              f"Current   {first['current']:.2f} m/s   ({src['current']})",
              'Drift uses the current plus 3.5% of the wind velocity.',
              f"24 h endpoint   {end['lat']:.5f}, {end['lon']:.5f}",
              f"{src['tracks']} tracks   /   2 h assumed age, 15 km search radius",
              'Simulated values are fictional. Scores cannot establish responsibility.']
        for i,line in enumerate(rows):
            pen.text((70,80+65*i),line,font=font(38 if not i else 25,i==0),fill=TEAL if not i else NAVY)
        for i,r in enumerate(ctx['tracks'][:15]):
            pen.text((70,720+58*i),f"{r['id']}    {r['km']} km    {r['score']} / 100    {r['time']}",font=font(24),fill=NAVY)
    page.save(buf,'PDF',resolution=150,quality=90,save_all=True,append_images=extra)
    return buf.getvalue()
