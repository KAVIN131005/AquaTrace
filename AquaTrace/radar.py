"""Extract the central dark feature in a georeferenced 512-pixel scene crop."""
from math import cos, radians
import cv2
import numpy as np
import rasterio
from rasterio.features import shapes
from investigation import DATA
from scene_model import Segmenter


def delineate(vv):
    smooth = cv2.blur(vv, (9, 9))
    contrast = cv2.blur(smooth, (129, 129)) - smooth
    dark = ((contrast > 1.5) & (smooth < -20)).astype('uint8')
    clean = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _, labels, stats, centers = cv2.connectedComponentsWithStats(clean, connectivity=4)
    for k in np.argsort(-stats[:, 4]):
        left, top, width, height, count = stats[k]
        margin = min(left, top, 512-left-width, 512-top-height)
        if k and count >= 100 and margin >= 4 and np.linalg.norm(centers[k]-256) <= 120:
            return labels == k, centers[k]
    raise ValueError('No qualifying central dark feature.')


def detect(patch_id):
    with rasterio.open(DATA/'tiles'/f'{patch_id}.tif') as src:
        if (src.descriptions != ('VH_sigma0_dB', 'VV_sigma0_dB') or
                src.crs.to_epsg() != 4326 or src.shape != (512, 512)):
            raise ValueError('Invalid radar grid or polarization order.')
        bands = src.read()
        transform = src.transform
    if not np.isfinite(bands).all() or (bands < -1000).any():
        raise ValueError('Incomplete radar coverage.')
    mask, center = delineate(bands[1])
    lon, lat = transform * tuple(center + .5)
    geometry = next(shapes(mask.astype('uint8'), mask=mask, transform=transform))[0]
    scores = Segmenter()(bands.clip(-40, 10))[mask]
    count = int(mask.sum())
    area = count * abs(transform.a * transform.e) * 111.32**2 * cos(radians(lat))
    return dict(id=patch_id, lat=round(lat, 6), lon=round(lon, 6), area=round(area, 4),
                pixels=count, geometry=geometry, positive=int((scores > .5).sum()),
                mean=round(float(scores.mean()), 3))
