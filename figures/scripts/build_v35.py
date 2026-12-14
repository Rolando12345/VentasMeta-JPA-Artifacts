from pathlib import Path
import pandas as pd,numpy as np,matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.colors import TwoSlopeNorm
import argparse
from matplotlib import font_manager
parser=argparse.ArgumentParser()
parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[2])
parser.add_argument('--out',type=Path)
parser.add_argument('--only',type=int,nargs='+')
args=parser.parse_args()
r=args.root.resolve();out=args.out or r/'figures'/'generated';out.mkdir(parents=True,exist_ok=True)
plt.rcParams.update({'font.family':next((x for x in ['Times New Roman','Liberation Serif','DejaVu Serif'] if x in {f.name for f in font_manager.fontManager.ttflist}), 'serif'),'font.size':11,'svg.fonttype':'path','pdf.fonttype':42,'ps.fonttype':42})
colors=['#404040','#0072B2','#D55E00','#009E73'];ts=['T0','T1','T2','T3'];ops=['O1','O2'];sc=['S1','S2','S3']
def read(p):return pd.read_csv(r/p)
def save(f,n):
 if args.only and n not in args.only:
  plt.close(f);return
 for ax in f.axes:
  cb=getattr(ax,'_colorbar',None)
  if cb is not None and cb.solids is not None: cb.solids.set_rasterized(False)
 for e in ['svg','pdf','eps','png','tiff']:
  f.savefig(out/f'Figure_{n:02}.{e}',dpi=800,facecolor='white',**({'pil_kwargs':{'compression':'tiff_lzw'}} if e=='tiff' else {}))
 plt.close(f);print(n,flush=True)
def diagram(n,labels,positions,edges,sz):
 f,a=plt.subplots(figsize=sz);a.set(xlim=(0,1),ylim=(0,1));a.axis('off')
 for i,(x,y,w,h) in enumerate(positions):
  a.add_patch(Rectangle((x,y),w,h,facecolor='#edf3f7' if n!=16 or i<3 else '#e9f0e5',edgecolor='#476579'));a.text(x+w/2,y+h/2,labels[i],ha='center',va='center',fontsize=11)
 for i,j,l in edges:
  x,y,w,h=positions[i];X,Y,W,H=positions[j];p=np.array([x+w/2,y+h/2]);q=np.array([X+W/2,Y+H/2]);d=q-p;start=p+d/max(2*abs(d[0])/w,2*abs(d[1])/h);end=q-d/max(2*abs(d[0])/W,2*abs(d[1])/H);a.annotate('',end,start,arrowprops={'arrowstyle':'->','color':'#476579'});a.text(*((start+end)/2),l,fontsize=8,ha='center',va='bottom',backgroundcolor='white')
 if n==16:
  a.annotate('',xy=(.12,.91),xytext=(.12,.11),arrowprops=dict(arrowstyle='->',connectionstyle='bar,angle=90,fraction=-.10',color='#476579'))
  a.text(.025,.5,'Local validation / feedback',rotation=90,ha='center',va='center',fontsize=9)
 f.tight_layout();save(f,n)
