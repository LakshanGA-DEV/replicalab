/* ================= data ================= */
var PAPERS=[
  {claim:94.2, mean:93.9, sd:0.55, label:"A"},
  {claim:87.5, mean:83.4, sd:1.15, label:"B"},
  {claim:91.0, mean:79.6, sd:2.30, label:"C"}
];
var FEATURES=[
 ["Reads the paper","Drop in a PDF, a DOI or an arXiv link. ReplicaLab reads the full text — methods, tables, footnotes, the appendix nobody opens.","INPUT — PDF / DOI / arXiv\nOUTPUT — structured claims"],
 ["Results-table extraction","Every claimed number is lifted from its table cell and pinned to the exact quote and page it came from. No orphan numbers.","PROVENANCE — quote + page\nPER VALUE, ALWAYS"],
 ["Leakage & data checks","Train/test contamination, target leakage, preprocessing fit on the full dataset — the quiet inflators get checked before any run starts.","CHECKS — splits · leakage\npreprocessing order"],
 ["Code-vs-paper diff","The repository is read against the text: learning rates, splits, seeds, silent defaults. Where code and paper disagree, it's flagged in red.","DIFF — paper § vs repo\nline by line"],
 ["Docker-isolated runs","Each seed executes in its own container with pinned dependencies. One run can never contaminate the next — or your machine.","ISOLATION — 1 seed\n1 container"],
 ["Metrics calculated itself","ReplicaLab computes accuracy, F1, AUC from raw predictions. It never copies the number the training script printed about itself.","TRUST — recomputed\nnever transcribed"],
 ["Pre-locked verdict rules","What counts as “reproduced” is fixed before run one. The tolerance cannot widen after the results come in.","RULES — locked first\nmoved never"],
 ["Independent auditor","A separate auditor calculates everything a second time from the stored files and can object to the stamp.","SEPARATION — runner ≠\nauditor"],
 ["HTML / PDF report","The whole replication exports as a citable report: claims, sources, spreads, diffs, checks and the signed verdict.","EXPORT — HTML · PDF\nready to cite"]
];

/* rows */
var rowsEl=document.getElementById('rows');
FEATURES.forEach(function(f,i){
  var d=document.createElement('div'); d.className='row'+(i===0?' open':'');
  d.innerHTML='<button class="row-head" aria-expanded="'+(i===0)+'"><span class="no">'+String(i+1).padStart(2,'0')+'</span><span class="t">'+f[0]+'</span><span class="plus">+</span></button>'+
    '<div class="row-body"><div class="row-inner"><span></span><p>'+f[1]+'</p><div class="note">'+f[2].replace(/\n/g,'<br>').replace(/^([A-Z]+)/,'<b>$1</b>')+'</div></div></div>';
  rowsEl.appendChild(d);
});
function syncRows(){document.querySelectorAll('.row').forEach(function(r){
  var b=r.querySelector('.row-body');
  b.style.maxHeight=r.classList.contains('open')?b.scrollHeight+'px':'0px';
  r.querySelector('.row-head').setAttribute('aria-expanded',r.classList.contains('open'));
});}
rowsEl.addEventListener('click',function(e){
  var h=e.target.closest('.row-head'); if(!h)return;
  var row=h.parentElement, was=row.classList.contains('open');
  document.querySelectorAll('.row').forEach(function(r){r.classList.remove('open')});
  if(!was)row.classList.add('open');
  syncRows();
});

/* marquee */
var words='<span>Reproduced</span><span class="r">✕</span><span class="o">Partially reproduced</span><span class="b">✕</span><span>Not reproduced</span><span class="r">✕</span><span>Blocked</span><span class="b">✕</span><span class="o">Inconclusive</span><span class="b">✕</span>';
document.getElementById('mq').innerHTML=words+words;

