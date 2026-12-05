"""Create the editable Word report with a two-column body and one-column appendix."""
from pathlib import Path
from copy import deepcopy
import hashlib
import json
import re
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import build_report as evidence
from report_content import SPLITS
from word_content import BODY

HERE=Path(__file__).resolve().parent
OUT=HERE/'codeqa_report_pdf_style.docx'

def child(parent,tag,**attrs):
    e=OxmlElement(tag)
    for k,v in attrs.items():e.set(qn(k),str(v))
    parent.append(e)
    return e

def columns(section,n):
    cols=section._sectPr.find(qn('w:cols'))
    if cols is None:cols=child(section._sectPr,'w:cols')
    for e in list(cols):cols.remove(e)
    cols.set(qn('w:num'),str(n));cols.set(qn('w:space'),'397')
    cols.set(qn('w:equalWidth'),'1')

def page_setup(section):
    section.page_width=Cm(21);section.page_height=Cm(29.7)
    section.top_margin=Cm(1.8);section.bottom_margin=Cm(1.8)
    section.left_margin=Cm(1.8);section.right_margin=Cm(1.8)
    section.header_distance=Cm(.7);section.footer_distance=Cm(.7)

def add_inline(p,text):
    # Bold lead-in for short bullets and retain all text as editable runs.
    if ': ' in text and len(text.split(': ',1)[0])<42:
        a,b=text.split(': ',1);p.add_run(a+': ').bold=True;p.add_run(b)
    else:p.add_run(text)

def para(doc,text,style=None,boldlead=None):
    p=doc.add_paragraph(style=style)
    if boldlead:
        p.paragraph_format.first_line_indent=Pt(0)
        p.add_run(boldlead+' ').bold=True;p.add_run(text)
    elif style=='List Bullet':add_inline(p,text)
    else:p.add_run(text)
    return p

def table(doc,headers,records,widths):
    t=doc.add_table(rows=1,cols=len(headers));t.autofit=False
    t.alignment=WD_TABLE_ALIGNMENT.CENTER
    for col,w in zip(t.columns,widths):col.width=Cm(w)
    for i,h in enumerate(headers):t.rows[0].cells[i].text=h
    child(t.rows[0]._tr.get_or_add_trPr(),'w:tblHeader')
    for record in records:
        for c,value in zip(t.add_row().cells,record):c.text=str(value)
    pr=t._tbl.tblPr
    borders=child(pr,'w:tblBorders')
    for side in ('top','bottom'):
        child(borders,'w:'+side,**{'w:val':'single','w:sz':'6','w:color':'000000'})
    for side in ('left','right','insideH','insideV'):
        child(borders,'w:'+side,**{'w:val':'nil'})
    margin=child(pr,'w:tblCellMar')
    for side in ('top','bottom'):child(margin,'w:'+side,**{'w:w':'25','w:type':'dxa'})
    for side in ('left','right'):child(margin,'w:'+side,**{'w:w':'65','w:type':'dxa'})
    for ri,row in enumerate(t.rows):
        child(row._tr.get_or_add_trPr(),'w:cantSplit')
        for ci,cell in enumerate(row.cells):
            cell.width=Cm(widths[ci])
            child(cell._tc.get_or_add_tcPr(),'w:vAlign',**{'w:val':'center'})
            if ri==0:
                cb=child(cell._tc.get_or_add_tcPr(),'w:tcBorders')
                child(cb,'w:bottom',**{'w:val':'single','w:sz':'4','w:color':'000000'})
            for p in cell.paragraphs:
                p.paragraph_format.first_line_indent=Pt(0)
                p.paragraph_format.space_after=Pt(0)
                p.paragraph_format.line_spacing=1
                p.paragraph_format.keep_with_next=ri==0
                if ci>0:p.alignment=WD_ALIGN_PARAGRAPH.RIGHT
                for r in p.runs:r.font.size=Pt(9);r.bold=False
    return t

