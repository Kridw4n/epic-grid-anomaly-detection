import json, os, time, threading, zipfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
import numpy as np
import pandas as pd
import joblib

ROOT = Path(__file__).resolve().parent
MODEL = joblib.load(ROOT / 'epic_autoencoder.joblib')
DATA = ROOT / 'EPIC_Attack_Datasets-main.zip'
COMBINED = ROOT / 'EPIC_Combined_Heldout_Traffic.csv'
TEST_RUNS = ['FDIA1_2','FDIA1_4','FDIA2_0','FDIA2_4','FDIA2_5','FDIA3_3','FDIA3_5','FDIA4_2','FDIA4_5','TDA1_1','TDA1_2','TDA2_4','TDA2_5']
RAW = ['TotW','TotVar','Phv.neut.ang','A.phsA','vsd1_speed','vsd2_speed','scada_q2c_sync_activated','q2c_in_sync','gen1_p_negative','gen2_p_negative']
DISC = ['vsd1_speed','vsd2_speed','scada_q2c_sync_activated','q2c_in_sync','gen1_p_negative','gen2_p_negative']
with zipfile.ZipFile(DATA) as archive:
    RECORDING_FILES = {Path(name).name.split('_custom')[0]: name for name in archive.namelist()
        if '/EPICA_Dataset/' in name and name.endswith('_custom_labelled_complete.csv')}
if not set(TEST_RUNS).issubset(RECORDING_FILES):
    raise RuntimeError('The EPIC dataset ZIP is missing expected test recordings.')
LOCK = threading.RLock()
STATE = {'run':None,'rows':[],'index':0,'playing':False,'speed':10.0,'started':0.0,'base':0,'origin':'beginning'}

def engineer(d):
    d=d.copy()
    d['vsd_zero']=((d.vsd1_speed<7000)|(d.vsd2_speed<7000)).astype(int)
    d['vsd1c']=d.vsd1_speed.clip(lower=7400); d['vsd2c']=d.vsd2_speed.clip(lower=7400)
    d['vsd_diff']=d.vsd1c-d.vsd2c
    d['vsd1_dev']=(d.vsd1c-7500).abs(); d['vsd2_dev']=(d.vsd2c-7500).abs()
    d['p_neg_any']=d.gen1_p_negative+d.gen2_p_negative
    d['neg1_vs_speed']=d.gen1_p_negative*(d.vsd_diff<=0).astype(int)
    d['noneg_vs_speed']=(1-d.p_neg_any)*(d.vsd_diff<0).astype(int)
    for c in DISC:
        change=d[c].diff().fillna(0).ne(0).astype(int)
        d[c+'_age']=d.groupby(change.cumsum()).cumcount().clip(upper=60)
    d['ang_abs']=d['Phv.neut.ang'].abs()
    d['ang_frac']=(d['Phv.neut.ang']-d['Phv.neut.ang'].round()).abs()
    change=(d['Phv.neut.ang'].diff().abs().fillna(1)>1e-4).astype(int)
    d['ang_age']=d.groupby(change.cumsum()).cumcount().clip(upper=60)
    return d

def score_dataframe(raw):
    missing=[col for col in ['frame.number']+RAW if col not in raw.columns]
    if missing: raise ValueError('Missing required columns: '+', '.join(missing))
    if raw.empty: raise ValueError('The recording has no rows.')
    if len(raw)>50000: raise ValueError('The maximum recording length is 50,000 rows.')
    raw=raw.copy()
    for col in ['frame.number']+RAW:
        raw[col]=pd.to_numeric(raw[col],errors='coerce')
        if not np.isfinite(raw[col].to_numpy(dtype=float)).all():
            raise ValueError('Column '+col+' must contain finite numeric values.')
    if (raw['frame.number']%1!=0).any(): raise ValueError('frame.number must contain whole numbers.')
    if not raw['frame.number'].is_monotonic_increasing:
        raise ValueError('Rows must be in chronological frame.number order.')
    if 'label' not in raw: raw['label']='unknown'
    else:
        raw['label']=raw['label'].fillna('unknown').astype(str).str.strip().str.lower()
        if not set(raw['label']).issubset({'normal','fdia','tda','unknown'}):
            raise ValueError('Labels must be normal, fdia, tda, or omitted.')
    raw=raw.reset_index(drop=True)
    d=engineer(raw); x=MODEL['scaler'].transform(d[MODEL['features']].to_numpy())
    err=((MODEL['autoencoder'].predict(x)-x)**2).sum(axis=1)
    ref=MODEL['normal_score_reference']; score=np.searchsorted(ref,err,side='right')/len(ref)
    threshold=float(MODEL['threshold'])
    return [{'frame':int(row['frame.number']),'label':str(row['label']),'score':round(float(s),6),'alert':bool(s>threshold),'angle':round(float(row['Phv.neut.ang']),3)} for (_,row),s in zip(raw.iterrows(),score)]

