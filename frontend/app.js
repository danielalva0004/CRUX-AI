const $=id=>document.getElementById(id);let current=null,source=null;
const finalizing = new Set();
const statusLabels = {
    queued: 'En cola', running: 'En análisis', awaiting_approval: 'Pendiente de aprobación',
    completed: 'Completado', partial: 'Parcial', failed: 'Fallido', cancelled: 'Cancelado',
};
const decisionLabels = {pending: 'Pendiente', approved: 'Aprobada', rejected: 'Rechazada'};
const priorityLabels = {critical: 'Crítica', high: 'Alta', medium: 'Media', optional: 'Opcional'};
const certaintyLabels = {observed: 'Observación', inferred: 'Inferencia', proposed: 'Propuesta'};
const promptLabel = run => 'Prompt #' + String(run.prompt_number).padStart(4, '0');
const el=(tag,text)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;return x};
async function api(path,method='GET',body){const r=await fetch('/api/v1'+path,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});if(!r.ok){const d=await r.json().catch(()=>({}));throw Error(typeof d.detail==='string'?d.detail:`Error ${r.status}`)}return r.status===204?null:r.json()}
function err(e){$('error').textContent=e.message||String(e)}
function button(text,fn,parent){const b=el('button',text);b.type='button';b.onclick=async()=>{try{$('error').textContent='';await fn()}catch(e){err(e)}};parent.append(b);return b}
async function models(){try{const items=await api('/models');$('model').replaceChildren(...items.map(m=>new Option(m.name,m.name)));$('health').textContent=items.length?'Ollama conectado':'Ollama sin modelos';$('submit').disabled=!items.length}catch(e){$('health').textContent='Ollama desconectado';$('submit').disabled=true;err(e)}}
async function history() {
    const items = await api('/runs');
    $('history').replaceChildren();
    for (const run of items) {
        button(`${promptLabel(run)} · ${run.title} · ${statusLabels[run.status]}`, () => open(run.id), $('history'));
    }
}
function section(title,parent){const a=el('article');a.append(el('h2',title));parent.append(a);return a}
async function saveFinal(run) {
    const { id } = run;
    finalizing.add(id);
    render(run);
    try {
        run = await api(`/runs/${id}/finalize`, 'POST');
        await history();
    } catch (error) {
        if (current === id) err(error);
    } finally {
        finalizing.delete(id);
        render(run);
    }
}
function renderVersion(version, parent, id) {
    const panel = section('Versión ' + version.number, parent);
    const audit = version.final_audit;
    if (audit) {
        panel.append(el('p', audit.corrected
            ? 'Auditoría final completada tras corregir el borrador.'
            : 'Auditoría final completada.'));
        for (const warning of audit.warnings) panel.append(el('p', warning));
    } else {
        panel.append(el('p', 'Versión guardada antes de incorporar la auditoría final.'));
    }
    panel.append(el('pre', version.text));
    button('Copiar', () => navigator.clipboard.writeText(version.text), panel);
    const link = el('a', ' Descargar .md');
    link.href = `/api/v1/runs/${id}/versions/${version.number}/download`;
    panel.append(link);
}
function renderBrief(run, parent) {
    if (run.explanation) {
        const overview = section('Explicación del borrador base', parent);
        const details = el('dl');
        for (const [label, value] of [
            ['Qué hace', run.explanation.purpose],
            ['Cómo funciona', run.explanation.approach],
            ['Resultado esperado', run.explanation.output],
        ]) {
            details.append(el('dt', label), el('dd', value));
        }
        overview.append(details);
    }
    const explicit = run.plan?.requirements ?? run.requirements ?? [];
    if (run.plan || explicit.length) {
        const requirements = section('Objetivo y requisitos', parent);
        if (run.plan) requirements.append(el('p', run.plan.objective));
        for (const text of explicit) requirements.append(el('p', '• ' + text));
    }
    const missing = run.plan?.missing ?? run.missing ?? [];
    if (missing.length) {
        const list = el('ul');
        for (const text of missing) list.append(el('li', text));
        section('Información pendiente', parent).append(list);
    }
}
function renderFinding(run, finding, parent, editable) {
    const panel = section(finding.title, parent);
    const origin = finding.agent || 'Modo rápido';
    panel.append(
        el('small', `${origin} · ${certaintyLabels[finding.certainty]} · ${priorityLabels[finding.priority]} · ${decisionLabels[finding.decision]}`),
        el('p', finding.description),
    );
    if (finding.recommendation) panel.append(el('p', 'Recomendación: ' + finding.recommendation));
    if (finding.reason) panel.append(el('p', 'Motivo: ' + finding.reason));
    panel.append(el('p', 'Evidencia declarada: ' + finding.evidence), el('p', 'Criterio: ' + finding.acceptance));
    if (editable) {
        for (const [decision, label] of [['approved', 'Aprobar'], ['rejected', 'Rechazar'], ['pending', 'Dejar pendiente']]) {
            button(label, async () => {
                render(await api(`/runs/${run.id}/recommendations/${finding.id}`, 'PATCH', {decision}));
            }, panel);
        }
    }
}
function render(run) {
    if (current !== run.id) return;
    $('report').hidden = false;
    $('editor').hidden = true;
    $('prompt-title').textContent = `${promptLabel(run)} · ${run.title}`;
    $('status').textContent = statusLabels[run.status];
    const result = $('result');
    const actions = $('actions');
    result.replaceChildren();
    actions.replaceChildren();

    const active = ['queued', 'running'].includes(run.status);
    const auditing = finalizing.has(run.id);
    const editable = !active && !auditing;
    if (active) button('Cancelar', async () => render(await api(`/runs/${run.id}/cancel`, 'POST')), actions);
    if (editable && ['failed', 'partial', 'cancelled'].includes(run.status) && !run.retries) {
        button('Reintentar', async () => {
            await api(`/runs/${run.id}/retry`, 'POST');
            await open(run.id);
        }, actions);
    }
    if (!active && run.draft) {
        const label = auditing ? 'Auditando versión…' : 'Auditar y guardar versión final';
        button(label, () => saveFinal(run), actions).disabled = auditing;
    }
    if (run.draft || run.plan || run.findings.length) {
        const link = el('a', 'Descargar informe visual');
        link.href = `/api/v1/runs/${run.id}/report/download`;
        actions.append(link);
        button('Imprimir informe', () => window.print(), actions);
    }
    if (editable) {
        button('Eliminar', async () => {
            if (confirm('¿Eliminar este análisis y sus versiones?')) {
                await api(`/runs/${run.id}`, 'DELETE');
                reset();
                await history();
            }
        }, actions);
    }

    renderBrief(run, result);
    const progress = section('Progreso', result);
    progress.append(el('p', run.events.map(event => event.message).join(' · ')),
        el('small', `Invocaciones del análisis: ${run.calls}`));
    if (run.error) progress.append(el('p', run.error));
    for (const report of run.reports) {
        const panel = section(report.agent + ' · ' + statusLabels[report.status], result);
        panel.append(el('p', report.report?.summary || report.error));
        for (const limit of report.report?.limitations || []) panel.append(el('small', limit));
    }
    for (const finding of run.findings) renderFinding(run, finding, result, editable);
    if (run.draft) {
        const draft = section('Borrador base', result);
        draft.append(el('pre', run.draft));
        button('Copiar borrador', () => navigator.clipboard.writeText(run.draft), draft);
    }
    if (run.audit) {
        const audit = section('Auditoría del borrador', result);
        const notes = [...run.audit.omissions, ...run.audit.warnings];
        for (const text of notes) audit.append(el('p', text));
        if (!notes.length) audit.append(el('p', 'El auditor no reportó observaciones.'));
    }
    for (const version of run.versions) renderVersion(version, result, run.id);
}
async function open(id){source?.close();current=id;const r=await api('/runs/'+id);render(r);if(['queued','running'].includes(r.status)){source=new EventSource(`/api/v1/runs/${id}/events`);source.onmessage=async()=>{try{render(await api('/runs/'+id))}catch(e){err(e)}};source.addEventListener('done',async()=>{source.close();try{render(await api('/runs/'+id));await history()}catch(e){err(e)}});source.onerror=()=>{if(current===id)err('Conexión de progreso interrumpida; vuelve a abrir el análisis.')}}}
function reset(){source?.close();current=null;$('editor').hidden=false;$('report').hidden=true;$('error').textContent=''}
$('new').onclick=reset;$('refresh').onclick=models;$('form').onsubmit=async e=>{e.preventDefault();try{$('error').textContent='';const agents=[...document.querySelectorAll('#agents input:checked')].map(x=>x.value);const r=await api('/runs','POST',{request:$('request').value,context:$('context').value,project:$('project').value,model:$('model').value,mode:$('mode').value,destination:$('destination').value,agents});await open(r.id);await history()}catch(e){err(e)}};
$('file').onchange=async e=>{try{const f=e.target.files[0];if(!f)return;if(!/\.(txt|md|json)$/i.test(f.name)||f.size>64000)throw Error('Solo archivos de texto de hasta 64 KB');const t=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());if(t.includes('\0'))throw Error('Archivo no válido');const combined=$('context').value+'\n'+t;if(combined.length>16000)throw Error('Contexto máximo: 16000 caracteres');$('context').value=combined}catch(e){err(e)}};
(async()=>{await models();await history();for(const a of await api('/agents')){const l=el('label');const c=el('input');c.type='checkbox';c.value=a.id;l.append(c,document.createTextNode(a.name));$('agents').append(l)}})().catch(err);
