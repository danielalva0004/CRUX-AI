import asyncio
import json
from unittest.mock import patch

import httpx
import pytest

from backend.app.domain.models import FinalAudit
from backend.app.infrastructure.ollama import Ollama


def test_final_audit_requires_an_uncut_context():
    def respond(request):
        if request.url.path == '/api/version':
            return httpx.Response(200, json={'version': '0.13.0'})
        assert request.url.path == '/api/chat'
        payload = json.loads(request.content)
        assert payload['truncate'] is False
        assert payload['shift'] is False
        assert json.loads(payload['messages'][1]['content']) == {
            'request': 'Conservar el objetivo original',
            'candidate': 'Prompt completo bajo revisión',
        }
        return httpx.Response(200, json={
            'done': True,
            'done_reason': 'stop',
            'message': {'content': '{"violations": [], "omissions": [], "warnings": []}'},
        })

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    with patch('backend.app.infrastructure.ollama.httpx.AsyncClient', return_value=client):
        audit = asyncio.run(Ollama().structured(
            'test-model', 'Audita el prompt', {
                'request': 'Conservar el objetivo original',
                'candidate': 'Prompt completo bajo revisión',
            }, FinalAudit, preserve_context=True,
        ))
    assert audit.violations == []


def test_final_audit_rejects_a_server_that_can_ignore_the_context_controls():
    def respond(request):
        assert request.url.path == '/api/version'
        return httpx.Response(200, json={'version': '0.12.0'})

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    with patch('backend.app.infrastructure.ollama.httpx.AsyncClient', return_value=client):
        with pytest.raises(ValueError, match='0.13.0'):
            asyncio.run(Ollama().structured(
                'test-model', 'Audita el prompt', {}, FinalAudit, preserve_context=True,
            ))
