<p align="center"><img src="frontend/icon.svg" width="88" alt="Cruz geométrica de Crux AI"></p>

# Crux AI

**De una idea a un prompt preciso.** Estudio local de ingeniería de prompts y análisis multiagente. Interfaz en español, blanco y negro, con una cruz geométrica que simboliza la convergencia de perspectivas.

## Estado: primera versión funcional de alcance reducido

- Integración HTTP nativa con Ollama, modelos instalados y salidas JSON validadas.
- Modos rápido, profesional y multiagente; catálogo de 22 especialistas y selección manual o por modelo.
- Llamadas separadas y secuenciales, progreso SSE, cancelación, un reintento por ejecución y persistencia SQLite.
- Informe, borrador base, decisiones, auditoría del borrador, versiones, copia y descarga Markdown.
- Adjuntos de texto incorporados como contexto, impresión del informe y eliminación confirmada.

No es la implementación completa de `docs/requisitos-originales.md`. No se ha verificado inferencia real: el entorno de desarrollo no tiene Ollama instalado. No exponer en Internet; diseñado para un usuario local.

## Instalación en Ubuntu

Requiere Python 3.11+ y Ollama instalado. Instala Ollama siguiendo https://ollama.com/download/linux. Selecciona un modelo compatible con tu RAM y que admita salida estructurada. Ejemplo orientativo para probar con un modelo pequeño (la capacidad y calidad varían):

```bash
ollama pull qwen2.5:1.5b
ollama list
```

Si el servicio no se encuentra activo, ejecuta `ollama serve` en otra terminal. No inicies una segunda instancia si ya está funcionando.

Desde la raíz del repositorio:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Abre http://127.0.0.1:8000. El frontend se sirve desde FastAPI; no requiere Node, CDN ni servidor frontend aparte. Los modelos se seleccionan en pantalla. El modo rápido consume menos recursos. Un modelo de 1.5B puede fallar en tareas complejas; no se garantiza compatibilidad.

Variables opcionales: `OLLAMA_URL`, `OLLAMA_TIMEOUT`, `CRUX_DB` (ver `.env.example`). Para cargarlas explícitamente: `set -a; source .env; set +a`. No se cargan automáticamente. La base de datos se crea en `data/crux.sqlite3`.

## Pruebas

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Resultado en entorno de creación: 2 pruebas aprobadas con proveedor simulado. `node --check frontend/app.js` y compilación Python correctos. No se ejecutaron pruebas de inferencia real ni de navegador automatizado. Para comprobar Ollama: `curl http://127.0.0.1:11434/api/tags`; después ejecutar un análisis rápido y otro multiagente desde la interfaz. Revisa que el borrador conserve la intención y que las mejoras aprobadas se exporten correctamente.

## Arquitectura y decisiones

```mermaid
flowchart TD
    U[Interfaz web] --> A[FastAPI / API REST y SSE]
    A --> E[Orquestador y casos de uso]
    E --> D[Modelos de dominio]
    E --> O[Adaptador Ollama HTTP]
    E --> S[Repositorio SQLite]
    O --> L[Ollama local]
```

Se eligió JavaScript nativo y SQLite estándar en vez de React/Vite, SQLAlchemy y Alembic para reducir dependencias en esta primera entrega. Se conservan carpetas por responsabilidad, pero el motor aún referencia la implementación de persistencia para las marcas de tiempo. El esquema se inicializa automáticamente; no hay migraciones versionadas ni lock de dependencias transitivas. Los proyectos se representan como etiquetas de análisis, no como entidades independientes. Los agentes no tienen shell, herramientas externas ni acceso arbitrario a archivos. Se escapa contenido mediante `textContent`; se validan entradas y orígenes de escritura. Los datos no están cifrados en reposo. La configuración de Ollama está controlada por el operador, no por el usuario del chat.

## Pendientes para completar el documento maestro

- Proyectos y conversaciones independientes, refinamiento conversacional, edición/comparación de versiones, catálogo editable y agentes nuevos dinámicos.
- Consolidación semántica y revisión cruzada, trazabilidad de evidencia comprobada, presupuestos de tokens medidos, contabilidad de reintentos HTTP, auditoría final con corrección acotada y controles más robustos de contexto.
- La separación entre borrador y propuestas se aplica en el ensamblaje final: solo se anexan propuestas aprobadas, pero un modelo puede introducir requisitos indebidos en el borrador inicial. Revisarlo antes de usarlo. No hay garantía automática de ausencia de alucinaciones o contradicciones.
- Migraciones, pruebas adicionales de cancelación, reintento, seguridad, concurrencia, Ollama real, navegador y accesibilidad. No se incluye Docker todavía.
- No se ha implementado autenticación, despliegue remoto ni cifrado en reposo. Aplicación local exclusivamente.

Consulta `docs/requisitos-originales.md` para las fases y criterios completos.
