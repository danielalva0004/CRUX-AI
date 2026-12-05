import time
import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from fastapi.testclient import TestClient
from backend.app.presentation.api import create_app
from backend.app.infrastructure.store import Store
from backend.app.domain.models import Plan,Report,Draft,PromptDraft,Audit,FinalAudit

def prompt_draft(text, *, requirements=(), missing=(), recommendations=()):
    return PromptDraft(
        prompt=text,
        title='Sitio web del restaurante',
        explanation={
            'purpose': 'Presentar el restaurante.',
            'approach': 'Organiza el contenido y los criterios de revisión.',
            'output': 'Un plan para el sitio.',
        },
        requirements=list(requirements),
        missing=list(missing),
        recommendations=list(recommendations),
    )

class Fake:
    def __init__(self): self.calls=[]
    async def models(self): return [{'name':'test-model'}]
    async def structured(self,model,instructions,data,schema,*,preserve_context=False):
        self.calls.append(schema.__name__)
        if schema==Plan: return Plan(objective='Restaurante',requirements=['Aplicación web'],missing=[],agents=['backend','frontend'])
        if schema == Report:
            return Report(summary='Análisis', findings=[dict(
                title='Reservas', description='El flujo de reservas no está definido.',
                recommendation='Añadir reservas', reason='Facilita la organización de horarios.',
                priority='medium', acceptance='Reserva confirmada', certainty='proposed', evidence='Supuesto',
            )], limitations=[])
        if schema==Audit: return Audit(omissions=[],warnings=[])
        if schema is FinalAudit:
            return schema(omissions=[], violations=[], warnings=[])
        if schema is PromptDraft:
            return prompt_draft('Crea una aplicación web para restaurante.')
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
        assert fake.calls==['Plan','Report','Report','PromptDraft','Audit']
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
        assert fake.calls==['PromptDraft']
        assert not r['reports']


class ScopeProvider(Fake):
    def __init__(self, correction=None, offline=False):
        super().__init__()
        self.correction = correction
        self.offline = offline
        self.reviewed = []

    async def structured(self, model, instructions, data, schema, *, preserve_context=False):
        if schema is Plan:
            return Plan(
                objective='Restaurante',
                requirements=['Aplicación web para restaurante'],
                missing=[],
                agents=['requisitos'],
            )
        if schema is Report:
            findings = [
                dict(title=title, description=f'Se puede ampliar el flujo con {title.lower()}.',
                     recommendation=f'Añadir {title.lower()}', reason='Considerar el flujo de atención.',
                     priority='medium', acceptance='Función disponible',
                     certainty='proposed', evidence='Supuesto')
                for title in ('Pedidos', 'Reservas', 'Inventario')
            ]
            return Report(summary='Propuestas', findings=findings, limitations=[])
        if schema is Draft:
            if 'review' in data and self.correction is not None:
                return Draft(prompt=self.correction)
            return Draft(prompt='Crea una aplicación web para restaurante con reservas de mesa.')
        if schema is PromptDraft:
            return prompt_draft('Crea una aplicación web para restaurante con reservas de mesa.')
        if schema is FinalAudit:
            if self.offline:
                raise TimeoutError
            self.reviewed.append(data)
            candidate = data['candidate']
            violations = ['Las reservas necesitan aprobación.'] if 'reservas' in candidate else []
            return schema(omissions=[], violations=violations, warnings=[])
        return await super().structured(model, instructions, data, schema)


def start_restaurant(client):
    response = client.post('/api/v1/runs', json={
        'request': 'Quiero crear una aplicación web para un restaurante',
        'model': 'test-model',
    })
    assert response.status_code == 202
    run_url = '/api/v1/runs/' + response.json()['id']
    for _ in range(100):
        run = client.get(run_url).json()
        if run['status'] == 'awaiting_approval':
            return run_url, run
        time.sleep(.02)
    raise AssertionError(f'El análisis no quedó listo: {run["status"]}')