def build():
    doc=Document()
    for sec in doc.sections:page_setup(sec);columns(sec,1)
    styles=doc.styles
    for name in ('Normal','Title','Heading 1','Heading 2','List Bullet'):
        s=styles[name];s.font.name='TeX Gyre TermesX';s.font.color.rgb=RGBColor(0,0,0);s.font.italic=False
        fonts=s.element.rPr.rFonts
        for key in list(fonts.attrib):
            if key.endswith('Theme') or key.endswith('theme'):del fonts.attrib[key]
        for script in ('ascii','hAnsi','eastAsia','cs'):fonts.set(qn('w:'+script),'TeX Gyre TermesX')
    normal=styles['Normal'];normal.font.size=Pt(10)
    normal.paragraph_format.line_spacing=Pt(12);normal.paragraph_format.space_after=Pt(2)
    normal.paragraph_format.first_line_indent=Pt(10)
    normal.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    for name,size,before,after in [('Heading 1',14.4,10,5),('Heading 2',12,8,4)]:
        s=styles[name];s.font.size=Pt(size);s.font.bold=True
        s.paragraph_format.space_before=Pt(before);s.paragraph_format.space_after=Pt(after)
        s.paragraph_format.keep_with_next=True
        s.paragraph_format.line_spacing=1.05
        s.paragraph_format.first_line_indent=Pt(0)
        s.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.LEFT
    styles['Title'].font.size=Pt(17.3);styles['Title'].font.bold=False
    styles['Title'].paragraph_format.space_before=Pt(24)
    styles['Title'].paragraph_format.space_after=Pt(18)
    styles['Title'].paragraph_format.first_line_indent=Pt(0)
    styles['Title'].paragraph_format.line_spacing=1.05
    bullet=styles['List Bullet'];bullet.paragraph_format.left_indent=Cm(.3)
    bullet.paragraph_format.first_line_indent=Cm(-.25)
    bullet.paragraph_format.space_after=Pt(3)
    auto=OxmlElement('w:autoHyphenation');auto.set(qn('w:val'),'true');doc.settings.element.append(auto)
    # Remove theme coloration from inherited heading styles.
    for name in ('Title','Heading 1','Heading 2'):
        pr=styles[name].element.find(qn('w:pPr'))
        if pr is not None:
            for border in list(pr.findall(qn('w:pBdr'))):pr.remove(border)
        color=styles[name].element.rPr.find(qn('w:color'))
        if color is not None:
            for k in list(color.attrib):
                if k!=qn('w:val'):del color.attrib[k]
            color.set(qn('w:val'),'000000')
    h=doc.sections[0].header.paragraphs[0]
    h.style=styles['Normal']
    h.text='GENERAL DAG VERSUS CONTINUOUS LOOP\tCODEQA / 30 PAIRED TASKS'
    h.runs[0].font.size=Pt(7)
    h.paragraph_format.first_line_indent=Pt(0)
    h.paragraph_format.tab_stops.add_tab_stop(Cm(17.4),WD_ALIGN_PARAGRAPH.RIGHT)
    hb=child(h._p.get_or_add_pPr(),'w:pBdr')
    child(hb,'w:bottom',**{'w:val':'single','w:sz':'4','w:color':'000000','w:space':'3'})
    foot=doc.sections[0].footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.CENTER
    foot.paragraph_format.first_line_indent=Pt(0)
    fld=child(foot._p,'w:fldSimple',**{'w:instr':'PAGE'})
    doc.sections[0].different_first_page_header_footer=True
    firstfooter=doc.sections[0].first_page_footer.paragraphs[0]
    firstfooter.alignment=WD_ALIGN_PARAGRAPH.CENTER
    firstfooter.paragraph_format.first_line_indent=Pt(0)
    child(firstfooter._p,'w:fldSimple',**{'w:instr':'PAGE'})
    title=doc.add_paragraph('General DAG versus a Continuous ReAct Loop:\nA CodeQA Analysis',style='Title')
    title.alignment=WD_ALIGN_PARAGRAPH.CENTER
    body=doc.add_section(WD_SECTION_START.CONTINUOUS);page_setup(body);columns(body,2)
    body.different_first_page_header_footer=True
    doc.add_heading('Abstract',2)
    para(doc,'Across 30 paired CodeQA tasks, both systems answer 19 correctly. General DAG uses 53% more tokens, with four exclusive successes per method. Trajectory analysis locates weaknesses in evidence interpretation, task boundaries, control overhead and final synthesis. Archived-trajectory retrieval is never used. We identify optimization targets along the execution flow while separating answer correctness from reasoning quality.')
    for kind,text in BODY:
        if kind=='h1':doc.add_heading(text,1)
        elif kind=='h2':doc.add_heading(text,2)
        elif kind=='p':para(doc,text)
        elif kind=='b':para(doc,text,style='List Bullet')
        elif kind=='example':
            p=doc.add_paragraph()
            p.alignment=WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.first_line_indent=Pt(0)
            p.paragraph_format.space_before=Pt(4);p.paragraph_format.space_after=Pt(6)
            pr=p._p.get_or_add_pPr();child(pr,'w:shd',**{'w:fill':'F7F7FF'})
            borders=child(pr,'w:pBdr')
            for side in ('top','left','bottom','right'):child(borders,'w:'+side,**{'w:val':'single','w:sz':'4','w:color':'B3B3B3','w:space':'5'})
            p.add_run('CodeQA example  Case 26\n').bold=True
            p.add_run('Context: fig.canvas.draw_idle()\nComment: needed to reset colors if transparent=True.\nQuestion: Which function resets the colors?\nA remove()   B draw_idle()\nC reset_colors()   D clear_all()\n')
            p.add_run('Key B  Both methods find the explicit call.').bold=True
            for r in p.runs:r.font.size=Pt(9)
        elif kind=='metrics':
            cp=para(doc,'Table 1: Canonical outcomes and resource use.')
            cp.paragraph_format.first_line_indent=Pt(0);cp.alignment=WD_ALIGN_PARAGRAPH.CENTER
            records=[('Choice accuracy','19/30','19/30'),('Concluded runs','29/30','30/30'),('Strict JSON compliance','29/30','2/30'),('Model calls','593','269'),('Environment calls','332','378'),('Input tokens','4,454,960','2,927,153'),('Output tokens','132,231','71,555'),('Total tokens','4,587,191','2,998,708')]
            table(doc,['Metric','DAG','Loop'],records,[3.7,2.2,2.2])
            doc.add_paragraph().paragraph_format.space_after=Pt(0)
    app=doc.add_section(WD_SECTION_START.NEW_PAGE);page_setup(app);columns(app,1)
    app.different_first_page_header_footer=False
    doc.add_heading('A  Paired Case Comparisons',1)
    para(doc,'Official keys and canonical outcomes are unchanged. Tokens include input and output. Each case distinguishes the selected letter from the quality of its reasoning.')
    records=[]
    for n,a in evidence.pairs.items():
        d,l=a['general_dag'],a['loop']
        records.append((f'{n:02d}',d['expected'],f"{d['explicit_answer'] or '--'} / {l['explicit_answer']}",f"{d['usage']['total_tokens']:,}",f"{l['usage']['total_tokens']:,}",d['model_calls'],l['model_calls'],evidence.outcome(d,l)))
    table(doc,['Case','Key','D / L','D tokens','L tokens','D calls','L calls','Outcome'],records,[1,.9,1.2,2.2,2.2,1.5,1.5,3.9])
    for n,a in evidence.pairs.items():
        start=len(doc.paragraphs)
        d,l=a['general_dag'],a['loop'];case=d['case']
        q=evidence.read(evidence.DATA/'cases'/case/'public/question.json')
        dec=next(x for x in evidence.decomp if x['case']==case)
        doc.add_heading(f'A.{n}   {n:02d}. {evidence.TOPICS[n-1]}',2)
        para(doc,q['question'],boldlead='Question')
        for k in 'ABCD':para(doc,q['choice_'+k],boldlead=k)
        para(doc,f"Key {d['expected']}; DAG {d['explicit_answer'] or 'no answer'}; loop {l['explicit_answer']}. DAG {d['usage']['total_tokens']:,} tokens, {d['model_calls']} model / {d['environment_calls']} environment calls. Loop {l['usage']['total_tokens']:,} tokens, {l['model_calls']} model / {l['environment_calls']} environment calls.",boldlead='Results')
        split='No spawn; A investigates alone.' if n not in SPLITS else f"A creates {len(dec['nodes'])-1} children, all sourcing A. "+SPLITS[n]
        para(doc,split,boldlead='Decomposition')
        para(doc,evidence.NOTES[n][0],boldlead='Observed behavior')
        para(doc,evidence.NOTES[n][1],boldlead='Assessment')
        group=doc.paragraphs[start:]
        for p in group[:-1]:p.paragraph_format.keep_with_next=True
        group[-1].paragraph_format.space_after=Pt(9)
    doc.add_page_break();doc.add_heading('B  Original Prompts',1)
    para(doc,'The experimental prompt texts below are unchanged. Line wrapping is typographic only.')
    for title,name in [('General DAG worker','dag_worker.txt'),('Continuous loop worker','loop_worker.txt'),('DAG root task','dag_root.txt'),('Automatic summarizer','dag_summary.txt'),('Finalizer','dag_finalizer.txt')]:
        doc.add_heading(title,2)
        text=(evidence.RESULTS/'prompts'/name).read_text(encoding='utf-8')
        p=doc.add_paragraph();p.paragraph_format.line_spacing=1
        p.alignment=WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.first_line_indent=Pt(0)
        p.paragraph_format.space_after=Pt(6)
        pb=child(p._p.get_or_add_pPr(),'w:pBdr')
        for side in ('top','left','bottom','right'):
            child(pb,'w:'+side,**{'w:val':'single','w:sz':'4','w:color':'CCCCCC','w:space':'3'})
        r=p.add_run(text);r.font.name='Courier New';r.font.size=Pt(8)
    props=doc.core_properties
    props.title='General DAG versus a Continuous ReAct Loop: A CodeQA Analysis'
    props.subject='Paired results and evidence-based error analysis'
    props.author='';props.keywords='CodeQA General DAG continuous loop'
    previous_heading=False
    for p in doc.paragraphs:
        if previous_heading and p.style.name=='Normal':p.paragraph_format.first_line_indent=Pt(0)
        previous_heading=p.style.name.startswith('Heading')
    references=[deepcopy(e) for e in doc.sections[0]._sectPr if e.tag in (qn('w:headerReference'),qn('w:footerReference'))]
    for section in list(doc.sections)[1:]:
        for existing in list(section._sectPr):
            if existing.tag in (qn('w:headerReference'),qn('w:footerReference')):section._sectPr.remove(existing)
        for ref in reversed(references):section._sectPr.insert(0,deepcopy(ref))
    doc.save(OUT)
    from embed_report_fonts import embed_fonts
    embed_fonts(OUT)
    texts='\n'.join(p.text for p in doc.paragraphs)
    assert all((evidence.RESULTS/'prompts'/name).read_text(encoding='utf-8').strip() in texts for name in ['dag_worker.txt','loop_worker.txt','dag_root.txt','dag_summary.txt','dag_finalizer.txt'])
    audit={'body_words':sum(len(t.split()) for _,t in BODY if t),'section_columns':[s._sectPr.find(qn('w:cols')).get(qn('w:num')) for s in doc.sections],'case_count':30,'prompts_unchanged':True,'body_chapters':['1','2','3','4','5','6'],'merged_subsections':['5.1','5.2','5.3'],'pdf_deliverable':False}
    (HERE/'word_verification.json').write_text(json.dumps(audit,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'docx':str(OUT),**audit},indent=2))

if __name__=='__main__':build()
