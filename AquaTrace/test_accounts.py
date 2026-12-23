from tempfile import TemporaryDirectory
from pathlib import Path
from fastapi.testclient import TestClient
from unittest.mock import patch
import accounts
from api import app


def test_accounts():
    root='/api/workspace'
    with TemporaryDirectory() as folder, patch.object(accounts,'DATABASE',Path(folder)/'test.sqlite3'), TestClient(app) as c:
        def login(mode,name):
            return c.post(root+'/auth/'+mode,json={'name':name,'password':'testonly245','role':'admin'})
        def state():
            return c.get(root).json()
        record=dict(name='Test',region='Gulf',observed='2024-01-15T00:10',patch='C',age=2,radius=15)
        assert state()['setup']
        assert c.post(root+'/cases',json=record).status_code==401
        assert login('setup','manager').status_code==200
        assert state()['user']['role']=='admin'
        assert login('setup','second').status_code==409
        c.post(root+'/logout')
        assert login('signup','first').status_code==200
        assert state()['user']['role']=='user'
        assert c.post(root+'/cases',json=record).status_code==200
        assert state()['cases'][0]['owner']=='first'
        evidence=root+'/cases/1/evidence'
        alerts=root+'/alerts'
        assert c.get(alerts).status_code==403
        assert c.post(alerts+'/1/read').status_code==403
        assert c.post(evidence,data={'note':'  '}).status_code==422
        assert c.post(evidence,files={'file':('bad.exe',b'bad')}).status_code==422
        assert c.post(evidence,files={'file':('track.csv',b'lat,lon')},data={'note':'Track'}).status_code==200
        assert c.post(evidence,data={'note':'Field notes'}).status_code==200
        assert len(c.get(evidence).json())==2
        assert c.get(evidence+'/1').content==b'lat,lon'
        assert c.post(evidence+'/1/review').status_code==403
        url=root+'/cases/1/report'
        report=c.get(url)
        assert report.status_code==200 and report.content.startswith(b'%PDF-')
        assert 'attachment' in report.headers['content-disposition']
        with accounts.database() as db:
            assert db.execute('SELECT pdf FROM reports WHERE case_id=1').fetchone()[0]==report.content
        c.post(root+'/logout')
        assert c.get(url).status_code==401
        assert c.get(alerts).status_code==401
        assert c.get(evidence).status_code==401
        assert not state()['user']
        assert login('signup','second').status_code==200
        assert not state()['cases']
        assert c.get(evidence).status_code==404
        assert c.get(evidence+'/1').status_code==404
        assert c.post(evidence,data={'note':'wrong account'}).status_code==404
        assert c.get(url).status_code==404
        c.post(root+'/logout')
        assert login('login','manager').status_code==200
        assert state()['cases'][0]['owner']=='first'
        assert c.get(url).content==report.content
        assert state()['cases'][0]['generated_at']
        assert c.get(evidence+'/1').content==b'lat,lon'
        assert c.post(evidence+'/1/review').status_code==200
        assert c.get(evidence).json()[1]['reviewed_by']=='manager'
        inbox=c.get(alerts).json()
        assert {r['kind'] for r in inbox}=={'Investigation','AIS','Evidence','Report'},inbox
        assert state()['unread']==len(inbox)==5
        assert c.post(alerts+'/1/read').status_code==200
        assert state()['unread']==4
        for path in ['/alerts','/reports','/evidence','/image-summary']:
            assert 'id="app"' in c.get(path).text
        print('Evidence, alerts, role isolation and page routes passed')
        pdf=c.get('/api/report/C/2?radius=25').content
        assert pdf.startswith(b'%PDF-')
        assert c.get(root+'/archive/1/pdf').content==pdf
        assert state()['archive'][0]['kind']=='Gulf'
        import io
        from PIL import Image
        buf=io.BytesIO()
        page=Image.new('RGB',(1600,583),'white')
        for y in range(30,560,18):
            page.paste('black',(50,y,640,y+4))
        page.save(buf,'JPEG')
        before=len(state()['archive'])
        rejected=c.post('/api/investigate',files={'file':('scan.jpeg',buf.getvalue(),'image/jpeg')})
        assert rejected.status_code==422 and 'document' in rejected.json()['detail']
        assert len(state()['archive'])==before
        buf=io.BytesIO()
        Image.effect_noise((100,100),25).save(buf,'PNG')
        result=c.post('/api/investigate',files={'file':('test.png',buf.getvalue(),'image/png')}).json()
        assert result['archive_id']==2
        assert c.get(root+'/archive/2/image').json()==result
        assert c.get(root+'/archive/2/pdf').content.startswith(b'%PDF-')
        c.post(root+'/logout')
        login('login','second')
        assert not state()['archive']
        assert c.get(root+'/archive/2/image').status_code==404
        assert c.get(root+'/archive/1/pdf').status_code==404
        print('PDF generation, storage and permissions passed')
        print('Account setup, role checks, case access and logout passed')




