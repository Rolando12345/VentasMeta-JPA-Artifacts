import pandas as pd,numpy as np,matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from pathlib import Path
import xml.etree.ElementTree as E
import glob, re, shutil, subprocess, zipfile
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
root=Path('/mnt/data'); out=root/'work'/'figures'; dirs={k:out/v for k,v in enumerate(['01_Diagramas_Drawio','02_Figuras_SVG','03_Figuras_PDF','04_Figuras_PNG_600dpi','05_Datos_CSV','06_Scripts_Python'],1)}
for p in dirs.values():p.mkdir(parents=True,exist_ok=True)
df=pd.read_csv(next(root.glob('dataset_maestro*.csv'))); keys=['variante','operacion','dataset','vus']; metrics=['latencia_p95_ms','throughput_req_s','cpu_promedio_percent','ram_promedio_mb']; g=df.groupby(keys)[metrics].mean().reset_index(); assert len(df)==720 and df.groupby(keys).size().eq(10).all() and df.prueba.nunique()==720
s=pd.read_csv(next(root.glob('estadistica_descriptiva*.csv'))); z=g.merge(s,on=keys); print('max differences',[(m,abs(z[m]-z[m+'_mean']).max()) for m in metrics]); print(df.solicitudes.sum(),df.errores.sum())
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none'})
colors=['#424242','#0072B2','#D55E00','#009E73']; ts=['T0','T1','T2','T3']; scales=['S1','S2','S3']; ops=['O1','O2']
def save(fig,n,data=None):
 for k,ext in [(2,'svg'),(3,'pdf'),(4,'png')]:fig.savefig(dirs[k]/f'Figure_{n:02}.{ext}',dpi=600,bbox_inches='tight',facecolor='white')
 if data is not None:data.to_csv(dirs[5]/f'Figure_{n:02}.csv',index=False)
 plt.close(fig)
for n,m,y in [(4,metrics[0],'P95 Response Time (ms)'),(6,metrics[1],'Throughput (requests/s)'),(8,metrics[2],'Process CPU Utilization (%)'),(9,metrics[3],'Resident Set Size (MiB)')]:
 fig,axs=plt.subplots(2,3,figsize=(8.5,5.1),sharex=True,sharey=True)
 for i,op in enumerate(ops):
  for j,sc in enumerate(scales):
   ax=axs[i,j]; ax.set_title(f'{op} · {sc}'); ax.grid(axis='y',alpha=.2)
   for t,c in zip(ts,colors):
    a=g[(g.operacion==op)&(g.dataset==sc)&(g.variante==t)].sort_values('vus'); ax.plot(a.vus,a[m],marker='o',color=c,label=t,linewidth=1.5)
   ax.set_xticks([1,10,25]); ax.set_ylim(bottom=0)
 fig.supxlabel('Concurrent Virtual Users'); fig.supylabel(y); fig.legend(ts,loc='upper center',ncol=4,frameon=False); fig.tight_layout(rect=(.04,.04,1,.92)); save(fig,n,g[keys+[m]])
a=g.merge(g[g.variante=='T0'][['operacion','dataset','vus',metrics[0]]],on=['operacion','dataset','vus'],suffixes=('','_base')); a=a[a.variante!='T0'].copy(); a['improvement_pct']=100*(a[metrics[0]+'_base']-a[metrics[0]])/a[metrics[0]+'_base']; fig,axs=plt.subplots(2,1,figsize=(8,4.5)); lim=abs(a.improvement_pct).max()
for ax,op in zip(axs,ops):
 b=a[a.operacion==op].pivot(index='variante',columns=['dataset','vus'],values='improvement_pct'); im=ax.imshow(b,cmap='RdBu',vmin=-lim,vmax=lim,aspect='auto'); ax.set_title(op); ax.set_yticks(range(3),b.index); ax.set_xticks(range(9),[f'{x}\n{v} VUs' for x,v in b.columns]);
 for i in range(3):
  for j in range(9):ax.text(j,i,f'{b.iloc[i,j]:.1f}',ha='center',va='center',fontsize=8,color='white' if abs(b.iloc[i,j])>lim*.55 else 'black')