diagram(1,['Python Experimental\nOrchestrator','k6 Load Generator','Spring Boot Application','Spring Data JPA /\nHibernate ORM','MySQL Database','psutil Resource Monitor','Experimental Evidence\nand Results'],[(.35,.83,.3,.13),(.01,.57,.29,.12),(.35,.57,.3,.12),(.35,.33,.3,.12),(.35,.08,.3,.12),(.70,.57,.29,.12),(.70,.08,.29,.13)],[(0,1,'Control'),(0,2,'Start'),(0,5,'Control'),(1,2,'HTTP'),(2,3,'Persistence'),(3,4,'SQL'),(5,2,'Sampling'),(5,6,'Resources'),(1,6,'')],(10,5.2))
diagram(2,['4 Treatments\nT0, T1, T2, T3','2 Business Operations\nO1, O2','3 Dataset Scales\nS1, S2, S3','3 Concurrency Levels\n1, 10, 25 VUs','72 Experimental Conditions','10 Repetitions per Condition','720 Experimental Runs'],[(.01+i*.25,.82,.23,.14) for i in range(4)]+[(.32,.55,.36,.13),(.32,.31,.36,.13),(.32,.07,.36,.13)],[(i,4,'') for i in range(4)]+[(4,5,''),(5,6,'')],(10,5))
g=read('data/original/dataset_maestro.csv').groupby(['variante','operacion','dataset','vus']).mean(numeric_only=True).reset_index()
for n,m,y,upper in [(3,'latencia_p95_ms','P95 Response Time (ms)',500),(5,'throughput_req_s','Throughput (requests/s)',None),(7,'cpu_promedio_percent','Mean CPU Utilization (%)',350),(8,'ram_promedio_mb','Resident Set Size (MiB)',None)]:
 f,axs=plt.subplots(2,3,figsize=(10,6.2),sharex=True,sharey=True)
 for i,o in enumerate(ops):
  for j,s in enumerate(sc):
   a=axs[i,j]
   for t,c in zip(ts,colors):
    q=g.query('operacion==@o and dataset==@s and variante==@t').sort_values('vus');a.plot(q.vus,q[m],'o-',color=c,label=t)
   a.set_title(f'{o} · {s}');a.set_xticks([1,10,25]);a.set_ylim(0,upper or g[m].max()*1.1);a.grid(axis='y',color='#dddddd');a.spines[['top','right']].set_visible(False)
 f.legend(*axs[0,0].get_legend_handles_labels(),loc='upper center',ncol=4,frameon=False);f.supxlabel('Concurrent Virtual Users');f.supylabel(y);f.tight_layout(rect=(.035,.04,1,.93));save(f,n)
p=read('analysis/descriptive/integral/03_comparaciones_P95.csv')
def heat(a,arr,rows,cols,lim,fmt='.1f'):
 im=a.pcolormesh(arr,cmap='RdBu',norm=TwoSlopeNorm(vmin=-lim,vcenter=0,vmax=lim),edgecolors='white',linewidth=.4);a.set_xticks(np.arange(len(cols))+.5,cols);a.set_yticks(np.arange(len(rows))+.5,rows);a.invert_yaxis()
 for i in range(len(rows)):
  for j in range(len(cols)):a.text(j+.5,i+.5,format(arr[i,j],fmt),ha='center',va='center',fontsize=9,color='white' if abs(arr[i,j])>.65*lim else 'black')
 return im
cols=[f'{s}\n{v} VUs' for s in sc for v in [1,10,25]]
f,axs=plt.subplots(2,1,figsize=(10,5.8));lim=abs(p.mejora_percent).max()
for a,o in zip(axs,ops):
 q=p.query('operacion==@o').pivot(index='tratamiento',columns=['escala','vus'],values='mejora_percent');im=heat(a,q.values,q.index,cols,lim);a.set_title(o)
f.subplots_adjust(right=.86,hspace=.55);f.colorbar(im,ax=axs,label='P95 improvement (%)');save(f,4)
f,axs=plt.subplots(1,2,figsize=(9,4),sharey=True)
for a,o in zip(axs,ops):
 for t,c in zip(ts,colors):
  q=g.query('operacion==@o and variante==@t and vus==25').sort_values('dataset');a.plot(q.dataset,q.latencia_p95_ms/q.latencia_p95_ms.iloc[0],'o-',label=t,color=c)
 a.set_title(o+' · 25 VUs');a.set_xlabel('Dataset scale');a.grid(axis='y')