def score_run(run):
    if run not in RECORDING_FILES: raise ValueError('Choose a recording from the EPICA dataset ZIP.')
    with zipfile.ZipFile(DATA) as z:
        with z.open(RECORDING_FILES[run]) as f:
            raw=pd.read_csv(f).sort_values('frame.number').reset_index(drop=True)
    return score_dataframe(raw)

def score_combined():
    """Score each original recording independently, preserving temporal boundaries."""
    raw=pd.read_csv(COMBINED)
    if 'recording' not in raw: raise ValueError('Combined CSV is missing the recording column.')
    labels=raw['recording'].astype(str)
    transitions=labels[labels.ne(labels.shift())].tolist()
    if transitions != TEST_RUNS:
        raise ValueError('Combined CSV must contain the 13 held-out recordings in their original order.')
    rows=[]; prefix=[0]
    for name in transitions:
        recording=raw[labels==name].copy()
        for row_number,row in enumerate(score_dataframe(recording),1):
            row['recording']=name;row['recording_row']=row_number
            rows.append(row);prefix.append(prefix[-1]+int(row['alert']))
    return rows,prefix

def advance():
    if STATE['playing']:
        position=STATE['base']+int((time.monotonic()-STATE['started'])*STATE['speed'])
        if STATE.get('playlist'):
            STATE['step']=position
            STATE['index']=position%len(STATE['rows'])
        else:
            end=STATE.get('replay_end',len(STATE['rows']))
            STATE['index']=min(end,position)
            if STATE['index']>=end: STATE['playing']=False