fig.subplots_adjust(right=.86,hspace=.65); fig.colorbar(im,ax=axs,label='P95 improvement (%)',fraction=.035,pad=.04); save(fig,5,a[keys+[metrics[0],metrics[0]+'_base','improvement_pct']])
b=g[g.vus==25].copy(); b['relative_p95']=b[metrics[0]]/b.groupby(['variante','operacion'])[metrics[0]].transform('first'); fig,axs=plt.subplots(1,2,figsize=(7.8,3.5),sharey=True)
for ax,op in zip(axs,ops):
 for t,c in zip(ts,colors):
  q=b[(b.operacion==op)&(b.variante==t)]; ax.plot(q.dataset,q.relative_p95,marker='o',color=c,label=t)
 ax.set_title(op+' · 25 VUs'); ax.grid(axis='y',alpha=.2); ax.set_xlabel('Dataset Scale')
axs[0].set_ylabel('P95 relative to S1'); fig.legend(ts,loc='upper center',ncol=4,frameon=False); fig.tight_layout(rect=(0,0,1,.88)); save(fig,7,b[keys+[metrics[0],'relative_p95']])
# Editable diagrams: same node coordinates in drawio and vector render.
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

def diagram(n,nodes,edges,W,H):
 fig,ax=plt.subplots(figsize=(W/100,H/100)); ax.set_xlim(0,W);ax.set_ylim(H,0);ax.axis('off'); mx=E.Element('mxfile'); di=E.SubElement(mx,'diagram',name=f'Figure {n}'); model=E.SubElement(di,'mxGraphModel',pageWidth=str(W),pageHeight=str(H)); r=E.SubElement(model,'root');E.SubElement(r,'mxCell',id='0');E.SubElement(r,'mxCell',id='1',parent='0'); lookup={}
 for id,label,x,y,w,h in nodes:
  lookup[id]=(x,y,w,h); cell=E.SubElement(r,'mxCell',id=id,value=label.replace('\n','<br>'),style='rounded=0;whiteSpace=wrap;html=1;fillColor=#EDF3F7;strokeColor=#476579;fontColor=#172D3B;',vertex='1',parent='1'); E.SubElement(cell,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),attrib={'as':'geometry'}); ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='square,pad=0',facecolor='#EDF3F7',edgecolor='#476579',linewidth=1));ax.text(x+w/2,y+h/2,label,ha='center',va='center',fontsize=9)
 for j,(u,v,label) in enumerate(edges):
  x,y,w,h=lookup[u]; X,Y,Ww,Hh=lookup[v]; p=np.array([x+w/2,y+h/2]); q=np.array([X+Ww/2,Y+Hh/2]); delta=q-p; start=p+delta/min(2*abs(delta[0])/w if delta[0] else 1e9,2*abs(delta[1])/h if delta[1] else 1e9) if False else p+delta/max(2*abs(delta[0])/w,2*abs(delta[1])/h); end=q-delta/max(2*abs(delta[0])/Ww,2*abs(delta[1])/Hh); ax.add_patch(FancyArrowPatch(start,end,arrowstyle='-|>',mutation_scale=12,color='#476579',linewidth=1));
  if label:ax.text(*( (start+end)/2 ),label,fontsize=7,ha='center',va='bottom',backgroundcolor='white')
  cell=E.SubElement(r,'mxCell',id='e'+str(j),value=label,style='endArrow=block;html=1;strokeColor=#476579;',edge='1',parent='1',source=u,target=v); E.SubElement(cell,'mxGeometry',relative='1',attrib={'as':'geometry'})
 E.ElementTree(mx).write(dirs[1]/f'Figure_{n:02}.drawio',encoding='utf-8',xml_declaration=True);save(fig,n)
