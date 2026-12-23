"""One historical case per candidate and age assumption. All timestamps are UTC."""
import json
from datetime import datetime, timedelta, timezone
from math import cos, radians, hypot
from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
ARCHIVE = DATA / 'cases'
ENV = DATA / 'scene_environment_20240115.csv'
TIME = datetime(2024,1,15,0,10,38,tzinfo=timezone.utc)
RADIUS = 15
AGES = (1,2,3)

def stamp(t):
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')

def drift(lat, lon, hours, env, windage=.035, origin=TIME):
    path = []
    step = 1 if hours > 0 else -1
    for n in range(0,hours+step,step):
        t = origin + timedelta(hours=n)
        row = env.loc[t.replace(minute=0,second=0)]
        path.append(dict(time=stamp(t),lat=round(lat,6),lon=round(lon,6),
                         wind=row.wind_speed_10m_m_s,current=row.current_speed_m_s))
        if n == hours:
            break
        # Interpolate the hourly velocity at the midpoint of each step.
        mid = t + timedelta(minutes=30*step)
        lo = mid.replace(minute=0,second=0)
        a = (mid-lo).total_seconds()/3600
        v = env.loc[lo]*(1-a) + env.loc[lo+timedelta(hours=1)]*a
        east = v.current_eastward_m_s + windage*v.wind_eastward_toward_m_s
        north = v.current_northward_m_s + windage*v.wind_northward_toward_m_s
        lon += step*3.6*east/(111.32*cos(radians(lat)))
        lat += step*3.6*north/111.32
    return path

def read_local_tracks():
    """Read only the regional four-hour extract, with stable anonymized identifiers."""
    source = ROOT/'ocean-trace-web/observations/tracks.json'
    frame = pd.DataFrame(json.loads(source.read_text()),
                         columns=['MMSI','seconds','LAT','LON','SOG','COG'])
    frame['time'] = TIME + pd.to_timedelta(frame.seconds, unit='s')
    frame.attrs['anonymous'] = True
    return frame


def read_ais():
    columns=['MMSI','BaseDateTime','LAT','LON','SOG','COG']
    frames=[]
    for name in ('data/ais_gulf_14.csv','ais_2024_01_15_gulf.csv'):
        frame=pd.read_csv(ROOT/name,usecols=columns)
        frame['time']=pd.to_datetime(frame.BaseDateTime,utc=True)
        frames.append(frame[frame.time.between(TIME-timedelta(hours=14),TIME)])
    return pd.concat(frames).drop_duplicates(['MMSI','time']).sort_values('time').reset_index(drop=True)

def rank(ais, source, radius=RADIUS):
    t=pd.Timestamp(source['time'])
    window=ais[ais.time.between(t-pd.Timedelta(minutes=45),t+pd.Timedelta(minutes=45))].copy()
    if window.empty or window.time.min()>t-pd.Timedelta(minutes=40) or window.time.max()<t+pd.Timedelta(minutes=40) or window.time.diff().max()>pd.Timedelta(minutes=5):
        raise ValueError('Incomplete AIS window')
    window['km']=111.32*np.hypot(window.LAT-source['lat'],
        (window.LON-source['lon'])*cos(radians(source['lat'])))
    aliases={m:(m if ais.attrs.get("anonymous") else i+1) for i,m in enumerate(sorted(ais.MMSI.unique()))}
    ids=sorted(window.loc[window.km<=radius,'MMSI'].unique())
    rows=[]
    for mmsi,track in window[window.MMSI.isin(ids)].groupby('MMSI'):
        # Score distance and timing at the same observed position.
        near=track[track.km<=radius]
        minutes=(near.time-t).abs().dt.total_seconds()/60
        points=55*(1-near.km/radius)+30*(1-minutes/45)
        best=near.loc[points.idxmax()]
        gap=track.time.diff().dt.total_seconds().max()/60 if len(track)>1 else None
        slow=near[(near.SOG>=0)&(near.SOG<=2)]
        stop=bool(slow.time.diff().dt.total_seconds().between(1,600).any())
        course=near.loc[(near.SOG>3)&near.COG.between(0,359.99)]
        turns=(course.COG.diff()+180)%360-180
        turn=bool(((turns.abs()>=60)&(course.time.diff().dt.total_seconds()<=600)).any())
        flags=[]
        if gap and gap>=30: flags.append('Reporting gap ≥30 min')
        if stop: flags.append('Repeated speed ≤2 kn')
        if turn: flags.append('Course change ≥60°')
        parts=[round(55*(1-best.km/radius),1),round(30*(1-abs((best.time-t).total_seconds())/2700),1),5*len(flags)]
        sample=track.iloc[np.unique(np.linspace(0,len(track)-1,min(60,len(track)),dtype=int))]
        rows.append(dict(id='Track %03d'%(aliases[mmsi]),km=round(best.km,2),
            time=stamp(best.time),lat=best.LAT,lon=best.LON,flags=flags,parts=parts,
            gap=round(gap,1) if gap else None,score=round(sum(parts),1),count=len(track),
            track=[[r.LON,r.LAT,stamp(r.time)] for r in sample.itertuples()]))
    return sorted(rows,key=lambda r:-r['score'])

def investigate(patch, hours, ais, env, radius=RADIUS):
    lat,lon=patch['lat'],patch['lon']
    back=drift(lat,lon,-hours,env)
    source=back[-1]
    alternatives=[drift(lat,lon,-hours,env,w)[-1] for w in (.02,.05)]
    spread=111.32*hypot(alternatives[0]['lat']-alternatives[1]['lat'],
        (alternatives[0]['lon']-alternatives[1]['lon'])*cos(radians(lat)))
    return dict(case_id=f"GULF-{patch['id']}-{hours:02d}H" + ("" if radius==RADIUS else f"-{radius}KM"),detection=patch,time=stamp(TIME),
        age=hours,back=back,forward=drift(lat,lon,24,env),spread=round(spread,2),
        radius=radius,candidates=rank(ais,source,radius),source=source,
        start=stamp(TIME-timedelta(hours=hours,minutes=45)),end=stamp(TIME-timedelta(hours=hours,minutes=-45)),
        note='Unverified SAR feature. Age is assumed. Scores prioritize review only and cannot establish responsibility.',
        inputs=['Sentinel-1 VH/VV Sigma0 dB','ERA5 + SMOC hourly via Open-Meteo','NOAA AIS 14–15 Jan 2024'])

def build_cases():
    env=pd.read_csv(ENV,index_col=0,parse_dates=True)
    ais=read_ais()
    ARCHIVE.mkdir(exist_ok=True)
    for patch in json.loads((ARCHIVE/'patches.json').read_text()):
        for age in AGES:
            result=investigate(patch,age,ais,env)
            print(result['case_id'],len(result['candidates']))
            (ARCHIVE/(result['case_id']+'.json')).write_text(json.dumps(result,allow_nan=False))

if __name__=='__main__':
    build_cases()
