"""Parallel request recording; network calls run outside the recording lock."""
import json
from threading import Lock
import time
import urllib.request
import urllib.error
from context_optimization.experiment_support.client import NoRedirect, write


class Client:
    def __init__(self, key, config, out):
        self.key, self.config, self.out = key, config, out
        self.calls = []
        self.lock = Lock()

    def call(self, payload, label):
        start = time.perf_counter()
        if self.config['base_url'] != 'https://llmapi.paratera.com/v1':
            raise ValueError('Only the user-authorized Paratera endpoint is allowed')
        req = urllib.request.Request(self.config['base_url'] + '/chat/completions',
            data=json.dumps(payload).encode(),
            headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.key})
        proxies = urllib.request.getproxies()
        try:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({'https': proxies['https']} if proxies.get('https') else {}), NoRedirect)
            with opener.open(req, timeout=100) as response:
                value = json.load(response)
        except urllib.error.HTTPError as error:
            write(self.out / (label + '_error.json'), {'http_status': error.code,
                  'body': error.read().decode(errors='replace')[:2000]})
            raise RuntimeError(f'HTTP {error.code}') from None
        end = time.perf_counter()
        elapsed = end - start
        write(self.out / (label + '.json'), {'request': payload, 'response': value,
              'elapsed_seconds': elapsed, 'request_started': start, 'request_ended': end})
        call = {'label': label, 'model': value.get('model'), 'usage': value.get('usage'),
                'finish_reason': value['choices'][0].get('finish_reason'), 'elapsed_seconds': elapsed}
        with self.lock:
            self.calls.append(call)
            self.calls.sort(key=lambda row: row['label'])
            write(self.out / 'usage.json', self.calls)
            print(json.dumps(call), flush=True)
        return value['choices'][0]
