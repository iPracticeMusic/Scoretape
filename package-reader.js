'use strict';
const MAX=60*1024*1024;
async function unzip(blob){if(blob.size>MAX)throw Error('Cassette is larger than 60 MB.');let b=await blob.arrayBuffer(),d=new DataView(b),u=new Uint8Array(b),decoder=new TextDecoder();let end=-1;for(let i=b.byteLength-22;i>=Math.max(0,b.byteLength-65557);i--)if(d.getUint32(i,true)===0x06054b50){end=i;break}if(end<0)throw Error('Not a valid ScoreTape ZIP package.');let count=d.getUint16(end+10,true),p=d.getUint32(end+16,true),entries=new Map(),total=0;if(count>100)throw Error('Too many entries.');for(let i=0;i<count;i++){if(d.getUint32(p,true)!==0x02014b50)throw Error('Invalid ZIP directory.');let method=d.getUint16(p+10,true),flags=d.getUint16(p+8,true),size=d.getUint32(p+20,true),rawSize=d.getUint32(p+24,true),nl=d.getUint16(p+28,true),xl=d.getUint16(p+30,true),cl=d.getUint16(p+32,true),off=d.getUint32(p+42,true),name=decoder.decode(u.slice(p+46,p+46+nl));p+=46+nl+xl+cl;total+=rawSize;if(total>MAX||flags&1)throw Error('Unsupported ZIP size or encryption.');if(d.getUint32(off,true)!==0x04034b50)throw Error('Invalid ZIP entry.');let start=off+30+d.getUint16(off+26,true)+d.getUint16(off+28,true);if(start+size>b.byteLength)throw Error('Truncated ZIP.');let bytes=u.slice(start,start+size);if(method===8){if(!window.DecompressionStream)throw Error('This device cannot open compressed cassettes. Use the Mobile cassette.');bytes=new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer())}else if(method!==0)throw Error('Unsupported ZIP compression.');if(bytes.length!==rawSize)throw Error('ZIP entry size mismatch.');entries.set(name,bytes)}return entries}
async function parse(blob){let entries=await unzip(blob),get=n=>{if(!entries.has(n))throw Error('Missing '+n);return entries.get(n)},read=n=>JSON.parse(new TextDecoder().decode(get(n))),m=read('manifest.json');if(m.format!=='scoretape'||m.version!==1)throw Error('Unsupported ScoreTape format/version: '+String(m.format)+' / '+String(m.version));let data=read(m.timeline);if(!Array.isArray(data.parts)||!data.parts.length||data.parts.length>12||!Array.isArray(data.measures)||!data.measures.length||!Number.isFinite(data.duration)||data.duration<=0||data.duration>1800)throw Error('Invalid timeline.');let tracks=data.parts.map(p=>{let t=m.tracks.find(t=>t.id===p.id);if(!t)throw Error('Missing audio track '+p.id);return t}),audio=tracks.map(t=>get(t.audio).buffer);let xmlText='',cover,pdfPack=null;
if (m.visual?.format === 'pdf-note-map-v1') {
  const map = read(m.visual.map);
  if (map.version !== 1 || !Array.isArray(map.pages) || !map.pages.length ||
      !Array.isArray(map.systems) || !map.systems.length || !map.notes) {
    throw Error('Invalid PDF note map.');
  }
  if (tracks.some(t => Number(t.offsetSeconds || 0) !== 0)) {
    throw Error('PDF playback currently requires zero-offset audio.');
  }
  const pageImages = map.pages.map(page => {
    if (!page?.image || !(page.width > 0) || !(page.height > 0)) {
      throw Error('Missing page image or size.');
    }
    return get(page.image);
  });
  pdfPack = {data, map, audio, pageImages, imageBytes: pageImages[0]};
}
else if(m.visual)throw Error('Unsupported visual score format: '+String(m.visual.format||'unknown'));
const xmlPath=[m.score,...entries.keys()].find(n=>typeof n==='string'&&/\.(?:musicxml|xml)$/i.test(n)&&entries.has(n));
try{if(!xmlPath)throw Error('Missing MusicXML score');xmlText=new TextDecoder().decode(get(xmlPath));if(data.fifths===undefined){let xml=new DOMParser().parseFromString(xmlText,'application/xml');data.fifths=Number(xml.querySelector('key > fifths')?.textContent||0)}ScoreTapeSignatures.attach(data,xmlText);cover=ScoreTapeCover.extract(data,xmlText);}catch(e){if(!pdfPack)throw e;cover={signatureVersion:2,composer:data.composer||'',notes:[]};}
return {data,tracks,audio,cover,pdfPack}}
