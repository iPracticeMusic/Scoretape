/* ScoreTape: MusicXML signature metadata and display helpers. */
window.ScoreTapeSignatures=(function createSignatures(){
  const children=(e,n)=>Array.from(e?.children||[]).filter(x=>x.localName===n), child=(e,n)=>children(e,n)[0], val=(e,n)=>child(e,n)?.textContent?.trim()||'';
  function meterFromString(s){
    s=String(s||'').trim();
    if(/^(c|common)$/i.test(s))return {symbol:'common',pairs:[['4','4']]};
    if(/^(cut|alla breve)$/i.test(s))return {symbol:'cut',pairs:[['2','2']]};
    if(/^(free|senza misura|senza-misura|unmeasured)$/i.test(s))return {symbol:'free',pairs:[]};
    let pairs=[], re=/(\d+(?:\s*\+\s*\d+)*)\s*\/\s*(\d+)/g, m;while((m=re.exec(s)))pairs.push([m[1].replace(/\s/g,''),m[2]]);
    return pairs.length?{symbol:'',pairs}:{symbol:s?'text':'',pairs:[],label:s};
  }
  function timeFromXML(e){
    if(child(e,'senza-misura'))return {symbol:'free',pairs:[]};
    const b=children(e,'beats'),d=children(e,'beat-type');const pairs=b.map((x,i)=>[x.textContent.trim(),d[i]?.textContent.trim()||'']).filter(x=>x[1]);
    const symbol=e.getAttribute('symbol')||'';
    return {symbol:['common','cut','single-number'].includes(symbol)?symbol:'',pairs};
  }
  function keyFromXML(e){
    const f=val(e,'fifths');
    if(f!==''&&Number.isInteger(Number(f)))return {fifths:Number(f)};
    const steps=children(e,'key-step'), alters=children(e,'key-alter'), acc=children(e,'key-accidental'), octaves=children(e,'key-octave');
    return {custom:steps.map((s,i)=>({step:s.textContent.trim(),alter:Number(alters[i]?.textContent||0),acc:acc[i]?.textContent.trim()||'',octave:Number(octaves.find(x=>Number(x.getAttribute('number'))===i+1)?.textContent)||null}))};
  }
  const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  function attach(data,xml){
    const doc=new DOMParser().parseFromString(xml,'application/xml');
    const root=doc.documentElement;
    const xmlParts=children(root,'part');
    const initial={fifths:Number.isInteger(Number(data.fifths))?Number(data.fifths):0};
    data.signatures=data.parts.map((part,pi)=>{
      const p=xmlParts.find(x=>x.getAttribute('id')===part.id)||xmlParts[pi], measures=children(p,'measure'), staves=Math.max(1,part.clefs?.length||1);
      let active=Array.from({length:staves},()=>({key:initial,time:null}));
      const source=measures.map((m,idx)=>{
        // The renderer displays measure-start attributes, not changes within a measure.
        const a=children(m,'attributes')[0];
        for(const tag of ['key','time'])for(const e of children(a,tag)){
          const field=tag==='key'?'key':'time',v=tag==='key'?keyFromXML(e):timeFromXML(e);
          const num=Number(e.getAttribute('number')||0);
          active=active.map((old,k)=>!num||num===k+1?{...old,[field]:v}:old);
        }
        return {n:m.getAttribute('number'),sig:active.map(x=>({...x}))};
      });
      const byNumber=new Map();for(const x of source){if(byNumber.has(x.n))byNumber.set(x.n,null);else byNumber.set(x.n,x.sig);}
      const aligned=source.length===data.measures.length&&source.every((x,j)=>String(x.n)===String(data.measures[j].n));
      return data.measures.map((m,j)=>{const sig=aligned?source[j]?.sig:byNumber.get(String(m.n));return Array.from({length:staves},(_,k)=>({key:sig?.[k]?.key||initial,time:sig?.[k]?.time||meterFromString(m.meter)}));});
    });
    return data;
  }
  function at(data,i,k,m){return data.signatures?.[i]?.[m]?.[k-1]||{key:{fifths:Number(data.fifths)||0},time:meterFromString(data.measures[m]?.meter)};}
  const sharpSteps=['F','C','G','D','A','E','B'],flatSteps=['B','E','A','D','G','C','F'];
  function marks(key,clef='G'){
    const f=key?.fifths||0, bass=clef==='F';
    const diatonic=(step,octave)=>octave*7+'CDEFGAB'.indexOf(step);
    const staffBottom=bass?diatonic('G',2):diatonic('E',4);
    const positions=(steps,octaves)=>steps.map((step,i)=>40-5*(diatonic(step,octaves[i])-staffBottom));
    const sharp=positions(sharpSteps,bass?[3,3,3,3,3,3,2]:[5,5,5,5,4,5,4]);
    const flat=positions(flatSteps,bass?[2,3,2,3,2,3,3]:[4,5,4,5,4,5,4]);
    if(Array.isArray(key?.custom))return key.custom.map(n=>{
      const names='CDEFGAB', di=names.indexOf(n.step), base=bass?18:30;
      const alter=n.alter, kind=({[-2]:'double-flat',[-1]:'flat',0:'natural',1:'sharp',2:'double-sharp'})[alter]||'other';
      let y=Number.isInteger(n.octave)&&di>=0?40-(n.octave*7+di-base)*5:null;
      if(y===null){const i=(alter<0?flatSteps:sharpSteps).indexOf(n.step);y=i>=0?(alter<0?flat:sharp)[i]:20;}
      return {step:n.step,kind,y,label:n.acc||String(alter),alter};
    });
    if(!Number.isInteger(f)||Math.abs(f)>7)return [{kind:'other',y:20,label:'Key '+f,step:'?'}];
    return Array.from({length:Math.abs(f)},(_,i)=>({step:(f>0?sharpSteps:flatSteps)[i],kind:f>0?'sharp':'flat',y:(f>0?sharp:flat)[i],octave:(f>0?(bass?[3,3,3,3,3,3,2]:[5,5,5,5,4,5,4]):(bass?[2,3,2,3,2,3,3]:[4,5,4,5,4,5,4]))[i],alter:f>0?1:-1}));
  }
  function changeMarks(oldKey,newKey,clef){
    const old=marks(oldKey,clef), next=marks(newKey,clef);
    return old.filter(x=>x.kind!=='other'&&x.alter!==0&&!next.some(y=>y.step===x.step&&y.alter===x.alter)).map(x=>({...x,kind:'natural',alter:0})).concat(next);
  }
  function keyWidth(ms){return ms.reduce((n,m)=>n+(m.kind==='other'?Math.max(34,String(m.label).length*8):m.kind.startsWith('double')?32:m.kind==='flat'?16:20),0);}
  function timeCells(t){
    if(t?.symbol==='common')return [{top:'C',bottom:'',width:26,symbol:true}];
    if(t?.symbol==='cut')return [{top:'¢',bottom:'',width:26,symbol:true,cut:true}];
    if(t?.symbol==='free')return [{top:'Free time',bottom:'',width:76,text:true}];
    if(t?.symbol==='text')return [{top:t.label,bottom:'',width:Math.max(30,String(t.label).length*8),text:true}];
    let cells=[];for(const [a,b] of t?.pairs||[]){if(cells.length)cells.push({top:'+',bottom:'',width:15,symbol:true});cells.push({top:a,bottom:t.symbol==='single-number'?'':b,width:Math.max(26,Math.max(a.length,b.length)*13+7),symbol:t.symbol==='single-number'});}return cells;
  }
  function timeWidth(t){return timeCells(t).reduce((n,x)=>n+x.width,0);}
  function plan(data,i,k,mi,group,clef){
    const sig=at(data,i,k,mi),prev=mi>0?at(data,i,k,mi-1):null;
    const changed=prev&&!equal(sig.key,prev.key), timeChanged=prev&&!equal(sig.time,prev.time);
    const ks=mi===group?[]:changed?changeMarks(prev.key,sig.key,clef):[];
    const ts=mi===group||!prev||timeChanged?sig.time:null;
    return {ks,ts,width:keyWidth(ks)+timeWidth(ts)};
  }
  function glyphParts(m){if(m.kind==='double-flat')return ['flat','flat'];if(m.kind==='double-sharp')return ['×'];if(m.kind==='other')return [m.label];return [m.kind];}
  return {attach,at,marks,changeMarks,keyWidth,timeCells,timeWidth,meterFromString,plan,glyphParts,equal};
})();
