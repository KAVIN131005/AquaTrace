"""Separate historical inputs from classroom scenarios for the 2020 chips."""
from datetime import datetime, timedelta
from math import radians, cos, sin, hypot
import json
import numpy as np
import pandas as pd
from investigation import DATA, drift, rank, stamp


def scenario_inputs(t):
    # Fixed teaching assumptions. No inference of weather from radar intensity.
    index = pd.date_range(t.replace(minute=0,second=0)-timedelta(hours=3), periods=29, freq='h')
    return pd.DataFrame(dict(wind_speed_10m_m_s=5.,current_speed_m_s=.2,
        wind_eastward_toward_m_s=3.,wind_northward_toward_m_s=4.,
        current_eastward_m_s=-.16,current_northward_m_s=.12),index=index)


def demo_tracks(t,lat,lon):
    points=[]
    for i,(east,north,speed,heading) in enumerate([(1,-1,6,75),(-2,1,1,130),(3,2,4,210)],1):
        for minute in range(-45,46,3):
            distance=minute/60*speed*1.852
            y=north+distance*cos(radians(heading))
            x=east+distance*sin(radians(heading))
            points.append((i,t+timedelta(minutes=minute),lat+y/111.32,
                           lon+x/(111.32*cos(radians(lat))),speed,heading))
    return pd.DataFrame(points,columns=['MMSI','time','LAT','LON','SOG','COG']).sort_values('time')


def analyze_chip(geo):
    t=datetime.fromisoformat(geo['acquired'].replace('Z','+00:00'))
    west,south,east,north=geo['bounds']
    lat,lon=geo.get('centroid',[(south+north)/2,(west+east)/2])
    env=scenario_inputs(t)
    sources={'wind':'Simulated','current':'Simulated','tracks':'Simulated'}
    folder=DATA/'cantarell'/geo['tile']
    for name,cols in [('wind',['wind_eastward_toward_m_s','wind_northward_toward_m_s','wind_speed_10m_m_s']),
                      ('current',['current_eastward_m_s','current_northward_m_s','current_speed_m_s'])]:
        path=folder/(name+'.csv')
        if not path.exists():continue
        rows=pd.read_csv(path)
        rows.index=pd.to_datetime(rows.time_utc,utc=True)
        if rows.index.has_duplicates:raise ValueError('Duplicate times')
        rows=rows.reindex(env.index)
        if not np.isfinite(rows[['east_m_s','north_m_s']]).all().all():raise ValueError('Incomplete coverage')
        env[cols[0]],env[cols[1]]=rows.east_m_s,rows.north_m_s
        env[cols[2]]=np.hypot(rows.east_m_s,rows.north_m_s)
        sources[name]='Imported'
    back=drift(lat,lon,-2,env,origin=t)
    forward=drift(lat,lon,24,env,origin=t)
    release=t-timedelta(hours=2)
    path=folder/'ais.csv'
    if path.exists():
        ais=pd.read_csv(path)
        ais['time']=pd.to_datetime(ais.BaseDateTime,utc=True)
        ais=ais[ais.LAT.between(lat-.35,lat+.35)&ais.LON.between(lon-.35,lon+.35)].sort_values('time')
        tracks=rank(ais,back[-1],15)
        sources['tracks']='Imported'
    else:
        tracks=rank(demo_tracks(release,lat,lon),back[-1],15)
        for row in tracks:row['id']=row['id'].replace('Track','Demo')
    return dict(sources=sources,simulation='Simulated' in sources.values(),time=stamp(t),
                origin='Mask centroid' if geo.get('centroid') else 'Tile center (no detected pixels)',
                forward=forward,back=back,tracks=tracks)
