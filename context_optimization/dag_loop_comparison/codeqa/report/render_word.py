"""Use the packaged DOCX renderer with an isolated Docker LibreOffice backend."""
from pathlib import Path
import importlib.util
import subprocess
import sys

SKILL=Path('C:/Users/37919/.codex/plugins/cache/openai-primary-runtime/documents/26.1123.11515/skills/documents')
spec=importlib.util.spec_from_file_location('packaged_docx_renderer',SKILL/'render_docx.py')
renderer=importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)

def docker_convert(doc_path,user_profile,convert_tmp_dir,stem,verbose):
    source=Path(doc_path).resolve();output=Path(convert_tmp_dir).resolve()
    cmd=['docker','run','--rm','--network','none',
         '--mount',f'type=bind,source={source.parent},target=/input,readonly',
         '--mount',f'type=bind,source={output},target=/output',
         'context-codeqa-docx-render:local','sh','-c',
         'rm -f /usr/local/share/fonts/report/TeXGyreTermesX-Slanted.otf /usr/local/share/fonts/report/TeXGyreTermesX-BoldSlanted.otf; fc-cache -f >/dev/null; exec soffice "$@"',
         'report-render','--headless',
         '-env:UserInstallation=file:///tmp/report-profile','--convert-to','pdf',
         '--outdir','/output','/input/'+source.name]
    p=subprocess.run(cmd,text=True,capture_output=True,encoding='utf-8',errors='replace',timeout=180)
    expected=output/(source.stem+'.pdf')
    log=p.stdout+'\n'+p.stderr
    if verbose:print(log)
    return (str(expected) if p.returncode==0 and expected.exists() else '',log)

renderer.convert_to_pdf=docker_convert
if __name__=='__main__':renderer.main()
