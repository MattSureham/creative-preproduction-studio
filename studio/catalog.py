"""构建可直接从 file:// 浏览的审片索引，无需本地服务。"""
from pathlib import Path
import json, hashlib, os, re
from dispatch import ROOT, write

def read(path, default=None):
    if not path.exists() and default is not None:
        return default
    return json.loads(path.read_text(encoding='utf-8'))

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def mark(data):
    data['revision']=digest(data)
    return data

def story_data(path):
    data=read(path)
    sid=data['id']
    require(sid==path.stem,'故事编号与文件不一致')
    lines=path.with_suffix('.shots').read_text(encoding='utf-8').strip().splitlines()
    require(lines[0]=='镜号|秒|景别|机位与运动|主体与空间|动作与表演|对白与声音|光线|衔接|连续性','分镜字段不匹配')
    shots=[]
    duration=0
    for num,line in enumerate(lines[1:],1):
        cells=line.split('|')
        require(len(cells)==10 and all(s.strip() for s in cells),'缺少镜头字段 '+sid+str(num))
        row=dict(zip('id sec scale camera where action sound light cut match'.split(),cells))
        require(row['id']==f'{sid}-{num:02}', '镜号断点 '+row['id'])
        row.update(sec=int(row['sec']),number=num,start=duration,version=data['version'],story=sid)
        require(row['sec']>0,'镜时长必须为正')
        duration+=row['sec']
        shots.append(mark(row))
    require(duration==data['seconds'],f'{sid} 时长应为 {duration} 秒')
    require([s for _,a,b in data['blocks'] for s in range(a,b+1)]==list(range(1,len(shots)+1)),sid+' 段落范围不完整')
    ids=[s['id'] for s in shots]
    require(all(v in ids for v in (data['highlight'],data['cover'])),sid+' 主镜号错误')
    require(all(0<x<=len(shots) for x in data['frames']),sid+' 关键帧编号错误')
    data['shots']=shots
    return mark(data)

def build(folder,full=False,strict=False):
    run=read(folder/'run.json')
    project=read(folder/'project.json')
    notes=read(folder/'notes.json',{})
    scope=project['scope']
    cast=[mark(read(p)) for p in sorted((folder/'cast').glob('*.json'))]
    stories=[story_data(p) for p in sorted((folder/'stories').glob('*.json'))]
    images=[]; paths=set();sha=set()
    castids=[p['id'] for p in cast]
    sids=[s['id'] for s in stories]
    shotids={sh['id'] for s in stories for sh in s['shots']}
    require(len(castids)==len(set(castids)) and set(castids)<=set(scope['cast']),'角色范围有误')
    require(len(sids)==len(set(sids)) and set(sids)<=set(scope['stories']),'故事范围有误')
    for s in stories:
        require(set(s['cast'])<=set(castids),'存在未登记角色 '+s['id'])
    attempts=run['attempts']
    require(len(attempts)==run.get('count',0)<=min(100,run['limit']),'预算计数不一致')
    for i,entry in enumerate(attempts,1):
        item=entry['item']
        require(entry['no']==i and entry['attempt']==sum(x['item']==item for x in attempts[:i])<=3,'重试或顺序错误 '+item)
        require(all(r in paths for r in entry['refs']),'参考图不存在或晚于请求 '+item)
        if entry['status']!='success': continue
        path=folder/entry['file']
        require(path.is_file() and path.resolve().parent==(folder/'originals').resolve(),'缺失原图 '+item)
        require(path.name==f"{item}-v{entry['attempt']:02}."+path.suffix[1:], '原图命名异常')
        require(entry['sha256'] not in sha,'原图重复 '+item)
        if full:
            from ingest import inspect_image
            require(all(entry.get(k)==v for k,v in inspect_image(path).items()),'解码数据或 SHA 不符 '+item)
        require((folder/'inputs'/(item+'.txt')).read_text().strip()==entry['prompt'],'输入与登记不一致 '+item)
        paths.add(entry['file']);sha.add(entry['sha256'])
        desc=notes.get(item,['待补观察','',''])
        if strict:
            require(item in notes and len(desc)==3 and all(desc),'缺逐图观察 '+item)
            require(item in shotids or item.rsplit('-',1)[0] in castids,'未关联原图 '+item)
        images.append(dict(entry,title=desc[0],observed=desc[1],issue=desc[2],revision=entry['sha256'],version=entry['attempt']))
    imageids={v['item'] for v in images}
    require(set(run['completed'])==imageids,'完工清单不一致')
    if strict:
        require(set(scope['cast'])==set(castids) and set(scope['stories'])==set(sids),'范围未完成')
        for p in cast:
            require({p['ref'],p['costumeRef']}<=imageids,'缺角色基准')
        for s in stories:
            require({s['id']+'-%02d'%i for i in s['frames']}<=imageids,'关键帧未齐 '+s['id'])
        require({p.name for p in (folder/'originals').iterdir() if p.is_file() and not p.name.startswith('.')}=={Path(s).name for s in paths},'有未登记原图')
    return dict(batch=run['batch'],project=project,cast=cast,stories=stories,images=images,
                clock=run['clock'],state=run['state'],requests=len(attempts),limit=run['limit'],
                pending=[r for r in attempts if r['status']!='success'],brief=hashlib.sha256((folder/'brief.md').read_bytes()).hexdigest())
def publish(folder,root=ROOT,**kwargs):
    data=build(folder,**kwargs)
    out=folder/'catalog.js'
    val='window.STUDIO.push('+json.dumps(data,ensure_ascii=False,indent=1)+');\n'
    if not out.exists() or out.read_text()!=val:
        tmp=out.with_suffix('.partial');tmp.write_text(val,encoding='utf-8');tmp.replace(out)
    return data
