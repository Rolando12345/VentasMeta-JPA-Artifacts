from pathlib import Path
import zipfile, pandas as pd, numpy as np, matplotlib.pyplot as plt, json
p=Path(__file__).parent
z=zipfile.ZipFile(p/'Analisis_Temporal_Original.zip')
def read(n): return pd.read_csv(z.open(next(x for x in z.namelist() if x.endswith(n))))
e=read('estabilidad_ejecuciones.csv'); s=read('segmentos_temporales.csv'); a=read('inventario_trazas.csv'); h=read('inventario_evidencias.csv'); h=h[h.archivo.str.endswith('.eventos_k6.json')]; m=a.merge(h,on=['prueba','archivo'],validate='one_to_one',suffixes=('_actual','_historico')); assert len(m)==720 and (m.sha256_actual==m.sha256_historico).all() and (m.bytes_actual==m.bytes_historico).all(); m.to_csv(p/'verificacion_hash.csv',index=False)
assert len(s)==4320 and s.solicitudes.sum()==1627878 and len(e)==720
k=['operacion','dataset','vus','variante']; metrics=['p95_original_ms','p95_primeros_30s_ms','p95_ultimos_30s_ms']; g=e.groupby(k)[metrics].mean().reset_index(); b=g[g.variante=='T0'].drop(columns='variante'); c=g[g.variante!='T0'].merge(b,on=k[:3],suffixes=('','_base')); 
for x in metrics: c[x+'_mejora_pct']=100*(1-c[x]/c[x+'_base'])
cols=[x+'_mejora_pct' for x in metrics]; c['cambio_signo_60_vs_30']=np.sign(c[cols[0]])!=np.sign(c[cols[2]]); c.to_csv(p/'sensibilidad_contrastes.csv',index=False); print(c.groupby(['operacion','variante'])[cols].mean().round(3)); print('sign changes',c.cambio_signo_60_vs_30.sum(), 'of',len(c)); print('half change median', (100*(e.p95_ultimos_30s_ms/e.p95_primeros_30s_ms-1)).median()); print('max delta',e.diferencia_p95_ms.max());
e['cambio_mitades_pct']=100*(e.p95_ultimos_30s_ms/e.p95_primeros_30s_ms-1); e.groupby(k).agg(n=('prueba','size'),cambio_mediano=('cambio_p95_percent','median'),cv_mediano=('cv_p95_percent','median'),mitades_mediana=('cambio_mitades_pct','median')).reset_index().to_csv(p/'estabilidad_condiciones.csv',index=False)
s=s.merge(e[['prueba','p95_original_ms']],on='prueba'); s['normalized_p95']=s.latencia_p95_ms/s.p95_original_ms; d=s.groupby(['operacion','variante','segmento']).normalized_p95.median().reset_index(); d.to_csv(p/'datos_figura.csv',index=False)
fig,ax=plt.subplots(1,2,figsize=(8,3.4),sharey=True)
for axis,(op,sub) in zip(ax,d.groupby('operacion')):
 for v,t in sub.groupby('variante'): axis.plot(t.segmento*10-5,t.normalized_p95,marker='o',label=v)
 axis.axhline(1,color='gray',linestyle='--',linewidth=.8); axis.set_title(op); axis.set_xlabel('Measurement time (s)'); axis.grid(alpha=.2); axis.legend(frameon=False)
ax[0].set_ylabel('Median normalized P95'); fig.tight_layout()
for ext in ['svg','pdf','eps','png']: fig.savefig(p/f'estabilidad_original.{ext}',dpi=600)
