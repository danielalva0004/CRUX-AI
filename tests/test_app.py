import time
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.infrastructure.store import Store
from backend.app.domain.models import Plan,Report,Draft,Audit
class Fake:
    def __init__(self): self.calls=[]
    async def models(self): return [{'name':'test-model'}]
    async def structured(self,model,instructions,data,schema):
        self.calls.append(schema.__name__)
        if schema==Plan: return Plan(objective='Restaurante',requirements=['Aplicación web'],missing=[],agents=['backend','frontend'])
        if schema==Report: return Report(summary='Análisis',findings=[dict(title='Reservas',description='Añadir reservas',priority='medium',acceptance='Reserva confirmada',certainty='proposed',evidence='Supuesto')],limitations=[])
        if schema==Audit: return Audit(omissions=[],warnings=[])
        return Draft(prompt='Crea una aplicación web para restaurante.')
def test_flow(tmp_path):
    fake=Fake(); store=Store(tmp_path/'test.db')
    with TestClient(create_app(store,fake)) as c:
        assert c.get('/api/v1/models').json()[0]['name']=='test-model'
        r=c.post('/api/v1/runs',json={'request':'Restaurante','model':'test-model','mode':'multiagente'}).json(); id=r['id']
        for _ in range(100):
            r=c.get('/api/v1/runs/'+id).json()
            if r['status']=='awaiting_approval':break
            time.sleep(.02)
        assert fake.calls==['Plan','Report','Report','Draft','Audit']
        assert len(r['reports'])==2
        v=c.post(f'/api/v1/runs/{id}/finalize').json()['versions'][0]; assert 'reservas' not in v['text']
        f=r['findings'][0]['id']; c.patch(f'/api/v1/runs/{id}/recommendations/{f}',json={'decision':'approved'})
        v2=c.post(f'/api/v1/runs/{id}/finalize').json()['versions'][1]; assert 'Añadir reservas' in v2['text']
        assert c.get(f'/api/v1/runs/{id}/versions/2/download').text==v2['text']
        assert c.post('/api/v1/runs',headers={'origin':'https://evil.example'},json={}).status_code==403
    assert Store(tmp_path/'test.db').get(id)['versions'][0]['text']==v['text']

def test_quick(tmp_path):
    fake=Fake()
    with TestClient(create_app(Store(tmp_path/'q.db'),fake)) as c:
        id=c.post('/api/v1/runs',json={'request':'Restaurante','model':'test-model','mode':'rapido'}).json()['id']
        for _ in range(100):
            r=c.get('/api/v1/runs/'+id).json()
            if r['status']=='awaiting_approval': break
            time.sleep(.02)
        assert fake.calls==['Draft']
        assert not r['reports']
