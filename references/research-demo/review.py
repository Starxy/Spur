"""Independent recomputation of the small synthetic handoff.
Input is a trusted catalog of accepted references plus a local, read-only object map.
No model output or producer summary is consulted. This is a toy metric, not inference.
"""
from lab_core import digest, require

def recompute(packet,catalog,objects):
    require(packet['slot']=='comparison','wrong review')
    need={'split-manifest','predictions-M','predictions-B'}
    evidence={}
    for link in packet['files']:
        ref,slot=link['ref'],link['slot']
        require(slot in need and slot not in evidence,'unexpected or duplicate slot')
        require(ref in catalog,'unknown input reference')
        source=catalog[ref]
        require(source['state']=='accepted' and source['project']==packet['project']
                and (source['order'],source['rev'])==(packet['order'],packet['rev']),'input scope')
        manifest=source['manifest']
        require(digest([source['attempt'],manifest])==ref,'manifest digest mismatch')
        require(manifest['snapshot']==packet['snapshot'] and manifest['slot']==slot,'wrong input')
        address=manifest['value']
        require(address in objects,'missing object')
        data=objects[address]
        require(digest(data)==address,'object digest mismatch')
        evidence[slot]=(link,manifest,data)
    require(set(evidence)==need,'incomplete evidence')
    split,_,people=evidence['split-manifest']
    require(people and len(people)==len(set(people)),'invalid split')
    results={}
    for slot in ('predictions-M','predictions-B'):
        link,manifest,rows=evidence[slot]
        job=catalog[link['ref']]['remote']
        require(job and job not in results,'missing or duplicate job')
        require(manifest['inputs']==[split] and manifest['job'],'wrong dependency')
        ids=[r['key']for r in rows]
        require(len(ids)==len(set(ids)) and set(ids)==set(people),'cohort mismatch')
        hits=[r['hit']for r in rows]
        require(all(type(x)is int and x in (0,1) for x in hits),'invalid hit flag')
        results[job]=sum(hits)
    return results

def validate(trace):
    result=recompute(trace['review_packet'],trace['evidence'],trace['objects'])
    require(trace['toy_hits']==result,'reported counts differ')
    require(trace['decision']['evidence']==trace['review_ref'],'wrong report')
    item=trace['evidence'][trace['review_ref']]
    manifest=item['manifest']
    pkt=trace['review_packet']
    require(all(item[k]==pkt[k] for k in ('project','order','rev','task')),'wrong review scope')
    order,decision=trace['order'],trace['decision']
    require((decision['oid'],decision['rev'],decision['by_pi'])==(pkt['order'],pkt['rev'],order['pi'])
            and (order['id'],order['project'],order['rev'])==(pkt['order'],pkt['project'],pkt['rev']),
            'decision scope mismatch')
    require(digest([item['attempt'],manifest])==trace['review_ref'] and item['state']=='accepted'
            and item['attempt']==pkt['attempt'] and manifest['slot']==pkt['slot']
            and manifest['snapshot']==pkt['snapshot'] and manifest['inputs']==pkt['files']
            and digest(result)==manifest['value'],'wrong review manifest')
    require(trace['objects'].get(manifest['value'])==result,'missing or changed report object')
    return result

if __name__=='__main__':
    import json,sys
    from pathlib import Path
    path=Path(sys.argv[1])if len(sys.argv)>1 else Path(__file__).with_name('R17.json')
    print(json.dumps(validate(json.loads(path.read_text('utf-8')))))

