'use strict';
(() => {
  const $ = (s, root = document) => root.querySelector(s);
  const all = (s, root = document) => Array.from(root.querySelectorAll(s));
  const esc = s => String(s ?? '').replace(/[<>&"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  } [c]));
  const textList = list => '<ul>' + list.map(t => '<li>' + esc(t) + '</li>').join('') + '</ul>';
  const pad = n => String(n).padStart(2, '0');
  const tc = n => pad(Math.floor(n / 60)) + ':' + pad(n % 60);
  const dateFmt = t => new Date(t).toLocaleString('zh-CN', {
    hour12: false
  });
  const statusNames = ['待审', '保留', '退回', '归档'];
  let comics, types;
  const legacyTypes = {
    cast: '人物',
    story: '故事',
    shot: '分镜',
    image: '原图'
  };
  const page = $('#page'),
    modal = $('#modal'),
    review = $('#review');
  const sets = window.STUDIO;
  if (!sets.length) {
    page.textContent = '还没有可供审阅的批次。';
    return
  }
  let data, base, batch, storeKey, entries, history = [],
    selected = new Set(),
    compare = {},
    filter = {},
    focusID = '',
    toastTimer, saved = true;
  // 存储受限时切换批次，尚未导出的意见继续留在这个标签页的内存中。
  const unsaved = new Map();
  const keyOf = (type, id) => type + '/' + id;
  const entry = (type, id) => entries.get(keyOf(type, id));
  const im = id => data.images.find(i => i.item === id);
  const reference = id => im(id) || data.library?.assets[id];
  const alternatives = id => data.images.filter(i => (i.target || i.item) === id);
  const frame = id => im(data.project.display?.[id] || id);
  const byId = (group, id) => data[group].find(i => i.id === id);
  const src = i => base + i.file;
  const route = (path = '') => '#/' + batch + '/' + path;
  const anchor = (path, label, cls = '') => `<a class="${cls}" href="${route(path)}">${label}</a>`;
  const btn = (act, val, label, cls = '') => `<button type="button" class="${cls}" data-do="${act}" data-val="${esc(val)}">${label}</button>`;
  const badge = (v) => `<span class="badge state${v}">${statusNames[v]}</span>`;
  const version = v => 'v' + pad(v);
  const notices = () => saved ? '本浏览器自动保存 · 可导出备份' : '存储受限 · 离开前请导出';

  function notify(s) {
    const f = $('#flash');
    f.textContent = s;
    f.classList.add('on');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => f.classList.remove('on'), 3200);
  }

  function loadSet(d) {
    data = d;
    document.body.classList.toggle('comicMode', !!d.book);
    document.body.classList.toggle('silentDesk', !!d.book?.casting);
    statusNames[1] = d.book ? '批准' : '保留';
    statusNames[2] = d.book ? '拒绝' : '退回';
    types = d.book ? {
      cast:'角色', story:'单集', page:'漫画页', shot:'画格', image:'原图',
      world:'宇宙', fact:'设定', pitch:'故事', place:'场景', prop:'道具'
    } : legacyTypes;
    batch = d.batch;
    base = (document.documentElement.dataset.root || '') + 'batches/' + batch + '/';
    entries = new Map();
    const add = (type, id, title, obj, path, scope, caption, preview) => {
      const key = keyOf(type, id),
        uid = [key, version(obj.version), obj.revision].join('@');
      entries.set(key, {
        key,
        uid,
        type,
        id,
        title,
        obj,
        path,
        scope,
        caption,
        preview
      });
    };
    for (const p of d.cast) add('cast', p.id, p.name, p, 'cast/' + p.id, p.id, p.logline, p.ref);
    for (const s of d.stories) {
      add('story', s.id, s.title, s, 'story/' + s.id, s.id, s.pitch, s.cover);
      for (const t of s.shots) add('shot', t.id, t.id + ' · ' + t.scale, t, 'shots/' + s.id + '/' + t.number, s.id, t.action, t.id);
    }
    for (const i of d.images) {
      const scope = i.item.split('-')[0];
      add('image', i.item, i.item + ' · ' + i.title, i, 'image/' + i.item, scope, i.observed, i.item);
    }
    comics = d.book ? window.makeComicDesk({
      data, base, add, entry, last, state, esc, pad, tc, textList, byId, btn, anchor, route, src, heading, crumb,
      reviewBtn, picture, frame, alternatives, im, reference, imageCaption, sourcePanel, castPage, compareFrames, shelf, proof,
      show: () => render(false), keys: () => parts()
    }) : null;
    storeKey = 'chaosheng.desk.v1.' + batch + '.' + d.brief + (comics ? '.' + comics.key : '');
    history = unsaved.get(storeKey) || [];
    readLog();
    selected.clear();
    filter = {};
    compare = {};
  }

  function last(e) {
    for (let n = history.length - 1; n >= 0; n--)
      if (history[n].uid === e.uid) return history[n];
    return {
      status: 0,
      note: ''
    };
  }

  function state(e) {
    return last(e).status
  }

  function reviewBtn(e, label = '') {
    const n = last(e);
    return `<button class="reviewBtn state${n.status}" data-do="review" data-val="${e.key}" aria-label="审阅${esc(e.title)}，${statusNames[n.status]}"><i></i>${label?label+' · ':''}${statusNames[n.status]}${n.note||n.pin?' <b>✎</b>':''}</button>`;
  }

  function picture(i, cls = '', eager = false) {
    if (!i) return '';
    if (i.sourceBatch) return `<a href="${src(i)}" target="_blank" rel="noopener" class="picture ${cls}" title="${esc(i.sourceBatch+' / '+i.sourceItem)}"><img src="${src(i)}" alt="${esc(i.title)}" width="${i.width}" height="${i.height}"></a>`;
    return `<button class="picture ${cls}" data-do="zoom" data-val="${i.item}" title="放大 · ${esc(i.title)}"><img src="${src(i)}" width="${i.width}" height="${i.height}" alt="${esc(i.item+' '+i.title)}" loading="${eager?'eager':'lazy'}" decoding="async"><span class="expand">⤢</span></button>`
  }

  function heading(n, title, tail = '') {
    return `<div class="sectionTitle"><h2>${n?`<small>${n}</small>`:''}${esc(title)}</h2><span class="rule"></span>${tail}</div>`;
  }
  const crumb = (label, extra = '') => `<div class="crumb">${anchor('home','总览')}<b>／</b>${extra}${esc(label)}</div>`;

  function batches() {
    if (sets.length===1) return `<span class="mono">批次 ${batch}</span>`;
    const groups = new Map();
    for (const s of sets) {
      const id=s.project.comic?.universe||null;
      if(!groups.has(id))groups.set(id,[]);
      groups.get(id).push(s);
    }
    const html=[...groups].map(([id,volumes])=>{
      const group=id?volumes[0].book.universe.name+' · '+id:'静帧预演';
      const rows=volumes.map(s=>{
        const c=s.project.comic;
        const sameName=volumes.filter(v=>v.project.name===s.project.name);
        let label=s.project.name;
        if(c && sameName.length>1) {
          label=s.book.universe.branchName;
          if(sameName.some(v=>v!==s && v.book.universe.branchName===label)) {
            label=s.project.edition?.split(' · ').at(-1)||label;
          }
        }
        const scope=c?[s.book.universe.branchName,c.style,c.production].join(' / '):s.project.medium;
        return `<option value="${s.batch}" title="${esc(scope)}" ${s===data?'selected':''}>${s.batch} · ${esc(label)}</option>`;
      });
      return `<optgroup label="${esc(group)}">${rows.join('')}</optgroup>`;
    }).join('');
    return `<select aria-label="切换宇宙与批次" id="batch">${html}</select>`;
  }

  function chrome(view) {
    const n = [...entries.values()].filter(e => state(e) > 0).length;
    const nav = comics?.nav || [
      ['home', '总览'],
      ['cast', '角色'],
      ['story', '故事'],
      ['shots', '逐镜'],
      ['shelf', '审阅单']
    ];
    $('#top').innerHTML = `<div class="rail"><a class="brand" href="${route('home')}"><span class="mark">${comics?esc(Array.from(data.book.universe.name)[0]||'漫'):'映'}</span><span class="brandTitle">${esc(data.project.name)}</span></a>
 <nav>${nav.map(([v,label])=>anchor(v,label,(comics?.section(view)||view)===v?'active':'')).join('')}</nav>
 <div class="progress">${batches()}
 ${anchor('shelf',`<span class="meter"><i style="width:${Math.round(n/Math.max(1,entries.size)*100)}%"></i></span>${n} / ${entries.size} 已审`,'count')}</div></div>`;
    $('#foot').innerHTML = `<span>${esc(data.project.medium)}　·　${notices()}</span><div>${anchor('proof','制作记录')}　${btn('export','','导出审阅单','textBtn')}　${btn('import','','导入','textBtn')}</div>`;
  }

  function personCard(p) {
    const e = entry('cast', p.id),
      allpics = data.images.filter(i => i.item.startsWith(p.id + '-'));
    return `<article class="personCard" style="--accent:${p.accent}">
 ${picture(im(p.ref),'portrait',true)}
 <div class="pCopy"><div class="spread"><span class="folio">${p.id}　/　${allpics.length} 张</span>${reviewBtn(e)}</div>
 <h2>${anchor(e.path,esc(p.name))}<span>${esc(p.role)} · ${p.age} 岁</span></h2>
 <p>${esc(p.logline)}</p>${anchor(e.path,allpics.length?'人物小传与图像对照　↗':'人物小传　↗','more')}</div></article>`
  }

  function storyCard(s) {
    const e = entry('story', s.id),
      i = frame(s.cover) || data.images.find(x => x.item.startsWith(s.id + '-'));
    return `<article class="storyCard" style="--accent:${s.accent}"><div class="still">${picture(i,'wide',true)}${i?`${anchor('shots/'+s.id+'/'+Number(i.target.split('-').at(-1)),i.target+' ↗','frameNo')}`:''}</div>
 <div class="spread filmMeta"><span><b>${s.id}</b>　${esc(s.genre)}</span><span>${s.shots.length} 镜 · ${tc(s.seconds)}</span></div>
 <h2>${anchor(e.path,esc(s.title))}</h2>
 <p>${esc(s.pitch)}</p><div class="lens">${esc(s.difference)}</div>
 <div class="spread"><div class="actions">${anchor(e.path,'读故事','lineLink')}${anchor('shots/'+s.id+'/1','逐镜看 →','lineLink')}</div>${reviewBtn(e)}</div></article>`;
  }

  function home() {
    return `<section class="folioHead"><div><span class="folio">创作审阅室　/　${esc(data.project.edition)}</span><h1>${esc(data.project.intro)}</h1></div>
 <div class="edition"><span>${data.cast.length} 位角色　/　${data.stories.length} 个故事</span><span>${data.stories.reduce((n,s)=>n+s.shots.length,0)} 个镜头　/　${data.images.length} 张原图</span></div></section>
 <section class="pair">${data.cast.map(personCard).join('')}</section>
 ${heading('01','候选故事',anchor('story','并排比较 ↗','more'))}
 <section class="stories">${data.stories.map(storyCard).join('')}</section>
 <div class="reminder"><strong>分开选，随时改。</strong> 人物、故事、单镜和原图各自记票。点图放大，点“待审”留下决定与意见。${anchor('shelf','查看审阅单 →','more')}</div>`
  }

  function tabbar(kind, arr, id) {
    return `<div class="switches">${arr.map(o=>anchor(kind+'/'+o.id,esc(o.name||o.title),o.id===id?'chosen':'')).join('')}</div>`
  }

  function linkedCredit(i) {
    return `<a class="rawLink" target="_blank" rel="noopener" href="${src(i)}">${esc(i.sourceBatch+' / '+i.sourceItem)} ↗</a>`;
  }

  function imageCaption(i) {
    if (i.sourceBatch) return `<div class="figCap"><div class="spread">${linkedCredit(i)}<small>${data.library.kind==='working'?'工作参考 · 待审':'已挂接'}　${version(i.version)}</small></div>
      <h3>${esc(i.purpose||i.title)}</h3><p>${esc(i.observed)}</p><p class="issue">${esc(i.issue)}</p>
      <details class="ccFingerprint"><summary>版本来源与指纹</summary><p>${esc(i.uid)}</p><p>${esc(i.file)}</p></details>${comics?.usage(i)||''}</div>`;
    return `<div class="figCap"><div class="spread"><small class="mono">${i.item}　·　${version(i.version)}</small>${reviewBtn(entry('image',i.item),'原图')}</div><h3>${esc(i.title)}</h3><p>${esc(i.observed)}</p><p class="issue">${esc(i.issue)}</p></div>`
  }

  function castPage(id) {
    const ps = data.cast,
      p = byId('cast', id) || ps[0];
    if (!p) return '还没有角色。';
    const e = entry('cast', p.id),
      pics = data.images.filter(i => i.item.startsWith(p.id + '-')).sort((a, b) => a.item.localeCompare(b.item));
    if (p.casting) {
      const linked = Object.values(data.library?.assets || {}).filter(i=>i.sourceItem.startsWith(p.id+'-'));
      pics.unshift(...linked.sort((a,b)=>a.sourceItem.localeCompare(b.sourceItem)));
    }
    if (comics) {
      const rank = i=>i.item===p.ref ? -1 : Number(data.project.alternates?.includes(i.item) || false);
      pics.sort((a,b)=>rank(a)-rank(b));
    }
    const picks = compare[p.id] || (compare[p.id] = pics.slice(0, 2).map(i => i.item));
    const col = (i, n) => `<div class="compareItem"><div class="spread"><span class="folio">对照 ${n?'乙':'甲'}</span>
 <select aria-label="对照${n?'乙':'甲'}" data-compare="${p.id}" data-slot="${n}">${pics.map(j=>`<option value="${j.item}" ${j===i?'selected':''}>${esc(j.sourceItem||j.item)}　${esc(j.purpose||j.title)}</option>`).join('')}</select></div>${picture(i,'comparePic',true)}${imageCaption(i)}</div>`;
    return `<div class="spread">${crumb('角色手册')}${tabbar('cast',ps,p.id)}</div>
 <section class="bio" style="--accent:${p.accent}">${picture(reference(p.ref),'bioCover',true)}
 <div><span class="folio">${p.id}　/　${esc(p.role)}　/　${comics?esc(p.category):p.age+' 岁'}</span>
 <div class="spread"><h1>${esc(p.name)}</h1>${reviewBtn(e,comics?'角色':'人物')}</div>${p.quote?`<blockquote>“${esc(p.quote)}”</blockquote>`:''}
 <p>${esc(p.bio)}</p><dl class="facts">${[['所求',p.want],['盲点',p.blind],['代价',p.cost],['表演',p.performance]].map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl></div></section>
 ${comics?comics.profile(p):''}${p.casting?comics.performances(p):''}<section class="two notes"><div><h3>固定锚点</h3>${textList(p.anchors)}</div><div><h3>允许变化</h3>${textList(p.variables)}</div></section>
 ${pics.length ? `${heading('01','逐图对照','<small>临时参考　'+esc(p.ref)+'　·　换图不会改变审阅状态</small>')}
 <div class="two compare">${picks.map((v,n)=>col(reference(v),n)).join('')}</div>
 ${heading('02',p.casting?'造型与补姿':'全部造型',`<small>${pics.length} 张独立原图</small>`)}
 <div class="looks">${pics.map(i=>`<article>${picture(i,'lookPic')}<h3>${esc(i.purpose||i.title)}${comics&&data.project.alternates?.includes(i.item)?' <small class="ccLabel">备查</small>':''}</h3><div class="spread"><div>${btn('pick',i.item+'|0','放甲','textBtn')}　${btn('pick',i.item+'|1','放乙','textBtn')}</div>${i.sourceBatch?linkedCredit(i):reviewBtn(entry('image',i.item))}</div></article>`).join('')}</div>
 `:reference(p.ref)?.sourceBatch?'<p class="lead">定妆引用来自已挂接的原件，点击主图查看。</p>':'<p class="lead">暂无实图，角色小传仍可独立审阅。</p>'}
 ${comics&&!p.casting?comics.performances(p):''}${heading(pics.length?'03':'01','出演',anchor('home','回总览','more'))}<div class="links">${data.stories.filter(s=>s.cast.includes(p.id)).map(s=>anchor('story/'+s.id,esc(s.title)+' ↗','outline')).join('')}</div>`;
  }

  function storyMenu() {
    return `${crumb('故事对照')}<h1>${data.stories.length} 个选择，${data.stories.length} 种结局</h1><p class="lead">${esc(data.project.approach)}</p><section class="stories">${data.stories.map(storyCard).join('')}</section>
 ${heading('02','对照阅读')}<div class="matrix">${[['矛盾',s=>s.tag],['转折',s=>s.beats[2][1]],['结局',s=>s.beats.at(-1)[1]],['无声信息',s=>s.silent]].map(([lab,get])=>`<div style="--num:${data.stories.length}"><h3>${lab}</h3>${data.stories.map(s=>`<p><b>${s.id}</b>　${esc(get(s))}</p>`).join('')}</div>`).join('')}</div>`;
  }


  function compareFrames(s, open = false) {
    const pair = s.pair || (comics && s.shots.length > 1 ? {
      shots: [1,s.shots.length], note: '对照开头和结尾，也可以选取同一画格的两版。'
    } : null);
    if (!pair) return '';
    const wanted = pair.shots.map(n => s.id + '-' + pad(n));
    if (!wanted.every(id => frame(id))) return '';
    const pool = s.shots.flatMap(t => alternatives(t.id));
    const chosen = compare['pair/' + s.id] ||= wanted.map(id => frame(id).item);
    const suggested = chosen.every((id, n) => comics ? id===frame(wanted[n]).item : im(id)?.target === wanted[n]);
    const pane = (id, n) => {
      const pic = im(id), t = s.shots.find(t => t.id === pic.target);
      const opts = pool.map(i => `<option value="${i.item}" ${id===i.item?'selected':''}>${i.target} · ${version(i.version)}${comics?(i===frame(i.target)?' · 选用':' · 备查'):''}　${esc(i.title)}</option>`);
      return `<div class="compareItem"><div class="spread">
        <span class="folio">${n?'乙':'甲'}</span>
        <select aria-label="${comics?'画格':'镜头'}对照${n?'乙':'甲'}" data-story="${s.id}" data-frame-slot="${n}">${opts.join('')}</select>
      </div>${picture(pic,comics?'ccPanel':'wide')}
      <div class="spread under">${anchor('shots/'+s.id+'/'+t.number,t.id+'　'+tc(t.start)+' ↗','lineLink')}${reviewBtn(entry('image',id),'原图')}</div>
      <p>${esc(t.action)}</p>${comics?`<p class="ccMatch">连戏　${esc(t.match)}</p>`:''}<p class="issue">${esc(pic.issue)}</p></div>`;
    };
    return `<details class="framePair" ${open?'open':''}>
      <summary>${comics?'画格对照':'两镜对照'}　${chosen.map(id=>im(id).target+(comics?' '+version(im(id).version):'')).join(comics?' ⇄ ':'　⇄　')}</summary>
      <p>${suggested?esc(pair.note):comics?'选取本集任意两格或同格两版。更换对照图不改变排版与审阅状态。':'可任意选取两个镜头或同镜两版。原图与分镜分别审阅。'}</p>
      <div class="two">${chosen.map(pane).join('')}</div></details>`;
  }

  function storyPage(id) {
    const s = byId('stories', id);
    if (!s) return storyMenu();
    const e = entry('story', id),
      keys = s.shots.filter(t => im(t.id)),
      c = frame(s.cover) || frame(keys[0]?.id);
    return `<div class="spread">${crumb(s.id,anchor('story','故事对照')+'<b>／</b>')}${tabbar('story',data.stories,id)}</div>
 <article class="film" style="--accent:${s.accent}"><section class="filmHero">${c?`<div>${picture(c,'wide',true)}<div class="spread under"><span>${esc(c.target)}　·　${esc(c.title)}</span>${reviewBtn(entry('image',c.item),'原图')}</div></div>`:''}
 <div><span class="folio">${s.id}　/　${esc(s.genre)}　/　${tc(s.seconds)}</span><h1>${esc(s.title)}</h1><p class="lead">${esc(s.pitch)}</p><div class="actions">${anchor('shots/'+id+'/1','看 '+s.shots.length+' 镜 →','primary')}${reviewBtn(e,'故事')}</div></div></section>
 ${heading('01','故事全文',`<small>${esc(s.tag)}</small>`)}
 <section class="read"><div class="beats">${s.beats.map(([k,v],n)=>`<div><b>${esc(k)}</b><p>${esc(v)}</p>${s.blocks[n]?anchor('shots/'+id+'/'+s.blocks[n][1],pad(s.blocks[n][1])+' – '+pad(s.blocks[n][2])+'　↗','more'):''}</div>`).join('')}</div>
 <aside><h3>世界规则</h3>${textList(s.rules)}<h3>关键场景</h3>${textList(s.scenes)}<div class="links">${s.cast.map(cid=>anchor('cast/'+cid,esc(byId('cast',cid).name)+' ↗','outline')).join('')}</div></aside></section>
 <section class="two notes"><div><h3>最值得拍　${anchor('shots/'+id+'/'+Number(s.highlight.split('-').pop()),s.highlight+' ↗','more')}</h3><p>${esc(s.money)}</p></div><div><h3>关掉声音也看得懂</h3><p>${esc(s.silent)}</p></div></section>
 ${heading('02','关键帧',anchor('shots/'+id+'/1','查看完整分镜 →','more'))}
 ${keys.length?'':'<p class="lead">暂无关键帧，所有文字分镜可逐镜浏览。</p>'}${compareFrames(s)}<section class="boards">${keys.map(t=>`<div>${picture(frame(t.id),'wide')}<div class="spread under">${anchor('shots/'+id+'/'+t.number,t.id+'　'+esc(frame(t.id).title)+' ↗','lineLink')}${reviewBtn(entry('image',frame(t.id).item))}</div></div>`).join('')}</section>
 ${heading('03','连戏核对')}${textList(s.continuity)}
 <div class="actions">${anchor('shots/'+id+'/1','从第一镜开始 →','primary')}${anchor('story','换一个故事','outline')}</div></article>`
  }

  function shotPage(id, number) {
    const s = byId('stories', id) || data.stories[0];
    if (!s) return '还没有分镜。';
    const t = s.shots[Number(number) - 1] || s.shots[0],
      i = frame(t.id),
      n = t.number;
    const url = k => 'shots/' + s.id + '/' + k;
    const step = (j, lab) => s.shots[j - 1] ? anchor(url(j), lab, 'outline step') : `<span class="outline disabled">${lab}</span>`;
    const item = entry('shot', t.id);
    const controls = `<div class="actions">${step(n-1,'← 上镜')}${step(n+1,'下镜 →')}</div>`;
    const block = s.blocks.find(b => b[1] <= n && b[2] >= n);
    return `<div class="spread">${crumb('逐镜预演',anchor('story/'+s.id,esc(s.title))+'<b>／</b>')}${tabbar('shots',data.stories,s.id)}</div>
 <div class="spread shotHead"><div><span class="folio">${s.id}　/　${esc(block[0])}　·　${s.shots.length} 镜　·　${tc(s.seconds)}</span><h1>${esc(s.title)}</h1></div>
 <div class="actions">${anchor('script/'+s.id,'通读脚本','outline')}${controls}</div></div>
 <div class="track" aria-label="镜号索引">${s.shots.map(x=>`<a style="--sec:${x.sec}" href="${route(url(x.number))}" class="${x===t?'current ':''}${im(x.id)?'hasImage ':''}state${state(entry('shot',x.id))}" title="${esc(x.id+' '+x.scale+' '+x.sec+' 秒'+(im(x.id)?' · 有图':''))}">${pad(x.number)}<i></i></a>`).join('')}</div>
 <div class="spread smallHelp"><span>短线标出关键帧　·　← → 切镜</span><span>${tc(t.start)} – ${tc(t.start+t.sec)}　/　${tc(s.seconds)}</span></div>
 <section class="shotStage"><div>${i?picture(i,'wide',true)+`<div class="spread under"><span>${esc(i.title)}　${btn('source',i.item,'原图与输入 ↗','textBtn')}</span>${reviewBtn(entry('image',i.item),'原图 '+version(i.version))}</div><p class="issue">${esc(i.issue)}</p>`:`<div class="scriptOnly"><span class="folio">${t.id}　/　文字镜头</span><p>${esc(t.action)}</p><div>${esc(t.sound)}</div></div>
 <div class="bridges">${[s.shots.slice(0,n-1).reverse().find(x=>im(x.id)),s.shots.slice(n).find(x=>im(x.id))].map((v,j)=>v?anchor(url(v.number),`<img alt="${v.id}" src="${src(frame(v.id))}"><small>${j?'下一帧':'上一帧'}　${v.id}</small>`):'').join('')}</div>`}
 ${t.study && im(t.study.item)?`<div class="studyLink">${btn('zoom',t.study.item,'角色参考　'+t.study.item+' ↗','more')}<span>${esc(t.study.purpose)}</span></div>`:''}
 </div><div class="shotSheet"><div class="spread"><b class="shotNum">${t.id}</b>${reviewBtn(item,'此镜')}</div>
 <div class="mono">${t.sec} 秒　/　${t.sec*s.fps} 帧　/　${esc(t.scale)}　/　分镜 ${version(t.version)}</div>
 <dl class="facts">${[['机位',t.camera],['空间',t.where],['表演',t.action],['声音',t.sound],['光线',t.light],['衔接',t.cut],['连戏',t.match]].map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl></div></section>
 <div class="spread bottomStep">${btn('jumpBlock',s.id+'|'+block[1]+'|'+block[2],'选这一段　'+pad(block[1])+'–'+pad(block[2]),'outline')}${controls}</div>
 ${alternatives(t.id).length>1?`${heading('','同镜不同版','<small>当前展示 '+version(i.version)+' · 各版分开审阅</small>')}<section class="two variants">${alternatives(t.id).map(j=>`<div>${picture(j,'wide')}${imageCaption(j)}</div>`).join('')}</section>`:''}
 ${heading('','关键帧索引',anchor('script/'+s.id,'跨镜选择 →','more'))}
 <div class="thumbs">${s.shots.filter(v=>im(v.id)).map(v=>anchor(url(v.number),`<img src="${src(frame(v.id))}" alt="${v.id}"><small>${v.id}　${tc(v.start)}</small>`,v===t?'current':'')).join('')}</div>
 <details><summary>轴线、服装与道具</summary>${textList(s.continuity)}</details>`;
  }

  function scriptPage(id) {
    const s = byId('stories', id) || data.stories[0];
    if (!s) return '';
    return `<div class="spread">${crumb('完整脚本',anchor('story/'+s.id,esc(s.title))+'<b>／</b>')}${tabbar('script',data.stories,s.id)}</div>
 <div class="spread"><h1>${esc(s.title)}</h1><div class="actions">${btn('print','','打印脚本','outline')}${anchor('shots/'+s.id+'/1','逐镜预演','primary')}</div></div>
 <p class="lead">${s.shots.length} 镜　·　${tc(s.seconds)}　·　${s.fps} 帧/秒　·　${s.fps*s.seconds} 帧</p>
 <div class="links">${s.blocks.map(([lab,a,b])=>btn('block',s.id+'|'+a+'|'+b,pad(a)+'–'+pad(b)+'　'+esc(lab),'outline')).join('')}</div>
 <div class="pickbar"><div>选中 <b id="nSel">${selected.size}</b> 镜　<small>只处理勾选的分镜，不改变原图、故事或人物。</small></div><div class="actions">${btn('none','','清空','textBtn')}${btn('bundle','','一起审阅','primary')}</div></div>
 <div class="scripts">${s.shots.map(t=>`<article id="row-${t.id}"><div><label><input type="checkbox" data-choice="shot/${t.id}" ${selected.has('shot/'+t.id)?'checked':''}> ${t.id}</label>
 <div class="mono">${tc(t.start)} · ${t.sec}s</div>${reviewBtn(entry('shot',t.id))}</div>
 <div>${picture(frame(t.id),'wide')}${anchor('shots/'+s.id+'/'+t.number,esc(t.scale)+'　逐镜 ↗','more')}</div>
 <div><h3>${esc(t.action)}</h3><p>${esc(t.where)}　·　${esc(t.camera)}</p><p>${esc(t.sound)}</p></div>
 <div><p>${esc(t.light)}</p><p>${esc(t.cut)}</p><p class="issue">${esc(t.match)}</p></div></article>`).join('')}</div>
 ${heading('','连戏核对')}${textList(s.continuity)}`;
  }

  function shelf() {
    const values = [...entries.values()];
    const labels = {kind:'类别',scope:'所属角色或故事',record:'当前版本的审阅记录'};
    const opts = (name, list) => `<select id="filter-${name}" data-filter="${name}" aria-label="${labels[name]}">${list.map(([k,v])=>`<option value="${k}" ${k===filter[name]?'selected':''}>${esc(v)}</option>`).join('')}</select>`;
    const records = comics ? opts('record', [
      ['', '不限记录'], ['any', '已留记录'], ['note', '有文字意见'], ['pin', '有画面定位'], ['canon', '已指定正式']
    ]) : '';
    const group = values.filter(e => {
      if (filter.kind && filter.kind !== e.type || filter.scope && filter.scope !== e.scope) return false;
      const rec = last(e);
      switch (filter.record) {
        case 'any': return !!rec.uid;
        case 'note': return !!rec.note.trim();
        case 'pin': return !!rec.pin;
        case 'canon': return rec.status === 1 && rec.canonical === true;
        default: return true;
      }
    });
    const list = group.filter(e => filter.status == null || filter.status === state(e));
    const rows = list.map(e => {
      const p = ['shot', 'story', 'page'].includes(e.type) ? frame(e.preview) : reference(e.preview),
        rec = last(e);
      return `<article><span class="sheetID">${types[e.type]}<br>${version(e.obj.version)}</span>${p?picture(p,'tiny'):'<span class="mono">'+esc(e.id)+'</span>'}
  <div>${anchor(e.path,esc(e.title)+' ↗','lineLink')}<p>${esc(e.caption)}</p>${rec.note||rec.pin?`<p class="comment">✎　${esc(rec.note)}${rec.pin?'　·　已定位':''}</p>`:''}</div>${reviewBtn(e)}</article>`;
    }).join('');
    const old = history.filter(r => !values.some(e => e.uid === r.uid));
    return `${crumb('审阅单')}<div class="spread"><h1>审阅单</h1><div class="actions">${btn('import','','导入记录','outline')}${btn('export','','导出全部记录 ↓','primary')}</div></div>
 <p class="lead">${notices()}。此页只显示本批次。归档保留原件与历史，可随时重新标记。</p>
 <div class="filterbar"><div class="filters">${['全部',...statusNames].map((v,k)=>btn('status',k-1,v+' '+(k?group.filter(e=>state(e)===k-1).length:group.length),((filter.status??-1)===k-1?'chosen':'')+' filter')).join('')}</div>
 <div class="actions">${records}${opts('kind',[['','全部类别'],...Object.entries(types)])}${opts('scope',[['','全部归属'],...data.cast.map(p=>[p.id,p.name]),...data.stories.map(s=>[s.id,s.title]),...(comics?.scopes||[])])}</div></div>
 <div class="shelf">${rows||'<p class="empty">这个筛选条件下没有项目。</p>'}</div>
 ${old.length?`<details><summary>旧版本审阅记录（${old.length}）</summary>${old.map(r=>`<p>${esc(r.title)} · ${esc(r.uid.slice(0,22))} · ${badge(r.status)}　${esc(r.note)}</p>`).join('')}</details>`:''}`;
  }

  function proof() {
    const d = data,
      rows = d.images.slice().sort((a, b) => a.no - b.no);
    const ids = new Set(rows.map(i => i.target)),
      actors = [...ids].filter(k => d.cast.some(c => k.startsWith(c.id + '-'))).length,
      frames = d.stories.reduce((n, s) => n + s.shots.filter(t => ids.has(t.id)).length, 0);
    return `${crumb('制作记录')}<h1>制作记录</h1><p class="lead">${d.requests} / ${d.limit} 次请求　·　${d.images.length} 张原图　·　${d.pending.filter(x=>x.status==='failed').length} 次失败　·　${d.pending.filter(x=>x.status==='unknown').length} 次待核实</p>
 <p class="mono">${actors} ${d.book?.casting?'张另画补姿　/　'+Object.keys(d.library?.assets||{}).length+' 张挂接参考':'个角色图号'}　/　${frames} 个有图镜号　/　${rows.length-ids.size} 张追加版本</p>
 <section class="two notes"><div><h3>本轮约定</h3><p>${esc(d.project.approach)}</p><p>${esc(d.project.palette)}</p></div><div><h3>输入与工具</h3><p>生图由本次 Codex 会话调用内置工具。脚本负责记账和验收，不会自行发图。未返回的模型与 seed 保留为 unknown。</p><div class="links"><a class="more" href="${base}brief.md" target="_blank" rel="noopener">原始委托 ↗</a><a class="more" href="${base}run.json" target="_blank" rel="noopener">请求账本 ↗</a></div></div></section>
 ${heading('','原图清单','<small>按调用顺序排列 · 点图查输入</small>')}
 <div class="boards ledger">${rows.map(i=>`<article>${picture(i,'wide')}<div class="spread under"><span>${pad(i.no)}　${i.item}　·　${i.width} × ${i.height}</span>${btn('source',i.item,'输入 ↗','textBtn')}</div></article>`).join('')}</div>
 ${d.pending.map(x=>`<p>${esc(x.item+' · '+x.status+' · '+(x.reason||'待核对回执'))}</p>`).join('')}`;
  }

  function related(e) {
    const o = e.obj,
      links = [];
    const add = (type, id) => {
      const x = entry(type, id);
      if (x && x !== e && !links.includes(x)) links.push(x)
    };
    if (e.type === 'cast') {
      data.images.filter(i => i.item.startsWith(e.id + '-')).forEach(i => add('image', i.item));
      data.stories.filter(s => s.cast.includes(e.id)).forEach(s => add('story', s.id))
    }
    if (e.type === 'story') {
      o.cast.forEach(id => add('cast', id));
      o.shots.forEach(t => add('shot', t.id))
    }
    if (e.type === 'shot') {
      add('story', o.story);
      alternatives(o.id).forEach(j => add('image', j.item));
      if (o.study) add('image', o.study.item);
    }
    if (e.type === 'image') {
      add('shot', o.target || e.id);
      add('cast', e.scope);
      o.refs.forEach(r => add('image', data.images.find(i => i.file === r)?.item));
    }
    if (comics) comics.relations(e, add);
    return links;
  }

  function sourcePanel(i, open) {
    const links = related(entry('image', i.item));
    const previous = comics?.externalLinks(i) || '';
    return `<details ${open?'open':''} class="source"><summary>输入、引用与校验</summary>${previous}<div class="links">${links.map(e=>e.type==='image'?btn('zoom',e.id,'参考 '+e.id,'outline'):anchor(e.path,types[e.type]+' '+e.id+' ↗','outline')).join('')}</div>
 <p>第 ${i.no} 次调用　·　${version(i.version)} 的第 ${i.attempt} 次尝试<br>${esc(i.tool)}<br>模型　${esc(i.model)}　 /　seed　${esc(i.seed)}<br>调用　${esc(i.called_at)}<br>返回　${esc(i.returned_at)}<br>${i.format} · ${i.mode} · ${i.bytes.toLocaleString()} 字节<br>${esc(src(i))}</p>
 <small class="mono">SHA-256</small><pre>${esc(i.sha256)}</pre><small>实际提示词</small><pre>${esc(i.prompt)}</pre>
 <a class="more" href="${base}inputs/${i.item}.txt" target="_blank" rel="noopener">打开提示词文件 ↗</a></details>`;
  }

  function zoom(id, open = false) {
    const i = im(id);
    if (!i) return;
    focusID = id;
    const group = data.images.filter(v => v.item.split('-')[0] === i.item.split('-')[0]).sort((a, b) => a.item.localeCompare(b.item));
    const k = group.indexOf(i);
    modal.innerHTML = `<section class="lightbox"><div class="lightLeft">
 <div class="spread"><div class="actions">${btn('photoStep',-1,'←','darkBtn')}<b>${k+1} / ${group.length}</b>${btn('photoStep',1,'→','darkBtn')}</div><span>${i.item}　·　${i.width} × ${i.height}</span>${btn('size','','原尺寸','darkBtn')}</div>
 <div class="canvas" data-do="size"><img alt="${esc(i.title)}" src="${src(i)}"></div></div>
 <aside class="lightText"><div class="spread"><a href="${src(i)}" target="_blank" rel="noopener" class="more">单独打开原图 ↗</a>${btn('close','','关闭 ×','outline')}</div>
 ${imageCaption(i)}${sourcePanel(i,open)}${comics?.usage(i)||''}</aside></section>`;
    modal.dataset.group = group.map(v => v.item).join(',');
    if (!modal.open) modal.showModal();
    modal.scrollTop = 0;
    if (open) $('.source', modal).scrollIntoView({
      block: 'nearest'
    });
  }

  function snapshot(e) {
    return {
      uid: e.uid,
      title: e.title,
      type: e.type,
      item: e.id,
      version: e.obj.version,
      revision: e.obj.revision,
      content: e.obj,
      links: related(e).map(x => ({
        uid: x.uid,
        title: x.title,
        path: x.type === 'image' ? src(x.obj) : route(x.path)
      }))
    };
  }

  function openReview(keys) {
    readLog();
    const items = keys.map(k => entries.get(k)).filter(Boolean);
    if (!items.length) return notify('先勾选要审的分镜');
    const single = items.length === 1,
      e = items[0],
      cur = single ? last(e) : {
        status: null,
        note: ''
      };
    const initial = items.map(x => JSON.stringify(last(x)));
    const locationEditor=single?comics?.pointEditor(e,cur.pin):null;
    const events = single ? history.filter(v => v.uid === e.uid).slice().reverse() : [];
    review.innerHTML = `<form id="reviewForm"><div class="spread"><span class="folio">${single?types[e.type]+'　/　'+e.id+'　/　'+version(e.obj.version):'跨镜审阅'}</span>${btn('dismiss','','关闭 ×','textBtn')}</div>
 <div class="reviewLayout">${locationEditor?.markup||''}<div class="reviewFields">
 <h2>${single?esc(e.title):'选中的 '+items.length+' 镜'}</h2>
 <p class="subdued">${single?esc(e.caption):items.map(t=>esc(t.id)).join('、')}</p>
 <fieldset>${statusNames.map((st,n)=>`<label class="state${n}"><input type="radio" name="decision" required value="${n}" ${cur.status===n?'checked':''}><span>${st}</span></label>`).join('')}</fieldset>
 ${comics && single && ['image','fact'].includes(e.type) ? `<label class="canonCheck" hidden><input type="checkbox" id="canon" ${cur.canonical?'checked':''}> 同时指定为正式${e.type==='fact'?'设定':'资产'}。只记录本版本，关联项不变。</label>` : ''}
 <label class="noteLabel" for="note">${comics&&e.type==='shot'?'画格修改要求或审阅意见':'审阅意见'}</label>
 <textarea name="note" id="note" rows="4" maxlength="4000" placeholder="想留下哪一点，或希望怎么改？">${esc(cur.note)}</textarea>
 <p class="subdued">${single?'这次选择只作用于当前'+types[e.type]+'版本。':'每镜单独记一条。意见留空时保留每镜最近的文字。'}历史可追溯。</p>
 <label class="archiveCheck" hidden><input type="checkbox" id="confirmArchive"> 确认手动归档所选版本，保留原件与引用，关联项状态不变。</label>
 <div class="spread"><span class="subdued" id="reviewHint">${notices()}</span><button class="primary" id="saveReview" type="submit">保存决定</button></div>
 ${events.length?`<details><summary>历史记录 · ${events.length}</summary>${events.map(r=>`<p>${badge(r.status)}${r.canonical?' · 正式':''}　${esc(dateFmt(r.at))}${r.pin?'　·　X '+esc(r.pin.x)+'　Y '+esc(r.pin.y):''}<br>${esc(r.note)}</p>`).join('')}</details>`:''}
 ${single?`<details><summary>版本与引用</summary><pre>${esc(e.uid)}</pre><p>${related(e).map(x=>types[x.type]+' '+esc(x.id)).join('　·　')||'无外部引用'}</p></details>`:''}</div></div></form>`;
    const form = $('#reviewForm'),
      check = $('#confirmArchive');
    locationEditor?.connect(form);
    const mode = () => {
      const archive = form.elements.decision.value === '3';
      const canon = $('#canon', form);
      if (canon) canon.parentElement.hidden = form.elements.decision.value !== '1';
      check.parentElement.hidden = !archive;
      check.required = archive;
      $('#saveReview').textContent = archive ? '确认归档' : '保存决定';
    };
    form.addEventListener('change', mode);
    mode();
    form.onsubmit = ev => {
      ev.preventDefault();
      const choice = Number(form.elements.decision.value),
        note = form.elements.note.value.trim();
      if (!statusNames[choice] || (choice === 3 && !check.checked)) return;
      updateLog(canWrite => {
        if (!review.open || !form.isConnected) return;
        const changed = items.filter((x,n) => initial[n] !== JSON.stringify(last(x)));
        if (changed.length) {
          const other = changed.slice(0, 3).map(x => {
            const row = last(x);
            return x.id + ' · ' + statusNames[row.status] + (row.canonical ? '（指定正式）' : '') +
              '　' + (row.note.slice(0,160) || '未留文字') + (row.note.length>160 ? '…' : '');
          }).join('\n');
          if (!confirm('其他标签页已更新 ' + changed.length + ' 项。\n' + other +
            '\n仍要追加本次决定吗？取消会保留当前输入，原有记录不会删除。')) return;
        }
        const at = new Date().toISOString(),
          itemsSaved = items.map(x => ({
            uid: x.uid,
            title: x.title,
            at,
            status: choice,
            note: !single && !note ? last(x).note : note,
            manualArchive: choice === 3,
            ...(locationEditor?.value ? {pin:locationEditor.value} : {}),
            ...((choice === 1 && $('#canon', form)?.checked) ? {canonical:true} : {})
          }));
        save([...history, ...itemsSaved], canWrite);
        review.close();
        selected.clear();
        refresh();
        notify(saved ? ('已保存 ' + items.length + ' 项 · ' + statusNames[choice]) : '存储受限，请立即导出审阅单');
      });
    };
    review.showModal();
    review.scrollTop=0;
  }

  function merged(existing, next) {
    const unique = new Map([...existing, ...next].map(x => [JSON.stringify(x), x]));
    return Array.from(unique.values()).sort((a,b) => Date.parse(a.at) - Date.parse(b.at));
  }

  function readLog() {
    try {
      const rows = JSON.parse(localStorage.getItem(storeKey) || '[]');
      if (!Array.isArray(rows)) throw Error('存储内容无法识别');
      saved = !unsaved.has(storeKey);
      history = saved ? rows : merged(rows, unsaved.get(storeKey));
      return true;
    } catch (e) {
      saved = false;
      return false;
    }
  }

  // 先取同一批次的最新记录，再一次性追加。无 Web Locks 时保留即时复读。
  async function updateLog(write) {
    const key = storeKey;
    let started = false;
    const update = () => {
      started = true;
      if (key === storeKey) write(readLog());
    };
    try {
      if (navigator.locks?.request) return await navigator.locks.request(key, update);
    } catch (e) {
      if (started) throw e;
    }
    update();
  }

  function save(rows, canWrite) {
    history = rows;
    saved = false;
    if (canWrite) {
      try {
        localStorage.setItem(storeKey, JSON.stringify(history));
        saved = true;
      } catch (e) { /* 仍可手动导出 */ }
    }
    if (saved) unsaved.delete(storeKey);
    else unsaved.set(storeKey, rows);
  }

  function exportLog() {
    readLog();
    const latest = [...entries.values()].filter(e => history.some(r => r.uid === e.uid));
    const out = {
      format: 'chaosheng.review.1',
      batch,
      brief: data.brief,
      ...(comics ? {context:data.project.comic} : {}),
      when: new Date().toISOString(),
      events: history,
      versions: latest.map(snapshot)
    };
    const a = document.createElement('a');
    const url = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], {
      type: 'application/json;charset=utf-8'
    }));
    a.href = url;
    a.download = 'review-' + batch + '-' + Date.now() + '.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }
  async function restore(file) {
    if (!file) return;
    try {
      const src = JSON.parse(await file.text());
      if (src.format !== 'chaosheng.review.1' || src.batch !== batch || src.brief !== data.brief || !Array.isArray(src.events)) throw Error('批次或委托不匹配');
      if (comics && !comics.matches(src.context)) throw Error('宇宙、分支或制作配置不匹配');
      readLog();
      const existing = new Set(history.map(x => JSON.stringify(x)));
      const rows = src.events.map(x => {
        if (typeof x.uid !== 'string' || !Number.isInteger(x.status) || x.status < 0 || x.status > 3 || typeof x.note !== 'string' || typeof x.title !== 'string' ||
          typeof x.at !== 'string' || !Number.isFinite(Date.parse(x.at)) || (x.status === 3 && x.manualArchive !== true)) throw Error('审阅记录格式有误');
        if (x.canonical && (!comics || x.status!==1 || !/^(fact|image)\//.test(x.uid) || x.canonical!==true)) throw Error('正式版本需要单独批准');
        const pin='pin' in x && comics?.readPin(x.uid,x.pin);
        if ('pin' in x && !pin) throw Error('画面定位与版本不符');
        return {
          uid: x.uid,
          title: x.title,
          at: x.at,
          status: x.status,
          note: x.note,
          manualArchive: x.status === 3,
          ...(pin?{pin}:{}),
          ...(x.canonical? {canonical:true} : {})
        };
      }).filter(x => {
        const key = JSON.stringify(x);
        if (existing.has(key)) return false;
        existing.add(key);
        return true
      });
      if (!rows.length) return notify('没有新的记录');
      if (!confirm('合并 ' + rows.length + ' 条人工记录（含 ' + rows.filter(r => r.status === 3).length + ' 条归档）？同一版本以较新的时间为准。')) return;
      await updateLog(canWrite => {
        save(merged(history, rows), canWrite);
        refresh();
        notify(saved ? '已合并审阅记录' : '已合并到本页，存储受限，请立即导出');
      });
    } catch (e) {
      notify('未导入 · ' + e.message)
    }
  }

  function parts() {
    return location.hash.slice(2).split('/')
  }

  function render(jump = true) {
    const [which, view = 'home', id, num] = parts();
    const d = sets.find(x => x.batch === which) || sets.at(-1);
    if (data !== d) loadSet(d);
    if (view !== 'image' && modal.open) modal.close();
    if (review.open) review.close();
    const v = view === 'script' ? 'shots' : view === 'proof' ? 'shelf' : view;
    chrome(v);
    document.title = data.project.name + ' · ' + (comics ? comics.title(view,id) : ({
      cast: '人物对照',
      story: '故事',
      shots: '逐镜预演',
      shelf: '审阅单',
      image: '原图'
    } [v] || '审片室'));
    if (view !== 'script' || [...selected].some(k => entries.get(k)?.scope !== id)) selected.clear();
    page.innerHTML = comics ? comics.render(view,id,num) : view === 'cast' ? castPage(id) : view === 'story' ? storyPage(id) : view === 'shots' ? shotPage(id, num) : view === 'script' ? scriptPage(id) :
      view === 'shelf' ? shelf() : view === 'proof' ? proof() : home();
    page.dataset.view = parts().slice(1).join('/') || 'home';
    if (jump) {
      window.scrollTo(0, 0);
      $('.track .current')?.scrollIntoView({
        block: 'nearest',
        inline: 'center'
      })
    }
    if (view === 'image' && im(id)) zoom(id);
  }

  function refresh() {
    const img = modal.open ? focusID : null,
      open = $('.source', modal)?.open;
    const scroll = window.scrollY,
      pairOpen = $('.framePair')?.open;
    render(false);
    if (pairOpen && $('.framePair')) $('.framePair').open = true;
    window.scrollTo(0, scroll);
    if (img) zoom(img, open);
  }

  function chooseBlock(val) {
    const [id, a, b] = val.split('|');
    selected.clear();
    for (let j = Number(a); j <= Number(b); j++) selected.add('shot/' + id + '-' + pad(j));
    for (const el of all('[data-choice]')) el.checked = selected.has(el.dataset.choice);
    if ($('#nSel')) $('#nSel').textContent = selected.size;
  }

  function photoStep(n) {
    const g = modal.dataset.group.split(','),
      idx = g.indexOf(focusID);
    zoom(g[(idx + n + g.length) % g.length]);
  }

  function action(cmd, val) {
    if (comics?.act(cmd,val)) return;
    switch (cmd) {
      case 'review':
        return openReview([val]);
      case 'dismiss':
        return review.close();
      case 'zoom':
        return zoom(val);
      case 'source':
        return zoom(val, true);
      case 'close':
        return modal.close();
      case 'photoStep':
        return photoStep(+val);
      case 'size': {
        const on = $('.canvas', modal).classList.toggle('full');
        $('.lightLeft button[data-do=size]', modal).textContent = on ? '适合窗口' : '原尺寸';
        break;
      }
      case 'reset-pair':
        delete compare['pair/' + val];
        return render(false);
      case 'pick': {
        const [id, k] = val.split('|');
        compare[(reference(id)?.sourceItem || id).split('-')[0]][+k] = id;
        render(false);
        $('.compare')?.scrollIntoView({
          block: 'start'
        });
        break;
      }
      case 'status':
        filter.status = val === '-1' ? null : +val;
        return render(false);
      case 'block':
        chooseBlock(val);
        return notify('已勾选 ' + selected.size + ' 镜');
      case 'jumpBlock':
        chooseBlock(val);
        return openReview([...selected]);
      case 'bundle':
        return openReview([...selected]);
      case 'none':
        selected.clear();
        all('[data-choice]').forEach(el => el.checked = false);
        $('#nSel').textContent = 0;
        break;
      case 'export':
        return exportLog();
      case 'import':
        return $('#restore').click();
      case 'print':
        return window.print();
    }
  }
  document.addEventListener('click', ev => {
    const el = ev.target.closest('[data-do]');
    if (el) {
      ev.preventDefault();
      action(el.dataset.do, el.dataset.val)
    }
    if (ev.target.closest('a[href^="#/"]') && modal.open) modal.close();
    if (ev.target === modal) modal.close();
  });
  document.addEventListener('input', ev => {
    if (ev.target.id === 'sharedSecond') comics?.act('shared-time', ev.target.value);
  });
  document.addEventListener('change', ev => {
    const el = ev.target;
    if (el.dataset.choice) {
      if (el.checked) selected.add(el.dataset.choice);
      else selected.delete(el.dataset.choice);
      $('#nSel').textContent = selected.size
    }
    if (el.dataset.filter) {
      filter[el.dataset.filter] = el.value;
      render(false);
      document.getElementById(el.id)?.focus({preventScroll:true});
    }
    if (el.dataset.duet) {
      const pair = [el.value, el.dataset.peer];
      if (el.dataset.duet === '1') pair.reverse();
      location.hash=route('duet/'+pair.join('/'));
    }
    if (el.dataset.frameSlot) {
      const s = byId('stories', el.dataset.story),
        box = el.closest('.framePair');
      compare['pair/' + s.id][+el.dataset.frameSlot] = el.value;
      box.outerHTML = compareFrames(s, true);
      $('.framePair [data-frame-slot="' + el.dataset.frameSlot + '"]')?.focus({preventScroll: true});
    }
    if (el.dataset.compare) {
      compare[el.dataset.compare][+el.dataset.slot] = el.value;
      render(false)
    }
    if (el.id === 'batch') location.hash = '#/' + el.value + '/home';
    if (el.id === 'restore') {
      restore(el.files[0]);
      el.value = ''
    }
  });
  document.addEventListener('keydown', ev => {
    if (review.open || document.querySelector('.ccPace[open]') || ev.target.closest('input,textarea,select') || ev.metaKey || ev.altKey || ev.ctrlKey) return;
    if (!['ArrowLeft', 'ArrowRight'].includes(ev.key)) return;
    const n = ev.key === 'ArrowLeft' ? -1 : 1;
    if (modal.open) {
      ev.preventDefault();
      return photoStep(n)
    }
    if (comics) {
      const target = page.querySelector('[data-step="'+n+'"]');
      if (target) { ev.preventDefault(); target.click() }
      return
    }
    if (parts()[1] === 'shots') {
      const arr = all('.shotHead .outline:not(.disabled)').filter(el => el.classList.contains('step'));
      const target = arr.find(el => el.textContent.includes(n < 0 ? '上镜' : '下镜'));
      if (target) {
        ev.preventDefault();
        target.click()
      }
    }
  });
  modal.addEventListener('close', () => {
    if (!modal.open && parts()[1] === 'image') location.hash = route('shelf')
  });
  window.addEventListener('storage', ev => {
    if (ev.key === storeKey && ev.newValue) {
      readLog();
      if (!review.open) refresh();
      else notify('另一窗口有更新，保存前请核对意见');
    }
  });
  window.addEventListener('hashchange', () => render());
  render();
})();
