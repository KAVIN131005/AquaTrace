"""Exercise every Cantarell PNG against the local API without network calls."""
import tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import accounts
from api import app
from train_public_sar import DATA_ROOT
import logging
logging.getLogger('httpx').setLevel(logging.WARNING)

def test_context():
    images=sorted((DATA_ROOT/'IMAGES/IMG-RGB').glob('*.png'))
    assert len(images)==173
    times=set()
    with tempfile.TemporaryDirectory() as tmp,patch.object(accounts,'DATABASE',Path(tmp)/'test.db'),TestClient(app) as client:
        for i,image in enumerate(images,1):
            r=client.post('/api/investigate',files={'file':('renamed.png',image.read_bytes(),'image/png')})
            assert r.status_code==200,(image,r.text[:100])
            result=r.json()
            context=result['context']
            geo=result['detection']['geolocation']
            assert geo['tile']==image.stem and context['time'][:10]==geo['date']
            assert len(context['forward'])==25 and len(context['back'])==3
            assert context['simulation'] and len(context['tracks'])==3
            assert all(row['id'].startswith('Demo ') and len(row['track'])==31 for row in context['tracks'])
            assert not result['candidates']
            times.add(context['time'])
            if i%25==0:print(i,'passed',flush=True)
    assert len(times)==24
    print('173 PNGs and 24 acquisition times passed')
if __name__=='__main__':test_context()