diagram(1,[('a','Python Experimental\nOrchestrator',280,10,220,60),('b','k6 Load Generator',20,120,190,55),('c','Spring Boot Application',290,120,200,55),('d','Spring Data JPA /\nHibernate ORM',290,220,200,55),('e','MySQL Database',290,320,200,55),('f','psutil Resource Monitor',570,120,200,55),('g','Experimental Evidence\nand Results',570,320,200,60)],[('a','b','Control'),('a','c','Start'),('a','f','Control'),('b','c','HTTP'),('c','d','Persistence'),('d','e','SQL'),('f','c','Sampling'),('f','g','Resources'),('b','g','')],800,410)
diagram(2,[(str(i),lab,15+i*195,15,175,65) for i,lab in enumerate(['4 Treatments\nT0, T1, T2, T3','2 Business Operations\nO1, O2','3 Dataset Scales\nS1, S2, S3','3 Concurrency Levels\n1, 10, 25 VUs'])]+[('c','72 Experimental Conditions',280,135,230,55),('r','10 Repetitions per Condition',280,230,230,55),('z','720 Experimental Runs',280,325,230,55)],[(str(i),'c','') for i in range(4)]+[('c','r',''),('r','z','')],800,400)
diagram(3,[(str(i),lab,x,45,w,75) for i,(lab,x,w) in enumerate([('Warm-up\n60 s',10,200),('Measurement\n60 s · Official metrics',225,200),('Cooldown\n60 s',440,200),('Inter-run Pause\n30 s',655,110)])],[(str(i),str(i+1),'') for i in range(3)],780,150)
diagram(10,[('a','Business Operation Characterization',170,10,350,45),('b','Performance Bottleneck Identification',170,80,350,45),('c','Candidate Optimization Strategies',170,150,350,45),('d','Multidimensional Benchmarking',170,220,350,45),('e','Performance Targets and Functional\nRequirements Met?',170,290,350,55),('f','Strategy Selection and Deployment\nDocumentation and Monitoring',170,385,350,65),('g','Reassess Candidates',560,220,180,45)],[('a','b',''),('b','c',''),('c','d',''),('d','e',''),('e','f','Yes'),('e','g','No'),('g','c','')],760,470)
# document
D=Document(next(root.glob('*.docx'))); P=D.paragraphs; T=D.tables
refs=[p for p in P[8:40] if re.match(r'^\[\d+\]',p.text)]; body=D._element.body
for p in refs:body.insert(len(body)-1,p._p)
def remove(p):p._element.getparent().remove(p._element)
for i in [7,16,17,40,*range(369,377),*range(394,428),173,225,263,595]:
 if P[i]._p.getparent() is not None:remove(P[i])
remove(T[8]); P[2].text='Resumen';P[4].text='Palabras clave'
# insert reference heading
h=D.add_paragraph('Referencias'); refs[0]._p.addprevious(h._p)
# convert latex with pandoc to native OMML, including inline math
from copy import deepcopy
for p in list(D.paragraphs):
 t=p.text.strip()
 if re.fullmatch(r'[\w.-]+\+\d+',t) or not t:remove(p);continue
 if '\\[' in t or '\\(' in t:
  tag=re.search(r'\\tag\{(\d+)\}',t); md=re.sub(r'\\tag\{\d+\}','',t).replace('\\[','$$').replace('\\]','$$').replace('\\(','$').replace('\\)','$'); subprocess.run(['pandoc','-f','markdown','-t','docx','-o',str(root/'work'/'math.docx')],input=md.encode(),check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); tmp=Document(root/'work'/'math.docx'); pp=tmp.paragraphs[0]; p.clear();
  for child in pp._p:
   if child.tag!=qn('w:pPr'):p._p.append(deepcopy(child))
  if tag:p.add_run('    ('+tag.group(1)+')')
  if md.startswith('$$'):p.alignment=WD_ALIGN_PARAGRAPH.CENTER
