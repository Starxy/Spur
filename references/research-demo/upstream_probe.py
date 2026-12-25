"""Optional, offline characterization tests. Run with -I -B -S on Python 3.12+.
Only the nine byte-exact files in probe_sources.json are accepted.
Never downloads anything, starts a model, launches a process or touches a queue.
"""
import argparse, ast, bisect, contextlib, datetime, glob, hashlib, io, json, math
import os, re, sys, tempfile, time, types, urllib.error, urllib.parse, urllib.request
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import List
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
META = json.loads((ROOT/'probe_sources.json').read_text('utf8'))
SLICES = {
 'reviewer_route': ('_config _backend resolve_route', 'ALIASES BACKENDS LEGACY_BACKENDS HOSTS TOOLS'),
 'review_gate': ('Transition NativeEvidence _normalized derive_model_family evaluate_transition',
 'KNOWN_FAMILIES POSITIVE_VERDICTS REPORTED_MODEL_BACKENDS SUCCESSFUL_REVIEW_STATUSES VALID_BACKENDS VALID_VERDICTS'),
 'iteration_log': ('pivot_for', 'PIVOT_STRUCTURAL_AT ESCALATE_HUMAN_AT'),
 'run_state': ('_terminal_statuses', 'TERMINAL_STATUSES'),
 'evidence_check': ('_dec _pure_number _value_in_text _resolve_sources check_claim check_batch',
 '_NUM_CORE _BEFORE_OK _AFTER_OK _NUM_TOKEN_RE _WS_GROUP_TAIL _WS_GROUP_LEAD _GROUP_TAIL_TOK _PURE_NUMBER_RE'),
 'queue_manager': ('output_exists phase_complete phase_ready pending_jobs_in_active_phases all_done job_status_check', ''),
}
def guard(event,args):
    if event.startswith(('socket.connect','socket.getaddrinfo','subprocess.','os.system','os.spawn','os.exec','os.startfile','urllib.Request')):
        raise RuntimeError('Unexpected external action in offline probe: '+event)

def checked_text(dirs):
    out = {}
    for k,m in META.items():
        p=dirs[m['key']]/m['path']
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=m['sha256']:
            raise ValueError('Source mismatch. Use original Git file bytes (no CRLF conversion): '+m['path'])
        out[k]=raw.decode('utf-8-sig')
    return out

def blocked(*args,**kwargs):
    raise AssertionError('Unexpected fallback operation')

def load_part(k,text):
    # Use complete reviewed functions, excluding imports with host side effects.
    tree=ast.parse(text)
    if k in SLICES:
        fn,const=(s.split() for s in SLICES[k])
        needed=[n for n in tree.body if (
          isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in fn or
          isinstance(n,ast.Assign) and all(isinstance(t,ast.Name) and t.id in const for t in n.targets))]
        if len(needed)!=len(fn)+len(const):raise ValueError(k)
        tree.body=needed
    mod=types.ModuleType('observed_'+k)
    sys.modules[mod.__name__]=mod
    for a in ('math','Path','List','Decimal','InvalidOperation','glob','os','json','sys','re','dataclass'):
        setattr(mod,a,globals()[a])
    mod.run=mod.screen_exists=mod.detect_oom_in_log=blocked
    exec(compile(tree,k+'.py','exec',dont_inherit=True),mod.__dict__)
    return mod

def invoke(mod,*args):
    stream,err=io.StringIO(),io.StringIO()
    with patch.object(sys,'argv',['probe.py',*args]),contextlib.redirect_stdout(stream),contextlib.redirect_stderr(err):
        try:rc=mod.main()
        except SystemExit as e:rc=e.code
    return rc or 0,stream.getvalue()

