#!/usr/bin/env python3
"""Compare connection policies on reproducible loopback links, never YouTube."""
import argparse
import hashlib
import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / 'tests'))
from range_server import RangeServer
from download_support import run_worker
import yt_dlp.version


def benchmark(runs, output):
    profiles = ['single', 'baseline', 'tuned']
    cases = [
        ('per_connection', {'per_connection_bps':2*1024*1024}),
        ('total_cap', {'total_bps':8*1024*1024}),
        ('slow_connection', {'per_connection_bps':2*1024*1024, 'slow_first':True}),
        ('startup_latency', {'per_connection_bps':2*1024*1024, 'startup_delay':0.15}),
    ]
    report = {'runs':runs,'python':sys.version,'yt_dlp':yt_dlp.version.__version__,
              'aria2':subprocess.check_output(['aria2c','--version'],text=True).splitlines()[0],
              'note':'Baseline uses the old connection settings with the progress delimiter fix applied; not a YouTube speed measurement.',
              'measurements':[],'summary':[]}
    for size in (1024*1024,16*1024*1024):
        payload = bytes(range(256)) * (size//256)
        digest = hashlib.sha256(payload).hexdigest()
        for case, settings in cases:
            for repeat in range(runs):
                order = profiles[repeat % 3:] + profiles[:repeat % 3]
                for profile in order:
                    connections = 1 if profile == 'single' else 8
                    with RangeServer(payload,**settings) as server, tempfile.TemporaryDirectory() as directory:
                        result = run_worker([sys.executable,str(ROOT/'tests'/'download_worker.py'),server.url,directory,str(connections),profile,str(size)],timeout=60)
                        if result.returncode:
                            raise RuntimeError(result.stderr)
                        worker = json.loads(result.stdout)
                        actual = hashlib.sha256((Path(directory)/'media.bin').read_bytes()).hexdigest()
                        if actual != digest:
                            raise RuntimeError('Downloaded hash differs from source')
                        measurement = {'case':case,'size':size,'settings':settings,'profile':profile,'repeat':repeat,
                                       'seconds':worker['seconds'],'sha256':actual,'peak_active':server.peak_active,
                                       'range_requests':sum(r['status']==206 for r in server.requests)}
                        report['measurements'].append(measurement)
                        print(f'{size//(1024*1024):2d} MiB {case:17} {profile:8} #{repeat+1}: {worker["seconds"]:.3f}s',flush=True)
                        # Keep completed measurements if the benchmark is interrupted.
                        output.write_text(json.dumps(report,indent=2)+'\n')
            row = {'case':case,'size':size}
            for profile in profiles:
                samples = [m['seconds'] for m in report['measurements'] if m['case']==case and m['size']==size and m['profile']==profile]
                row[profile] = {'median':statistics.median(samples),'min':min(samples),'max':max(samples)}
            report['summary'].append(row)
            output.write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs',type=int,default=3)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error('--runs must be positive')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    benchmark(args.runs,args.output)
