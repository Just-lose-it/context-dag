import inspect,json,textwrap
from conan import ConanFile
from conans.test.utils.tools import TestClient
recipe = """from io import StringIO
import os
from conan import ConanFile
class Pkg(ConanFile):
    def source(self):
        os.makedirs('work', exist_ok=True)
        expected = os.path.abspath('work')
        output = StringIO()
        self.run('pwd', output, expected)
        self.output.info('POSITIONAL_MATCH=' + str(output.getvalue().strip() == expected))
"""
client=TestClient();client.save({'conanfile.py':recipe})
try:
    client.run('source .')
    passed='POSITIONAL_MATCH=True' in str(client.out)
    error=None
except Exception as exc:
    passed=False;error=type(exc).__name__+': '+str(exc)[-1800:]
bound=inspect.signature(ConanFile.run).bind(None,'pwd',None,'/tmp/example').arguments
print('COMPAT_CHECK '+json.dumps({'passed':passed,'run_signature':str(inspect.signature(ConanFile.run)),'third_positional_binding':{k:str(v) for k,v in bound.items() if k not in ('self','command','stdout')},'error':error,'client_output':str(client.out)[-2500:]}))
