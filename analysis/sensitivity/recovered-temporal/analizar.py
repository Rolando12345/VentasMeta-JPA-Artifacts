import zipfile,json,hashlib,sys
from pathlib import Path
import pandas as pd,numpy as np
from collections import defaultdict
out=Path(__file__).parent
base=Path(sys.argv[1]) if len(sys.argv)>1 else out.parent
z=zipfile.ZipFile(base/'Trazas_Temporales_Complementarias.zip'); e=zipfile.ZipFile(base/'Evidencias_Complementarias_VentasMeta.zip'); d=pd.read_csv(e.open('dataset_complementario.csv')).set_index('prueba'); inv=pd.read_csv(e.open(next(n for n in e.namelist() if '02_inventario' in n))); hashes={str(r.archivo).replace('\\','/').split('/')[-1]:r.sha256 for r in inv.itertuples()}; rows=[]
for n in z.namelist():
 name=n.split('.')[0]; r=d.loc[name]; prefix=r.operacion.lower(); starts=defaultdict(list); durations=defaultdict(list); h=hashlib.sha256()
 with z.open(n) as f:
  for l in f:
   h.update(l)
   if b'"phase":"measurement"' not in l or not (b'_request_start_epoch_ms"' in l or b'_duration_ms"' in l): continue
   x=json.loads(l); a=x['data']; v=a['tags']['vu_id']; m=x['metric']
   if m==prefix+'_request_start_epoch_ms': starts[v].append(a['value'])
   elif m==prefix+'_duration_ms': durations[v].append(a['value'])
 assert h.hexdigest()==hashes[n],n
 assert starts.keys()==durations.keys() and all(len(starts[v])==len(durations[v]) for v in starts),n
 t=np.array([t for v in starts for t in starts[v]])-pd.Timestamp(r.inicio_ventana_medicion_utc).timestamp()*1000; y=np.array([a for v in starts for a in durations[v]])
 assert len(y)==r.solicitudes and abs(np.percentile(y,95)-r.latencia_p95_ms)<1e-5,(n,len(y),np.percentile(y,95),r.latencia_p95_ms)
 assert t.min()>=-1 and t.max()<60100,(n,t.min(),t.max())
 for i in range(6):
  a=y[np.clip((t//10000).astype(int),0,5)==i]; assert len(a)>0
  rows.append(dict(prueba=name,variante=r.variante,operacion=r.operacion,dataset=r.dataset,vus=r.vus,repeticion=r.repeticion,intervalo=i+1,solicitudes=len(a),throughput=len(a)/10,p95=np.percentile(a,95),p95_normalizado=np.percentile(a,95)/r.latencia_p95_ms))
 print(name,flush=True)
f=pd.DataFrame(rows); f.to_csv(out/'intervalos.csv',index=False); keys=['variante','operacion','dataset','vus']; g=f.groupby(keys+['intervalo']).agg(p95=('p95','mean'),throughput=('throughput','mean'),p95_normalizado=('p95_normalizado','mean')).reset_index(); g.to_csv(out/'condiciones.csv',index=False)
p=f.pivot(index='prueba',columns='intervalo',values='p95'); q=f.pivot(index='prueba',columns='intervalo',values='throughput'); s=pd.DataFrame({'p95_cambio_pct':100*(p[6]/p[1]-1),'throughput_cambio_pct':100*(q[6]/q[1]-1),'p95_cv_pct':100*p.std(axis=1)/p.mean(axis=1),'throughput_cv_pct':100*q.std(axis=1)/q.mean(axis=1)}); s.to_csv(out/'estabilidad_ejecuciones.csv'); print(s.describe().to_string()); print('counts',f.solicitudes.sum(),len(f)); print('over20', (s.p95_cambio_pct.abs()>20).sum(),(s.throughput_cambio_pct.abs()>20).sum())
