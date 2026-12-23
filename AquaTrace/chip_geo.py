"""Bind exact PNG bytes to the supplied GeoTIFF grid, never by upload name."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent
INDEX = ROOT/'ocean-trace-web/src/tileIndex.json'

def build():
    import rasterio
    from PIL import Image
    data=ROOT/'oilspill-detection-dataset-main'
    tiles={}
    for split in ('train','val','test'):
        with (data/'splits'/f'{split}.csv').open() as f:
            for row in csv.DictReader(f):
                png=data/row['image_path']
                tile=png.stem
                with rasterio.open(data/'RASTER/IMG-TIFF/8-BIT'/f'{tile}.tiff') as src:
                    assert src.crs.to_epsg()==4326 and src.transform.a>0>src.transform.e
                    assert src.transform.b==src.transform.d==0
                    assert Image.open(png).size==(src.width,src.height)
                    bounds=list(src.bounds)
                vector=data/'RASTER/LABELS-VECTOR/GEOJSON'/f'{tile}.geojson'
                props=json.loads(vector.read_text())['features']
                dates={str(r['properties'].get('DATE') or '') for r in props}
                key=hashlib.sha256(png.read_bytes()).hexdigest()
                assert key not in tiles
                tiles[key]=dict(tile=tile,split=split,bounds=bounds,date=dates.pop() if len(dates)==1 else '')
    import datetime
    with (data/'CSV/Oil_Stats_manual_windows_8bits_800x600.csv').open() as src:
        scenes={r['IMG_FNAME'][:2]:r['IMG_FNAME'].split('_')[4] for r in csv.DictReader(src,delimiter=';')}
    for tile in tiles.values():
        time=datetime.datetime.strptime(scenes[tile['tile'][4:6]],'%Y%m%dT%H%M%S')
        assert str(time.date())==tile['date']
        tile['acquired']=time.isoformat()+'Z'
    INDEX.write_text(json.dumps(tiles,indent=1))
    print(len(tiles))

def lookup(raw):
    return json.loads(INDEX.read_text()).get(hashlib.sha256(raw).hexdigest())

def locate(raw,mask):
    meta=lookup(raw)
    if not meta:
        return None
    west,south,east,north=meta['bounds']
    h,w=mask.shape
    dx,dy=(east-west)/w,(north-south)/h
    widths=dx*111.32*np.cos(np.radians(north-(np.arange(h)+.5)*dy))
    y,x=np.nonzero(mask)
    meta['area']=round(float(widths[y].sum()*dy*111.32),5)
    if len(x):
        meta['centroid']=[round(float(north-(np.average(y,weights=widths[y])+.5)*dy),6),
                          round(float(west+(np.average(x,weights=widths[y])+.5)*dx),6)]
        # Exposed grid edges include all components and holes.
        a=np.pad(mask.astype('int8'),1)
        horizontal=np.abs(np.diff(a,axis=0)).sum(axis=1)
        vertical=np.abs(np.diff(a,axis=1)).sum()
        edge_widths=dx*111.32*np.cos(np.radians(north-np.arange(h+1)*dy))
        from rasterio.features import shapes
        from rasterio.transform import from_bounds
        grid=from_bounds(west,south,east,north,w,h)
        regions=[geom for geom,_ in shapes(mask.astype('uint8'),mask=mask,transform=grid)]
        meta['geometry']=dict(type='MultiPolygon',coordinates=[r['coordinates'] for r in regions])
        meta['perimeter']=round(float(horizontal@edge_widths+vertical*dy*111.32),3)
    return meta

if __name__=='__main__':
    build()


def compare_label(geo, mask):
    """Compare only after prediction, and only for an exact file match."""
    from PIL import Image
    if not geo:
        return None, None
    folder = ROOT/'oilspill-detection-dataset-main/IMAGES/LABELS-1D'
    label = folder/(geo['tile']+'_1D.png')
    if not label.is_file():
        return None, None
    with Image.open(label) as ref:
        truth = np.asarray(ref.convert('L').resize(mask.shape[::-1], Image.Resampling.NEAREST)) > 0
    union = int((mask | truth).sum())
    overlap = float((mask & truth).sum()) / union if union else None
    comparison = np.zeros((*mask.shape, 3), dtype=np.uint8)
    comparison[truth & mask] = (72, 220, 198)
    comparison[truth & ~mask] = (246, 179, 83)
    comparison[~truth & mask] = (239, 117, 177)
    return overlap, Image.fromarray(comparison)