def run(sources):
    results=[]
    def obs(source,case,actual,expected):
        if actual!=expected:raise AssertionError((source,case,actual,expected))
        results.append(dict(id='P%02d'%(len(results)+1),source=source,case=case,observed=actual))
    def write(p,s):Path(p).write_text(s,'utf8')
    lib={k:load_part(k,v)for k,v in sources.items()}
    q=lib['prior_search']
    rc,_=invoke(q,'group split','--json','plan.json')
    obs('prior_search','未启用联网，只请求输出文件',[rc,Path('plan.json').exists()],[0,False])
    # Replace BOTH external source functions with local deterministic fixtures.
    def fail(*args):raise TimeoutError('synthetic')
    def hit(*args):return 1,[{'id':'toy','source':'arXiv','title':'toy paper','url':'about:blank','date':'','venue':'','abstract':''}]
    q.search_openreview,q.search_arxiv = fail,hit
    with patch.object(time,'sleep',lambda *_:None):
        rc,_=invoke(q,'group split','--online','--json','partial.json')
        d=json.loads(Path('partial.json').read_text('utf8'))
        obs('prior_search','替身返回一路超时、一路命中',[rc,len(d['rows']),len(d['failed'])],[0,1,1])
        q.search_arxiv=fail
        rc,_=invoke(q,'group split','--online','--json','failed.json')
        d=json.loads(Path('failed.json').read_text('utf8'))
        obs('prior_search','两个来源替身都超时',[rc,len(d['rows']),len(d['failed'])],[1,0,2])
    pack=lib['prepare_packet']
    write('p.md','Review the stated scope only.')
    write('a.md','Synthetic data A')
    rc,_=invoke(pack,'packet.md','p.md','a.md')
    prior=Path('packet.md').read_text('utf8')
    obs('prepare_packet','明示材料并新建文件',[rc,'untrusted data' in prior],[0,True])
    write('a.md','Synthetic data B')
    rc,_=invoke(pack,'packet.md','p.md','a.md')
    obs('prepare_packet','对同名输出再次写入',[rc,Path('packet.md').read_text('utf8')==prior],[2,True])
    write('.draft.md','Synthetic data')
    rc,_=invoke(pack,'tmp.md','p.md','.draft.md')
    obs('prepare_packet','隐藏材料名被拒绝',rc,2)
    def trace(label,text,table,expected):
        write('claim.md',text)
        write('table.csv',table)
        rc,out=invoke(lib['number_trace'],'claim.md','--source','table.csv')
        counts=list(map(int,re.search(r'(\d+) numbers checked.*?, (\d+) found in none',out).groups()))
        obs('number_trace',label,[rc,*counts],expected)
    trace('比例 0.843 和稿中 84%','Accuracy 84%.','acc = 0.843',[0,1,0])
    trace('独立数字 97% 无来源','准确率 97%。','acc = 0.843',[1,1,1])
    trace('中文紧邻数字，稿中为“准确率为97%”','准确率为97%。','acc = 0.843',[0,0,0])
    trace('甲组主张 84%，只有乙组是 84%','A accuracy 84%.','A 0.630\nB 0.843',[0,1,0])
    trace('小整数、年份被略过','2024 year. Count 7.','0.843',[0,0,0])
    trace('精确分数不可被两个散落数字代替','12/20','12, 20',[1,1,1])
    route=lib['reviewer_route'].resolve_route
    obs('reviewer_route','Codex 宿主请求 Codex 评审',route('.','codex',reviewer='codex')['transport'],'native')
    obs('reviewer_route','另一宿主请求 Codex 评审',route('.','claude-code',reviewer='codex')['transport'],'codex-mcp')
    Path('.aris').mkdir()
    write('.aris/reviewer.json',json.dumps({'backend':'codex','model':'toy-local'}))
    selected=route('.','claude-code',reviewer='antigravity')
    obs('reviewer_route','临时换评审，不沿用原后端模型',[selected['source'],selected['backend'],selected['model']=='toy-local'],['inline','antigravity',False])
    judge=lib['review_gate'].evaluate_transition
    def evaluate(label,backend,actor,reviewer,complete,score,expect):
        t=judge(round_backend=backend,score=score,verdict='ready',executor_model=actor,reviewer_model=reviewer,
                review_completed=True,review_scope_complete=complete,review_status='ok')
        obs('review_gate',label,[t.decision,t.acceptance_status],expect)
    evaluate('同族完整复核且评分达标','antigravity','gemini','gemini',True,8,['stop','provisional'])
    evaluate('异族完整复核且评分达标','antigravity','gpt','gemini',True,8,['stop','accepted'])
    evaluate('异族高分但复核范围不全','antigravity','gpt','gemini',False,9,['review_unavailable','provisional'])
    evaluate('文字肯定但分数未到阈值','antigravity','gpt','gemini',True,5,['continue','provisional'])
    evaluate('普通 Codex 路线达到正向停止条件','codex','gpt','gpt',True,9,['stop','provisional'])
    st=lib['run_state']._terminal_statuses
    obs('run_state','默认策略与设定暂定可推进策略',['provisional' in st({}),'provisional' in st({'policy':{'provisional_advances':True}})],[False,True])
    obs('iteration_log','连续无新发现次数取一、二、四时的建议',[lib['iteration_log'].pivot_for(i)for i in (1,2,4)],['none','structural','human'])
    queue=lib['queue_manager']
    phase={'name':'one','depends_on':[],'status':'running'}
    next_phase={'name':'two','depends_on':['one'],'status':'pending'}
    state={'phases':[phase,next_phase],'jobs':[{'phase':'one','status':'stuck'},{'phase':'two','status':'pending'}]}
    ended=queue.phase_complete('one',state)
    if ended:phase['status']='completed'  # mirror the step() update without starting workers
    obs('queue_manager','上游仅有 stuck，按原更新规则推进后检查下游',[ended,len(queue.pending_jobs_in_active_phases(state,state))],[True,1])
    write('old.csv','synthetic output from earlier run')
    st=queue.job_status_check({'screen_name':'dummy','id':'toy','expected_output':'*.csv'},'log','.')
    obs('queue_manager','已有 CSV 命中输出模式，未启动任何计算',st[0],'completed')
    check=lib['evidence_check'].check_claim
    write('out.txt','A metric = 0.630\nB metric = 0.843\n')
    obs('evidence_check','来源中另一组存在同值',check('0.843','out.txt')['status'],'verified')
    obs('evidence_check','只提供比例时按百分数查精确值',check('84.3%','out.txt')['status'],'value_not_found')
    obs('evidence_check','引用的文件缺失',check('0.843','absent.txt')['status'],'path_missing')
    return results
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ins',required=True,type=Path)
    p.add_argument('--aris',required=True,type=Path)
    args=p.parse_args()
    sources=checked_text(vars(args))
    sys.addaudithook(guard)
    cwd=Path.cwd()
    with tempfile.TemporaryDirectory(prefix='lab-check-',dir=cwd) as tmp:
        try:
            os.chdir(tmp)
            observations=run(sources)
        finally:
            os.chdir(cwd)
    print(json.dumps(observations,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