for p in list(D.paragraphs):
 t=p.text.strip(); m=re.match(r'^Figura (\d+)\.',t)
 if m:
  n=int(m.group(1)); pic=D.add_paragraph();pic.alignment=WD_ALIGN_PARAGRAPH.CENTER;pic.add_run().add_picture(str(dirs[4]/f'Figure_{n:02}.png'),width=Inches(6.35));p._p.addprevious(pic._p);pic.paragraph_format.keep_with_next=True
# normalize
sec=D.sections[0];sec.page_width=Inches(8.27);sec.page_height=Inches(11.69);sec.top_margin=sec.bottom_margin=Inches(.8);sec.left_margin=sec.right_margin=Inches(.85)
for style in D.styles:
 if style.type in (1,2):style.font.name='Times New Roman';style.font.color.rgb=RGBColor(0,0,0)
for p in D.paragraphs:
 t=p.text.strip(); fmt=p.paragraph_format;fmt.space_before=Pt(0);fmt.space_after=Pt(5);fmt.line_spacing=1.05;fmt.page_break_before=False
 ishead=bool(re.match(r'^\d+(?:\.\d+)*\.\s+\D',t)) and len(t)<150 or t in ['Resumen','Palabras clave','Referencias']; cap=bool(re.match(r'^(Figura|Tabla) \d+\.',t)); title=p._p is P[0]._p; subtitle=p._p is P[1]._p
 if ishead:p.style='Heading 1' if re.match(r'^\d\.\s',t) or t=='Referencias' else 'Heading 2';fmt.keep_with_next=True;fmt.space_before=Pt(8)
 else:p.style='Normal';fmt.keep_with_next=bool(t.startswith('Tabla ') and cap) or bool(p._p.xpath('.//w:drawing'))
 p.alignment=WD_ALIGN_PARAGRAPH.CENTER if title or subtitle or t.startswith('Figura ') and cap or p._p.xpath('.//w:drawing') or p._p.xpath('.//m:oMathPara') else WD_ALIGN_PARAGRAPH.LEFT if ishead or cap else WD_ALIGN_PARAGRAPH.JUSTIFY
 for run in p.runs:
  run.font.name='Times New Roman';run.font.size=Pt(17 if title else 12 if ishead or subtitle else 9 if cap or t.startswith('Nota.') else 11);run.font.color.rgb=RGBColor(0,0,0);run.bold=title or ishead or cap;run.underline=False
for table in D.tables:
 table.autofit=True
 for i,row in enumerate(table.rows):
  trpr=row._tr.get_or_add_trPr();trpr.append(OxmlElement('w:cantSplit'))
  if i==0:trpr.append(OxmlElement('w:tblHeader'))
  for cell in row.cells:
   for p in cell.paragraphs:
    p.paragraph_format.space_after=Pt(2);p.paragraph_format.space_before=Pt(2);p.paragraph_format.line_spacing=1;p.alignment=WD_ALIGN_PARAGRAPH.LEFT
    for r in p.runs:r.font.name='Times New Roman';r.font.size=Pt(9);r.font.color.rgb=RGBColor(0,0,0);r.bold=i==0 or r.bold
D.save(root/'Articulo_VentasMeta_V1_0.docx')
shutil.copy(__file__,dirs[6]/'build.py'); (out/'README.txt').write_text('Figures 4–9: arithmetic means of ten runs per condition, computed from dataset_maestro.csv. Figure 7: normalized to S1 at 25 VUs. Figure 9: MiB according to manuscript equation RSS/2^20; original monitor script not supplied. No inferential statistics. Script build.py uses the original uploaded files in /mnt/data. Diagrams are conceptual and editable.\n',encoding='utf-8');shutil.make_archive(str(root/'Figuras_VentasMeta_Paper'),'zip',out)