axs[0].set_ylabel('P95 relative to S1');f.legend(*axs[0].get_legend_handles_labels(),loc='upper center',ncol=4,frameon=False);f.tight_layout(rect=(0,0,1,.9));save(f,6)
f,axs=plt.subplots(1,2,figsize=(9,4))
for a,o in zip(axs,ops):
 q=p.query('operacion==@o and escala=="S3" and vus==25').sort_values('tratamiento');y=np.arange(3);x=q.mejora_percent.to_numpy();lo=-q.ic95_cambio_superior.to_numpy();hi=-q.ic95_cambio_inferior.to_numpy();a.hlines(y,lo,hi,color=colors[1]);a.plot(x,y,'o',color=colors[1]);a.axvline(0,color='gray',linestyle='--');a.set_yticks(y,q.tratamiento);a.set_title(o);a.set_xlabel('P95 improvement (%)');a.grid(axis='x')
f.tight_layout();save(f,9)
f,a=plt.subplots(figsize=(10,4.5));q=p.pivot(index=['operacion','tratamiento'],columns=['escala','vus'],values='delta_cliff');im=heat(a,q.values,[' '.join(x) for x in q.index],cols,1,'.2f');f.colorbar(im,ax=a,label="Cliff's delta");f.tight_layout();save(f,10)
c=read('analysis/descriptive/campaign-comparison/comparaciones.csv');q=c[c.metric.eq('latencia_p95_ms')].pivot(index=['operacion','dataset','vus'],columns='tratamiento',values='difference_pp');f,a=plt.subplots(figsize=(8,5));im=heat(a,q.values,[f'{o} / {s} / {v} VUs' for o,s,v in q.index],['Pagination','DTO','Combined'],abs(q.values).max());f.colorbar(im,ax=a,label='Percentage points');a.set_title('Change in relative P95 improvement (pp)');f.tight_layout();save(f,11)
c=read('analysis/descriptive/integrated-cpu/comparacion_cpu.csv')
for n,o in [(12,'O1'),(13,'O2')]:
 f,a=plt.subplots(figsize=(8,5));q=c.query('operacion==@o and dataset=="S3" and vus==25').sort_values('variante');x=np.arange(4);a.bar(x-.18,q.ponderado_ms_req_original,.36,label='Original',color=colors[1]);a.bar(x+.18,q.ponderado_ms_req_complementaria,.36,label='Complementary',color=colors[2]);a.set_xticks(x,q.variante);a.set_ylabel('Java CPU time (ms/request)');a.set_xlabel('Treatment');a.set_title(o+' — S3, 25 VUs');a.legend(frameon=False);f.tight_layout();save(f,n)
c=read('analysis/sensitivity/verified-original/datos_figura.csv');f,axs=plt.subplots(1,2,figsize=(10,4),sharey=True)
for a,o in zip(axs,ops):
 for t,col in zip(ts,colors):
  q=c.query('operacion==@o and variante==@t').sort_values('segmento');a.plot(q.segmento*10-5,q.normalized_p95,'o-',label=t,color=col)
 a.set_title(o);a.set_xlabel('Measurement time (s)');a.grid(axis='y');a.legend(frameon=False)
axs[0].set_ylabel('Median normalized P95');f.tight_layout();save(f,14)
c=read('analysis/sensitivity/recovered-temporal/datos_figura.csv');f,a=plt.subplots(figsize=(8,5));
for (o,v),q in c.groupby(['operacion','vus']):
 q=q.sort_values('intervalo');a.plot(q.intervalo*10-5,q.p95_normalizado,'o-',label=f'{o}, {v} VUs')
a.axhline(1,color='gray',linestyle='--');a.set(xlabel='Measurement time (s)',ylabel='Median normalized P95');a.legend(frameon=False);f.tight_layout();save(f,15)
diagram(16,['1. Operational context\nOperation · Data scale · Concurrency','2. Candidate strategies\nBaseline · Pagination · DTO · Combined','3. Performance assessment\nP95 · Throughput · CPU · RSS','4. Evidence assessment\nPractical relevance · Uncertainty · Consistency','5. Multi-objective selection\nPareto frontier · Operational priorities','6. Context-aware decision\nConditional recommendation · Local validation'],[(.12,.85-i*.16,.76,.12) for i in range(6)],[(i,i+1,'') for i in range(5)],(8,8))