/* ================= seeded runs (real computed) ================= */
function mulberry(seed){return function(){seed|=0;seed=seed+0x6D2B79F5|0;var t=Math.imul(seed^seed>>>15,1|seed);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}}
function computeRuns(p){
  var rnd=mulberry(1234+p.claim*10), runs=[];
  for(var i=0;i<12;i++){
    var u=Math.max(rnd(),1e-9), v=rnd();
    var z=Math.sqrt(-2*Math.log(u))*Math.cos(2*Math.PI*v);
    runs.push(p.mean+z*p.sd);
  }
  var m=runs.reduce(function(a,b){return a+b},0)/runs.length;
  var sd=Math.sqrt(runs.reduce(function(a,b){return a+(b-m)*(b-m)},0)/(runs.length-1));
  return {runs:runs,mean:m,sd:sd,delta:m-p.claim};
}
function verdictFor(delta,tol){
  var a=Math.abs(delta);
  if(a<=tol)return{t:"Reproduced",c:"blue"};
  if(a<=Math.max(tol*4,4))return{t:"Partially reproduced",c:""};
  return{t:"Not reproduced",c:""};
}
var paper=PAPERS[0], result=computeRuns(paper), tolerance=1.0;
function fmt(n,d){return n.toFixed(d===undefined?1:d)}
function refreshReadout(){
  document.getElementById('rClaim').textContent=fmt(paper.claim)+'%';
  document.getElementById('rMean').textContent=fmt(result.mean)+'%';
  document.getElementById('rSpread').textContent='±'+fmt(result.sd,2);
  var d=document.getElementById('rDelta');
  d.textContent=(result.delta>=0?'+':'')+fmt(result.delta)+' pp';
  d.className=Math.abs(result.delta)<=tolerance?'blue':'red';
  document.getElementById('tAcc').textContent=fmt(result.mean)+'% ± '+fmt(result.sd,1);
  var v=verdictFor(result.delta,tolerance), st=document.getElementById('stamp');
  st.textContent=v.t; st.className='stamp'+(v.c?' '+v.c:'');
}

/* presets */
document.querySelectorAll('.presets button').forEach(function(b){
  b.addEventListener('click',function(){
    document.querySelectorAll('.presets button').forEach(function(x){x.classList.remove('on')});
    b.classList.add('on');
    paper=PAPERS[+b.dataset.paper]; result=computeRuns(paper);
    phaseStart=performance.now(); phase=0; syncModes(); refreshReadout();
  });
});

/* tolerance slider */
var tol=document.getElementById('tol');
tol.addEventListener('input',function(){
  tolerance=+tol.value;
  document.getElementById('tolOut').textContent='±'+fmt(tolerance)+' pp';
  refreshReadout();
});

/* ================= canvas ================= */
var cv=document.getElementById('cv'), ctx=cv.getContext('2d');
var W=0,H=0,DPR=1;
function resize(){
  DPR=Math.min(window.devicePixelRatio||1,2);
  cv.style.height=(window.innerWidth<640?440:540)+'px';
  var r=cv.getBoundingClientRect(); W=r.width; H=r.height;
  cv.width=W*DPR; cv.height=H*DPR; ctx.setTransform(DPR,0,0,DPR,0,0);
  syncRows();
}
window.addEventListener('resize',resize);

var INK='#121210',RED='#e10600',BLUE='#1d3fd6',HAIR='#d8d5cb',MUT='#6b6a63';
var PHASE_MS=[4200,4600,3600], phase=0, phaseStart=performance.now(), manualUntil=0;
var modeBtns=document.querySelectorAll('.modes button');
function syncModes(){modeBtns.forEach(function(b,i){b.classList.toggle('on',i===phase)})}
modeBtns.forEach(function(b){
  b.addEventListener('click',function(){
    phase=+b.dataset.mode; phaseStart=performance.now();
    manualUntil=performance.now()+9000; syncModes();
  });
});
var reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function mono(s,x,y,size,color,align,weight){
  ctx.font=(weight||500)+' '+size+'px "IBM Plex Mono",monospace';
  ctx.fillStyle=color; ctx.textAlign=align||'left'; ctx.textBaseline='middle';
  ctx.fillText(s,x,y);
}
function ease(t){return 1-Math.pow(1-t,3)}
function clamp01(t){return Math.max(0,Math.min(1,t))}