def snapshot():
    with LOCK:
        advance(); rows=STATE['rows']; idx=STATE['index']; start=STATE.get('replay_start',0)
        playlist=bool(STATE.get('playlist')); cycle=0
        if playlist and rows:
            seen=STATE.get('step',0); n=len(rows); completed,rem=divmod(seen,n)
            prefix=STATE['alert_prefix']; alerts=completed*prefix[-1]+prefix[rem]
            last=rows[(seen-1)%n] if seen else None
            history=[dict(rows[j%n],index=j+1) for j in range(max(0,seen-120),seen)]
            recent=[]
            if alerts:
                for j in range(seen-1,max(-1,seen-n-1),-1):
                    row=rows[j%n]
                    if row['alert']:
                        recent.append(dict(row,index=j+1))
                        if len(recent)>=12: break
            cycle=((seen-1)//n+1) if seen else 1
        else:
            displayed=rows[start:idx]; seen=len(displayed)
            last=displayed[-1] if displayed else None
            alerts=sum(r['alert'] for r in displayed)
            history=[dict(r,index=start+j+1) for j,r in enumerate(displayed)][-120:]
            recent=[dict(r,index=start+j+1) for j,r in enumerate(displayed) if r['alert']][-12:][::-1]
        return {'run':STATE['run'],'current_run':last.get('recording',STATE['run']) if last else None,'run_kind':STATE.get('run_kind'),'index':idx,'start_index':start,'end_index':STATE.get('replay_end',len(rows)),'total':len(rows),'playing':STATE['playing'],'speed':STATE['speed'],'threshold':float(MODEL['threshold']),'current':last,'rows_seen':seen,'alerts':alerts,'history':history,'recent_alerts':recent,'runs':sorted(RECORDING_FILES),'test_runs':TEST_RUNS,'origin':STATE['origin'],'playlist':playlist,'playlist_cycle':cycle}

def start(data):
    run=data.get('run','FDIA1_2');speed=float(data.get('speed',10));origin=data.get('origin','beginning')
    if not (1<=speed<=100): raise ValueError('Speed must be between 1 and 100 rows/sec.')
    if origin=='continuous':
        rows,prefix=score_combined()
        with LOCK: STATE.update(run='Held-out playlist',run_kind='held-out test',rows=rows,index=0,step=0,replay_start=0,replay_end=len(rows),base=0,started=time.monotonic(),playing=True,speed=speed,origin=origin,playlist=True,alert_prefix=prefix)
        return
    if 'csv' in data: raise ValueError('CSV upload is not supported; use the bundled recordings.')
    rows=score_run(run);kind='held-out test' if run in TEST_RUNS else 'development'
    idx=0;end=len(rows)
    if origin=='attack':
        first=next((i for i,r in enumerate(rows) if r['label'] in ('fdia','tda')),None)
        if first is None: raise ValueError('No fdia or tda label found; choose the beginning of the recording.')
        idx=max(0,first-15)
    elif origin=='cycle':
        first=next((i for i,r in enumerate(rows) if r['label'] in ('fdia','tda')),None)
        if first is None: raise ValueError('No labeled attack found; choose the beginning of the recording.')
        if first==0 or rows[first-1]['label']!='normal': raise ValueError('This recording has no normal rows immediately before the first attack.')
        attack_end=first
        while attack_end<len(rows) and rows[attack_end]['label'] in ('fdia','tda'):
            attack_end+=1
        if attack_end>=len(rows) or rows[attack_end]['label']!='normal': raise ValueError('This recording has no normal rows immediately after the first attack.')
        before=first
        while before>0 and rows[before-1]['label']=='normal': before-=1
        after=attack_end
        while after<len(rows) and rows[after]['label']=='normal': after+=1
        idx=max(before,first-20);end=min(after,attack_end+20)
    elif origin!='beginning': raise ValueError('Invalid start option.')
    with LOCK: STATE.update(run=run,run_kind=kind,rows=rows,index=idx,replay_start=idx,replay_end=end,base=idx,started=time.monotonic(),playing=True,speed=speed,origin=origin,playlist=False)

class Handler(BaseHTTPRequestHandler):
    def response(self,status,body,ctype):
        data=body if isinstance(body,bytes) else body.encode('utf-8'); self.send_response(status); self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        path=urlparse(self.path).path
        if path=='/': self.response(200,(ROOT/'web'/'index.html').read_bytes(),'text/html; charset=utf-8')
        elif path=='/api/state': self.response(200,json.dumps(snapshot()),'application/json')
        elif path=='/metrics':
            s=snapshot();c=s['current'] or {}; label=c.get('label','unknown'); known=label in ('normal','fdia','tda'); lines=['# HELP epic_anomaly_score Current normal-score percentile (0 to 1).','# TYPE epic_anomaly_score gauge',f"epic_anomaly_score {c['score'] if c else 'NaN'}",'# TYPE epic_threshold gauge',f"epic_threshold {s['threshold']}",'# TYPE epic_current_alert gauge',f"epic_current_alert {int(c['alert']) if c else 'NaN'}",'# TYPE epic_replay_alerts gauge',f"epic_replay_alerts {s['alerts']}",'# TYPE epic_replay_rows gauge',f"epic_replay_rows {s['rows_seen']}",'# TYPE epic_replay_running gauge',f"epic_replay_running {int(s['playing'])}",'# TYPE epic_recorded_label_known gauge',f"epic_recorded_label_known {int(known)}",'# TYPE epic_recorded_attack gauge',f"epic_recorded_attack {int(label in ('fdia','tda')) if known else 'NaN'}",'# TYPE epic_recorded_frame gauge',f"epic_recorded_frame {c.get('frame',0)}"]
            run=s.get('current_run'); run=run if run in RECORDING_FILES else 'waiting'
            lines.extend(['# HELP epic_recording_info Current EPICA recording.','# TYPE epic_recording_info gauge',f'epic_recording_info{{recording="{run}"}} 1'])
            self.response(200,'\n'.join(lines)+'\n','text/plain; version=0.0.4; charset=utf-8')
        else:self.response(404,'Not found','text/plain')
    def do_POST(self):
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length>1048576: raise ValueError('Request is too large.')
            data=json.loads(self.rfile.read(length) or b'{}')
            if self.path=='/api/start':start(data)
            elif self.path=='/api/pause':
                with LOCK:
                    advance();STATE['base']=STATE.get('step',0) if STATE.get('playlist') else STATE['index'];STATE['playing']=False
            elif self.path=='/api/resume':
                with LOCK:
                    if STATE['rows'] and (STATE.get('playlist') or STATE['index']<STATE.get('replay_end',len(STATE['rows']))):
                        STATE.update(base=STATE.get('step',0) if STATE.get('playlist') else STATE['index'],started=time.monotonic(),playing=True)
            else:self.response(404,'Not found','text/plain');return
            self.response(200,json.dumps(snapshot()),'application/json')
        except (ValueError,KeyError,TypeError) as e:self.response(400,json.dumps({'error':str(e)}),'application/json')
    def log_message(self,format,*args): pass

if __name__=='__main__':
    port=int(os.environ.get('EPIC_PORT','8765'))
    host=os.environ.get('EPIC_HOST','127.0.0.1')
    server=ThreadingHTTPServer((host,port),Handler)
    print(f'EPIC replay dashboard: http://127.0.0.1:{port}',flush=True)
    server.serve_forever()
