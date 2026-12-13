import pandas as pd, numpy as np, zipfile, hashlib, pathlib, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams.update({"font.family":"serif","font.serif":["Times New Roman","Liberation Serif"],"svg.fonttype":"none","pdf.fonttype":42})
from matplotlib.colors import TwoSlopeNorm
import sys
base=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parent.parent; out=pathlib.Path(__file__).parent
p=base/'dataset_maestro(3).csv'; z=zipfile.ZipFile(base/'Evidencias_Complementarias_VentasMeta.zip'); a=pd.read_csv(p); b=pd.read_csv(z.open('dataset_complementario.csv'))
assert len(a)==720 and len(b)==160 and a.prueba.is_unique and b.prueba.is_unique
assert a.errores.sum()==b.errores.sum()==0
assert hashlib.sha256(p.read_bytes()).hexdigest()=='094b63797dcc50aca34d9a468f4f1aa0c86de3b8ec6792d1db167188f859056e'
assert hashlib.sha256(z.read('dataset_complementario.csv')).hexdigest()=='2180a4389ecc8615e84dfbe1e5a094246543928314ddb691b6f4c35d2b128822'
a=a[a.dataset.isin(['S1','S3']) & a.vus.isin([1,25])].copy(); assert len(a)==320
metrics=['latencia_p95_ms','throughput_req_s','cpu_promedio_percent','ram_promedio_mb']; keys=['operacion','dataset','vus','tratamiento']; rows=[]; scales=[]; desc=[]
for name,d in [('Original',a),('Complementary',b)]:
 d=d.copy(); d['tratamiento']=d.variante.str[-1].astype(int); g=d.groupby(keys)[metrics].agg(['mean','std','count']); g.columns=['_'.join(x) for x in g.columns]; g=g.reset_index(); g['campaign']=name; desc.append(g)
 for (op,s,v),q in d.groupby(keys[:3]):
  means=q.groupby('tratamiento')[metrics].mean(); assert len(means)==4
  for t in [1,2,3]:
   for m in metrics:
    sign=1 if m=='throughput_req_s' else -1
    rows.append([name,op,s,v,t,m,means.loc[0,m],means.loc[t,m],sign*100*(means.loc[t,m]/means.loc[0,m]-1)])
 for (op,v,t),q in d.groupby(['operacion','vus','tratamiento']):
  means=q.groupby('dataset').latencia_p95_ms.mean(); scales.append([name,op,v,t,means.S3/means.S1])
r=pd.DataFrame(rows,columns=['campaign',*keys,'metric','baseline_mean','treatment_mean','improvement_pct']); w=r.pivot(index=keys+['metric'],columns='campaign',values='improvement_pct').reset_index(); w['difference_pp']=w.Complementary-w.Original; w['direction_agreement']=np.sign(w.Original)==np.sign(w.Complementary); w.to_csv(out/'comparaciones.csv',index=False); r.to_csv(out/'efectos.csv',index=False); pd.concat(desc).to_csv(out/'descriptivos.csv',index=False); sc=pd.DataFrame(scales,columns=['campaign','operation','vus','treatment','S3_S1_P95']); sc.to_csv(out/'escalabilidad.csv',index=False)
print(w[w.metric=='latencia_p95_ms'].to_string(index=False)); print(w.groupby(['metric','operacion']).direction_agreement.agg(['sum','count'])); print(w.groupby(['metric','operacion','tratamiento'])[['Original','Complementary']].mean().to_string()); print(sc[sc.vus==25].to_string(index=False))
for m,label in zip(metrics,['P95 latency','Throughput','Mean JVM CPU','Mean RSS']):
 q=w[w.metric==m]; fig,ax=plt.subplots(figsize=(7.6,4.8)); ax.axhline(0,color='gray',lw=.7); ax.axvline(0,color='gray',lw=.7); lo=min(q.Original.min(),q.Complementary.min(),0)-5; hi=max(q.Original.max(),q.Complementary.max(),0)+5; ax.plot([lo,hi],[lo,hi],ls='--',color='gray',lw=.8); 
 for (op,t),v in q.groupby(['operacion','tratamiento']): ax.scatter(v.Original,v.Complementary,label=f'{op} / {t}',marker='o' if op=='O1' else '^',s=45)
 ax.set(xlabel='Original improvement (%)',ylabel='Complementary improvement (%)',title=label,xlim=(lo,hi),ylim=(lo,hi)); ax.legend(ncol=2,fontsize=8); fig.tight_layout(); fig.savefig(out/f'{m}.png',dpi=600); [fig.savefig(out/f'{m}.{ext}') for ext in ('svg','eps','pdf')]; plt.close(fig)
q=w[w.metric=='latencia_p95_ms'].copy(); q['condition']=q.operacion+' / '+q.dataset+' / '+q.vus.astype(str)+' VUs'; mat=q.pivot(index='condition',columns='tratamiento',values='difference_pp'); fig,ax=plt.subplots(figsize=(7,5)); lim=max(abs(mat.to_numpy()).max(),1); im=ax.imshow(mat,cmap='RdBu',norm=TwoSlopeNorm(vmin=-lim,vcenter=0,vmax=lim),aspect='auto'); ax.set_xticks(range(3),['Pagination','DTO','Combined']); ax.set_yticks(range(len(mat)),mat.index); ax.set_title('Change in relative P95 improvement (pp)');
for i in range(len(mat)):
 for j in range(3): ax.text(j,i,f'{mat.iloc[i,j]:+.1f}',ha='center',va='center',color='white' if abs(mat.iloc[i,j])>lim*.6 else 'black')
fig.colorbar(im,ax=ax,label='Percentage points'); fig.tight_layout(); fig.savefig(out/'p95_heatmap.png',dpi=600); [fig.savefig(out/f'p95_heatmap.{ext}') for ext in ('svg','eps','pdf')]; plt.close(fig)
