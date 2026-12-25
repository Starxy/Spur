"""Optional offline CLI integration trial, using only caller-provided pinned files.
Run from a writable scratch directory. No shell, model, queue or online search.
Five full upstream Python scripts run as separate short-lived processes.
"""
import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from contracts import check_claim
from lab_core import Conflict, digest, require

def run(dirs):
    metadata = json.loads((ROOT/'probe_sources.json').read_text('utf8'))
    with tempfile.TemporaryDirectory(dir=Path.cwd(),prefix='trial-') as tmp:
        work = Path(tmp)
        for name in ('prior_search','prepare_packet','number_trace','reviewer_route','evidence_check'):
            m = metadata[name]
            data = (dirs[m['key']]/m['path']).read_bytes()
            require(hashlib.sha256(data).hexdigest()==m['sha256'], 'upstream file mismatch: '+name)
            (work/(name+'.py')).write_bytes(data)

        env = {k:v for k,v in os.environ.items() if k.lower() in
               ('systemroot','windir','comspec','systemdrive','lang','lc_all')}
        def invoke(name,*args):
            argv=[sys.executable,'-I','-B','-S','-X','utf8',name+'.py',*args]
            p=subprocess.run(argv,cwd=work,env=env,stdin=subprocess.DEVNULL,capture_output=True,
                             text=True,encoding='utf8',timeout=15,check=False)
            if p.returncode!=0:
                raise RuntimeError((name,p.returncode,p.stderr[:300]))
            return p.stdout.strip()

        # One table. Only the second group has 84 percent.
        source = 'group\trate\nA\t63%\nB\t84%\n'
        (work/'readout.tsv').write_text(source,'utf8')
        (work/'draft.md').write_text('甲组的准确率为 84%。\n','utf8')
        (work/'prompt.md').write_text('核实组别及表中位置。\n','utf8')
        dry = invoke('prior_search','group split','--json','unused.json')
        require('未联网' in dry and not (work/'unused.json').exists(),'unexpected online search')
        invoke('prepare_packet','packet.md','prompt.md','draft.md')
        packet = (work/'packet.md').read_text('utf8')
        require('84%' in packet and 'Material 1' in packet,'missing draft in local packet')

        route = json.loads(invoke('reviewer_route','--project','.','--host','codex','--tier','regular'))
        require(route['transport']=='native','unexpected routing hint')
        state = json.loads(invoke('evidence_check','.','--source','readout.tsv','--value','84%'))
        require(state['status']=='verified','expected a file-level match')
        counts = invoke('number_trace','draft.md','--source','readout.tsv')
        require(re.search(r'\b1 numbers checked',counts) and '0 found in none' in counts,'unexpected coverage')

        # Demonstrate why even a successful CLI exit is not enough for a batch.
        claims = [{'id':'c1','value':'84%','source':'readout.tsv'}, {'id':'c2','value':'63%'}]
        (work/'requested.json').write_text(json.dumps(claims),'utf8')
        batch = json.loads(invoke('evidence_check','.','--batch','requested.json'))
        require(batch['summary']=={'verified':1,'unparseable':1},'unexpected batch coverage')

        # G reads both values from that same table and binds the declared group and row.
        table = (work/'readout.tsv').read_text('utf8')
        common = dict(snapshot='v2',manifest=digest(table),method='baseline',metric='accuracy',
                      split='by-id',population='sample')
        rows = []
        for group, pct in (line.split('\t') for line in table.splitlines()[1:]):
            rows.append(dict(**common,row='row-'+group,group=group,unit='fraction',
                             value=str(Decimal(pct.removesuffix('%'))/100)))
        registered = dict(**common,manuscript='ms-v2',anchor='draft.md / L1',unit='%',places=0,
                          row='row-A',group='A',display='84%')
        def check(claim):
            return check_claim(claim,rows,manuscript='ms-v2',snapshot='v2',manifest=common['manifest'])
        try:
            check(registered)
        except Conflict as exc:
            if str(exc)!='display mismatch':
                raise
        else:
            raise AssertionError('incorrectly accepted a different group')
        corrected=check(dict(registered,display='63%'))
        return dict(dry_search_written=False, local_packet_created=True, route_hint=route['transport'],
                    evidence_check=state['status'], number_trace=dict(checked=1,unmatched=0),
                    batch=dict(exit_code=0,counts=batch['summary']),
                    group_A_as_84='display mismatch',group_A_as_63=corrected['status'])

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--aris',type=Path,required=True)
    parser.add_argument('--ins',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(run({'aris':args.aris.resolve(),'ins':args.ins.resolve()}),indent=2))

