"""Verify the packaged app without needing an open network port."""
import io
import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from api import app, load_model, DEVICE, DEFAULT_THRESHOLD
from investigation import ARCHIVE, ENV, read_local_tracks, investigate
from train_public_sar import SpillPairs, DataLoader, score, DATA_ROOT
import pandas as pd

logging.getLogger('httpx').setLevel(logging.WARNING)


def test_pipeline():
    with TestClient(app) as client:
        for page in ('/', '/results','/reports','/new-investigation'):
            assert client.get(page).status_code == 200
        assert client.get('/api/health').json()['status']=='ready'
        assert client.post('/api/recalculate/X/6').status_code==400
        for invalid in [0,26]:
            assert client.post(f'/api/recalculate/C/2?radius={invalid}').status_code==422
        def upload(content):
            return client.post('/api/investigate',files={'file':('renamed.png',content,'image/png')})
        assert upload(b'unreadable').status_code==415
        for color, expected in [('red',422),('white',422),('gray',422)]:
            buf=io.BytesIO()
            Image.new('RGB',(100,100),color).save(buf,'PNG')
            response=upload(buf.getvalue())
            assert response.status_code==expected
            if expected==200:
                assert response.json()['detection']['geolocation'] is None
        for tile,split in [('IMG_02_TILE_004','train'),('IMG_07_TILE_004','test'),('IMG_26_TILE_001','test')]:
            image=DATA_ROOT/'IMAGES/IMG-RGB'/f'{tile}.png'
            result=upload(image.read_bytes()).json()
            det=result['detection']
            geo=det['geolocation']
            assert geo['tile']==tile and geo['split']==split
            assert det['mask_pixels']==49152 and not result['candidates']
            assert ('centroid' in geo)==(det['positive_pixels']>0)
            if tile=='IMG_07_TILE_004':
                assert geo['area']>0 and geo['perimeter']>0
                assert 0 < det['iou'] < 1 and det['comparison'].startswith('data:image/png')
        print('Upload, identity and input validation passed')
        env=pd.read_csv(ENV,index_col=0,parse_dates=True)
        tracks=read_local_tracks()
        for patch in 'ABCDEFGHIJKL':
            for suffix in ['.jpg','-map.jpg','-raw.jpg']:
                assert client.get('/api/cases/'+patch+suffix).headers['content-type']=='image/jpeg'
            for age in (1,2,3):
                saved=json.loads((ARCHIVE/f'GULF-{patch}-0{age}H.json').read_text())
                case=client.post(f'/api/recalculate/{patch}/{age}').json()
                assert case['case_id']==saved['case_id']
                assert [r['score'] for r in case['candidates']]==[r['score'] for r in saved['candidates']]
                assert case['detection']['geometry']['type']=='Polygon'
                assert case['detection']['pixels']==saved['detection']['pixels']
                assert abs(case['detection']['positive']-saved['detection']['positive'])<=1
                assert case['source']==case['back'][-1]==saved['source']
                assert len(case['forward'])==25 and len(case['back'])==age+1
                count=0
                for radius in [1,5,10,15,20,25]:
                    r=investigate(case['detection'],age,tracks,env,radius)
                    assert len(r['candidates'])>=count
                    count=len(r['candidates'])
                    scores=[row['score'] for row in r['candidates']]
                    assert scores==sorted(scores,reverse=True)
                    for row in r['candidates']:
                        assert row['km']<=radius and r['start']<=row['time']<=r['end']
                        assert round(sum(row['parts']),1)==row['score']<=100
                print(case['case_id'],'passed at six radii',flush=True)
        metrics=score(load_model(),DataLoader(SpillPairs('test'),batch_size=4),DEVICE,DEFAULT_THRESHOLD)
        reference=client.get('/api/health').json()['held_out_test']
        assert abs(metrics['pixel_iou']-reference['pixel_iou']) < .001
        print('22 held-out tiles:',metrics)
        print('All checks passed')

if __name__=='__main__':
    test_pipeline()
