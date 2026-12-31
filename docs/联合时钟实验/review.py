import csv, hashlib, statistics as s, math
from decimal import Decimal
from pathlib import Path

def load(path, sha, fields):
    path = Path(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == fields
        rows = {}
        for i, row in enumerate(reader, 1):
            pid = row.pop('pid')
            assert pid and pid not in rows and None not in row
            row = {k: Decimal(v) for k, v in row.items()}
            assert all(0 <= v <= 1 for v in row.values())
            assert 'y' not in row or row['y'] in (0, 1)
            rows[pid] = (i, row)
        return rows

cols = ['p0','p1','p2','p3']
p = load('inputs/82b808fa393c4a3480b486d255cae914_predictions.csv','a68ef4778cb35c0dc025e963be43d7cec32b1555b7987ed67f73569d63c18aca',['pid', *cols])
b = load('inputs/d63c0936062d41df95cc4d4f984bfe42_盲评.csv','9600e971757e6d38d437a6dfeff725136db5fb4fa6f794d56f923a72e4bbce09',['pid','y', *cols])
assert p.keys() == b.keys()
n = len(b)
y = [float(row['y']) for _, row in b.values()]
out = {'n': n, 'events': int(sum(y)), 'event_rate': s.mean(y)}
for col in cols:
    diffs = [(pid, p[pid][0], i, str(p[pid][1][col]), str(row[col])) for pid, (i,row) in b.items() if p[pid][1][col] != row[col]]
    out['mismatch_'+col] = len(diffs)
    print(col, diffs[:5])
for label, table in [('blind', b), ('frozen', p)]:
    probs = {col: [float(table[pid][1][col]) for pid in b] for col in cols}
    loss = {col: [(v-t)**2 for v,t in zip(vals,y)] for col,vals in probs.items()}
    for col in ('p1','p3'):
        out[label+'_brier_'+col] = s.mean(loss[col])
    ds = [a-c for a,c in zip(loss['p1'],loss['p3'])]
    d = s.mean(ds)
    ll, ul = (d + sign*1.96*s.stdev(ds)/math.sqrt(n) for sign in (-1,1))
    g = abs(s.mean(probs['p3'])-s.mean(y))
    out.update({label+'_d':d,label+'_ll':ll,label+'_ul':ul,label+'_g':g})
    print(label, 'stop' if g > .05 or ul < .005 else 'advance' if ll > .005 else 'hold')
    print('worse example',next((i,pid,ds[i-1]) for pid,(i,_) in b.items() if ds[i-1]<0))
with Path('outputs/review_metrics.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f,fieldnames=list(out))
    w.writeheader()
    w.writerow(out)
print(out)
