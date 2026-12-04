import asyncio,uuid
from pathlib import Path
from ..domain.models import RunInput,Plan,Report,Draft,Audit
from ..infrastructure.store import now
TEMPLATES=Path(__file__).resolve().parents[1]/'templates'
AGENTS={}
for line in (TEMPLATES/'agents.md').read_text().splitlines():
    if '|' in line:
        key,name,mission=line.split('|',2); AGENTS[key]={'id':key,'name':name,'mission':mission}
BASE=(TEMPLATES/'base.md').read_text()
ACTIVE={'queued','running'}

def final_text(r):
    if not r.get('draft'): raise ValueError('No existe borrador')
    accepted=[f for f in r['findings'] if f['decision']=='approved']
    extra='\n\n## Mejoras aprobadas expresamente\n'+'\n'.join(f"- {f['title']}: {f['description']}\n  - Criterio de aceptación: {f['acceptance']}" for f in accepted) if accepted else ''
    return r['draft']+extra

class Engine:
    def __init__(self,store,provider):
        self.store=store; self.provider=provider; self.tasks={}; self.lock=asyncio.Lock()
    def event(self,r,message):
        r['events'].append({'id':len(r['events'])+1,'time':now(),'message':message}); self.store.save(r)
    def start(self,inp):
        if any(a not in AGENTS for a in inp.agents): raise ValueError('Agente desconocido')
        if len(self.tasks)>=5: raise ValueError('Cola llena; espera o cancela un análisis')
        r={'id':str(uuid.uuid4()),'created':now(),'input':inp.model_dump(),'status':'queued','events':[],'reports':[],'findings':[],'versions':[],'draft':None,'plan':None,'audit':None,'error':None,'calls':0}
        self.event(r,'En cola'); self.launch(r['id']); return r
    def launch(self,id):
        task=asyncio.create_task(self.execute(id)); self.tasks[id]=task; task.add_done_callback(lambda _:self.tasks.pop(id,None))
    async def call(self,r,instructions,data,schema):
        if r['calls']>=10: raise ValueError('Presupuesto de llamadas agotado')
        r['calls']+=1; self.store.save(r)
        return await self.provider.structured(r['input']['model'],instructions,data,schema)
    async def execute(self,id):
        r=self.store.get(id)
        try:
            async with self.lock:
                async with asyncio.timeout(900):
                    r['status']='running'; self.event(r,'Analizando solicitud'); inp=r['input']; data={k:inp[k] for k in ('request','context','destination')}
                    if inp['mode']!='rapido':
                        limit=4 if inp['mode']=='profesional' else 6
                        if not r['plan']:
                            plan=await self.call(r,'Identifica objetivo, requisitos explícitos y faltantes. Selecciona especialistas pertinentes del catálogo por ID.',{**data,'catalogue':AGENTS,'max_agents':limit},Plan)
                            r['plan']=plan.model_dump()
                            selected=list(dict.fromkeys(inp['agents'] or plan.agents)); r['selected']=[a for a in selected if a in AGENTS][:limit] or ['requisitos','prompts']; self.event(r,'Equipo seleccionado')
                        for aid in r['selected']:
                            if any(x['agent']==aid and x['status']=='completed' for x in r['reports']): continue
                            r['reports']=[x for x in r['reports'] if x['agent']!=aid]; self.event(r,'Ejecutando '+AGENTS[aid]['name'])
                            try:
                                result=await self.call(r,AGENTS[aid]['mission']+' Presenta hallazgos como propuestas no aprobadas. Cita evidencia textual o declara supuesto.',data,Report)
                                r['reports'].append({'agent':aid,'status':'completed','report':result.model_dump()})
                                for f in result.findings: r['findings'].append({**f.model_dump(),'id':str(uuid.uuid4()),'agent':aid,'decision':'pending'})
                            except asyncio.CancelledError: raise
                            except Exception as e: r['reports'].append({'agent':aid,'status':'failed','error':type(e).__name__})
                            self.event(r,'Resultado registrado: '+aid)
                    if not r['draft']:
                        draft=await self.call(r,BASE,data,Draft); r['draft']=draft.prompt; self.event(r,'Borrador generado')
                    if inp['mode']!='rapido' and not r['audit']:
                        try:
                            a=await self.call(r,'Audita el borrador frente a la entrada original. Indica omisiones y riesgos; no inventes requisitos.',{**data,'draft':r['draft']},Audit); r['audit']=a.model_dump()
                        except Exception: r['audit']={'omissions':[],'warnings':['Auditoría no completada']}
                    r['status']='partial' if any(x['status']=='failed' for x in r['reports']) else 'awaiting_approval'; self.event(r,'Revisa el borrador y las propuestas')
        except asyncio.CancelledError:
            r['status']='cancelled'; self.event(r,'Cancelado'); raise
        except Exception as e:
            r['status']='partial' if r['draft'] or r['reports'] else 'failed'; r['error']=type(e).__name__; self.event(r,'Error: comprueba Ollama, modelo y límites; '+type(e).__name__)
