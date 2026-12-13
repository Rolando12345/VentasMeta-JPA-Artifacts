import zipfile,json,hashlib,itertools
import pandas as pd,numpy as np
from scipy.stats import rankdata
import matplotlib.pyplot as plt
plt.rcParams.update({"font.family":"serif","font.serif":["Times New Roman","Liberation Serif"],"svg.fonttype":"none","pdf.fonttype":42})
from pathlib import Path
z=zipfile.ZipFile(Path(__file__).resolve().parent.parent/'Evidencias_Complementarias_VentasMeta.zip'); out=Path(__file__).resolve().parent; d=pd.read_csv(z.open('dataset_complementario.csv')); p=json.loads(z.read('plan_experimental.json')); a=json.loads(z.read(next(n for n in z.namelist() if n.endswith('04_resumen_auditoria.json')))); assert hashlib.sha256(z.read('dataset_complementario.csv')).hexdigest()==a['dataset_sha256']; assert hashlib.sha256(z.read('plan_experimental.json')).hexdigest()==a['plan_sha256']; assert len(d)==160 and d.prueba.nunique()==160 and d.errores.sum()==0 and d.solicitudes.sum()==484289
for x in p['plan']:
 r=d.set_index('prueba').loc[x['nombre']]; assert all(r[k]==x[v] for k,v in [('variante','variante'),('operacion','operacion'),('dataset','escala'),('vus','vus'),('repeticion','repeticion'),('orden_experimental','orden'),('bloque_experimental','bloque')])
keys=['operacion','dataset','vus','variante']; metrics={'latencia_p95_ms':'P95 latency (ms)','throughput_req_s':'Throughput (req/s)','cpu_promedio_percent':'Mean CPU (%)','ram_promedio_mb':'Mean RSS (MiB)'}
d['cpu_proxy_ms_req']=d.cpu_promedio_percent*600/d.solicitudes; metrics['cpu_proxy_ms_req']='Approx. CPU time (ms/request)'
s=d.groupby(keys)[list(metrics)].agg(['mean','std','median','min','max']); s.columns=['_'.join(c) for c in s.columns]; s.to_csv(out/'descriptivos.csv'); rows=[]; rng=np.random.default_rng(20261201)
for k,g in d.groupby(keys[:3]):
 for m in metrics:
  w=g.pivot(index='repeticion',columns='variante',values=m); assert w.shape==(5,4)
  for t in ['C1','C2','C3']:
   b=w.C0.to_numpy(); v=w[t].to_numpy(); diff=v-b; sign=1 if m=='throughput_req_s' else -1; imp=sign*100*(v.mean()-b.mean())/b.mean(); idx=rng.integers(0,5,(10000,5)); boot=sign*100*(v[idx].mean(1)-b[idx].mean(1))/b[idx].mean(1); perm=np.array(list(itertools.product([-1,1],repeat=5))); pv=np.mean(np.abs(perm@diff)>=abs(diff.sum())-1e-10); ranks=rankdata(abs(diff[diff!=0])); rb=np.sum(ranks*np.sign(diff[diff!=0]))/ranks.sum() if len(ranks) else 0
   rows.append(dict(zip(keys[:3],k),variante=t,metrica=m,media_C0=b.mean(),media_tratamiento=v.mean(),mejora_pct=imp,ic_boot_inf=np.quantile(boot,.025),ic_boot_sup=np.quantile(boot,.975),p_signflip=pv,rank_biserial=rb,pares_favorables=int(sum(sign*diff>0))))
r=pd.DataFrame(rows); r['p_holm']=np.nan
for m,g in r.groupby('metrica'):
 ix=g.p_signflip.sort_values().index; r.loc[ix,'p_holm']=np.minimum(1,np.maximum.accumulate(r.loc[ix,'p_signflip'].to_numpy()*np.arange(len(ix),0,-1)))
r.to_csv(out/'comparaciones_pareadas.csv',index=False)
for m,label in metrics.items():
 fig,axs=plt.subplots(2,4,figsize=(13,6),sharey=False)
 for ax,(k,g) in zip(axs.flat,d.groupby(keys[:3])):
  for _,rep in g.groupby('repeticion'):
   rep=rep.set_index('variante').loc[['C0','C1','C2','C3']]; ax.plot(range(4),rep[m],color='0.7',linewidth=.7,marker='o',markersize=3)
  means=g.groupby('variante')[m].mean(); ax.plot(range(4),means,marker='D',linewidth=2); ax.set_xticks(range(4),means.index); ax.set_title(' / '.join(map(str,k))+' VUs'); ax.grid(axis='y',alpha=.2)
 fig.supylabel(label); fig.tight_layout(); fig.savefig(out/(m+'.png'),dpi=600); fig.savefig(out/(m+'.pdf')); [fig.savefig(out/(m+'.'+ext)) for ext in ('svg','eps','pdf')]; plt.close(fig)
q=r[r.metrica=='latencia_p95_ms']; print(q[['operacion','dataset','vus','variante','mejora_pct','p_signflip']].to_string(index=False)); print(r.groupby(['metrica','operacion','variante']).mejora_pct.mean().to_string()); print('MAX',r.p_holm.min()); print(d.groupby(keys[:3]).size()); print('audit',a)