def test_finalization_corrects_the_candidate_and_audits_the_download(tmp_path):
    fake = ScopeProvider(correction='Crea una aplicación web para restaurante.')
    with TestClient(create_app(Store(tmp_path / 'crux.db'), fake)) as client:
        run_url, run = start_restaurant(client)
        findings = {finding['title']: finding['id'] for finding in run['findings']}
        for title, decision in [('Pedidos', 'approved'), ('Reservas', 'rejected')]:
            response = client.patch(
                f'{run_url}/recommendations/{findings[title]}', json={'decision': decision},
            )
            assert response.status_code == 200

        response = client.post(f'{run_url}/finalize')
        assert response.status_code == 200
        saved = response.json()
        version, = saved['versions']
        assert 'restaurante' in version['text']
        assert 'Añadir pedidos' in version['text']
        assert 'reservas' not in version['text'].lower()
        assert 'inventario' not in version['text'].lower()
        assert version['decisions'][findings['Reservas']] == 'rejected'
        assert version['decisions'][findings['Inventario']] == 'pending'
        assert 'reservas' in saved['draft']
        assert len(fake.reviewed) == 2
        assert fake.reviewed[-1]['candidate'] == version['text']
        assert client.get(f'{run_url}/versions/1/download').text == version['text']
        assert client.post(f'{run_url}/finalize').json()['versions'] == [version]
        assert len(fake.reviewed) == 2


def test_finalization_blocks_a_violation_that_survives_correction(tmp_path):
    fake = ScopeProvider(correction='Crea una aplicación web para restaurante con reservas de mesa.')
    with TestClient(create_app(Store(tmp_path / 'crux.db'), fake)) as client:
        run_url, _ = start_restaurant(client)

        response = client.post(f'{run_url}/finalize')

        assert response.status_code == 422
        assert 'reservas' in response.json()['detail']
        assert len(fake.reviewed) == 2
        assert client.get(run_url).json()['versions'] == []
        assert client.get(f'{run_url}/versions/1/download').status_code == 404


def test_finalization_preserves_previous_version_if_auditor_is_unavailable(tmp_path):
    fake = ScopeProvider(correction='Crea una aplicación web para restaurante.')
    with TestClient(create_app(Store(tmp_path / 'crux.db'), fake)) as client:
        run_url, run = start_restaurant(client)
        response = client.post(f'{run_url}/finalize')
        assert response.status_code == 200
        original, = response.json()['versions']
        finding = next(f for f in run['findings'] if f['title'] == 'Pedidos')
        client.patch(f'{run_url}/recommendations/{finding["id"]}', json={'decision': 'approved'})
        fake.offline = True

        response = client.post(f'{run_url}/finalize')

        assert response.status_code == 503
        assert client.get(run_url).json()['versions'] == [original]
        assert client.get(f'{run_url}/versions/1/download').text == original['text']


def test_legacy_download_is_preserved_when_finalizing_again(tmp_path):
    store = Store(tmp_path / 'crux.db')
    fake = ScopeProvider(correction='Crea una aplicación web para restaurante.')
    with TestClient(create_app(store, fake)) as client:
        run_url, run = start_restaurant(client)
        old_version = {
            'number': 1,
            'text': run['draft'],
            'decisions': {finding['id']: 'pending' for finding in run['findings']},
            'date': run['created'],
            'model': 'test-model',
            'template': 'v1',
        }
        run['versions'].append(old_version)
        run['status'] = 'completed'
        store.save(run)

        result = client.post(f'{run_url}/finalize')

        assert result.status_code == 200
        old, audited = result.json()['versions']
        assert old == old_version
        assert audited['number'] == 2
        assert 'reservas' not in audited['text']
        assert client.get(f'{run_url}/versions/1/download').text == old_version['text']


def test_finalization_guards_the_decision_snapshot(tmp_path):
    class PausedReview(ScopeProvider):
        entered = Event()
        release = Event()

        async def structured(self, model, instructions, data, schema, *, preserve_context=False):
            if schema is FinalAudit and not self.entered.is_set():
                self.entered.set()
                if not await asyncio.to_thread(self.release.wait, 5):
                    raise TimeoutError
            return await super().structured(
                model, instructions, data, schema, preserve_context=preserve_context,
            )

    fake = PausedReview(correction='Crea una aplicación web para restaurante.')
    with TestClient(create_app(Store(tmp_path / 'crux.db'), fake)) as client:
        run_url, run = start_restaurant(client)
        finding = next(f for f in run['findings'] if f['title'] == 'Pedidos')
        with ThreadPoolExecutor(max_workers=1) as worker:
            first = worker.submit(client.post, f'{run_url}/finalize')
            try:
                assert fake.entered.wait(3)
                assert client.post(f'{run_url}/finalize').status_code == 409
                assert client.patch(
                    f'{run_url}/recommendations/{finding["id"]}', json={'decision': 'approved'},
                ).status_code == 409
                assert client.delete(run_url).status_code == 409
            finally:
                fake.release.set()
            response = first.result(timeout=5)

        assert response.status_code == 200
        version, = response.json()['versions']
        assert version['decisions'][finding['id']] == 'pending'