def test_management():
    import os
    import httpx
    root='/api/workspace'
    password='test-credential'
    with TemporaryDirectory() as folder, patch.object(accounts,'DATABASE',Path(folder)/'test.sqlite3'), TestClient(app) as admin, TestClient(app) as member, patch.dict(os.environ,{'OPENROUTER_API_KEY':''}):
        def login(client,action,name,pw=password):
            return client.post(root+'/auth/'+action,json=dict(name=name,password=pw))
        def change(role,active):
            return admin.post(root+'/admin/users/member',json=dict(role=role,active=active))
        def assign(name,status='Under Review'):
            return admin.post(root+'/admin/cases/1',json=dict(status=status,investigator=name))
        def state(client):
            return client.get(root).json()
        assistant=root+'/assistant'
        question=dict(question='Explain the drift.',case_id=1)
        assert member.get(assistant).status_code==401
        assert login(admin,'setup','manager').is_success
        assert login(member,'signup','member').is_success
        assert admin.post(root+'/cases',json=dict(name='Private title',region='Gulf',description='Private notes',
            observed='2024-01-15T00:10',patch='C',age=2,radius=15)).is_success
        for url in ['/admin/users','/admin/activity']:
            assert member.get(root+url).status_code==403
            assert admin.get(root+url).is_success
        access=dict(role='admin',active=True)
        assert member.post(root+'/admin/users/member',json=access).status_code==403
        assert admin.post(root+'/admin/users/MANAGER',json=access).status_code==409
        assert member.post(root+'/admin/cases/1',json=dict(status='Closed')).status_code==403
        assert member.post(assistant,json=question).status_code==404
        assert assign('missing').status_code==422
        assert assign('member').is_success
        assert state(member)['cases'][0]['status']=='Under Review'
        assert member.get(root+'/cases/1/evidence').is_success
        assert member.get(root+'/cases/1/report').is_success
        assert not member.get(assistant).json()['configured']
        assert member.post(assistant,json=question).status_code==503
        with patch.dict(os.environ,{'OPENROUTER_API_KEY':'test-only'}), patch('api.httpx.post') as send:
            send.return_value=httpx.Response(200,request=httpx.Request('POST','https://example.com'),
                json={'choices':[{'message':{'content':'Sample answer'}}]})
            assert member.post(assistant,json=question).json()['answer']=='Sample answer'
            sent=send.call_args.kwargs['json']
            assert sent['model']=='openrouter/free' and 'top_tracks' in str(sent)
            assert 'Private notes' not in str(sent) and 'Private title' not in str(sent)
            assert admin.post(assistant,json={'question':'General guidance'}).is_success
            chats=root+'/chats'
            assert len(member.get(chats).json())==1
            assert admin.get(chats+'/1').status_code==404
            assert member.get(chats+'/1').json()[0]['answer']=='Sample answer'
            assert member.post(assistant,json=dict(question,chat_id=1)).is_success
            assert send.call_args.kwargs['json']['messages'][-2]['content']=='Sample answer'
            assert len(member.get(chats+'/1').json())==2
            send.return_value=httpx.Response(429)
            assert member.post(assistant,json={'question':'General guidance'}).status_code==429
        assert assign(None,'Resolved').is_success
        assert member.get(chats+'/1').status_code==404
        assert member.get(chats).json()==[]
        assert not state(member)['cases']
        assert member.get(root+'/cases/1/report').status_code==404
        assert change('admin',True).is_success
        assert state(member)['user'] is None
        assert login(member,'login','member').is_success
        assert state(member)['user']['role']=='admin'
        assert member.post(root+'/alerts/1/read').is_success
        assert state(admin)['unread']==state(member)['unread']+1
        assert admin.post(root+'/preferences',json=dict(display='Lead',muted=['Investigation','AIS','Report'])).is_success
        assert state(admin)['unread']==0 and state(admin)['user']['display']=='Lead'
        assert change('user',False).is_success
        assert state(member)['user'] is None
        assert login(member,'login','member').status_code==403
        assert assign('member').status_code==422
        assert change('user',True).is_success
        assert login(member,'login','member').is_success
        assert state(member)['user']['role']=='user'
        assert member.post(root+'/password',json=dict(previous='wrong',replacement='new-pw-123')).status_code==403
        assert member.post(root+'/password',json=dict(previous=password,replacement='new-pw-123')).is_success
        assert login(member,'login','member',password).status_code==401
        assert login(member,'login','member','new-pw-123').is_success
        logs=admin.get(root+'/admin/activity').json()
        assert 'new-pw-123' not in str(logs) and password not in str(logs)
        assert {'Changed account','Updated investigation','Downloaded report','Changed password'} <= {r['action'] for r in logs}
        for path in ['/admin','/activity','/investigations','/users','/assistant']:
            assert 'id="app"' in admin.get(path).text
        print('Administration, assignment access, preferences and simulated OpenRouter checks passed')


if __name__=='__main__':
    test_accounts()
    test_management()