/* --- stage 1: table scan --- */
var TABLE=[["METHOD","ACC %","F1","AUC"],
 ["Baseline","89.4","0.882","0.951"],
 ["+ Augment.","91.7","0.904","0.963"],
 ["Ours","94.2","0.931","0.978"],
 ["Ablation","92.0","0.908","0.966"]];
function drawScan(t){
  var pad=Math.min(56,W*0.07), x0=pad, y0=54;
  var tw=Math.min(W-pad*2,640), th=Math.max(210,Math.min(H-150,300));
  var cx=x0+tw/2;
  mono('TABLE 3 — MAIN RESULTS',x0,30,11,MUT);
  mono('p. 7',x0+tw,30,11,MUT,'right');
  /* sheet */
  ctx.fillStyle='#fffefa'; ctx.strokeStyle=INK; ctx.lineWidth=1.5;
  ctx.fillRect(x0,y0,tw,th); ctx.strokeRect(x0,y0,tw,th);
  var cols=[0.34,0.22,0.22,0.22], rows=TABLE.length, rh=th/rows;
  var colX=[x0]; cols.forEach(function(c){colX.push(colX[colX.length-1]+c*tw)});
  /* scan progress: cell by cell, left→right top→bottom */
  var total=(rows-1)*4, scanned=Math.floor(ease(clamp01(t))*total);
  for(var r=0;r<rows;r++){
    if(r>0){ctx.strokeStyle=HAIR;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x0,y0+r*rh);ctx.lineTo(x0+tw,y0+r*rh);ctx.stroke();}
    for(var c=0;c<4;c++){
      var idx=(r-1)*4+c;
      var isClaim=(r===3&&c===1);
      if(r>0&&idx<scanned){ctx.fillStyle=isClaim?'rgba(225,6,0,.10)':'rgba(29,63,214,.06)';ctx.fillRect(colX[c],y0+r*rh,colX[c+1]-colX[c],rh);}
      if(r>0&&idx===scanned&&t<1){
        ctx.strokeStyle=RED;ctx.lineWidth=2.5;
        ctx.strokeRect(colX[c]+2,y0+r*rh+2,colX[c+1]-colX[c]-4,rh-4);
      }
      var val=(r===3&&c===1)?fmt(paper.claim):TABLE[r][c];
      var done=r===0||idx<scanned;
      ctx.font=(r===0?'500 10px':(isClaim?'900 ':'600 ')+(W<560?13.5:19)+'px ')+(r===0?'"IBM Plex Mono",monospace':'"Libre Franklin",sans-serif');
      if(r===0)ctx.font='500 10px "IBM Plex Mono",monospace';
      ctx.fillStyle=r===0?MUT:(isClaim&&done?RED:(done?INK:'#c4c1b6'));
      ctx.textAlign=c===0?'left':'center'; ctx.textBaseline='middle';
      ctx.fillText(val,c===0?colX[c]+10:(colX[c]+colX[c+1])/2,y0+r*rh+rh/2);
    }
  }
  for(var c2=1;c2<4;c2++){ctx.strokeStyle=HAIR;ctx.beginPath();ctx.moveTo(colX[c2],y0);ctx.lineTo(colX[c2],y0+th);ctx.stroke();}
  /* extraction callout */
  var a=clamp01((t-0.55)/0.3);
  if(a>0){
    ctx.globalAlpha=a;
    var bx=Math.min(x0+tw+18,W-190), by=y0+3*rh;
    if(W>820){
      ctx.strokeStyle=RED;ctx.lineWidth=1.5;ctx.setLineDash([4,4]);
      ctx.beginPath();ctx.moveTo(colX[2],by);ctx.lineTo(bx,by);ctx.stroke();ctx.setLineDash([]);
      mono('CLAIM EXTRACTED',bx,by-26,10,RED);
      ctx.font='900 34px "Libre Franklin",sans-serif';ctx.fillStyle=RED;ctx.textAlign='left';
      ctx.fillText(fmt(paper.claim)+'%',bx,by+4);
      mono('“achieves '+fmt(paper.claim)+'% accuracy”',bx,by+34,10.5,MUT);
      mono('— Table 3, p. 7',bx,by+52,10.5,MUT);
    }else{
      mono('CLAIM EXTRACTED → '+fmt(paper.claim)+'%',x0,y0+th+30,11,RED,'left',600);
      mono('“achieves '+fmt(paper.claim)+'% accuracy” — Table 3, p. 7',x0,y0+th+50,10.5,MUT);
    }
    ctx.globalAlpha=1;
  }
  mono('READING CELL BY CELL — '+Math.min(scanned,total)+'/'+total+' CELLS',x0,H-26,10.5,MUT);
}

