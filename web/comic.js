'use strict';
// 漫画阅读视图复用审片室的版本号、原图、意见与导入导出机制。
window.makeComicDesk = function (api) {
  const {data:d, base, add, entry, last, esc, pad, tc, textList, btn, anchor, route, src,
    heading, crumb, reviewBtn, picture, frame, alternatives, im, reference, imageCaption, sourcePanel,
    castPage, compareFrames, shelf, proof, show} = api;
  const b=d.book, w=b.universe, ctx=d.project.comic, cast=d.cast, eps=d.stories;
  const key=JSON.stringify([ctx.universe,ctx.branch,ctx.style,ctx.production]);
  const matches=x=>!!x && Object.keys(ctx).every(k=>ctx[k]===x[k]);
  const map = xs => new Map(xs.map(x=>[x.id,x]));
  const people=map(cast), series=map(b.series), episodes=map(eps), settings=map(b.sets), props=map(b.props);
  const imported=Object.values(d.library?.assets||{});
  const byfile=new Map([...d.images,...imported].map(x=>[x.file,x]));
  const external = i=>`<a class="more" href="${src(i)}" target="_blank" rel="noopener">${esc(i.item+'　来自 '+i.sourceBatch+' / '+i.sourceItem)} ↗</a>`;
  const externalLinks = i=>i.refs.map(file=>byfile.get(file)).filter(x=>x?.sourceBatch).map(external).join('　');
  const group=id=>d.images.filter(i=>i.target.startsWith(id+'-'));
  const guide=x=>[...new Set([...group(x.id),...(x.guides||[]).map(im)])];
  const ready=s=>s.shots.every(t=>frame(t.id));
  const finished=eps.filter(ready);
  const pages=eps.flatMap(s=>s.pages);
  const silent=!!b.casting;
  const words=d.project.shelf||{}, actorLabel=words.castLabel||'角色';
  const nav=[['home',silent?'试映厅':'书架'], ['cast',silent?'演员':actorLabel], ['story','漫画'], ['pitch','故事库'], ['world','世界观'], ['shelf','审阅单']];
  const section=view=>({group:'cast',clean:'story',duet:'cast',shots:'story',pair:'story',script:'story',ideas:'pitch',timeline:'pitch',image:'shelf',proof:'shelf'}[view]||view);
  const title=(view,id)=>((view==='clean'&&'无字页') || (view==='duet'&&'同框对照') || (view==='timeline'&&series.get(id)?.name) || (section(view)==='story'&&episodes.get(id)?.title) ||
    (view==='cast'&&people.get(id)?.name) || nav.find(i=>i[0]===section(view))?.[1] || '审阅室');
  const scopes=[[w.id,w.name],...[...b.sets,...b.props,...b.series].map(x=>[x.id,x.name])];
  const flag = (kind,x,caption='')=>reviewBtn(entry(kind,x.id),caption);
  const isCanon = (kind,id)=>last(entry(kind,id)).canonical===true;
  add('world',w.id,w.name,w,'world',w.id,w.description);
  for (const x of b.facts) add('fact',x.id,x.title,x,'world/'+x.id,w.id,x.text);
  for (const x of b.stories) add('pitch',x.id,x.title,x,'pitch/'+x.id,x.series,x.logline);
  for (const [kind,items] of [['place',b.sets],['prop',b.props]]) {
    for (const x of items) add(kind,x.id,x.name,x,'world/'+x.id,x.id,x.description,guide(x)[0]?.item);
  }
  for (const pg of pages) {
    const s=episodes.get(pg.episode);
    add('page',pg.id,s.title+' · 第 '+pg.number+' 页',pg,'story/'+s.id+'/'+pg.number,s.id,pg.panels.join(' / '),pg.panels[0]);
  }

  // 实际派发顺序是拓扑序。保留所有成功文件的引用，作品列表则仅列当前排版。
  function usage(source) {
    const chains=new Map([[source.file,[]]]), direct=[];
    for(const i of d.images){
      const parents=i.refs.filter(file=>chains.has(file));
      if(!parents.length) continue;
      const prev=parents.sort((a,b)=>chains.get(a).length-chains.get(b).length)[0];
      if(prev===source.file) direct.push(i);
      chains.set(i.file, [...chains.get(prev),i.item]);
    }
    if(!direct.length) return '<p class="ccNone">本批次没有其他原图使用这一版作参考。</p>';
    chains.delete(source.file);
    const rows=[[],[]], counts=[0,0];
    for(const story of eps){
      const links=[[],[]];
      for(const t of story.shots){
        const chain=chains.get(frame(t.id)?.file);
        if(!chain) continue;
        const group=chain.length===1?0:1;
        const title=esc([source.item,...chain].join(' → '));
        const text=pad(t.number)+(group?'　间接':'　直接');
        links[group].push(`<a class="outline" title="${title}" href="${route('shots/'+story.id+'/'+t.number)}">${text}</a>`);
        counts[group]++;
      }
      links.forEach((a,n)=>{
        if(a.length) rows[n].push(`<div class="ccWhere"><b>${esc(story.title)}</b><div class="links">${a.join('')}</div></div>`);
      });
    }
    const actor=people.get((source.sourceItem||source.item).split('-')[0]);
    const castLink=actor?anchor('story/'+actor.id,'查看'+esc(actor.name)+'参演的漫画 ↗','more'):'';
    const backup=new Set(d.project.alternates||[]);
    return `<details class="ccUsage">
      <summary>哪些图用过这一版　·　${direct.length} 张直接引用</summary>
      <div class="links">${direct.map(i=>btn('zoom',i.item,esc(i.item)+(backup.has(i.item)?' 备查':''),'outline')).join('')}</div>
      <p>按实际传入的文件统计，含光色、场景等参考。${castLink}</p>
      <p>当前排版中有 ${counts[0]} 格直接使用这一版。</p>
      ${rows[0].join('')}
      ${counts[1]?`<details><summary>另有 ${counts[1]} 格经其他图间接引用</summary>
        <p>鼠标停在格号上可看最短引用路径。每格只列一次。</p>${rows[1].join('')}</details>`:''}
    </details>`;
  }

  function relations(e,link) {
    const o=e.obj;
    if(e.type==='world') b.facts.forEach(x=>link('fact',x.id));
    if(e.type==='fact') link('world',w.id);
    if(e.type==='pitch') {
      o.cast.forEach(a=>link('cast',a));
      eps.filter(s=>s.sourceStory===o.id).forEach(s=>link('story',s.id));
    }
    if(e.type==='story') {
      link('pitch',o.sourceStory);
      o.pages.forEach(p=>link('page',p.id));
    }
    if(e.type==='page') {
      link('story',o.episode);
      o.panels.forEach(id=>link('shot',id));
    }
    if(e.type==='shot') {
      link('page',episodes.get(o.story).pages[o.page-1].id);
      link('place',o.set);
      o.cast.forEach(a=>link('cast',a));
      o.props.forEach(a=>link('prop',a));
      o.motion?.studies?.forEach(x=>link('image',x.item));
    }
    if(e.type==='image') {
      link('place',e.scope);
      link('prop',e.scope);
      if(silent) for(const s of eps) for(const t of s.shots){
        if(t.motion?.studies?.some(x=>x.item===e.id)) link('shot',t.id);
      }
    }
    if(['place','prop'].includes(e.type)) {
      guide(o).forEach(i=>link('image',i.item));
      eps.filter(s=>s.settings.includes(o.id)||s.props.includes(o.id)).forEach(s=>link('story',s.id));
    }
  }
  const names = (xs,source,sep='、')=>xs.map(id=>esc(source.get(id)?.name||id)).join(sep);
  const castLinks = ids => ids.map(id=>anchor('cast/'+id,esc(people.get(id)?.name||id),'personLink')).join('　');
  const label = (text,cls='')=>`<span class="ccLabel ${cls}">${esc(text)}</span>`;
  const dl = list=>'<dl class="facts">'+list.filter(([,value])=>value).map(([name,value])=>`<dt>${name}</dt><dd>${value}</dd>`).join('')+'</dl>';
  const still = (img,desc,eager=false)=>img ? `<img src="${src(img)}" alt="${esc(desc)}" width="${img.width}" height="${img.height}" decoding="async" loading="${eager?'eager':'lazy'}">` : label('尚无画面');
  const jump = (path,by,text)=>`<a data-step="${by}" class="lineLink" href="${route(path)}">${esc(text)}</a>`;
  const tag = (xs,empty)=>xs.length?xs.join(''):`<p class="empty">${empty}</p>`;
  const cover=s=>frame(s.cover)||s.shots.map(x=>frame(x.id)).find(Boolean);
  const meta=s=>`${s.pages.length} 页　·　${s.shots.length} 格　·　${s.seconds} 秒`;
  const primary = s=>anchor('story/'+s.id,'读《'+esc(s.title)+'》 →','primary');
  const head = (labelText,headline,trail='')=>`<div class="ccHead"><div>${label(labelText)}<h1>${esc(headline)}</h1></div><div class="actions">${trail}</div></div>`;

  function tile(s,eager=false) {
    if(silent) return silentCard(s);
    const path='story/'+s.id;
    return `<article class="storyTile">
      ${anchor(path,still(cover(s),s.title,eager),'jacket')}
      <div class="spread">${label(s.id+'　'+series.get(s.series).name)}${flag('story',s)}</div>
      <h2>${anchor(path,esc(s.title))}</h2><p>${esc(s.pitch)}</p>
      <div class="spread tileEnd">${anchor(path,ready(s)?'读漫画 →':'看进度 →','lineLink')}<small>${meta(s)}</small></div>
    </article>`;
  }
  function actor(p,full) {
    const n=eps.filter(s=>s.cast.includes(p.id)).length;
    return `<article class="resident" style="--accent:${p.accent}">
      ${anchor('cast/'+p.id,still(reference(p.ref),p.name),'jacket')}
      <div class="spread"><h2>${anchor('cast/'+p.id,esc(p.name))}</h2>${flag('cast',p)}</div>
      ${label(p.role)}<p>${esc(p.logline)}</p>
      ${full?`<div class="spread tileEnd">${anchor('cast/'+p.id,group(p.id).length+' 张造型 ↗','more')}${anchor('story/'+p.id,'参演 '+n+' 集 →','lineLink')}</div>`:''}
    </article>`
  }
  function profile(p){
    if(p.casting){
      const f=p.casting;
      return `<section class="productionInfo scBio">${dl([['类别',anchor('group/'+groupId(f.group),esc(f.group)+' ↗','lineLink')+'　'+esc(f.why)],
      ['识别',esc(f.sign)],['能做',esc(f.can)],['边界',esc(f.limit)],['比例',esc(p.scale)],['习惯',esc(p.habit)]])}
      <div class="links">${original(reference(p.ref),'打开定妆原图 ↗')}${anchor('pitch/'+p.id,'动作提案与取舍','outline')}
      ${eps.filter(s=>s.cast.includes(p.id)).map(s=>quickPace(s,'静音试读 '+s.id,'outline')+anchor('story/'+s.id,'审阅四格','lineLink')).join('')}</div></section>`;
    }
    return `<section class="productionInfo">${dl([['比例',esc(p.scale)],['习惯',esc(p.habit)],['声音',esc(p.voice)],['能拍什么',esc(p.engine)]])}
      <div class="links">${duetLink(p.id)}${anchor('story/'+p.id,'按角色读漫画 ↗','outline')}${anchor('pitch/'+p.id,'相关创意 ↗','outline')}</div></section>`;
  }
  function performances(p) {
    const picks = b.performances?.[p.id];
    if (!picks?.length) return '';
    const shots = map(eps.flatMap(s=>s.shots));
    return `<section class="ccActing">
      ${heading('','表演选段',label('取自漫画　·　沿用画格原图'))}
      <div class="ccGrid">${picks.map(x=>{
        const t=shots.get(x.panel), s=episodes.get(t.story);
        return `<article>
          ${picture(frame(x.panel),'ccPanel')}
          <h3>${esc(x.label)}</h3>
          <p>${esc(x.direction)}</p>
          <div class="tileEnd">${anchor('shots/'+s.id+'/'+t.number,esc(s.title)+'　·　'+pad(t.number)+' ↗','more')}</div>
        </article>`;
      }).join('')}</div></section>`;
  }
  const withActor=(s,id)=>s.shots.some(t=>t.cast.includes(id) && t.cast.length>1);
  function partner(a,b) {
    const first=people.get(a)||cast.find(p=>eps.some(s=>withActor(s,p.id)))||cast[0];
    const second=(b!==first.id && people.get(b))
      || people.get(eps.flatMap(s=>s.shots).find(t=>t.cast.includes(first.id)&&t.cast.length>1)?.cast.find(k=>k!==first.id))
      || cast.find(p=>p!==first);
    return [first,second];
  }
  const duetLink=(a,caption='同框对照 ↗')=>cast.length<2?'':anchor('duet/'+partner(a).map(p=>p.id).join('/'),caption,'outline');

  function duet(a,b) {
    const pair=partner(a,b);
    const together=t=>pair.every(p=>t.cast.includes(p.id));
    const ideas=d.book.stories.filter(x=>unmade(x)&&together(x));
    const groups=eps.map(s=>({s,shots:s.shots.filter(t=>together(t)&&frame(t.id))})).filter(x=>x.shots.length);
    const shared=groups.reduce((n,x)=>n+x.shots.length,0);
    const max=Math.max(...pair.flatMap(p=>(p.measurements||[]).map(x=>x.mm)),1);
    const presets=[];
    for(const s of eps) for(const t of s.shots) {
      if(!frame(t.id))continue;
      for(let n=1;n<t.cast.length;n++) for(const k of t.cast.slice(0,n)){
        const ids=[k,t.cast[n]];
        if(!presets.some(x=>ids.every(key=>x.includes(key)))) presets.push(ids);
      }
    }
    function actorSide(p,n) {
      const q=pair[1-n];
      const options=cast.filter(x=>x!==q).map(x=>`<option value="${x.id}" ${x===p?'selected':''}>${esc(x.name)}　${x.id}</option>`).join('');
      const scales=(p.measurements||[]).map(x=>`<div class="ccMetric">
        <div class="spread"><span>${esc(x.label)}</span><b>${x.mm} mm</b></div>
        <div class="ccTape"><i style="width:${100*x.mm/max}%"></i></div></div>`).join('');
      return `<article style="--tint:${p.accent}">
        <select aria-label="${n?'右':'左'}侧角色" data-duet="${n}" data-peer="${q.id}">${options}</select>
        <div class="ccWho"><div>${picture(reference(p.ref),'ccPanel',true)||label('待画')}</div>
        <div>${label(p.role)}<h2>${anchor('cast/'+p.id,esc(p.name)+' ↗')}</h2><p>${esc(p.scale)}</p></div></div>
        <div>${scales}</div><p class="ccCharacterNote">${esc(p.performance)}</p>
      </article>`;
    }
    function scene({s,shots}){
      return `<section class="ccJoint">
        ${heading(s.id,s.title,anchor('story/'+s.id,'读漫画 →','more'))}
        <p>${esc(s.blocking||s.direction)}</p>
        <div class="ccShared">${shots.map(t=>`<article>
          ${picture(frame(t.id),'ccPanel')}
          ${anchor('shots/'+s.id+'/'+t.number,pad(t.number)+'　'+esc(t.purpose)+' ↗','more')}
          <p>${esc(t.match)}</p>
        </article>`).join('')}</div></section>`;
    }
    return `<section class="ccDuet">
      ${head(actorLabel+'手册　/　'+groups.length+' 集　·　'+shared+' 格同框','同框对照',anchor('cast','← 全部'+esc(actorLabel),'outline'))}
      ${presets.length?`<div class="switches">${presets.map(ids=>anchor('duet/'+ids.join('/'),names(ids,people,' × '),pair.every(p=>ids.includes(p.id))?'chosen':'')).join('')}</div>`:''}
      <div class="ccPartners">${pair.map(actorSide).join('')}</div>
      <div class="spread ccLegend">
        <small>${pair.some(p=>p.measurements?.length)?'横条按设定尺寸同比例绘制，图像保留各自的取景。':''}局部出镜也计入同框。</small>
        ${anchor('duet/'+pair[1].id+'/'+pair[0].id,'左右互换 ⇄','more')}
      </div>
      ${tag(groups.map(scene),'两位还没有画好的同框镜头。')}
      ${ideas.length?heading('','一起出演的文字提案')+'<div class="links">'+ideas.map(x=>anchor('pitch/'+x.id,esc(x.title)+' ↗','more')).join('')+'</div>':''}
    </section>`;
  }


  // 无声卷的第一条路径只给编号和演员，点入审阅才揭示片名与导演提示。
  const stageGroups = [...new Set(Object.values(b.casting||{}).map(x=>x.group))];
  const groupId = name=>'g'+(stageGroups.indexOf(name)+1);
  const original = (i,caption='原图 ↗')=>i?
    `<a class="rawLink" target="_blank" rel="noopener" href="${src(i)}">${caption}</a>`:'';
  const quickPace = (s,caption='静音试读',cls='textBtn')=>ready(s) ? btn('pace',s.id+'|1',caption,cls) : '';
  function familyTabs(id){
    return `<nav class="switches familyTabs" aria-label="按演员类别筛选">
      ${anchor('cast','全员',id?'':'chosen')}
      ${stageGroups.map(g=>anchor('group/'+groupId(g),esc(g),id===groupId(g)?'chosen':'')).join('')}
    </nav>`;
  }
  function silentCard(s,spotlight=false){
    const group=b.casting[s.cast[0]].group;
    const actor=names(s.cast,people);
    const blind='clean/'+s.id+'/1';
    const image=still(frame(s.shots[0].id),s.id+' 第一格',spotlight);
    const poster=quickPace(s, image+`<span class="playTag" aria-hidden="true">▶</span>`+
      `<span class="playHint">静音试读 ${s.id}</span>`, 'playPoster');
    return `<article class="scFilm" data-episode="${s.id}">
      ${poster||anchor('story/'+s.id,image,'jacket')}
      <div class="filmID"><span>${s.id}　/　${s.seconds} 秒</span>${anchor('group/'+groupId(group),esc(group),'family')}</div>
      <h2>${spotlight?anchor('cast/'+s.cast[0],actor):anchor('story/'+s.id,esc(s.title))}${quickPace(s)}</h2>
      ${spotlight?'':`<div class="spread">${castLinks(s.cast)}${flag('story',s)}</div>`}
      <div class="filmLinks">${ready(s)?anchor(blind,'无字四格','lineLink'):''}
        ${anchor('story/'+s.id,'审阅','lineLink')}${anchor('shots/'+s.id+'/1','分镜 ↗','lineLink')}</div>
    </article>`;
  }
  function castingGrid(id){
    const selected=stageGroups.find(g=>groupId(g)===id);
    return `<section class="scCast">
      <div class="castHead"><h1>${esc(selected||'演员手册')}</h1>${familyTabs(selected?id:'')}</div>
      <div class="ccGrid">${cast.filter(p=>!selected||p.category===selected).map(p=>resident(p)).join('')}</div>
      <div class="links">${anchor('home','← 回试映厅','lineLink')}${anchor('pitch','查看动作提案与取舍 ↗','lineLink')}</div></section>`;
  }
  function resident(p){
    const acting=eps.filter(s=>s.cast.includes(p.id));
    return `<article class="scResident">
      ${anchor('cast/'+p.id,still(reference(p.ref),p.name+' 定妆'),'jacket')}
      <div class="filmID">${label(p.category)}${flag('cast',p)}</div>
      <h2>${anchor('cast/'+p.id,esc(p.name))}</h2>
      <div class="filmLinks">${anchor('cast/'+p.id,'定妆与表演','lineLink')}${original(reference(p.ref))}</div>
      ${acting.map(s=>`<div class="filmLinks">${anchor('clean/'+s.id,s.id+' 四格','lineLink')}${quickPace(s)}${anchor('shots/'+s.id+'/1','分镜','lineLink')}</div>`).join('')}
    </article>`;
  }
  function silentHome(){
    const picks=(d.project.featured||[]).map(id=>episodes.get(id)).filter(s=>s&&ready(s));
    const hero=picks.length?picks:finished.slice(0,3);
    return `<section class="scHome">
      <header class="scMast">
       <div><div class="scOver">${esc(w.name)}　 /　${esc(d.project.edition.split(' · ')[0])}　 /　候选试映</div>
       <h1>${esc(d.project.edition.split(' · ').at(-1))}</h1>
       <p>${esc(d.project.intro)}　点画面静音试读，点名字看定妆与表演。</p></div>
       <aside>${familyTabs('')}<div class="filmInfo">
        ${anchor('story','看全部 '+finished.length+' 篇 →','primary')}
        <a class="lineLink" href="${base}reader.html" target="_blank" rel="noopener">连读与打印 ↗</a></div></aside>
      </header>
      <div class="scMark"><strong>${hero.length===3?'先看这三篇':'本辑选读'}</strong><span>静帧计时预演　/　${b.production.fps} fps</span></div>
      <div class="screenings">${hero.map(s=>silentCard(s,true)).join('')}</div>
      <div class="scMark"><strong>全体演员</strong>${anchor('cast','按类别选角 →','lineLink')}</div>
      <div class="ccGrid">${cast.map(resident).join('')}</div>
      <div class="reminder">${esc(w.branchName)} · 候选分支　　定妆为临时工作参考。角色、单集和画格分别审阅。　${anchor('shelf','查看审阅单 →','more')}</div>
    </section>`;
  }
  function cleanPage(s,n) {
    const pg=s.pages[Number(n)-1]||s.pages[0], list=finished.flatMap(ep=>ep.pages), i=list.indexOf(pg);
    function via(shift){
      const page=list[i+shift];
      return page ? jump('clean/'+page.episode+'/'+page.number,shift,shift<0?'← '+page.episode:page.episode+' →')
        :anchor('story',shift<0?'← 目录':'目录 →','lineLink');
    }
    return `<section class="scClean">
      <header>${via(-1)}<b>${s.id}${s.pages.length>1?' · '+pg.number:''}</b>${via(1)}</header>
      <div class="ccPage" data-page="${pg.id}">${s.shots.filter(t=>t.page===pg.number).map(t=>
        `<figure data-panel="${t.id}">${original(frame(t.id),still(frame(t.id),'第 '+t.number+' 格，打开原图',true))}</figure>`).join('')}</div>
      <div class="actions">${quickPace(s,'从头静音试读','primary')}
        ${anchor('story/'+s.id+'/'+pg.number,'审阅本页','lineLink')}
        ${anchor('shots/'+s.id+'/'+s.shots.find(t=>t.page===pg.number).number,'动作分镜','lineLink')}
        ${btn('print','','打印','textBtn')}</div>
    </section>`;
  }

  function home(){
    if(silent)return silentHome();
    const selection=(d.project.featured||[]).map(id=>episodes.get(id)).filter(s=>s&&ready(s));
    const ordered=[...new Set([...selection,...finished,...eps])];
    const lead=ordered[0], img=(lead&&cover(lead))||reference(cast[0]?.ref);
    const path=lead?'story/'+lead.id:'cast';
    return `<section class="sillCover">
      <div class="coverCopy">${label(d.project.edition+'　/　候选集')}
      <h1>${esc(w.name)}</h1><p>${esc(w.tagline)}</p>
      <div class="actions">${lead?primary(lead):''}${anchor('world','翻开设定集 ↗','lineLink')}</div>
      <div class="ccStats">${cast.length} 位${esc(actorLabel)}　/　${finished.length} 集漫画　/　${b.stories.length} 个故事</div></div>
      ${anchor(path,still(img,lead?.title||w.name,true),'coverImage')}</section>
      ${heading('01',selection.length?(words.picks||'本辑选读'):(words.ongoing||'连载漫画'),anchor('story','全部漫画　→','more'))}
      <div class="ccGrid">${tag(ordered.slice(1,5).map(s=>tile(s)), lead?'点击封面，翻开第一篇。':'本批次暂未编排单集。')}</div>
      ${heading('02',words.castHeading||'出场角色',anchor('cast','翻看角色手册　→','more'))}
      <div class="ccGrid">${tag(cast.map(p=>actor(p)), '还没有'+esc(actorLabel)+'。')}</div>
      <div class="reminder"><strong>${esc(w.branchName)} · 候选分支</strong>　角色、单集、画格分别审阅。只有人工明确选定的设定与原图会列入正式库。${anchor('shelf','查看审阅单 →','more')}</div>`
  }
  function picker(path,id){
    return `<div class="ccSelect">
      <div class="switches">${anchor(path,'全部',id?'':'chosen')}${b.series.map(s=>anchor(path+'/'+s.id,esc(s.name),id===s.id?'chosen':'')).join('')}</div>
      <div class="actorFilter">${cast.map(p=>anchor(path+'/'+p.id,esc(p.name),id===p.id?'chosen':'')).join('')}</div></div>`
  }
  const itemsOf = (list,id)=>list.filter(s=> !id || s.series===id || s.id===id || s.cast.includes(id));
  function directory(id) {
    const group=itemsOf(eps,id), by=series.get(id)||people.get(id);
    const ideas=itemsOf(b.stories,id).filter(unmade).length;
    return head((by?'本组':'全卷')+'　/　'+group.length+' 集',by?.name||'四格漫画',
      `<a href="${base}reader.html" class="outline" target="_blank" rel="noopener">连续阅读与打印 ↗</a>`)+
      picker('story',id)+`<p class="lead">${esc(silent?'点画面试播，无字四格可放大原图。打开审阅看版本、盲读与动作分镜。':by?.description||by?.logline||'从左上到右下。点画面看高清，点格号看分镜。')}</p>
      ${ideas?anchor('ideas'+(by?'/'+by.id:''),(group.length?'另有 ':'还没有漫画，先读 ')+ideas+' 则文字提案　→','more ccMoreIdeas'):''}
      ${group.length?`<div class="ccGrid">${group.map((s,n)=>tile(s,n<2)).join('')}</div>`:ideas?'':'<p class="empty">这个选择还没有单集。</p>'}`;
  }

  const unmade=x=>!eps.some(s=>s.sourceStory===x.id);
  function beats(x) {
    if(!x.beats?.length) return '';
    const total=x.beats.reduce((n,b)=>n+b.sec,0);
    return `<details class="ccBeats"><summary>试写片段　·　约 ${total} 秒</summary>
      <ol>${x.beats.map(b=>`<li><b>${b.sec} 秒</b>${esc(b.action)}</li>`).join('')}</ol></details>`;
  }
  // 文字提案的并行时间轴，角色图只作为身份索引。所有区间含首秒、不含结束秒。
  let liveTime, selectedTime=new Map();
  function eventLink(group) {
    return anchor('timeline/'+group.id,'对看《'+esc(group.name)+'》的不同视角 →','more timeLink');
  }
  function timeline(group) {
    const tracks=b.stories.filter(x=>x.series===group.id&&x.viewpoint)
      .sort((a,b)=>a.viewpoint.start-b.viewpoint.start||a.viewpoint.cue-b.viewpoint.cue)
      .map(x=>{
        let end=x.viewpoint.start;
        const windows=x.beats.map(m=>{
          const start=end;
          end+=m.sec;
          return {start,end,action:m.action};
        });
        return {x,...x.viewpoint, windows, end};
      });
    const stop=Math.max(...tracks.map(t=>t.end));
    const pct=n=>(n*100/stop)+'%';
    const second=selectedTime.get(group.id)??tracks[1].cue;
    const active=(t,n)=>n>=t.start && n<t.end;
    function track(t) {
      const count=t.end-t.start;
      const sub=esc(t.place)+'<span class="eventRange">'+tc(t.start)+' – '+tc(t.end)+'</span>';
      return `<button type="button" class="eventTrack" data-do="shared-time" data-val="${t.cue}"
        aria-label="看${esc(t.x.title)}在第 ${t.cue} 秒的接点" aria-pressed="${t.cue===second}" data-live="${active(t,second)}">
        <span><b>${esc(t.x.title)}</b><small>${sub}</small></span>
        <span class="eventLane"><span class="eventBar" style="left:${pct(t.start)};width:${pct(count)}">
        ${t.windows.map(v=>`<i style="flex:${v.end-v.start}"></i>`).join('')}</span>
        <span class="eventCue" style="left:${pct(t.cue)}"></span></span>
      </button>`;
    }
    function cards(n){
      return tracks.filter(t=>active(t,n)).map(t=>{
        const beat=t.windows.find(v=>active(v,n)), x=t.x;
        const roles=x.cast.map(id=>people.get(id)).filter(Boolean);
        const faces=roles.map(p=>anchor('cast/'+p.id, still(reference(p.ref),p.name+' · 角色参考')+'<span>'+esc(p.name)+'</span>','eventActor')).join('');
        return `<article data-pitch="${x.id}">
          <div class="spread">${label(x.id+'　/　'+t.place)}${flag('pitch',x,'故事')}</div>
          <h2>${anchor('pitch/'+x.id,esc(x.title)+' ↗')}</h2>
          <div class="eventMoment"><div>
          <small>${tc(beat.start)} – ${tc(beat.end)}　·　第 ${t.windows.indexOf(beat)+1} 段</small>
          <p>${esc(beat.action)}</p></div>
          ${faces?`<aside>${faces}<small>角色参考</small></aside>`:''}</div>
          <p class="eventNote"><b>${tc(t.cue)}　接点</b>${esc(t.match)}</p>
        </article>`;
      }).join('');
    }
    liveTime=value=>{
      const n=Math.max(0,Math.min(stop-1,Math.floor(Number(value)||0)));
      const panel=document.querySelector('.eventDesk');
      if(!panel)return;
      selectedTime.set(group.id,n);
      panel.style.setProperty('--at',pct(n));
      panel.querySelector('output').textContent=tc(n);
      panel.querySelector('input').value=n;
      panel.querySelectorAll('.eventTrack').forEach((el,i)=>{
        el.dataset.live=active(tracks[i],n);
        el.setAttribute('aria-pressed',tracks[i].cue===n);
      });
      panel.querySelector('.eventCards').innerHTML=cards(n);
    };
    return head('文字提案　/　'+tracks.length+' 个视角　·　同一事件',group.name,
        anchor('pitch/'+group.id,'读这组提案 ↗','outline')+anchor('pitch','回到故事库','lineLink'))+
      `<section class="eventDesk" style="--at:${pct(second)}">
      <p class="eventIntro">${esc(group.timeline.origin)}<br>${esc(group.timeline.object)}</p>
      <div class="eventBoard">
        <div class="eventScale" style="--span:${pct(stop-1)}">
          <label for="sharedSecond"><output for="sharedSecond">${tc(second)}</output> / ${tc(stop)}</label>
          <input id="sharedSecond" aria-label="对照同一秒的动作" type="range" min="0" max="${stop-1}" value="${second}" step="1">
        </div>
        ${tracks.map(track).join('')}
      </div>
      <p class="eventHint">拖动滑块，或点击篇名跳到红点。色块代表试写片段，竖线经过的故事在下方同时展开。</p>
      <div class="eventCards" aria-live="polite">${cards(second)}</div>
      <p class="eventHint">共用物件和时序只在本组试写中成立。插图来自角色库，各篇单独审阅。</p>
      </section>`;
  }
  function pitches(id,onlyIdeas=false) {
    const all=itemsOf(b.stories,id), drafts=all.filter(unmade), list=onlyIdeas?drafts:all;
    const focus=list.some(x=>x.id===id), by=series.get(id)||people.get(id);
    const scope=by?'/'+by.id:'';
    const toggle=onlyIdeas?anchor('pitch'+scope,'返回故事库','lineLink'):
      drafts.length&&!focus?anchor('ideas'+scope,'只看文字提案　'+drafts.length,'lineLink'):'';
    return head('故事候选　/　'+list.length+' 篇',focus?'故事提案':onlyIdeas?'文字提案':'故事库',
      toggle+anchor('story'+scope,'去漫画书架 →','outline'))+picker(onlyIdeas?'ideas':'pitch',id)+
      `${by?.description?`<p class="lead">${esc(by.description)}</p>`:''}
      ${b.series.filter(s=>s.timeline&&list.some(x=>x.series===s.id&&x.viewpoint)).map(eventLink).join('')}
      <section class="ccPitches">${tag(list.map(x=>{
        const made=eps.filter(s=>s.sourceStory===x.id);
        return `<article><div class="spread">${label(x.id+'　'+series.get(x.series).name)}${flag('pitch',x,'故事')}</div>
        <h2>${esc(x.title)}</h2><p>${esc(x.logline)}</p>
        <div class="ccCrew">${castLinks(x.cast)}</div>
        <details ${focus?'open':''}><summary>打开结局</summary><p>${esc(x.ending)}</p></details>
        ${x.selection?dl([['取舍',esc(x.selection)+'　'+esc(x.decision)],['对照',esc(x.prior)]]):''}
        ${beats(x)}<div class="links">${made.map(s=>anchor('story/'+s.id,(ready(s)?'读漫画 ':'看制作进度 ')+s.id+' →','more')).join('')||label('仅有提案')}</div></article>`;
      }),'暂时没有故事。')}</section>`;
  }

  function lines(t,layer=false) {
    return `<div class="ccLines">${t.dialogue.map((l,n)=>{
      const name=people.get(l.speaker)?.name||l.speaker;
      const prev=t.dialogue[n-1];
      if(prev?.speaker===l.speaker && prev.kind===l.kind) return `<p>${esc(l.text)}</p>`;
      return `<p><b>${esc(l.kind==='拟声'?'音效':name+(l.kind==='独白'?' · 心声':''))}</b>${esc(l.text)}</p>`;
    }).join('')||(!layer?'<i>无台词</i>':'')}</div>`;
  }
  let lettering=!silent, fitted=true;
  function cell(t) {
    const i=frame(t.id);
    return `<figure class="ccCell" data-panel="${t.id}">
      ${picture(i,'ccPanel',true)||'<div class="ccMissing">待画</div>'}
      <figcaption>${lines(t,true)}
        <div class="spread">${anchor('shots/'+t.story+'/'+t.number,pad(t.number)+'　分镜 ↗','lineLink')}${silent?original(i):''}${flag('shot',t)}</div>
      </figcaption></figure>`;
  }
  function browse(s,pg){
    const idx=pages.indexOf(pg);
    const ref = (p,n)=>{
      if(!p) return anchor('story',n<0?'← 目录':'回目录 →','lineLink');
      const text=p.episode===s.id?(n<0?'上一页':'下一页'):episodes.get(p.episode).title;
      return jump('story/'+p.episode+'/'+p.number,n,n<0?'← '+text:text+' →');
    }
    return `<nav class="ccNav">${ref(pages[idx-1],-1)}<span>第 ${pg.number} / ${s.pages.length} 页${pg.panels.length===4?'':' · '+pg.panels.length+' 格'}</span>${ref(pages[idx+1],1)}</nav>`;
  }
  function reader(s,n) {
    const pg=s.pages[Number(n)-1]||s.pages[0];
    return `<div class="reading ${fitted?'fit':''}">
      <div class="spread">${anchor('story/'+s.series,'← '+esc(series.get(s.series).name),'lineLink')}${label(s.id+'　/　'+meta(s))}${ready(s)&&s.shots.length>1?anchor('pair/'+s.id+'/'+pg.number,'两格对照 ↗','lineLink'):''}</div>
      <div class="readHead"><h1>${esc(s.title)}</h1><div class="actions">
       <button id="fit" class="outline" data-do="fit" aria-pressed="${fitted}">${fitted?'放大排版':'整页适配'}</button>
       ${silent ? (ready(s)?quickPace(s,'从头静音试读','primary')+anchor('clean/'+s.id+'/'+pg.number,'无字整页','outline'):'') : `<button id="letters" class="outline" data-do="lettering" aria-pressed="${lettering}">${lettering?'隐藏台词':'显示台词'}</button>`}
       ${flag('story',s,'单集')}</div></div>
      <div class="ccPage ${lettering?'':'silent'}" data-page="${pg.id}">${s.shots.filter(t=>t.page===pg.number).map(cell).join('')}</div>
      ${browse(s,pg)}
      <div class="spread">${castLinks(s.cast)?`<div>${castLinks(s.cast)}</div>`:''}<div class="actions">${silent?anchor('shots/'+s.id+'/1','动作分镜 ↗','lineLink'):ready(s)?btn('pace',s.id+'|1','按秒试读','textBtn'):''}${flag('page',pg,'本页')}${btn('print','','打印本页','textBtn')}</div></div>
      ${readBack(s)}
      <details class="ccDirector"><summary>本集假设、连戏与拍摄建议</summary>
        ${dl([['仅本集',esc(s.assumption)],['演出',esc(s.direction)],['目检',esc(s.quality||'待连贯性复核')],['环境',names(s.settings,settings)],['道具',names(s.props,props)]])}
        ${s.blocking?'<p>'+esc(s.blocking)+'</p>':''}
        <div class="links">${s.cast.length===2?anchor('duet/'+s.cast.join('/'),'同框对照 ↗','lineLink'):''}${anchor('pitch/'+s.sourceStory,'查看故事提案 ↗','lineLink')}</div>
      </details>
    </div>`
  }
function sourceSet(items) {
    return `<div class="ccRefs">${tag(items.map(i=>`<article>${picture(i,'ccRef')}<p>${i.sourceBatch?external(i):btn('source',i.item,esc(i.item+' · '+i.title)+' ↗','textBtn')}</p>${i.sourceBatch?usage(i):''}</article>`),'无外部图像引用。')}</div>`;
  }
  // 画面坐标跟随这次审阅时的原件。以左上像素为 (0,0)，不在图片上落笔。
  function noteSource(e) {
    return e.type==='image'?im(e.id):e.type==='shot'?frame(e.id):null;
  }
  function readPin(uid,pin) {
    const [type,id]=uid.split('@')[0].split('/');
    if(!['image','shot'].includes(type)||!pin||typeof pin.item!=='string'||typeof pin.sha256!=='string'||
       !/^[a-f0-9]{64}$/.test(pin.sha256)||![pin.x,pin.y].every(v=>Number.isSafeInteger(v)&&v>=0)) return null;
    const record=entry(type,id);
    if(record?.uid===uid) {
      const i=noteSource(record);
      if(!i||pin.item!==i.item||pin.sha256!==i.sha256||pin.x>=i.width||pin.y>=i.height) return null;
    }
    return {item:pin.item,sha256:pin.sha256,x:pin.x,y:pin.y};
  }
  function pointEditor(e,initial) {
    const i=noteSource(e);
    if(!i)return null;
    let pin=initial&&readPin(e.uid,initial);
    const markup=`<details class="ccLocation" ${pin||matchMedia('(min-width:900px)').matches?'open':''}>
      <summary>画面定位　·　${esc(i.item)}</summary>
      <button type="button" class="pinPad" aria-label="在这张原图标一个位置" aria-describedby="pinGuide">
        <img src="${src(i)}" alt="${esc(i.title)}" width="${i.width}" height="${i.height}" draggable="false"><i hidden></i>
      </button>
      <div class="spread"><output id="pinCoords" aria-live="polite"></output>
        <button type="button" class="textBtn pinClear">清除定位</button></div>
      <p id="pinGuide" class="subdued">点图标出一处，也可以用方向键微调，按住 Shift 每次移十个像素。位置随本条意见保存，原图不变。</p>
    </details>`;
    function connect(form) {
      const pad=form.querySelector('.pinPad'), cross=pad.querySelector('i');
      const remove=form.querySelector('.pinClear'), text=form.querySelector('#pinCoords');
      function paint() {
        cross.hidden=!pin;
        remove.disabled=!pin;
        text.textContent=pin?'X '+pin.x+'　Y '+pin.y+'　px':'尚未定位';
        if(!pin)return;
        cross.style.left=(pin.x+.5)*100/i.width+'%';
        cross.style.top=(pin.y+.5)*100/i.height+'%';
      }
      const limit=(n,size)=>Math.max(0,Math.min(size-1,Math.floor(n)));
      function point(x,y){
        pin={item:i.item,sha256:i.sha256,x:limit(x,i.width),y:limit(y,i.height)};
        paint();
      }
      remove.onclick=()=>{pin=null;paint();pad.focus({preventScroll:true})};
      pad.onclick=ev=>{
        if(!ev.detail)return point(pin?.x??i.width/2,pin?.y??i.height/2);
        const r=pad.querySelector('img').getBoundingClientRect();
        if(r.width&&r.height)point((ev.clientX-r.left)*i.width/r.width,(ev.clientY-r.top)*i.height/r.height);
      };
      pad.onkeydown=ev=>{
        const shift={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[ev.key];
        if(!shift)return;
        ev.preventDefault();
        const step=ev.shiftKey?10:1;
        point((pin?.x??i.width/2)+step*shift[0],(pin?.y??i.height/2)+step*shift[1]);
      };
      paint();
    }
    return {markup,connect,get value(){return pin}};
  }
  function actionPlan(t) {
    const m=t.motion;
    if(!m) return '';
    const timing=m.beats.map(x=>{
      const key=m.keyFrame>=x.startFrame && m.keyFrame<x.endFrameExclusive;
      return `<li class="${key?'keyBeat':''}"><b>${x.startFrame}–${x.endFrameExclusive-1}　·　${x.frames} 帧</b>
        <div><strong>${esc(x.stage)}</strong>　${esc(x.action)}
        <small>${esc(x.cut+' '+x.camera+'　'+x.lens)}　/　${esc(x.sound)}</small></div></li>`;
    }).join('');
    return `<section class="ccMotion"><h3>动作分解　·　关键姿势在第 ${m.keyFrame} 帧</h3>
      ${dl([['视线',esc(m.gaze)],['方向',esc(m.vector)],['物态',esc(m.state)]])}
      <ol>${timing}</ol>
      ${(m.studies||[]).map(x=>`<div class="scStudy">${picture(im(x.item),'ccPanel')}
        <div>${label('另画的过渡姿势　/　机位 '+x.camera+'　/　第 '+x.frame+' 帧')}
        <p>${esc(x.note)}</p><div class="actions">${original(im(x.item),'补姿原图 ↗')}${btn('source',x.item,'参考与生成记录','textBtn')}</div></div></div>`).join('')}
      <p>衔接与补姿　${esc(m.bridge)}</p><small>24 fps · 全篇从第 0 帧起算，含首尾帧。声音为拍摄建议。</small></section>`;
  }

  function readBack(s) {
    const r=s.reading;
    if(!r)return '';
    return `<details class="ccDirector"><summary>无字试读与返修</summary>
      ${dl([['自检',esc(r.chain)],['易误读',esc(r.risk)],['保留',esc(r.keep)],['图与设想',esc(r.gap)],['整页',esc(r.page)],['节奏',esc(r.pace)],['请判断',esc(r.choice)]])}
      ${r.blind.map(x=>`<p><b>独立 AI 盲读　${esc(x.format||'顺序原图')}　${esc(x.versions.join(' · '))}</b></p><p>${esc(x.text)}</p>`).join('')}
      ${s.pauseTest?`<p>同图停顿对照　${esc(s.pauseTest.result)}</p>`:''}</details>`;
  }
  function shot(s,n) {
    const t=s.shots[Number(n)-1]||s.shots[0], i=frame(t.id), variants=alternatives(t.id);
    const {note,pin}=last(entry('shot',t.id));
    const where=t=> 'shots/'+s.id+'/'+t.number;
    const frames=`${tc(t.start)} – ${tc(t.start+t.sec)}　·　${t.sec} 秒　/　${t.sec*s.fps} 帧`;
    return `<section class="ccShot">
      <div class="spread">${anchor('story/'+s.id+'/'+t.page,'← 回《'+esc(s.title)+'》第 '+t.page+' 页','lineLink')}
        <div class="actions">${silent?original(i):''}${ready(s)?btn('pace',s.id+'|'+t.number,'从这格试读','textBtn'):''}${t.number>1?jump(where(s.shots[t.number-2]),-1,'← 上格'):''}
        ${t.number<s.shots.length?jump(where(s.shots[t.number]),1,'下格 →'):''}</div></div>
      ${head(t.id+'　/　'+t.scale,t.purpose,flag('shot',t,'画格意见'))}
      <div class="take">
        <div>${picture(i,'ccPanel',true)||'<div class="ccMissing">待画</div>'}
        <div class="ccTrack">${s.shots.map(x=>anchor(where(x),pad(x.number),x===t?'current':'')).join('')}</div>
        ${i?`<div class="spread">${btn('source',i.item,'实际输入与原图 ↗','more')}${reviewBtn(entry('image',i.item),'原图')}</div>`:''}</div>
        <div class="ccScript">
        ${label(frames)}${lines(t)}${note||pin?`<p class="comment">修改意见　${esc(note)} ${pin?btn('review','shot/'+t.id,'查看标记位置 ↗','more'):''}</p>`:''}
        ${dl([['角色',castLinks(t.cast)||'空镜'],['场景',anchor('world/'+t.set,esc(settings.get(t.set).name),'lineLink')],['道具',t.props.map(p=>anchor('world/'+p,esc(props.get(p).name),'lineLink')).join('、')||'无'],
          ['构图',esc(t.composition)],['机位',esc(t.scale+' · '+t.angle)],['运镜',esc(t.move)],['表演',esc(t.action)],['神态',esc(t.expression+' · '+t.emotion)],['环境声',esc(t.sound)],['连戏',esc(t.match)],['起帧',esc(t.entry)],['尾帧',esc(t.exit)]])}
        </div></div>
        ${actionPlan(t)}
        ${i?`${heading('01','本格实际参考图',label('按传入顺序'))}${sourceSet(i.refs.map(p=>byfile.get(p)))}
        ${heading('02','画面版本',label(variants.length+' 版'))}<section class="ccVariants">${variants.map(x=>`<article>${label(x===i?'本页选用':'另版备查')}${picture(x,'ccPanel')}${imageCaption(x)}${sourcePanel(x,false)}</article>`).join('')}</section>`:''}
        <p class="lead">${esc(s.direction)}</p>
      </section>`;
  }
function world(id) {
    const canon=b.facts.filter(x=>isCanon('fact',x.id));
    const pending=b.facts.filter(x=>!isCanon('fact',x.id));
    const assets=d.images.filter(x=>isCanon('image',x.item));
    const fact=x=>`<article class="ccNote" id="record-${x.id}"><div class="spread"><h3>${esc(x.title)}</h3>${flag('fact',x)}</div><p>${esc(x.text)}</p></article>`;
    const entity=(kind,x)=>{
      const refs=guide(x);
      const related=eps.filter(s=>(kind==='place'?s.settings:s.props).includes(x.id));
      return `<article class="ccNote" id="record-${x.id}"><div class="spread"><h3>${esc(x.name)}</h3>${flag(kind,x)}</div><p>${esc(x.description)}</p>
      ${refs.length?label('取景与比例参考')+sourceSet(refs):label('文字设定')}
      <div class="links">${related.map(s=>anchor('story/'+s.id,esc(s.title)+' ↗','more')).join('')}</div></article>`
    };
    return `<section class="ccWorld">${head(w.id+'　/　'+w.branchName+' · 候选分支',w.name,flag('world',w,'宇宙'))}
      <p class="lead">${esc(w.description)}</p>
      <div class="two notes"><div><h3>活动范围</h3>${textList(w.bounds)}</div>
        <div><h3>${esc(b.style.name)}　${label(ctx.style)}</h3>${textList(b.style.principles)}</div></div>
      ${heading('01','正式库',label('只显示人工指定的当前版本'))}
      <p>单独批准设定或原图时，勾选“同时指定为正式”才会出现在这里。角色和单集的选择互不影响。</p>
      <div class="ccNotes">${tag(canon.map(fact),'尚未指定正式设定。')}</div>
      ${assets.length?sourceSet(assets):'<p class="empty">尚未指定正式资产。</p>'}
      ${d.library?`<h3>挂接自批次 ${esc(d.library.source)} · ${d.library.kind==='working'?'临时工作参考，待人工审阅':'人工指定的版本'}</h3>
      ${textList(d.library.facts.map(x=>x.title+'　'+x.text))}${sourceSet(imported)}`:''}
      ${heading('02','分支设定',label('仅供候选作品共享'))}
      <div class="ccNotes">${tag(pending.map(fact),'没有其他设定。')}</div>
      ${heading('03','场景与道具')}<div class="ccNotes">${b.sets.map(x=>entity('place',x)).join('')}${b.props.map(x=>entity('prop',x)).join('')}</div>
      ${heading('04','单集假设',label('只在各自的故事里成立'))}
      <dl class="ccAssumptions">${eps.map(s=>`<dt>${anchor('story/'+s.id,esc(s.title)+' ↗','more')}</dt><dd>${esc(s.assumption)}</dd>`).join('')}</dl>
      ${heading('05',b.production.name,label(ctx.production))}
      <p>${b.production.rows} × ${b.production.columns}　/　${b.production.width} × ${b.production.height} px　/　${b.production.fps} fps　/　${esc(b.production.reading)}</p>
      <p>${esc(b.production.rationale)}</p></section>`;
  }

  function render(view,id,n){
    if(view==='shelf'||view==='image')return shelf();
    if(view==='proof')return proof();
    if(view==='world') {
      if(id) requestAnimationFrame(()=>document.getElementById('record-'+id)?.scrollIntoView());
      return world(id)
    }
    if(view==='timeline'&&series.get(id)?.timeline) return timeline(series.get(id));
    if(view==='pitch'||view==='ideas') return pitches(id,view==='ideas');
    if(silent&&(view==='group'||view==='duet'||(view==='cast'&&!id))) return castingGrid(id);
    if(view==='duet'&&cast.length>1) return duet(id,n);
    if(view==='cast') return id ? castPage(id) :
      head(d.project.edition,actorLabel+'手册',duetLink()+anchor('world','场景与设定 ↗','outline'))+
      `<div class="ccGrid">${cast.map(p=>actor(p,true)).join('')}</div>`;
    const s=episodes.get(id);
    if(view==='clean'&&silent&&s&&ready(s)) return cleanPage(s,n);
    if(view==='pair'&&s&&ready(s)&&s.shots.length>1) {
      const page=s.pages[Number(n)-1]?.number||1;
      return `<section class="ccCompare">
        <div class="spread">${anchor('story/'+s.id+'/'+page,'← 回《'+esc(s.title)+'》第 '+page+' 页','lineLink')}${btn('reset-pair',s.id,'恢复推荐对照','textBtn')}</div>
        ${compareFrames(s,true)}
      </section>`;
    }
    if(view==='story')return s?reader(s,n):directory(id);
    if(view==='shots'||view==='script')return s?shot(s,n):directory();
    return home()
  }

  // 本地按时间表翻静帧，不读写审阅表，也不合成视频。
  function rehearsal(s, startAt) {
    if (!s || !ready(s) || document.querySelector('.ccPace[open]')) return;
    const modal=document.createElement('dialog');
    modal.className='ccPace'+(silent?' silentPace':'');
    modal.setAttribute('aria-label',silent?'无字静帧试读':'分镜试读 · '+s.title);
    const test=s.pauseTest, duration=s.seconds*s.fps;
    let alternate=false, total=duration;
    const begin=t=>t.start*s.fps + (alternate && t.number>test.panel ? test.delta : 0);
    const timecode=f=>tc(Math.floor(f/s.fps))+(silent?'·'+pad(f%s.fps):'');
    const first=s.shots.find(t=>t.number===startAt)||s.shots[0];
    let at=first.start*s.fps, index=-1, running=false, origin=0, loop=0, captions=lettering;
    let startWhenReady=true;
    const events=new AbortController();
    const one=key=>modal.querySelector('.'+key);
    modal.innerHTML=`<div class="pacePane">
      <header>
        ${silent?'':`<b>${esc(s.title)}</b>`}
        <small>${silent?'静帧计时预演 · 无声 · 24 fps':'静帧试读　·　无声'}</small>
        ${silent?'<button class="paceClean" aria-label="仅看画面，再点画面或按空格恢复控件">仅画面</button>':''}
        <button class="paceExit" aria-label="关闭试读">关闭 ×</button>
      </header>
      <div class="paceView">
        ${s.shots.map(t=>`<img hidden src="${src(frame(t.id))}" alt="${silent?'第 '+t.number+' 格':esc(t.action)}" data-id="${t.id}">`).join('')}
      </div>
      <div class="paceWords" aria-live="polite"></div>
      ${test?`<div class="paceTest">第 ${test.panel} 格停顿
        <button type="button" aria-pressed="true" data-variant="a">A　${test.base} 帧</button>
        <button type="button" aria-pressed="false" data-variant="b">B　${test.alternate} 帧</button></div>`:''}
      <div class="paceTime">
        <span class="paceCounter"></span>
        <input aria-label="分镜时间线" class="paceProgress" type="range" min="0" max="${total}" step="1">
        <span class="paceEnd">${timecode(total)}</span>
      </div>
      <div class="paceButtons">
        <button class="paceBefore" aria-label="上一格">←</button>
        <button class="paceToggle" autofocus disabled>载入</button>
        <button class="paceNext" aria-label="下一格">→</button>
        <button class="paceText" ${silent?'hidden':''}></button>
        ${silent?'<button class="paceRestart">从头</button><button class="paceGrid">整页</button>':''}
        <a class="paceLink"></a>
      </div>
    </div>`;
    document.body.append(modal);
    const images=[...modal.querySelectorAll('img')];
    const play=one('paceToggle'), slider=one('paceProgress'), words=one('paceWords');
    function paint() {
      const time=Math.min(at,total-1)/s.fps;
      const n=s.shots.findIndex((t,i)=>!s.shots[i+1] || begin(s.shots[i+1])>Math.min(at,total-1));
      const t=s.shots[n];
      if(index!==n) {
        if(index>=0) images[index].hidden=true;
        images[n].hidden=false;
        index=n;
        one('paceLink').textContent=pad(t.number)+' 分镜 ↗';
        one('paceLink').href=route('shots/'+s.id+'/'+t.number);
        one('paceBefore').disabled=n===0;
        one('paceNext').disabled=n===images.length-1;
      }
      const k=Math.floor((time-t.start)/t.sec*t.dialogue.length);
      const text=captions && t.dialogue.length ? lines({dialogue:[t.dialogue[k]]},true) : '';
      if(text!==words.dataset.html) {
        words.innerHTML=text;
        words.dataset.html=text;
      }
      slider.value=String(at);
      slider.setAttribute('aria-valuetext','第'+t.number+'格　'+tc(Math.floor(at/s.fps)));
      one('paceCounter').textContent=timecode(at);
      if(!play.disabled) play.textContent=running?'暂停':at===total?'重播':'播放';
    }
    function pause() {
      startWhenReady=false;
      running=false;
      cancelAnimationFrame(loop);
      paint();
    }
    function step() {
      if(!running || !modal.open) return;
      const tick=Math.max(0,Math.min(total,Math.floor((performance.now()-origin)*s.fps/1000)));
      if(tick!==at) {
        at=tick;
        if(at===total) return pause();
        paint();
      }
      loop=requestAnimationFrame(step);
    }
    function toggle() {
      if(play.disabled) return;
      if(running) return pause();
      if(at===total) at=0;
      origin=performance.now()-at*1000/s.fps;
      running=true;
      paint();
      step();
    }
    function seek(n) {
      if(s.shots[n]) at=begin(s.shots[n]);
      pause();
    }
    function letteringControl() {
      one('paceText').textContent=captions?'隐藏台词':'显示台词';
      one('paceText').setAttribute('aria-pressed',String(captions));
      paint();
    }
    function restart() {
      pause();
      at=0;
      if(play.disabled) {startWhenReady=true;paint()}
      else toggle();
    }
    if(silent) {
      const clean=()=>modal.classList.toggle('onlyImage');
      one('paceClean').onclick=clean;
      one('paceView').onclick=()=>{if(modal.classList.contains('onlyImage')) clean()};
      one('paceRestart').onclick=restart;
      one('paceGrid').onclick=()=>{
        modal.close();
        location.hash=route('clean/'+s.id+'/'+s.shots[index].page);
      };
    }
    for(const button of modal.querySelectorAll('[data-variant]')){
      button.onclick=()=>{
        alternate=button.dataset.variant==='b';
        total=duration+(alternate?test.delta:0);
        slider.max=String(total);
        one('paceEnd').textContent=timecode(total);
        for(const opt of modal.querySelectorAll('[data-variant]')) opt.setAttribute('aria-pressed',String(opt===button));
        restart();
      };
    }
    play.onclick=toggle;
    one('paceExit').onclick=()=>modal.close();
    one('paceLink').onclick=()=>modal.close();
    one('paceBefore').onclick=()=>seek(index-1);
    one('paceNext').onclick=()=>seek(index+1);
    one('paceText').onclick=()=>{captions=!captions; letteringControl()};
    slider.oninput=()=>{at=Number(slider.value); pause()};
    modal.onclick=e=>{if(e.target===modal) modal.close()};
    modal.onkeydown=e=>{
      e.stopPropagation();
      if(e.key===' ' && modal.classList.contains('onlyImage')) {
        e.preventDefault();
        modal.classList.remove('onlyImage');
        play.focus();
        return;
      }
      if(e.target===slider || e.altKey || e.ctrlKey || e.metaKey) return;
      if(e.key==='ArrowLeft' || e.key==='ArrowRight') {
        e.preventDefault();
        seek(index+(e.key==='ArrowLeft'?-1:1));
      }
    };
    window.addEventListener('hashchange',()=>modal.close(),{signal:events.signal});
    document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()},{signal:events.signal});
    modal.onclose=()=>{
      running=false;
      cancelAnimationFrame(loop);
      events.abort();
      modal.remove();
    };
    letteringControl();
    modal.showModal();
    Promise.all(images.map(img=>img.decode())).then(()=>{
      if(!modal.open) return;
      play.disabled=false;
      paint();
      if(startWhenReady && !document.hidden) toggle();
    }).catch(()=>{
      if(!modal.open) return;
      play.textContent='缺图';
      words.textContent='有原图无法载入，请检查本地批次目录。';
    });
  }

  function act(cmd,val) {
    if(cmd==='shared-time') {
      liveTime?.(val);
      return true;
    }
    if(cmd==='pace') {
      const [id,first]=val.split('|');
      rehearsal(episodes.get(id),Number(first));
      return true;
    }
    if(cmd==='fit'){
      fitted=!fitted;
      const control=document.getElementById('fit');
      document.querySelector('.reading').classList.toggle('fit',fitted);
      control.textContent=fitted?'放大排版':'整页适配';
      control.setAttribute('aria-pressed',String(fitted));
      window.scrollTo(0,0);
      return true
    }
    if(cmd!=='lettering')return false;
    lettering=!lettering;
    const control=document.getElementById('letters');
    document.querySelector('.ccPage').classList.toggle('silent',!lettering);
    control.textContent=lettering?'隐藏台词':'显示台词';
    control.setAttribute('aria-pressed',String(lettering));
    return true;
  }
  return {key, matches, nav, section, scopes, readPin, pointEditor, profile, performances, title, render, act, relations, externalLinks, usage};
}