def test_quick_mode_delivers_a_numbered_prompt_and_separate_report(tmp_path):
    class QuickReview(Fake):
        async def structured(self, model, instructions, data, schema, *, preserve_context=False):
            if schema is PromptDraft:
                return prompt_draft(
                    'Diseña un sitio web informativo para el restaurante.',
                    requirements=['Sitio web para el restaurante'],
                    missing=['Horarios de atención'],
                    recommendations=[{
                        'title': '<img src=x>',
                        'description': 'Falta una forma de consultar disponibilidad.',
                        'recommendation': 'Añadir reservas en línea.',
                        'reason': 'El visitante puede consultar disponibilidad.',
                        'priority': 'medium',
                        'acceptance': 'El visitante puede seleccionar un horario.',
                        'certainty': 'proposed',
                        'evidence': 'Sugerencia de alcance',
                    }],
                )
            return await super().structured(
                model, instructions, data, schema, preserve_context=preserve_context,
            )

    path = tmp_path / 'crux.db'
    with TestClient(create_app(Store(path), QuickReview())) as client:
        response = client.post('/api/v1/runs', json={
            'request': 'Quiero una web para mi restaurante',
            'model': 'test-model',
            'mode': 'rapido',
        })
        assert response.status_code == 202
        assert response.json()['prompt_number'] == 1
        run_url = '/api/v1/runs/' + response.json()['id']
        for _ in range(100):
            run = client.get(run_url).json()
            if run['status'] == 'awaiting_approval':
                break
            time.sleep(.02)
        assert run['status'] == 'awaiting_approval'
        assert run['calls'] == 1
        assert run['title'] == 'Sitio web del restaurante'
        assert run['explanation']['output'] == 'Un plan para el sitio.'
        assert run['requirements'] == ['Sitio web para el restaurante']
        assert run['missing'] == ['Horarios de atención']
        recommendation, = run['findings']
        assert recommendation['decision'] == 'pending'
        assert recommendation['agent'] is None

        report = client.get(f'{run_url}/report/download')
        assert report.status_code == 200
        assert 'Prompt #0001' in report.text
        assert 'Sitio web para el restaurante' in report.text
        assert 'Horarios de atención' in report.text
        assert 'El visitante puede consultar disponibilidad.' in report.text
        assert '&lt;img src=x&gt;' in report.text and '<img src=x>' not in report.text

        version, = client.post(f'{run_url}/finalize').json()['versions']
        markdown = client.get(f'{run_url}/versions/1/download')
        assert markdown.text == version['text']
        assert 'reservas' not in markdown.text
        assert 'crux-prompt-0001-v1.md' in markdown.headers['content-disposition']

        response = client.patch(f'{run_url}/recommendations/{recommendation["id"]}', json={
            'decision': 'approved',
        })
        assert response.status_code == 200
        assert client.post(f'{run_url}/finalize').status_code == 200
        approved_markdown = client.get(f'{run_url}/versions/2/download').text
        assert 'Añadir reservas en línea.' in approved_markdown
        assert 'El visitante puede consultar disponibilidad.' not in approved_markdown

    assert Store(path).get(run['id'])['prompt_number'] == 1


def test_prompt_numbers_backfill_existing_runs_without_recycling(tmp_path):
    path = tmp_path / 'legacy.db'
    def record(id, created):
        return {'id': id, 'created': created, 'draft': 'Texto histórico'}

    first = record('first', '2026-01-01T00:00:00Z')
    second = record('second', '2026-01-02T00:00:00Z')
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE runs (id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL)')
        db.executemany('INSERT INTO runs VALUES (?,?,?)', [
            (run['id'], run['created'], json.dumps(run)) for run in (second, first)
        ])

    store = Store(path)
    assert store.get('first') == {**first, 'prompt_number': 1}
    assert store.get('second') == {**second, 'prompt_number': 2}
    for _ in range(2):
        store.save(store.get('first'))
    store.delete('second')
    store = Store(path)
    created = record('new', '2026-01-03T00:00:00Z')
    store.save(created)
    assert store.get('new') == {**created, 'prompt_number': 3}
    assert {run['prompt_number'] for run in store.list()} == {1, 3}
