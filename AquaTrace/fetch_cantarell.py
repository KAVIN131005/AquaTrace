"""Optional historical model retrieval for a selected Cantarell tile."""
import argparse
import io
from math import radians,sin,cos
import json
import httpx
import pandas as pd
import numpy as np
from chip_geo import INDEX
from investigation import DATA

def wind(client,lat,lon,index):
    result=client.get('https://archive-api.open-meteo.com/v1/archive',params={
        'latitude':lat,'longitude':lon,'start_date':str(index[0].date()),
        'end_date':str(index[-1].date()),'models':'era5','cell_selection':'sea',
        'hourly':'wind_speed_10m,wind_direction_10m','wind_speed_unit':'ms','timezone':'GMT'})
    result.raise_for_status()
    rows=result.json()['hourly']
    speed=np.array(rows['wind_speed_10m'],float)
    angle=np.radians(np.array(rows['wind_direction_10m'],float))
    return pd.DataFrame({'east_m_s':-speed*np.sin(angle),'north_m_s':-speed*np.cos(angle)},
                        index=pd.to_datetime(rows['time'],utc=True)).reindex(index)

def current(client,lat,lon,index):
    result=client.get('https://ncss.hycom.org/thredds/ncss/grid/GLBy0.08/expt_93.0/uv3z/2020',params={
        'var':['water_u','water_v'],'latitude':lat,'longitude':lon,'vertCoord':0,
        'time_start':index[0].floor('3h').strftime('%Y-%m-%dT%H:%M:%SZ'),
        'time_end':index[-1].ceil('3h').strftime('%Y-%m-%dT%H:%M:%SZ'),'accept':'csv'})
    result.raise_for_status()
    rows=pd.read_csv(io.StringIO(result.text))
    def column(prefix):
        return rows[next(k for k in rows if k.lower().startswith(prefix))]
    xy=pd.DataFrame({'east_m_s':column('water_u'),'north_m_s':column('water_v')})
    xy.index=pd.to_datetime(column('time'),utc=True)
    if not xy.index.equals(pd.date_range(index[0].floor('3h'),index[-1].ceil('3h'),freq='3h')):
        raise ValueError('Missing current time steps')
    if not np.isfinite(xy).all().all() or (xy.abs()>6).any().any():
        raise ValueError('Invalid ocean velocity')
    return xy.resample('h').interpolate('time').reindex(index)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tile',help='For example IMG_07_TILE_004')
    args=parser.parse_args()
    geo=next((v for v in json.loads(INDEX.read_text()).values() if v['tile']==args.tile),None)
    if geo is None:parser.error('Unknown tile')
    w,s,e,n=geo['bounds']
    index=pd.date_range(pd.Timestamp(geo['acquired']).floor('h')-pd.Timedelta(hours=3),periods=29,freq='h')
    folder=DATA/'cantarell'/geo['tile']
    folder.mkdir(parents=True,exist_ok=True)
    failed=False
    with httpx.Client(timeout=35,follow_redirects=True) as client:
        for fetch in (wind,current):
            path=folder/(fetch.__name__+'.csv')
            if path.exists():
                print('Keeping',path)
                continue
            try:
                frame=fetch(client,(s+n)/2,(w+e)/2,index)
                if not np.isfinite(frame).all().all():raise ValueError('Missing values')
                frame.to_csv(path.with_suffix('.tmp'),index_label='time_utc')
                path.with_suffix('.tmp').replace(path)
                print('Saved',path)
            except (httpx.HTTPError,ValueError,KeyError,StopIteration,TypeError) as exc:
                failed=True
                print(fetch.__name__,'unavailable',str(exc)[:100])
    if failed:raise SystemExit(1)
if __name__=='__main__':main()
