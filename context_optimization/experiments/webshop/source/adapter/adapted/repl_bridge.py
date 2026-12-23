"""Same Docker/timeout/output policy for history-analysis tools in RLM and Compiler."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue, Empty
from threading import Thread
import json
import subprocess
import uuid
from common import HERE, write
from native import RLM_SOURCE


class ReplWorker:
    def __init__(self, context, client, config, output, allow_submodels=False, environment_helper=None, allow_actions=False):
        self.client, self.config, self.output = client, config, Path(output)
        self.environment_helper = environment_helper
        self.name = 'webshop-analysis-' + uuid.uuid4().hex
        command = ['docker', 'run', '--rm', '-i', '--name', self.name,
            '--network', 'none', '--read-only', '--user', '65534:65534',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
            '--pids-limit', '128', '--memory', '1g', '--cpus', '2',
            '--tmpfs', '/tmp:rw,uid=65534,gid=65534,size=134217728',
            '--mount', f'type=bind,source={RLM_SOURCE.resolve()},target=/opt/native,readonly',
            '--mount', f'type=bind,source={(HERE / "repl_worker.py").resolve()},target=/opt/worker.py,readonly',
            '--workdir', '/tmp', '--entrypoint', 'python', config['analysis_image'],
            '-u', '/opt/worker.py', '--native-root', '/opt/native']
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding='utf-8', bufsize=1)
        self.frames, self.errors = Queue(), []
        def receive():
            try:
                for line in self.process.stdout:
                    self.frames.put(json.loads(line))
            except Exception as exc:
                self.frames.put({'type': 'failure', 'error_type': type(exc).__name__})
            finally:
                self.frames.put({'type': 'eof'})
        def drain_errors():
            for line in self.process.stderr:
                self.errors.append(line[-1000:])
                self.errors[:] = self.errors[-4:]
        Thread(target=receive, daemon=True).start()
        Thread(target=drain_errors, daemon=True).start()
        try:
            self.send({'context': context, 'allow_submodels': allow_submodels,
                       'environment_helpers': environment_helper is not None, 'real_actions': allow_actions})
            if self.receive()['type'] != 'ready':
                raise RuntimeError('Analysis worker failed to initialize')
        except Exception:
            try:
                self.close()
            except Exception as exc:
                self.errors.append('cleanup_error:' + type(exc).__name__)
            raise

    def send(self, message):
        self.process.stdin.write(json.dumps(message, ensure_ascii=False) + '\n')
        self.process.stdin.flush()

    def receive(self):
        try:
            frame = self.frames.get(timeout=self.config['repl_timeout_seconds'])
        except Empty:
            raise TimeoutError('Analysis worker timed out') from None
        if frame['type'] in ('failure', 'eof'):
            raise RuntimeError('Analysis worker exited or returned invalid framing')
        return frame

    def execute(self, code):
        index = self.client.analysis_call()
        self.send({'op': 'execute', 'code': code})
        try:
            while True:
                frame = self.receive()
                if frame['type'] == 'environment':
                    try:
                        if self.environment_helper is None:
                            raise ValueError('Environment helpers unavailable')
                        self.client.check()
                        value = self.environment_helper(frame['name'], frame['arguments'])
                        self.send({'result': value})
                    except (ValueError, KeyError, TypeError, IndexError) as exc:
                        world = getattr(self.client, 'world', None)
                        if getattr(world, 'fatal', None) is not None:
                            self.client.fatal = exc
                        self.send({'error_type': type(exc).__name__, 'message': str(exc)})
                    except Exception as exc:
                        self.client.fatal = exc
                        self.send({'error_type': type(exc).__name__})
                    continue
                if frame['type'] == 'subqueries':
                    try:
                        from branch_support.session import RESOURCE_LIMIT
                        with ThreadPoolExecutor(max_workers=RESOURCE_LIMIT) as pool:
                            responses = list(pool.map(lambda p: self.client.request(p, role='rlm_submodel'), frame['prompts']))
                        self.send({'responses': responses})
                    except (ValueError, KeyError, TypeError, IndexError) as exc:
                        self.send({'error_type': type(exc).__name__, 'message': str(exc)})
                    except Exception as exc:
                        self.client.fatal = exc
                        self.send({'error_type': type(exc).__name__})
                    continue
                if frame['type'] != 'result':
                    raise ValueError('Invalid analysis result')
                write(self.output / 'analysis' / f'{index:04d}.json', {'code': code, 'result': frame})
                self.client.check()
                limit = self.config['output_limit_characters']
                # Same combined output bound for both analysis-using methods.
                stdout = frame['stdout'][:limit]
                stderr = frame['stderr'][:max(0, limit - len(stdout))]
                return dict(frame, stdout=stdout, stderr=stderr)
        except Exception as exc:
            self.client.fatal = exc
            try:
                self.close()
            except Exception as cleanup:
                self.errors.append('cleanup_error:' + type(cleanup).__name__)
            raise

    def close(self):
        try:
            if self.process.poll() is None:
                try:
                    self.send({'op': 'close'})
                    self.process.wait(timeout=2)
                except Exception:
                    try:
                        subprocess.run(['docker', 'rm', '-f', self.name], capture_output=True, timeout=15)
                    finally:
                        if self.process.poll() is None:
                            self.process.kill()
                            self.process.wait(timeout=3)
        finally:
            for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
                if stream:
                    stream.close()
