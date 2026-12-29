"""在内置工具调用前锁定额度。脚本本身不连接任何生图服务。"""
from pathlib import Path
from datetime import datetime, timezone
import json, fcntl, sys, re, hashlib

ROOT = Path(__file__).resolve().parents[1]
def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def write(path,obj):
    tmp = path.with_suffix('.partial')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)
def reserve(batch,item,refs=()):
    if not re.fullmatch('[A-Za-z0-9_-]+',batch) or not re.fullmatch('[A-Za-z0-9_-]+',item):
        raise ValueError('编号无效')
    folder=ROOT/'batches'/batch
    with (folder/'.run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        state=folder/'run.json'
        run=json.loads(state.read_text())
        at=now()
        attempts=run['attempts']
        prior=[x for x in attempts if x['item']==item]
        if run['state']!='ACTIVE' or at[:19]>=run['clock']['stop'][:19] or len(attempts)>=min(100,run['limit']):
            raise ValueError('本轮禁止派发')
        if len(prior)>=3 or any(x['status']!='failed' for x in prior):
            raise ValueError('请跳过已完成或状态不明项')
        path=folder/'inputs'/(item+'.txt')
        prompt=path.read_text().strip()
        entry=dict(no=len(attempts)+1,item=item,attempt=len(prior)+1,called_at=at,status='unknown',
                   tool='image_gen__imagegen',model='unknown',seed='unknown',prompt=prompt,
                   refs=list(refs),transparent_background=False,file='unknown',sha256='unknown')
        attempts.append(entry)
        run.update(current=item,count=len(attempts))
        write(state,run)
        return entry
if __name__=='__main__':
    print(json.dumps(reserve(*sys.argv[1:3],sys.argv[3:]),ensure_ascii=False))
