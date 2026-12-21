import argparse
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request
import zipfile

parser = argparse.ArgumentParser()
parser.add_argument('--runtime', default='')
args = parser.parse_args()
demo = Path(__file__).resolve().parent
workspace_runtime = demo.parent.parent / 'work' / 'grafana_runtime'
if args.runtime:
    runtime = Path(args.runtime).resolve()
elif (workspace_runtime / 'grafana-v11.6.3' / 'bin' / 'grafana.exe').exists() and (workspace_runtime / 'prometheus-3.2.1.windows-amd64' / 'prometheus.exe').exists():
    runtime = workspace_runtime
else:
    runtime = demo / 'runtime'
runtime.mkdir(parents=True, exist_ok=True)

def ensure(directory, executable, url, archive_name):
    target = runtime / directory
    if not (target / executable).exists():
        archive = runtime / archive_name
        if not archive.exists():
            print('Downloading', archive_name, 'from the official release source.', flush=True)
            urllib.request.urlretrieve(url, archive)
        print('Extracting', archive_name, flush=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(runtime)
    if not (target / executable).exists():
        raise RuntimeError('Expected executable missing: ' + str(target / executable))
    return target

def listening(port):
    with socket.socket() as sock:
        sock.settimeout(.2)
        return sock.connect_ex(('127.0.0.1', port)) == 0

try:
    urllib.request.urlopen('http://127.0.0.1:8765/api/state', timeout=2).close()
except Exception:
    raise SystemExit('Start the EPIC dashboard with Start_Dashboard.bat first.')

grafana = ensure('grafana-v11.6.3', 'bin/grafana.exe',
    'https://dl.grafana.com/oss/release/grafana-11.6.3.windows-amd64.zip', 'grafana.zip')
prom = ensure('prometheus-3.2.1.windows-amd64', 'prometheus.exe',
    'https://github.com/prometheus/prometheus/releases/download/v3.2.1/prometheus-3.2.1.windows-amd64.zip', 'prometheus.zip')
state = runtime / 'demo-state'
state.mkdir(exist_ok=True)
(state / 'grafana-data').mkdir(exist_ok=True)
(state / 'grafana-logs').mkdir(exist_ok=True)
env = os.environ.copy()
env.update({'EPIC_DEMO_DIR': demo.as_posix(), 'GF_PATHS_PROVISIONING': str(demo / 'grafana' / 'provisioning'),
    'GF_PATHS_DATA': str(state / 'grafana-data'), 'GF_PATHS_LOGS': str(state / 'grafana-logs'),
    'GF_AUTH_ANONYMOUS_ENABLED': 'true', 'GF_AUTH_ANONYMOUS_ORG_ROLE': 'Viewer',
    'GF_DASHBOARDS_MIN_REFRESH_INTERVAL': '1s', 'GF_USERS_ALLOW_SIGN_UP': 'false', 'GF_SERVER_HTTP_ADDR': '127.0.0.1', 'GF_SERVER_HTTP_PORT': '3000'})
flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
if not listening(9090):
    subprocess.Popen([str(prom / 'prometheus.exe'), '--config.file=' + str(demo / 'grafana' / 'prometheus.yml'),
        '--storage.tsdb.path=' + str(state / 'prometheus-data'), '--web.listen-address=127.0.0.1:9090'],
        cwd=prom, env=env, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
else:
    print('Port 9090 is already in use; reusing it.')
if not listening(3000):
    subprocess.Popen([str(grafana / 'bin' / 'grafana.exe'), 'server', '--homepath=' + str(grafana),
        '--config=' + str(grafana / 'conf' / 'defaults.ini')], cwd=grafana, env=env,
        creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
else:
    print('Port 3000 is already in use; reusing it.')
for _ in range(45):
    try:
        urllib.request.urlopen('http://127.0.0.1:3000/api/health', timeout=2).close()
        break
    except Exception:
        time.sleep(1)
else:
    raise SystemExit('Grafana did not start. Check for port conflicts.')
try:
    import json
    result = json.load(urllib.request.urlopen('http://127.0.0.1:9090/api/v1/query?query=up%7Bjob%3D%22epic_replay%22%7D', timeout=3))
    if not result.get('data', {}).get('result'):
        print('Warning: Prometheus has not yet reported the EPIC target. Refresh after a few seconds.')
    urllib.request.urlopen('http://127.0.0.1:3000/api/dashboards/uid/epic-grid-watch', timeout=3).close()
except Exception as e:
    raise SystemExit('Services are running but the EPIC dashboard/data source is not available. Check for port conflicts: ' + str(e))
print('Grafana: http://127.0.0.1:3000/d/epic-grid-watch/epic-grid-watch-replay-demo')
print('Choose a recording and start replay at http://127.0.0.1:8765/')
