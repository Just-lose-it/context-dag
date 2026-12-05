"""Defense-in-depth Python execution guard for a local compatibility pilot.

Not an OS container or a security boundary against hostile native extensions.
The controller also restricts paths/commands; only the known task code is run.
"""
import os
from pathlib import Path
import runpy
import sys

root=Path(sys.argv[1]).resolve()
mode=sys.argv[2]
args=sys.argv[3:]
runtime=Path(sys.executable).parent.resolve()
self_path=Path(__file__).resolve()
os.chdir(root)
sys.path.insert(0,str(root))

def inside(path,base):
    return path==base or base in path.parents

def audit(event,arguments):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.startfile','os.exec','os.posix_spawn','ctypes.dlopen'):
        raise PermissionError('Pilot execution forbids network, process launch, and ctypes loading')
    if event=='open':
        name,mode,flags=arguments
        if isinstance(name,int):return
        p=Path(os.fsdecode(name)).resolve()
        writing=bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if inside(p,root):return
        if not writing and (inside(p,runtime) or p==self_path or str(p).lower() in ('nul',os.devnull.lower())):return
        raise PermissionError('Pilot file access outside task/runtime is forbidden: '+str(p))
    if event in ('os.listdir','os.scandir'):
        name=arguments[0]
        if isinstance(name,int):return
        p=Path(name or '.').resolve()
        if not inside(p,root) and not inside(p,runtime):raise PermissionError('Directory enumeration outside task/runtime is forbidden')
    if event in ('os.remove','os.rmdir','os.mkdir','os.chdir','os.chmod','os.utime'):
        if not inside(Path(os.fsdecode(arguments[0])).resolve(),root):raise PermissionError('Mutation outside task is forbidden')
    if event in ('os.rename','os.link','os.symlink'):
        for name in arguments[:2]:
            if not inside(Path(os.fsdecode(name)).resolve(),root):raise PermissionError('Cross-boundary file operation forbidden')

sys.addaudithook(audit)
if mode=='mypy':
    sys.argv=['mypy',*args];runpy.run_module('mypy',run_name='__main__')
elif mode=='pytest':
    sys.argv=['pytest',*args];runpy.run_module('pytest',run_name='__main__')
elif mode in ('reproduce','script'):
    p=(root/'reproduce_error.py').resolve() if mode=='reproduce' else Path(args[0]).resolve()
    if not inside(p,root):raise ValueError('Script must stay inside task')
    sys.argv=[str(p),*(args[1:] if mode=='script' else [])];runpy.run_path(str(p),run_name='__main__')
else:raise ValueError('Only mypy, pytest and the checkpoint reproduction are allowed')
