"""Rehearse R17 with invented identifiers and local receipts. Does not execute a real model or job."""
import json,sys
from lab_core import Lab,Worker,Conflict,digest
from review import recompute

OWNER='student'
PI='pi'
OLD='split-v1'
NEW='split-v2'
DOC=Worker('reader','lab','deerflow',frozenset({'read'}))
CODER=Worker('coder','lab','codex',frozenset({'read','compute'}))
NEXT=Worker('successor','lab','human',frozenset({'read','compute'}))
AUDIT=Worker('independent','lab','local',frozenset({'read','recompute'}))

def receive(lab,tid,aid,worker,tick,ttl=50):
    packet=lab.claim(tid,aid,worker,tick,ttl)
    if not lab.delivery(aid,'uncertain',tick):raise RuntimeError('unexpected duplicate')
    lab.delivery(aid,'received',tick)
    return packet

def submit(lab,aid,recipe,units,tick):
    grant='approval-'+aid
    lab.approve(grant,PI,aid,'batch-lab',units,recipe,tick)
    op=lab.reserve(aid,'batch-lab',units,recipe,tick,grant)
    if not lab.send_once(op):raise RuntimeError('duplicate dispatch')
    return op

def rehearse():
    lab=Lab()
    story=[]
    objects={}
    def put(data):
        objects[digest(data)]=data
        return digest(data)
    def accepted():
        catalog={}
        for r in lab._do("""SELECT c.ref,c.tid,x.attempt,x.manifest,t.oid,t.rev,t.state,o.project
                            FROM checks c JOIN artifacts x ON x.ref=c.ref
                            JOIN tasks t ON c.tid=t.id JOIN orders o ON t.oid=o.id ORDER BY c.tid"""):
            body=json.loads(r['manifest'])
            catalog[r['ref']]=dict(project=r['project'],order=r['oid'],rev=r['rev'],task=r['tid'],
                manifest=body,state=r['state'],attempt=r['attempt'],
                remote=lab.job(body['job'])['remote'] if body['job'] else None)
        return catalog
    people=['row-'+str(i) for i in range(1,6)]
    def step(text):
        o=lab.order('R17')
        story.append(dict(after_seq=lab.events()[-1]['seq'],what=text,rev=o['rev'],
                          held=o['held'],spent=o['spent'],available=o['ceiling']-o['held']-o['spent']))
    def plan(tid,kind,slot,need,cap=0,parents=(),rev=2):
        lab.add('R17',OWNER,rev,tid,kind,slot,needs=need,parents=parents,ceiling=cap)
    lab.start('R17','lab',OWNER,PI,18,'沿用原划分补查旧结果',OLD,'先复现，暂不扩大')
    plan('T0','compute','old-predictions',['compute'],4,rev=1)
    receive(lab,'T0','A0',CODER,0)
    old=submit(lab,'A0','original',4,0)
    lab.observe(old,'batch-lab','J0',old)
    step('旧划分已提交 J0，占用四个演示预算单位。')
    lab.revise('R17',PI,1,'按人划分后改善还在吗',NEW,'未排除人员交叉，或独立复算未显示优势时，暂不扩大。')
    plan('T1','collect','split-manifest',['read'])
    plan('T2','collect','paper-locations',['read'])
    plan('T3','compute','predictions-M',['compute'],6,['T1'])
    plan('T4','compute','predictions-B',['compute'],6,['T1'])
    plan('T5','review','comparison',['read','recompute'],parents=['T1','T3','T4'])
    receive(lab,'T1','A-map',NEXT,2)
    receive(lab,'T2','A-lit',DOC,2)
    try:lab.claim('T3','A-blocked',CODER,2)
    except Conflict as exc:
        if str(exc)!='missing accepted input':raise
    else:raise RuntimeError('missing inputs were not blocked')
    lit=lab.offer('A-lit','paper-locations',NEW,put({'paper':'synthetic','page':4}),3)
    lab.accept(lit,OWNER,'已标记公开来源的定位。')
    step('人员编号暂缺，T3 暂停。T2 的文献定位可先验收。')
    ids=lab.offer('A-map','split-manifest',NEW,put(people),4)
    lab.accept(ids,OWNER,'已补齐编号并验收划分清单。')
    receive(lab,'T3','A1',CODER,5,ttl=4)
    one=submit(lab,'A1','method',6,5)
    receive(lab,'T4','A-base',CODER,5)
    two=submit(lab,'A-base','baseline',6,5)
    lab.observe(two,'batch-lab','J7',two)
    step('两条路线都使用同一清单。T4 获得 J7，T3 的提交回执丢失。')
    if lab.send_once(one):raise RuntimeError('duplicate submission')
    lab.observe(one,'batch-lab','J6',one)
    p=receive(lab,'T3','A2',NEXT,10)
    if p['job']['remote']!='J6':raise RuntimeError('lost job identity')
    step('对账找回 J6。A1 租约到期，A2 接手已存在的 J6。')
    lab.settle(old,'batch-lab','J0','succeeded',3,'toy-v1')
    lab.offer('A0','old-predictions',OLD,'toy-v1',10,job=old)
    step('旧的 J0 晚到。费用入账，文件仅归入旧版本。')
    # The following numbers are made up solely to test handoff.
    rows={'J6':[1,0,1,0,0],'J7':[1,1,1,0,0]}
    files={job:put([dict(key=k,hit=v)for k,v in zip(people,data)]) for job,data in rows.items()}
    lab.settle(one,'batch-lab','J6','succeeded',5)
    lab.collect(one,'J6',files['J6'])
    lab.offer('A1','predictions-M',NEW,files['J6'],11,job=one)
    m=lab.offer('A2','predictions-M',NEW,files['J6'],11,job=one)
    lab.accept(m,OWNER,'候选表来自 A2 接手的 J6，A1 仅留历史。')
    lab.settle(two,'batch-lab','J7','succeeded',4,files['J7'])
    b=lab.offer('A-base','predictions-B',NEW,files['J7'],11,job=two)
    lab.accept(b,OWNER,'同一划分、同一版本。')
    step('J6 缺少清单时只补取文件。T3 和 T4 的预测表都已收齐。')
    pkt=receive(lab,'T5','A-review',AUDIT,12)
    if {f['ref'] for f in pkt['files']}!={ids,m,b}:raise RuntimeError('bad handoff')
    # Synthetic hit indicators, not an experiment or an effect estimate.
    total=recompute(pkt,accepted(),objects)
    review=lab.offer('A-review','comparison',NEW,put(total),13)
    lab.accept(review,OWNER,'复核者按同一清单复算，两条路线均已列出。')
    lab.decide('R17',2,PI,'T5','hold','此演示中新方法没有显示优势。保留结果，暂不扩大。')
    step('复核材料通过验收。导师决定暂缓扩大，负结果仍完整留存。')
    result={'example':'仅合成数据与模拟回执','steps':story,'review_packet':pkt,'toy_hits':total,
            'evidence':accepted(),'objects':objects,'review_ref':review,
            'packets':{r['id']:json.loads(r['packet'])for r in lab._do('SELECT * FROM attempts ORDER BY rowid')},
            'decision':lab._row('SELECT * FROM decisions'),
            'events':lab.events(),'order':lab.order('R17')}
    lab.close()
    return result

if __name__=='__main__':
    d=rehearse()
    if '--json' in sys.argv:print(json.dumps(d,ensure_ascii=False,indent=2))
    else:
        for s in d['steps']:
            print('V{}  占用 {:2}  已用 {:2}  剩余 {:2}    {}'.format(s['rev'],s['held'],s['spent'],s['available'],s['what']))
        print('本次只使用虚构记录。完整交接包和事件可运行 python demo.py --json 查看。')

