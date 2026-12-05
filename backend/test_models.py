import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import main


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.async_client = httpx.AsyncClient

    def models(self, handler, config=None, path='/models?include_status=true'):
        def client(**kwargs):
            self.assertFalse(kwargs['trust_env'])
            return self.async_client(transport=httpx.MockTransport(handler), **kwargs)

        with patch.object(main, 'load_config', return_value=config or main.DEFAULT_CONFIG), \
                patch.object(main.httpx, 'AsyncClient', side_effect=client):
            return self.client.get(path)

    def test_installed_models_and_trailing_slash(self):
        def handler(request):
            self.assertEqual(str(request.url), 'http://localhost:11434/api/tags')
            return httpx.Response(200, json={'models': [{'name': 'mistral:7b'}, {'name': 'gpt-oss:20b'}]})

        result = self.models(handler, {'ollama_url': 'http://localhost:11434/'}).json()
        self.assertEqual([m['id'] for m in result['models']], ['mistral:7b', 'gpt-oss:20b'])
        self.assertTrue(all(m['provider'] == 'Ollama (local)' for m in result['models']))
        self.assertEqual(result['ollama']['status'], 'connected')

    def test_empty_ollama(self):
        result = self.models(lambda _: httpx.Response(200, json={'models': []})).json()
        self.assertEqual(result['models'], [])
        self.assertEqual(result['ollama']['status'], 'empty')

    def test_unavailable_ollama_preserves_cloud_models(self):
        def handler(request):
            raise httpx.ConnectError('offline', request=request)

        result = self.models(handler, {**main.DEFAULT_CONFIG, 'openai_api_key': 'test'}).json()
        self.assertEqual(result['ollama']['status'], 'unavailable')
        self.assertTrue(all(m['provider'] == 'OpenAI' for m in result['models']))
        self.assertGreater(len(result['models']), 0)

    def test_http_error_is_not_reported_as_empty(self):
        result = self.models(lambda _: httpx.Response(500)).json()
        self.assertEqual(result['ollama']['status'], 'unavailable')

    def test_legacy_models_response(self):
        result = self.models(lambda _: httpx.Response(200, json={'models': []}), path='/models').json()
        self.assertEqual(result, [])

    def test_local_gpt_model_routes_to_ollama(self):
        calls = []

        async def stream(model, messages, url):
            calls.append((model, url))
            yield 'Réponse locale'

        with patch.object(main, 'load_config', return_value=main.DEFAULT_CONFIG), \
                patch.object(main, 'collection_exists', return_value=False), \
                patch.object(main, 'json_db_exists', return_value=True), \
                patch.object(main, 'search_json_db', return_value=[{'text': 'Document', 'source': 'test.txt', 'score': 1}]), \
                patch('llm.stream_ollama', side_effect=stream):
            response = self.client.post('/chat', data={
                'domain': 'test', 'query': 'Question', 'model_id': 'gpt-oss:20b', 'provider': 'Ollama (local)',
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [('gpt-oss:20b', 'http://localhost:11434')])
        self.assertNotIn('"type": "error"', response.text)


if __name__ == '__main__':
    unittest.main()