/* --- stage 2: seed runs --- */
function drawRuns(t){
  var pad=W<560?46:64, x0=pad, x1=W-(W<560?24:64), y0=64, y1=H-84;
  var lo=Math.min(paper.claim,result.mean)-Math.max(4,result.sd*3.2);
  var hi=Math.max(paper.claim,result.mean)+Math.max(4,result.sd*3.2);
  function X(v){return x0+(v-lo)/(hi-lo)*(x1-x0)}
  mono('12 SEEDS · DOCKER-ISOLATED · METRICS RECOMPUTED',x0,32,11,MUT);
  /* tolerance band around claim */
  ctx.fillStyle='rgba(29,63,214,.08)';
  ctx.fillRect(X(paper.claim-tolerance),y0,X(paper.claim+tolerance)-X(paper.claim-tolerance),y1-y0);
  mono('PRE-LOCKED ±'+fmt(tolerance)+' pp',X(paper.claim),y0-14,10,BLUE,'center');
  /* axis */
  ctx.strokeStyle=INK;ctx.lineWidth=1.5;
  ctx.beginPath();ctx.moveTo(x0,y1);ctx.lineTo(x1,y1);ctx.stroke();
  for(var v=Math.ceil(lo/2)*2;v<=hi;v+=2){
    ctx.strokeStyle=HAIR;ctx.lineWidth=1;
    ctx.beginPath();ctx.moveTo(X(v),y0);ctx.lineTo(X(v),y1);ctx.stroke();
    mono(v+'%',X(v),y1+20,10,MUT,'center');
  }
  /* claimed line */
  ctx.strokeStyle=RED;ctx.lineWidth=2.5;ctx.setLineDash([7,5]);
  ctx.beginPath();ctx.moveTo(X(paper.claim),y0);ctx.lineTo(X(paper.claim),y1);ctx.stroke();ctx.setLineDash([]);
  mono('CLAIMED '+fmt(paper.claim)+'%',X(paper.claim),y1+40,11,RED,'center',600);
  /* runs appear + converge toward their value */
  var shown=Math.floor(ease(clamp01(t*1.15))*12);
  result.runs.forEach(function(run,i){
    if(i>=shown)return;
    var local=clamp01(t*1.15*12-i), e=ease(local);
    var startX=X(paper.claim), endX=X(run);
    var x=startX+(endX-startX)*e;
    var y=y0+((y1-y0)*(i+0.5)/12);
    ctx.strokeStyle='rgba(18,18,16,.18)';ctx.lineWidth=1;
    ctx.beginPath();ctx.moveTo(x0,y);ctx.lineTo(x1,y);ctx.stroke();
    mono('seed '+(i+1),x0-8,y,9.5,MUT,'right');
    ctx.beginPath();ctx.arc(x,y,6.5,0,Math.PI*2);
    ctx.fillStyle=Math.abs(run-paper.claim)<=tolerance?BLUE:RED;ctx.fill();
    ctx.strokeStyle='#fffefa';ctx.lineWidth=2;ctx.stroke();
  });
  /* mean line */
  if(t>0.55){
    var a=clamp01((t-0.55)/0.3);ctx.globalAlpha=a;
    ctx.strokeStyle=BLUE;ctx.lineWidth=3;
    ctx.beginPath();ctx.moveTo(X(result.mean),y0);ctx.lineTo(X(result.mean),y1);ctx.stroke();
    mono('MEAN '+fmt(result.mean)+'%',X(result.mean),y0-14,11,BLUE,'center',600);
    ctx.globalAlpha=1;
  }
}

