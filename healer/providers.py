"""Optional real LLM adapters; request only schema, metadata and bounded samples."""
from __future__ import annotations
import json
import os
import re
from urllib.parse import urlsplit
from typing import Protocol
import httpx

from pipeline.contract import EXPECTED_UNITS

# Constrain field names in the model-facing schema as well as in Patch.from_dict.
# The independent validator remains authoritative if a model ignores the schema.
PATCH_SCHEMA = {
    'type':'object', 'additionalProperties':False,
    'required':['mappings','numeric_casts','unit_conversions'],
    'properties':{
        'mappings':{'type':'array','maxItems':8,'items':{'type':'object','additionalProperties':False,
                 'required':['source','target'],
                 'properties':{'source':{'type':'string','pattern':r'^hourly(?:\.[A-Za-z_][A-Za-z0-9_]*){1,3}$'},
                               'target':{'type':'string','enum':sorted(EXPECTED_UNITS)}}}},
        'numeric_casts':{'type':'array','maxItems':8,'items':{'type':'string','enum':sorted(EXPECTED_UNITS)}},
        'unit_conversions':{'type':'array','maxItems':8,'items':{'type':'string','enum':['temperature_2m']}},
    },
}

class LLMProvider(Protocol):
    def propose(self, prompt: str) -> dict: ...


class OllamaProvider:
    def __init__(self):
        self.model = os.environ.get('DD_OLLAMA_MODEL', 'qwen2.5-coder:3b')
        self.url = os.environ.get('DD_OLLAMA_URL', 'http://localhost:11434').rstrip('/')
        parsed = urlsplit(self.url)
        if (parsed.scheme != 'http' or parsed.hostname not in
            {'localhost', '127.0.0.1', 'host.docker.internal'} or
            parsed.username is not None or parsed.password is not None or
            parsed.path not in ('', '/') or parsed.query or parsed.fragment):
            raise ValueError('Only local Ollama endpoints are permitted')

    def propose(self, prompt: str) -> dict:
        with httpx.Client(timeout=100) as client:
            r = client.post(f'{self.url}/api/generate', json={
                'model':self.model, 'prompt':prompt, 'stream':False, 'format':PATCH_SCHEMA,
                'options':{'temperature':0}})
            r.raise_for_status()
            return json.loads(r.json()['response'])


class GeminiProvider:
    def __init__(self):
        self.model = os.getenv('DD_GEMINI_MODEL', '')
        self.key = os.getenv('GEMINI_API_KEY', '')
        if not self.key or not self.model or not re.fullmatch(r'[a-zA-Z0-9_.-]+',self.model):
            raise RuntimeError('Set GEMINI_API_KEY and DD_GEMINI_MODEL; choose an eligible free-tier model')

    def propose(self, prompt: str) -> dict:
        url=f'https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent'
        body={'contents':[{'parts':[{'text':prompt}]}],
              'generationConfig':{'temperature':0,'responseMimeType':'application/json'}}
        with httpx.Client(timeout=60) as client:
            r=client.post(url, headers={'x-goog-api-key':self.key},json=body)
            r.raise_for_status()
            return json.loads(r.json()['candidates'][0]['content']['parts'][0]['text'])


def select_provider(name: str) -> LLMProvider | None:
    if name == 'off':
        return None
    if name == 'ollama':
        return OllamaProvider()
    if name == 'gemini':
        return GeminiProvider()
    raise ValueError('DD_AI_PROVIDER must be off, ollama or gemini')
