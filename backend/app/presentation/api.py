import asyncio,json,os
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import HTMLResponse,StreamingResponse,PlainTextResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from ..domain.models import RunInput,Decision
from ..application.engine import Engine,AGENTS,ACTIVE,FinalScopeError,FinalReviewUnavailable
from ..infrastructure.store import Store
from ..infrastructure.ollama import Ollama
from .report import describe_prompt,render_report

def create_app(store=None,provider=None):
    store=store or Store(); provider=provider or Ollama(); engine=Engine(store,provider)
    @asynccontextmanager
    async def lifespan(app):
        for r in store.list():
            if r['status'] in ACTIVE: r['status']='partial'; engine.event(r,'Interrumpido al reiniciar; disponible para reintento')
        yield
        tasks=list(engine.tasks.values())
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
    app=FastAPI(title='Crux AI',lifespan=lifespan)
    @app.middleware('http')
    async def guard(req,call_next):
        host=req.headers.get('host','').split(':')[0]
        allowed={'127.0.0.1','localhost','testserver'}
        if host not in allowed: return JSONResponse({'detail':'Host no permitido'},403)
        if req.method not in ('GET','HEAD','OPTIONS'):
            origin=req.headers.get('origin'); expected=str(req.base_url).rstrip('/')
            if origin and origin!=expected: return JSONResponse({'detail':'Origen no permitido'},403)
            if int(req.headers.get('content-length','0'))>150000: return JSONResponse({'detail':'Solicitud demasiado grande'},413)
            if req.headers.get('transfer-encoding'): return JSONResponse({'detail':'Transferencia no permitida'},400)
        return await call_next(req)
    def get(id):
        r=store.get(id)
        if not r: raise HTTPException(404,'Análisis no encontrado')
        return describe_prompt(r)
    def get_editable(id):
        r = get(id)
        if id in engine.finalizing:
            raise HTTPException(409, 'La auditoría final está en curso')
        return r
    @app.get('/health')
    async def health():
        try: await provider.models(); ollama='connected'
        except Exception: ollama='unavailable'
        return {'backend':'ok','ollama':ollama}
    @app.get('/api/v1/models')
    async def models():
        try: return await provider.models()
        except Exception: raise HTTPException(503,'Ollama no disponible. Ejecuta ollama serve y verifica modelos instalados.')
    @app.get('/api/v1/agents')
    def agents(): return list(AGENTS.values())
    @app.get('/api/v1/runs')
    def runs(): return [describe_prompt(run) for run in store.list()]
    @app.post('/api/v1/runs',status_code=202)
    async def start(inp:RunInput):
        try: return describe_prompt(engine.start(inp))
        except ValueError as e: raise HTTPException(400,str(e))
    @app.get('/api/v1/runs/{id}')
    def run(id:str): return get(id)
    @app.get('/api/v1/runs/{id}/events')
    async def events(id:str,request:Request):
        get(id)
        async def stream():
            try: cursor=max(0,int(request.headers.get('last-event-id','0')))
            except ValueError: cursor=0
            while not await request.is_disconnected():
                r=get(id)
                for e in r['events'][cursor:]:
                    yield f"id: {e['id']}\ndata: {json.dumps(e,ensure_ascii=False)}\n\n"; cursor=e['id']
                if r['status'] not in ACTIVE: yield 'event: done\ndata: {}\n\n'; break
                await asyncio.sleep(.5)
        return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-cache'})
    @app.post('/api/v1/runs/{id}/cancel')
    async def cancel(id:str):
        r=get(id)
        if r['status'] not in ACTIVE: raise HTTPException(409,'No está activo')
        task=engine.tasks.get(id)
        if task: task.cancel(); await asyncio.gather(task,return_exceptions=True)
        r=get(id)
        if r['status'] in ACTIVE: r['status']='cancelled'; engine.event(r,'Cancelado')
        return r
    @app.post('/api/v1/runs/{id}/retry')
    async def retry(id:str):
        r=get_editable(id)
        if r['status'] not in {'failed','partial','cancelled'} or id in engine.tasks: raise HTTPException(409,'No se puede reintentar')
        if r.get('retries',0)>=1 or engine.queue_full(): raise HTTPException(409,'Límite de reintentos o cola')
        r['retries']=1; r['status']='queued'; r['calls']=0; engine.event(r,'Reintento'); engine.launch(id); return r
    @app.patch('/api/v1/runs/{id}/recommendations/{fid}')
    async def decide(id:str,fid:str,decision:Decision):
        r=get_editable(id)
        if r['status'] in ACTIVE: raise HTTPException(409,'Análisis activo')
        f=next((f for f in r['findings'] if f['id']==fid),None)
        if not f: raise HTTPException(404,'Propuesta no encontrada')
        f['decision']=decision.decision; store.save(r); return r
    @app.post('/api/v1/runs/{id}/finalize')
    async def finalize(id:str):
        r=get_editable(id)
        if r['status'] in ACTIVE or not r['draft']: raise HTTPException(409,'Borrador no disponible')
        if engine.queue_full(): raise HTTPException(409,'Cola llena; espera a que termine otro análisis')
        try:
            return await engine.finalize(r)
        except FinalScopeError as exc:
            raise HTTPException(422, str(exc)) from exc
        except FinalReviewUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
    @app.get('/api/v1/runs/{id}/versions/{version}/download')
    def download(id:str,version:int):
        r=get(id); v=next((v for v in r['versions'] if v['number']==version),None)
        if not v: raise HTTPException(404,'Versión inexistente')
        filename = f"crux-prompt-{r['prompt_number']:04d}-v{version}.md"
        return PlainTextResponse(v['text'], media_type='text/markdown',
                                 headers={'Content-Disposition': f'attachment; filename="{filename}"'})
    @app.get('/api/v1/runs/{id}/report/download')
    def download_report(id: str):
        r = get(id)
        if not (r.get('draft') or r.get('plan') or r['findings']):
            raise HTTPException(409, 'El análisis todavía no tiene contenido para el informe')
        filename = f"crux-informe-{r['prompt_number']:04d}.html"
        return HTMLResponse(render_report(r), headers={
            'Content-Disposition': f'attachment; filename="{filename}"',
            'Cache-Control': 'no-store',
        })
    @app.delete('/api/v1/runs/{id}',status_code=204)
    async def delete(id:str):
        if get_editable(id)['status'] in ACTIVE: raise HTTPException(409,'Cancela primero')
        store.delete(id)
    app.mount('/',StaticFiles(directory=Path(__file__).resolve().parents[3]/'frontend',html=True),name='web')
    return app