/* --- stage 3: verdict --- */
function drawVerdict(t){
  var cx=W/2, cy=H/2-14;
  var v=verdictFor(result.delta,tolerance);
  var col=v.c?BLUE:RED;
  mono('VERDICT — RULE LOCKED BEFORE RUN 1',cx,44,11,MUT,'center');
  /* claimed vs reproduced bars */
  var bw=Math.min(W*0.62,520), bx=cx-bw/2, base=cy+92, scale=(H*0.42)/100;
  var e=ease(clamp01(t*1.6));
  [[paper.claim,RED,'CLAIMED',bx+bw*0.14],[result.mean,BLUE,'REPRODUCED',bx+bw*0.60]].forEach(function(bar){
    var h=bar[0]*scale*e, w=bw*0.26;
    ctx.fillStyle=bar[1];ctx.fillRect(bar[3],base-h,w,h);
    ctx.font='900 '+Math.min(40,W*0.07)+'px "Libre Franklin",sans-serif';
    ctx.fillStyle=INK;ctx.textAlign='center';
    ctx.fillText(fmt(bar[0])+'%',bar[3]+w/2,base-h-26);
    mono(bar[2],bar[3]+w/2,base+22,10.5,MUT,'center',600);
  });
  ctx.strokeStyle=INK;ctx.lineWidth=1.5;
  ctx.beginPath();ctx.moveTo(bx-16,base);ctx.lineTo(bx+bw+16,base);ctx.stroke();
  mono('Δ '+(result.delta>=0?'+':'')+fmt(result.delta)+' pp · spread ±'+fmt(result.sd,2)+' · 12 seeds',cx,base+48,11,MUT,'center');
  /* stamp slams in */
  var st=clamp01((t-0.45)/0.18);
  if(st>0){
    var s=1+(1-ease(st))*1.6;
    ctx.save();ctx.translate(cx,cy-58);ctx.rotate(-0.14);ctx.scale(s,s);
    ctx.globalAlpha=Math.min(1,st*2);
    ctx.font='900 '+Math.min(44,W*0.075)+'px "Libre Franklin",sans-serif';
    var label=v.t.toUpperCase(), twd=ctx.measureText(label).width;
    ctx.fillStyle='rgba(246,245,240,.88)';ctx.fillRect(-twd/2-22,-34,twd+44,68);
    ctx.strokeStyle=col;ctx.lineWidth=3.5;
    ctx.strokeRect(-twd/2-22,-34,twd+44,68);
    ctx.lineWidth=1.2;ctx.strokeRect(-twd/2-16,-28,twd+32,56);
    ctx.fillStyle=col;ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.fillText(label,0,2);
    ctx.restore();ctx.globalAlpha=1;
  }
}

function frame(now){
  var t=(now-phaseStart)/PHASE_MS[phase];
  if(t>=1&&now>manualUntil){
    phase=(phase+1)%3; phaseStart=now; t=0; syncModes();
  }
  ctx.clearRect(0,0,W,H);
  /* faint graph paper */
  ctx.strokeStyle='rgba(216,213,203,.5)';ctx.lineWidth=1;
  for(var gx=0;gx<W;gx+=44){ctx.beginPath();ctx.moveTo(gx,0);ctx.lineTo(gx,H);ctx.stroke();}
  for(var gy=0;gy<H;gy+=44){ctx.beginPath();ctx.moveTo(0,gy);ctx.lineTo(W,gy);ctx.stroke();}
  var tt=reduced?1:clamp01(t);
  if(phase===0)drawScan(tt); else if(phase===1)drawRuns(tt); else drawVerdict(tt);
  if(!reduced)requestAnimationFrame(frame);
}

/* reveal */
var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target)}})},{threshold:0.12});
document.querySelectorAll('.reveal').forEach(function(el){io.observe(el)});

resize(); refreshReadout(); syncRows();
requestAnimationFrame(frame);
window.addEventListener('load',function(){resize();syncRows();if(reduced)requestAnimationFrame(frame)});
