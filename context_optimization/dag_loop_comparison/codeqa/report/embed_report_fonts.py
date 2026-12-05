"""Embed the editable-embedding-permitted font family used in the PDF."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree
import uuid

W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P='http://schemas.openxmlformats.org/package/2006/relationships'
C='http://schemas.openxmlformats.org/package/2006/content-types'
FONT=Path('D:/texlive/2025/texmf-dist/fonts/opentype/public/newtx')

def embed_fonts(path):
    with ZipFile(path) as z:parts={n:z.read(n) for n in z.namelist()}
    fonts=etree.fromstring(parts['word/fontTable.xml'])
    rels=etree.fromstring(parts.get('word/_rels/fontTable.xml.rels',f'<Relationships xmlns="{P}"/>'.encode()))
    font=next((f for f in fonts if f.get('{'+W+'}name')=='TeX Gyre TermesX'),None)
    if font is None:
        font=etree.SubElement(fonts,'{'+W+'}font');font.set('{'+W+'}name','TeX Gyre TermesX')
    for role,file in [('Regular','Regular'),('Bold','Bold'),('Italic','Italic'),('BoldItalic','BoldItalic')]:
        data=bytearray((FONT/f'TeXGyreTermesX-{file}.otf').read_bytes())
        guid=uuid.uuid4();key=guid.bytes[::-1]
        for i in range(32):data[i]^=key[i%16]
        name=f'termesx-{file.lower()}.odttf';rid='rIdTermes'+role
        parts['word/fonts/'+name]=bytes(data)
        rel=etree.SubElement(rels,'{'+P+'}Relationship',Id=rid,Type=R+'/font',Target='fonts/'+name)
        e=etree.SubElement(font,'{'+W+'}embed'+role)
        e.set('{'+R+'}id',rid);e.set('{'+W+'}fontKey','{'+str(guid).upper()+'}')
    parts['word/fontTable.xml']=etree.tostring(fonts,xml_declaration=True,encoding='UTF-8',standalone=True)
    parts['word/_rels/fontTable.xml.rels']=etree.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
    types=etree.fromstring(parts['[Content_Types].xml'])
    if not any(e.get('Extension')=='odttf' for e in types):
        etree.SubElement(types,'{'+C+'}Default',Extension='odttf',ContentType='application/vnd.openxmlformats-officedocument.obfuscatedFont')
    parts['[Content_Types].xml']=etree.tostring(types,xml_declaration=True,encoding='UTF-8',standalone=True)
    settings=etree.fromstring(parts['word/settings.xml'])
    if settings.find('{'+W+'}embedTrueTypeFonts') is None:etree.SubElement(settings,'{'+W+'}embedTrueTypeFonts')
    parts['word/settings.xml']=etree.tostring(settings,xml_declaration=True,encoding='UTF-8',standalone=True)
    tmp=path.with_suffix('.tmp.docx')
    with ZipFile(tmp,'w',ZIP_DEFLATED) as z:
        for name,data in parts.items():z.writestr(name,data)
    tmp.replace(path)
