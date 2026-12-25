"""Pinned SQL and pure-function characterization. No remote service is used."""
from __future__ import annotations
import argparse, ast, hashlib, json, sqlite3, __future__
from pathlib import Path
from types import SimpleNamespace as Box

BASE=Path(__file__).resolve().parent
PIN=json.loads((BASE/'probe_components.json').read_text('utf8'))
observations=[]
def obs(key,label,v,expected):
    if v!=expected:raise AssertionError((key,label,v,expected))
    prefix='O'if key=='mod'else 'D'
    n=1+sum(r['id'].startswith(prefix)for r in observations)
    observations.append(dict(id=prefix+f'{n:02d}',source=key,case=label,observed=v))

def read(key,roots):
    m=PIN[key]
    raw=(roots[m['key']]/m['path']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=m['sha256']:
        raise ValueError('Unexpected file bytes (check commit and line endings): '+m['path'])
    return raw.decode('utf-8-sig')

def ole(source):
    # Three literal queries, unchanged. Synthetic columns, rows, clock, and process IDs.
    def sql(a,b):
        text='\n'.join(source.splitlines()[a-1:b]).strip()
        assert text.startswith('"') and text.endswith('",')
        return text[1:-2]
    pick,take,finish=sql(378,392),sql(417,430),sql(704,708)
    db=sqlite3.connect(':memory:')
    db.executescript("""
    CREATE TABLE research_tasks(id TEXT PRIMARY KEY, status TEXT, start_requested INT, owner_kind TEXT,
      run_after INT, pending_start_json TEXT, created_at INT, execution_generation INT, session_id TEXT,
      native_session_id TEXT, cancel_requested INT, source_revision TEXT, isolation_json TEXT, error TEXT,
      result_json TEXT, review_json TEXT, apply_state TEXT, apply_selection_json TEXT, apply_expected_generation INT,
      started_at INT, finished_at INT, updated_at INT, owner_pid INT, owner_started INT, phase TEXT,
      stop_reason TEXT, evidence_json TEXT, plan_approved INT, resumed_from INT, reclaim_requested INT, handoff_json TEXT);
    CREATE TABLE research_task_dependencies(task_id TEXT,dependency_id TEXT);
    """)
    def add(ident,age,when=0,owner='app',status='queued',pending=None):
        db.execute("INSERT INTO research_tasks(id,status,start_requested,owner_kind,run_after,pending_start_json,created_at,execution_generation,cancel_requested) VALUES(?,?,1,?,?,?,?,4,0)",(ident,status,owner,when,pending,age))
    def chosen(now=10):
        row=db.execute(pick,('app',now)).fetchone()
        return row[0] if row else None
    add('up',1,status='awaiting_review')
    add('down',2)
    db.execute("INSERT INTO research_task_dependencies VALUES('down','up')")
    obs('mod','上游只交回候选，后继尚不能领取',chosen(),None)
    db.execute("UPDATE research_tasks SET status='completed' WHERE id='up'")
    obs('mod','上游完成后解锁后继',chosen(),'down')
    add('later',0,when=11)
    add('daemon',-1,owner='daemon')
    obs('mod','到期边界和执行者范围',[chosen(),chosen(11)],['down','later'])
    add('carry',99,pending='{"mode":"resume"}')
    obs('mod','续办先于新的到期任务',chosen(),'carry')
    db.commit()
    db.execute('BEGIN IMMEDIATE')
    def claim():return db.execute(take,('carry','sess-5',10,123,4,'v2','{}',1,1)).rowcount
    def end(n):return db.execute(finish,('carry',n,'{}',20)).rowcount
    obs('mod','重复领取同一任务影响的行数',[claim(),claim()],[1,0])
    obs('mod','执行代次递增并保留前次号',list(db.execute("SELECT execution_generation,resumed_from FROM research_tasks WHERE id='carry'").fetchone()),[5,4])
    db.commit()
    obs('mod','旧代次完成不能更新当前任务',end(4),0)
    db.execute("UPDATE research_tasks SET cancel_requested=1 WHERE id='carry'")
    obs('mod','已请求取消后拒收当前完成回执',end(5),0)
    # Separate fixture: undo cancellation strictly for this positive control.
    db.rollback()
    obs('mod','正常完成只进入一次待审',[end(5),end(5),db.execute("SELECT status FROM research_tasks WHERE id='carry'").fetchone()[0]],[1,0,'awaiting_review'])
    db.close()

def extract(source,fn,env):
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name==fn)
    assert not node.decorator_list
    exec(compile(ast.Module(body=[node],type_ignores=[]),fn,'exec',flags=__future__.annotations.compiler_flag),env)
    return env[fn]

def deer(thread,factory):
    # Authentication and Graph creation are test doubles, not imported services.
    scope=extract(thread,'_scope_http_run_idempotency_key',dict(
        hashlib=hashlib,get_trusted_internal_owner_user_id=lambda r:None,
        INTERNAL_SYSTEM_ROLE='internal',HTTPException=lambda **kw:ValueError(kw)))
    def req(user='alice',role='member'):return Box(state=Box(user=Box(id=user,system_role=role)))
    def key(user='alice',role='member',thread='t1',value='task1'):return scope(req(user,role),thread,value)
    obs('thread_runs','同一用户、线程和键产生相同作用域',key()==key(value=' task1 '),True)
    obs('thread_runs','普通用户换线程或换用户不会合并',[key()==key(thread='t2'),key()==key(user='bob')],[False,False])
    obs('thread_runs','内部调用以拥有者为范围，跨线程遇到同键',key(role='internal')==key(role='internal',thread='t2'),True)
    obs('thread_runs','没有键时不生成作用域',key(value=None),None)
    try:key(value=' ')
    except ValueError as e:obs('thread_runs','空白键被拒绝',e.args[0]['status_code'],422)
    else:raise AssertionError('blank key accepted')
    calls=[]
    def assemble(*a,**kw):calls.append('assembled');return ['from_features'],[Box(name='read',mine=False),Box(name='extra')]
    fn=extract(factory,'create_deerflow_agent',dict(
        RuntimeFeatures=Box,AgentMiddleware=object,get_thread_state_schema=lambda *a:dict,
        _assemble_from_features=assemble,normalize_middleware_state_schemas=lambda x,*a:x,
        create_agent=lambda **kw:kw))
    mine=Box(name='read',mine=True)
    result=fn('fake',tools=[mine])
    obs('factory','模拟注入同名及新工具，显式传入的同名工具优先',[[x.name for x in result['tools']],result['tools'][0] is mine],[['read','extra'],True])
    result=fn('fake',tools=[mine],middleware=[])
    obs('factory','显式空中间件列表绕开自动装配',[len(calls),result['middleware'],len(result['tools'])],[1,[],1])
    for label,kwargs in [
        ('同时传入 features 与完整 middleware',dict(features=Box(),middleware=[])),
        ('将 delta 持久化直接交给低层工厂',dict(checkpoint_channel_mode='delta',checkpointer=Box())),
        ('子委派未启用就传入子任务运行时',dict(subagent_runtime=Box()))]:
        try:fn('fake',**kwargs)
        except ValueError:obs('factory',label,'ValueError','ValueError')
        else:raise AssertionError(label)

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    for k in ('deer','ole'):a.add_argument('--'+k,type=Path,required=True)
    roots=vars(a.parse_args())
    ole(read('mod',roots))
    deer(read('thread_runs',roots),read('factory',roots))
    print(json.dumps(observations,ensure_ascii=False,indent=2))

