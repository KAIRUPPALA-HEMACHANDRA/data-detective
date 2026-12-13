"""Verify that the current machine/container can reach its configured Ollama host.

Read-only; does not call a model or modify stored pipeline data.
"""
import json
import os
import sys
import httpx


def main():
    url = os.environ.get('DD_OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
    desired = os.environ.get('DD_OLLAMA_MODEL', 'qwen2.5-coder:3b')
    try:
        with httpx.Client(timeout=10) as client:
            r = client.get(f'{url}/api/tags')
            r.raise_for_status()
            available = [m.get('name', '') for m in r.json().get('models', [])]
        result = {'endpoint': url, 'model': desired, 'available_models': available,
                  'model_found': desired in available}
        print(json.dumps(result, indent=2))
        return 0 if result['model_found'] else 1
    except (httpx.HTTPError, ValueError) as exc:
        print(f'OLLAMA CHECK FAILED: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
