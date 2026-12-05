"""Minimal editor for a disposable container, with persisted undo snapshots."""
import json
from pathlib import Path
import sys

ROOT=Path('/testbed').resolve()
STATE=Path('/tmp/pilot-editor-undo.json')

def editor(a):
    cmd=a.get('command');original=Path(a['path'])
    if not original.is_absolute():raise ValueError('An absolute path is required')
    if cmd=='view' and str(original)=='/workspace':return '/workspace/python__mypy__0.820'
    path=original.resolve()
    if path!=ROOT and ROOT not in path.parents:raise ValueError('Path must stay inside the task repository')
    if cmd=='view':
        if path.is_dir():
            if 'view_range' in a:raise ValueError('view_range is invalid for a directory')
            return '\n'.join(str(x.relative_to(ROOT)) for x in sorted(path.glob('*')) if not x.name.startswith('.'))
        lines=path.read_text().splitlines();start,end=a.get('view_range',[1,-1])
        if start<1 or start>len(lines) or (end!=-1 and (end<start or end>len(lines))):raise ValueError('Invalid view_range')
        if end==-1:end=len(lines)
        result='\n'.join(f'{i+1}\t{lines[i]}' for i in range(start-1,end))
        return result if len(result)<=24000 else result[:24000]+'\n<response clipped>; request a narrower range'
    history=json.loads(STATE.read_text()) if STATE.exists() else {}
    key=str(path)
    if cmd=='undo_edit':
        stack=history.get(key,[])
        if not stack:raise ValueError('No prior edit recorded in this container')
        previous=stack.pop()
        if previous is None:path.unlink()
        else:path.write_text(previous)
    else:
        previous=path.read_text() if path.exists() else None
        if cmd=='create':
            if previous is not None:raise ValueError('File already exists')
            text=a['file_text']
        elif cmd=='str_replace':
            if previous is None:raise ValueError('File does not exist')
            old=a['old_str']
            if not old or previous.count(old)!=1:raise ValueError('old_str must have exactly one nonempty match')
            text=previous.replace(old,a.get('new_str',''),1)
        elif cmd=='insert':
            if previous is None:raise ValueError('File does not exist')
            lines=previous.splitlines(keepends=True);line=a['insert_line']
            if type(line) is not int or not 0<=line<=len(lines):raise ValueError('Invalid insert_line')
            text=''.join(lines[:line])+a['new_str'].rstrip('\n')+'\n'+''.join(lines[line:])
        else:raise ValueError('Unknown editor operation')
        history.setdefault(key,[]).append(previous)
        path.write_text(text)
    STATE.write_text(json.dumps(history))
    return {'status':'edit_applied','path':str(original)}

if __name__=='__main__':
    try:print(json.dumps({'observation':editor(json.load(sys.stdin))}))
    except (ValueError,OSError,KeyError,TypeError) as e:print(json.dumps({'error':str(e)}))
