from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
p=Path(__file__).parent
f=pd.read_csv(p/'intervalos.csv'); s=pd.read_csv(p/'estabilidad_ejecuciones.csv'); g=f.groupby(['operacion','vus','intervalo']).p95_normalizado.median().reset_index(); g.to_csv(p/'datos_figura.csv',index=False)
plt.rcParams.update({'font.family':'Liberation Serif','svg.fonttype':'none','pdf.fonttype':42})
fig,ax=plt.subplots(figsize=(6.5,4))
for (op,v),d in g.groupby(['operacion','vus']): ax.plot(d.intervalo*10-5,d.p95_normalizado,marker='o',label=f'{op}, {v} VUs')
ax.axhline(1,color='gray',linestyle='--'); ax.set(xlabel='Measurement time (s)',ylabel='Median normalized interval P95',xticks=[5,15,25,35,45,55]); ax.legend(frameon=False); fig.tight_layout()
for ext in ['svg','pdf','eps','png']: fig.savefig(p/f'estabilidad_p95.{ext}',dpi=600)
print(s.describe().to_string()); print('decreases', (s.p95_cambio_pct<0).sum(), 'below -20', (s.p95_cambio_pct<-20).sum(), 'above 20',(s.p95_cambio_pct>20).sum())
