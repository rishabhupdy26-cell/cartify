function initSpinWheel(){
'use strict';
var REWARDS=window._SW_REWARDS||[];
var canSpin=window._SW_CAN_SPIN;
var NEXT_SPIN=window._SW_NEXT_SPIN_AT;
var API_URL=window._SW_SPIN_API_URL;
var NUM=REWARDS.length;
if(!NUM)return;
var ARC=(2*Math.PI)/NUM;
var canvas=document.getElementById('spinCanvas');
if(!canvas)return;
var ctx=canvas.getContext('2d');
var SIZE=canvas.width;
var CX=SIZE/2;
var R=CX-22;
var currentAngle=0;
var isSpinning=false;
var spinBtn=document.getElementById('swSpinBtn');
if(!canSpin){canvas.classList.add('disabled');}
function getCSRF(){var v=null;document.cookie.split(';').forEach(function(c){c=c.trim();if(c.indexOf('csrftoken=')===0)v=decodeURIComponent(c.substring(10));});return v;}
function hexRgb(hex){hex=hex.replace('#','');if(hex.length===3)hex=hex[0]+hex[0]+hex[1]+hex[1]+hex[2]+hex[2];return{r:parseInt(hex.slice(0,2),16),g:parseInt(hex.slice(2,4),16),b:parseInt(hex.slice(4,6),16)};}
function rgba(c,a){return'rgba('+c.r+','+c.g+','+c.b+','+a+')';}
function shiftC(c,n){return{r:Math.min(255,Math.max(0,c.r+n)),g:Math.min(255,Math.max(0,c.g+n)),b:Math.min(255,Math.max(0,c.b+n))};}
function pad(n){return String(n).padStart(2,'0');}
/* ===== SOUND ENGINE (Web Audio API — no external files) ===== */
var audioCtx=null;
var soundOn=(function(){try{return localStorage.getItem('sw_sound')!=='off'}catch(e){return true}})();
function ensureAudio(){
  if(!audioCtx){
    try{audioCtx=new(window.AudioContext||window.webkitAudioContext)();}catch(e){audioCtx=null;}
  }
  if(audioCtx&&audioCtx.state==='suspended') audioCtx.resume();
}
function playTick(){
  if(!soundOn||!audioCtx)return;
  try{
    var t=audioCtx.currentTime;
    var osc=audioCtx.createOscillator();
    var gain=audioCtx.createGain();
    osc.type='sine';
    osc.frequency.setValueAtTime(1800,t);
    osc.frequency.exponentialRampToValueAtTime(600,t+0.03);
    gain.gain.setValueAtTime(0.18,t);
    gain.gain.exponentialRampToValueAtTime(0.001,t+0.05);
    osc.connect(gain);gain.connect(audioCtx.destination);
    osc.start(t);osc.stop(t+0.05);
  }catch(e){}
}
function playWin(){
  if(!soundOn||!audioCtx)return;
  try{
    var t=audioCtx.currentTime;
    var notes=[523.25,659.25,783.99,1046.50];
    notes.forEach(function(freq,i){
      var osc=audioCtx.createOscillator();
      var gain=audioCtx.createGain();
      osc.type='sine';
      osc.frequency.setValueAtTime(freq,t+i*0.12);
      gain.gain.setValueAtTime(0,t+i*0.12);
      gain.gain.linearRampToValueAtTime(0.18,t+i*0.12+0.02);
      gain.gain.exponentialRampToValueAtTime(0.001,t+i*0.12+0.35);
      osc.connect(gain);gain.connect(audioCtx.destination);
      osc.start(t+i*0.12);osc.stop(t+i*0.12+0.35);
    });
    var shimmer=audioCtx.createOscillator();
    var sGain=audioCtx.createGain();
    shimmer.type='triangle';
    shimmer.frequency.setValueAtTime(2093,t+0.48);
    shimmer.frequency.exponentialRampToValueAtTime(4186,t+1.2);
    sGain.gain.setValueAtTime(0.06,t+0.48);
    sGain.gain.exponentialRampToValueAtTime(0.001,t+1.2);
    shimmer.connect(sGain);sGain.connect(audioCtx.destination);
    shimmer.start(t+0.48);shimmer.stop(t+1.2);
  }catch(e){}
}
function playLose(){
  if(!soundOn||!audioCtx)return;
  try{
    var t=audioCtx.currentTime;
    var osc=audioCtx.createOscillator();
    var gain=audioCtx.createGain();
    osc.type='sine';
    osc.frequency.setValueAtTime(400,t);
    osc.frequency.exponentialRampToValueAtTime(200,t+0.5);
    gain.gain.setValueAtTime(0.12,t);
    gain.gain.exponentialRampToValueAtTime(0.001,t+0.5);
    osc.connect(gain);gain.connect(audioCtx.destination);
    osc.start(t);osc.stop(t+0.5);
  }catch(e){}
}
/* sound toggle button */
var soundToggle=document.getElementById('swSoundToggle');
function updateSoundBtn(){
  if(!soundToggle)return;
  if(soundOn){
    soundToggle.innerHTML='<i class="fa-solid fa-volume-high"></i>';
    soundToggle.title='Sound ON';
    soundToggle.classList.remove('sw-sound-off');
  }else{
    soundToggle.innerHTML='<i class="fa-solid fa-volume-xmark"></i>';
    soundToggle.title='Sound OFF';
    soundToggle.classList.add('sw-sound-off');
  }
}
if(soundToggle){
  soundToggle.addEventListener('click',function(){
    soundOn=!soundOn;
    try{localStorage.setItem('sw_sound',soundOn?'on':'off')}catch(e){}
    updateSoundBtn();
  });
  updateSoundBtn();
}
/* ===== DRAW THE WHEEL ===== */
function drawWheel(angle){
  ctx.clearRect(0,0,SIZE,SIZE);
  ctx.save();
  ctx.translate(CX,CX);
  ctx.rotate(angle);
  for(var i=0;i<NUM;i++){
    var sa=i*ARC-Math.PI/2;
    var ea=sa+ARC;
    var ma=sa+ARC/2;
    var rgb=hexRgb(REWARDS[i].color);
    ctx.beginPath();ctx.moveTo(0,0);ctx.arc(0,0,R,sa,ea);ctx.closePath();
    var g=ctx.createRadialGradient(0,0,R*0.06,0,0,R);
    g.addColorStop(0,rgba(shiftC(rgb,60),0.92));
    g.addColorStop(0.4,rgba(rgb,1));
    g.addColorStop(1,rgba(shiftC(rgb,-45),1));
    ctx.fillStyle=g;ctx.fill();
    ctx.save();ctx.beginPath();ctx.moveTo(0,0);ctx.arc(0,0,R,sa,ea);ctx.closePath();ctx.clip();
    var ig=ctx.createRadialGradient(0,0,R*0.55,0,0,R);
    ig.addColorStop(0,'transparent');ig.addColorStop(1,'rgba(0,0,0,0.10)');
    ctx.fillStyle=ig;ctx.fill();ctx.restore();
    ctx.beginPath();ctx.moveTo(0,0);
    ctx.lineTo(Math.cos(sa)*R,Math.sin(sa)*R);
    ctx.strokeStyle='rgba(255,255,255,0.22)';ctx.lineWidth=2.5;ctx.stroke();
    ctx.save();
    ctx.rotate(ma);
    var label=REWARDS[i].label;
    var parts=label.split(' ');
    var norm=((ma%(2*Math.PI))+2*Math.PI)%(2*Math.PI);
    var flip=norm>Math.PI/2&&norm<Math.PI*1.5;
    var f1=Math.round(SIZE*0.034);
    var f2=Math.round(SIZE*0.025);
    var tr=R*0.62;
    ctx.fillStyle='#ffffff';
    ctx.shadowColor='rgba(0,0,0,0.55)';ctx.shadowBlur=5;
    ctx.shadowOffsetX=1;ctx.shadowOffsetY=1;
    ctx.textBaseline='middle';ctx.textAlign='center';
    if(flip){
      ctx.rotate(Math.PI);
      if(parts.length>=2){
        ctx.font='900 '+f1+'px "Segoe UI",system-ui,sans-serif';
        ctx.fillText(parts[0],-tr,-10);
        ctx.font='700 '+f2+'px "Segoe UI",system-ui,sans-serif';
        ctx.fillText(parts.slice(1).join(' '),-tr,14);
      }else{
        ctx.font='900 '+f1+'px "Segoe UI",system-ui,sans-serif';
        ctx.fillText(label,-tr,2);
      }
    }else{
      if(parts.length>=2){
        ctx.font='900 '+f1+'px "Segoe UI",system-ui,sans-serif';
        ctx.fillText(parts[0],tr,-10);
        ctx.font='700 '+f2+'px "Segoe UI",system-ui,sans-serif';
        ctx.fillText(parts.slice(1).join(' '),tr,14);
      }else{
        ctx.font='900 '+f1+'px "Segoe UI",system-ui,sans-serif';
        ctx.fillText(label,tr,2);
      }
    }
    ctx.shadowBlur=0;ctx.shadowOffsetX=0;ctx.shadowOffsetY=0;
    ctx.restore();
  }  /* depth shadow */
  var depthG=ctx.createRadialGradient(0,0,R*0.92,0,0,R);
  depthG.addColorStop(0,'transparent');depthG.addColorStop(1,'rgba(0,0,0,0.08)');
  ctx.beginPath();ctx.arc(0,0,R,0,2*Math.PI);ctx.fillStyle=depthG;ctx.fill();
  /* LED dots */
  var dots=NUM*4;
  for(var j=0;j<dots;j++){
    var da=(j/dots)*2*Math.PI-Math.PI/2;
    ctx.beginPath();
    ctx.arc(Math.cos(da)*(R+9),Math.sin(da)*(R+9),3.2,0,2*Math.PI);
    ctx.fillStyle=j%2===0?'rgba(255,255,255,0.88)':'rgba(255,210,60,0.95)';
    ctx.fill();
  }
  /* golden hub */
  ctx.beginPath();ctx.arc(0,0,R*0.135,0,2*Math.PI);
  var hg=ctx.createRadialGradient(0,0,R*0.04,0,0,R*0.135);
  hg.addColorStop(0,'#fef9c3');hg.addColorStop(0.5,'#f59e0b');hg.addColorStop(1,'#92400e');
  ctx.fillStyle=hg;ctx.fill();
  ctx.strokeStyle='rgba(255,255,255,0.35)';ctx.lineWidth=2;ctx.stroke();
  ctx.restore();
}

/* ===== EASING ===== */
function easeOutQuart(t){return 1-Math.pow(1-t,4);}

/* ===== SEGMENT UNDER POINTER ===== */
function segmentAtPointer(angle){
  /* pointer is at top (12 o'clock). In drawWheel the first segment
     starts at -PI/2, so the effective wheel position at the pointer
     is determined by -angle (wheel rotates clockwise). */
  var raw=(-angle%(2*Math.PI)+2*Math.PI)%(2*Math.PI);
  return Math.floor(raw/ARC)%NUM;
}

/* ===== ANIMATE SPIN WITH TICK SOUNDS ===== */
var lastTickSeg=-1;
function animateSpin(from,to,ms,cb){
  var t0=performance.now();
  lastTickSeg=segmentAtPointer(from);
  function tick(now){
    var p=Math.min((now-t0)/ms,1);
    var cur=from+(to-from)*easeOutQuart(p);
    drawWheel(cur);
    /* detect segment crossing for tick sound */
    var seg=segmentAtPointer(cur);
    if(seg!==lastTickSeg){
      playTick();
      lastTickSeg=seg;
    }
    if(p<1) requestAnimationFrame(tick);
    else if(cb) cb();
  }
  requestAnimationFrame(tick);
}
/* ===== AJAX SPIN ===== */
function startSpin(){
  if(isSpinning||!canSpin)return;
  ensureAudio(); /* unlock AudioContext on first user click */
  isSpinning=true;
  spinBtn.classList.add('disabled');spinBtn.disabled=true;
  canvas.classList.add('disabled');
  fetch(API_URL,{method:'POST',headers:{'X-CSRFToken':getCSRF()}})
  .then(function(r){return r.json().then(function(d){return{ok:r.ok,data:d};});})
  .then(function(res){
    if(!res.ok){
      isSpinning=false;
      if(res.data.next_spin_at){canSpin=false;startCountdown(res.data.next_spin_at);}
      if(window.showToast)window.showToast(res.data.error||'Cannot spin now','error');
      return;
    }
    var idx=res.data.reward_index;
    var fullSpins=5+Math.random()*3;
    var segCenter=idx*ARC+ARC/2;
    var target=fullSpins*2*Math.PI-segCenter;
    animateSpin(currentAngle,target,5000,function(){
      currentAngle=target%(2*Math.PI);
      isSpinning=false;canSpin=false;
      /* play win or lose sound */
      if(res.data.reward_type==='none') playLose();
      else playWin();
      setTimeout(function(){
        showResult(res.data);
        startCountdown(res.data.next_spin_at);
      },400);
    });
  })
  .catch(function(){
    isSpinning=false;
    if(window.showToast)window.showToast('Network error. Try again.','error');
    spinBtn.classList.remove('disabled');spinBtn.disabled=false;
    canvas.classList.remove('disabled');
  });
}
spinBtn.addEventListener('click',startSpin);
canvas.addEventListener('click',function(){if(!isSpinning&&canSpin)startSpin();});
/* ===== COUNTDOWN TIMER ===== */
var cdInterval=null;
var cdBox=document.getElementById('swCountdownBox');
var cdH=document.getElementById('swCdHrs');
var cdM=document.getElementById('swCdMins');
var cdS=document.getElementById('swCdSecs');
function startCountdown(iso){
  if(!iso)return;
  cdBox.style.display='';
  if(cdInterval)clearInterval(cdInterval);
  function tick(){
    var diff=Math.max(0,new Date(iso).getTime()-Date.now());
    if(diff<=0){
      cdH.textContent='00';cdM.textContent='00';cdS.textContent='00';
      clearInterval(cdInterval);
      canSpin=true;
      spinBtn.classList.remove('disabled');spinBtn.disabled=false;
      canvas.classList.remove('disabled');
      cdBox.style.display='none';
      return;
    }
    var h=Math.floor(diff/3600000);diff-=h*3600000;
    var m=Math.floor(diff/60000);diff-=m*60000;
    var s=Math.floor(diff/1000);
    cdH.textContent=pad(h);cdM.textContent=pad(m);cdS.textContent=pad(s);
  }
  tick();cdInterval=setInterval(tick,1000);
}
/* ===== RESULT MODAL ===== */
var overlay=document.getElementById('swModalOverlay');
var modal=document.getElementById('swModal');
var modalClose=document.getElementById('swModalClose');
var modalEmoji=document.getElementById('swModalEmoji');
var modalTitle=document.getElementById('swModalTitle');
var modalSubtitle=document.getElementById('swModalSubtitle');
var modalPrize=document.getElementById('swModalPrize');
var modalCpnBox=document.getElementById('swModalCouponBox');
var modalCpnCode=document.getElementById('swModalCouponCode');
var modalCopyBtn=document.getElementById('swModalCopyBtn');
function showResult(d){
  if(d.reward_type==='none'){
    modal.classList.add('sw-modal-luck');
    modalEmoji.textContent='\uD83D\uDE14';
    modalTitle.textContent='Better Luck Next Time!';
    modalSubtitle.textContent='Don\u2019t worry \u2014 try again later!';
    modalPrize.textContent='No Prize';
    modalCpnBox.style.display='none';
    modalCopyBtn.style.display='none';
  }else{
    modal.classList.remove('sw-modal-luck');
    modalEmoji.textContent='\uD83C\uDF89';
    modalTitle.textContent='Congratulations!';
    modalSubtitle.textContent='You won an amazing prize!';
    modalPrize.textContent=d.reward_label;
    modalCpnBox.style.display='';
    modalCopyBtn.style.display='';
    modalCpnCode.textContent=d.coupon_code;
  }
  overlay.classList.add('show');
  document.body.style.overflow='hidden';
  if(d.reward_type!=='none')launchConfetti();
}
function closeModal(){
  overlay.classList.remove('show');
  document.body.style.overflow='';
}
modalClose.addEventListener('click',closeModal);
overlay.addEventListener('click',function(e){if(e.target===overlay)closeModal();});
modalCopyBtn.addEventListener('click',function(){
  var code=modalCpnCode.textContent;
  navigator.clipboard.writeText(code).then(function(){
    modalCopyBtn.innerHTML='<i class="fa-solid fa-check me-1"></i> Copied!';
    if(window.showToast)window.showToast('Coupon code copied!','success');
    setTimeout(function(){
      modalCopyBtn.innerHTML='<i class="fa-regular fa-copy me-1"></i> Copy Code';
    },2000);
  });
});
/* ===== CONFETTI ===== */
function launchConfetti(){
  var cc=document.getElementById('confettiCanvas');
  var cctx=cc.getContext('2d');
  cc.width=window.innerWidth;cc.height=window.innerHeight;
  var colors=['#ff2d55','#8b5cf6','#3b82f6','#10b981','#f59e0b','#ec4899','#fbbf24','#34d399'];
  var pts=[];
  for(var i=0;i<160;i++){
    pts.push({
      x:Math.random()*cc.width,
      y:Math.random()*cc.height-cc.height,
      w:Math.random()*10+5,h:Math.random()*6+3,
      color:colors[Math.floor(Math.random()*colors.length)],
      vx:(Math.random()-0.5)*4,vy:Math.random()*4+2,
      rot:Math.random()*360,rs:(Math.random()-0.5)*10,op:1
    });
  }
  var t0=performance.now();
  function anim(now){
    var p=(now-t0)/4000;
    cctx.clearRect(0,0,cc.width,cc.height);
    if(p>=1){cctx.clearRect(0,0,cc.width,cc.height);return;}
    pts.forEach(function(pt){
      pt.x+=pt.vx;pt.y+=pt.vy;pt.vy+=0.05;pt.rot+=pt.rs;
      pt.op=Math.max(0,1-p*1.2);
      cctx.save();cctx.translate(pt.x,pt.y);
      cctx.rotate(pt.rot*Math.PI/180);cctx.globalAlpha=pt.op;
      cctx.fillStyle=pt.color;
      cctx.fillRect(-pt.w/2,-pt.h/2,pt.w,pt.h);
      cctx.restore();
    });
    requestAnimationFrame(anim);
  }
  requestAnimationFrame(anim);
}

/* ===== INITIAL RENDER ===== */
drawWheel(0);
if(NEXT_SPIN)startCountdown(NEXT_SPIN);

} /* end initSpinWheel */
window.initSpinWheel=initSpinWheel;