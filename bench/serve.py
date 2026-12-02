"""Serve only the bench UI and its fixed Python model on loopback."""
import argparse
import inspect
import json
import math
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import webbrowser

import physics as m
import viewer
import lesson
import coil_design
import imaging
import receiver_lab
import field_lab
import weekly_pages
import weekly_project
import weekly_hardware
import weekly_early

ROOT = Path(__file__).resolve().parent
COURSE = ROOT.parent/'references'/'course'
COURSE_PDFS = {weekly_pages.MANUAL: COURSE/'MR Engineering Lab Manual 2026 _1_.pdf',
               weekly_pages.SCHEDULE: COURSE/'Lab Plan 26 MRE Class _1_.pdf'}
ASSETS = {'/field_lab.js': ('field_lab.js','text/javascript'), '/receiver_lab.js': ('receiver_lab.js','text/javascript'), '/gradient_drive.js': ('gradient_drive.js','text/javascript'), '/imaging.js': ('imaging.js','text/javascript'), '/coil.js': ('coil.js','text/javascript'), '/verification': ('verification.html','text/html'), '/lesson.js': ('lesson.js','text/javascript'), '/spin3d.js': ('spin3d.js','text/javascript'), '/': ('index.html','text/html'), '/bench.js': ('bench.js','text/javascript'),
          '/bench.css': ('bench.css','text/css')}
for name in ('weekly.js','weekly_early.js','weekly_hardware.js','weekly_imaging.js','weekly_start.js','weekly.css','weekly_embed.css'):
    ASSETS['/'+name]=(name,'text/css' if name.endswith('.css') else 'text/javascript')
BLOCKS = {
    'W1': [m.rf_source, m.oscillator, m.pulse_gates],
    'T1': [m.attenuator], 'switch': [m.transmit_receive, m.pulse_gates],
    'T2': [m.transmit_receive, m.coil_factors, m.coil_drive, m.reference_match, m.winding_impedance],
    'coil': [m.induced_voltage, m.coil_factors, m.coil_drive, m.reference_match, m.winding_impedance],
    'T3': [m.preamp], 'T4': [m.rf_filter], 'loNode': [m.oscillator],
    'mix': [m.mixer], 'out': [m.if_output, m.real_trace],
    'spin': [m.spin_echo, m.gradient_area, m.column_phase, m.phantom_sum],
    'chain': [m.frame],
}
SOURCES = {key: '\n\n'.join(inspect.getsource(f) for f in funcs) for key, funcs in BLOCKS.items()}
RANGES = dict(turns=(8,22), length=(10,24), diam=(12,21), te=(6,18), lo=(3150,3250), gx=(-1,1), gain=(0,60))
PROBES = set(BLOCKS) - {'switch','spin','chain'}

def calculate(payload):
    params = payload['params']
    for name,(low,high) in RANGES.items():
        v = params[name]
        if type(v) not in (int,float) or not math.isfinite(v) or not low <= v <= high:
            raise ValueError(f'{name} must be between {low} and {high}')
    if not float(params['turns']).is_integer():
        raise ValueError('Use a whole number of turns')
    cols, ref = payload['columns'], payload['referenceArea']
    if len(cols) != m.GRID or not all(type(x) is int and 0 <= x <= m.GRID for x in cols):
        raise ValueError('Invalid water mask')
    if type(ref) is not int or not 1 <= ref <= m.GRID**2:
        raise ValueError('Invalid reference area')
    probes, t, carrier = payload['probes'],payload['time'],payload['carrier']
    if len(probes)!=2 or any(p not in PROBES for p in probes) or type(carrier) is not bool or not 0 <= t <= 24:
        raise ValueError('Invalid scope settings')
    return m.frame(params, cols, ref, t, probes, carrier)

class Bench(BaseHTTPRequestHandler):
    def send(self, code, content, kind):
        self.send_response(code)
        self.send_header('Content-Type',kind if kind=='application/pdf' else kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path in ('/labs','/labs/'):
            self.send(200,weekly_pages.render(),'text/html')
        elif (week:=re.fullmatch(r'/labs/week-([1-9]|1[0-5])/?',self.path)):
            self.send(200,weekly_pages.render(int(week[1])),'text/html')
        elif self.path in COURSE_PDFS:
            try:
                document = COURSE_PDFS[self.path].read_bytes()
            except FileNotFoundError:
                return self.send_error(404, 'Optional reference PDF is not installed')
            self.send(200, document, 'application/pdf')
        elif (embed:=re.fullmatch(r'/lab-bench/(receiver|gradient|projection|phaseEncoding)',self.path)):
            html=(ROOT/'index.html').read_text().replace('<html lang="en">',f'<html lang="en" data-lab="{embed[1]}">',1)
            html=html.replace('href="/bench.css">','href="/bench.css"><link rel="stylesheet" href="/weekly_embed.css">',1)
            self.send(200,html.encode(),'text/html')
        elif self.path == '/nmr-lesson':
            self.send(200,json.dumps(lesson.experiment(), separators=(',',':'),allow_nan=False).encode(),'application/json')
        elif self.path == '/stage1-source':
            self.send(200,json.dumps(viewer.sources()).encode(),'application/json')
        elif self.path == '/blocks':
            self.send(200,json.dumps(SOURCES).encode(),'application/json')
        elif self.path in ASSETS:
            name, kind = ASSETS[self.path]
            self.send(200,(ROOT/name).read_bytes(),kind)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path not in ('/frame', '/experiment', '/voxel-packets', '/coil-design', '/imaging', '/field-lab', '/receiver-lab','/weekly-early','/weekly-hardware','/weekly-project'):
            return self.send_error(404)
        if self.headers.get('Content-Type') != 'application/json':
            return self.send_error(415)
        try:
            length = int(self.headers.get('Content-Length',0))
            if not 0 < length <= (64*1024*1024 if self.path=='/imaging' else 16384):
                return self.send_error(413)
            payload = json.loads(self.rfile.read(length))
            result = (weekly_early.experiment(payload) if self.path=='/weekly-early' else
                      weekly_hardware.experiment(payload) if self.path=='/weekly-hardware' else
                      weekly_project.experiment(payload) if self.path=='/weekly-project' else
                      field_lab.experiment(payload) if self.path=='/field-lab' else
                      receiver_lab.experiment(payload) if self.path=='/receiver-lab' else
                      imaging.experiment(payload) if self.path=='/imaging' else
                      coil_design.experiment(payload) if self.path=='/coil-design' else
                      calculate(payload) if self.path == '/frame' else
                      viewer.experiment(payload, packets_only=self.path == '/voxel-packets'))
        except (KeyError, TypeError, ValueError) as exc:
            return self.send(400,str(exc).encode(),'text/plain')
        self.send(200,json.dumps(result, separators=(',',':'),allow_nan=False).encode(),'application/json')

    def log_message(self,*args):
        pass

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=0)
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1',args.port),Bench) as server:
        url=f'http://127.0.0.1:{server.server_port}/'
        print(url,flush=True)
        if args.open:
            webbrowser.open(url)
        server.serve_forever()
