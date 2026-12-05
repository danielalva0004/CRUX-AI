from html import escape


STATUS = {
    'queued': 'En cola',
    'running': 'En análisis',
    'awaiting_approval': 'Pendiente de aprobación',
    'completed': 'Completado',
    'partial': 'Parcial',
    'failed': 'Fallido',
    'cancelled': 'Cancelado',
}
DECISIONS = {'pending': 'Pendiente', 'approved': 'Aprobada', 'rejected': 'Rechazada'}
PRIORITIES = {'critical': 'Crítica', 'high': 'Alta', 'medium': 'Media', 'optional': 'Opcional'}
CERTAINTY = {'observed': 'Observación', 'inferred': 'Inferencia', 'proposed': 'Propuesta'}


def describe_prompt(run):
    title = ' '.join((run.get('title') or '').split())
    if not title:
        entry = run['input']
        title = ' '.join((entry.get('project', '').strip() or entry['request']).split())
        if len(title) > 100:
            title = title[:99].rstrip() + '…'
    run['title'] = title or 'Prompt sin título'
    if run.get('draft') and not run.get('explanation'):
        run['explanation'] = {
            'purpose': (run.get('plan') or {}).get('objective') or run['title'],
            'approach': 'Organiza el objetivo, las tareas y las restricciones para guiar a la IA de destino.',
            'output': 'Una instrucción en Markdown que se puede revisar, guardar y llevar a otra IA.',
        }
    return run


def _list_section(heading, entries):
    if not entries:
        return ''
    items = ''.join(f'<li>{escape(text)}</li>' for text in entries)
    return f'<section><h2>{heading}</h2><ul>{items}</ul></section>'


def _recommendation(finding):
    decision = DECISIONS[finding['decision']]
    priority = PRIORITIES[finding['priority']]
    certainty = CERTAINTY[finding['certainty']]
    origin = escape(finding.get('agent') or 'Modo rápido')
    reason = f'<p><strong>Motivo</strong> {escape(finding["reason"])}</p>' if finding.get('reason') else ''
    recommendation = finding.get('recommendation')
    action = f'<p><strong>Recomendación</strong> {escape(recommendation)}</p>' if recommendation else ''
    return f'''<article>
      <h3>{escape(finding['title'])}</h3>
      <p>{origin} · {certainty} · {decision} · Prioridad {priority.lower()}</p>
      <p>{escape(finding['description'])}</p>
      {action}
      {reason}
      <p><strong>Criterio de aceptación</strong> {escape(finding['acceptance'])}</p>
      <p><strong>Evidencia declarada</strong> {escape(finding['evidence'])}</p>
    </article>'''


def _specialists(run):
    reports = {report['agent']: report for report in run['reports']}
    selected = run.get('selected') or reports
    if not selected:
        return ''
    items = []
    for agent in selected:
        report = reports.get(agent, {})
        status = STATUS.get(report.get('status'), 'Sin resultado registrado')
        overview = report.get('report') or {}
        summary = f'<p>{escape(overview["summary"])}</p>' if overview.get('summary') else ''
        limitations = _list_section('Limitaciones', overview.get('limitations', []))
        items.append(f'<article><h3>{escape(agent)} · {status}</h3>{summary}{limitations}</article>')
    return '<section><h2>Especialistas</h2>' + ''.join(items) + '</section>'


def render_report(run):
    title = escape(run['title'])
    number = run['prompt_number']
    status = STATUS[run['status']]
    plan = run.get('plan') or {}
    objective = plan.get('objective')
    explanation = run.get('explanation')
    details = ''
    if explanation:
        details = f'''<section><h2>Explicación del borrador base</h2><dl>
            <dt>Qué hace</dt><dd>{escape(explanation['purpose'])}</dd>
            <dt>Cómo funciona</dt><dd>{escape(explanation['approach'])}</dd>
            <dt>Resultado esperado</dt><dd>{escape(explanation['output'])}</dd>
          </dl></section>'''
    objective_html = f'<p><strong>Objetivo</strong> {escape(objective)}</p>' if objective else ''
    requirements = _list_section('Requisitos identificados', plan.get('requirements', run.get('requirements', [])))
    missing = _list_section('Información pendiente', plan.get('missing', run.get('missing', [])))
    recommendations = ''.join(_recommendation(finding) for finding in run['findings'])
    if not recommendations:
        recommendations = '<p>El análisis no registró recomendaciones.</p>'
    specialists = _specialists(run)
    return f'''<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
  <title>Informe del prompt #{number:04d} · {title}</title>
  <style>
    body {{ margin: 0; color: #000; background: #fff; font: 1rem/1.55 system-ui, sans-serif; }}
    main {{ max-width: 54rem; margin: auto; padding: 2rem 1.1rem; }}
    header {{ border-bottom: 2px solid; padding-bottom: 1rem; }}
    section {{ margin-top: 1.6rem; }}
    h1 {{ font-size: clamp(1.8rem, 5vw, 3rem); line-height: 1.15; overflow-wrap: anywhere; }}
    h2, h3 {{ margin-bottom: .5rem; }}
    h3 {{ overflow-wrap: anywhere; }}
    dt {{ font-weight: 700; }}
    dd {{ margin: 0 0 .7rem; }}
    article {{ border: 1px solid; padding: .15rem 1rem; margin-bottom: .9rem; overflow-wrap: anywhere; }}
    @media print {{ article {{ break-inside: avoid; }} }}
  </style>
</head>
<body>
<main>
  <header><p>CRUX AI · Prompt #{number:04d}</p><h1>{title}</h1><p>{status}</p>{objective_html}</header>
  {details}
  {requirements}
  {missing}
  {specialists}
  <section><h2>Recomendaciones y decisiones</h2>{recommendations}</section>
</main>
</body>
</html>
'''
