const MAXSEG={'':0,login:0,register:0,'password-reset':0,'set-password':0,'coach-apply':0,'coach-application':0,dashboard:0,store:0,'online-coach':0,courses:1,episode:1,search:0,cart:0,checkout:0,tournaments:0,videos:0,academy:0,ai:0,clubs:0,gyms:1,'specialist-services':0,'nutrition-coaches':0,'sports-clinics':0,'sports-psychologists':0,profile:0,gems:0,sponsors:0,'my-profile':0,coaches:1,tatamipedia:1,blog:1,product:1,video:1,tournament:1,instructor:1,club:1};
if(APP.fixed)role=APP.role;
const tpLocalApp=$('#app');
function tpUpdateNavigation(route){
 for(const id of ['nv','nvd']){
  const nav=$('#'+id);
  if(!nav)continue;
  if(!nav.firstElementChild)nav.innerHTML=NAV.map(([key,label])=>`<a href="#/${key}">${label}</a>`).join('');
  for(const link of nav.querySelectorAll('a[href]')){
   const current=link.getAttribute('href')==='#/'+route;
   link.classList.toggle('on',current);
   if(current)link.setAttribute('aria-current','page');
   else link.removeAttribute('aria-current');
  }
 }
}
function R(f){const host=location.hostname.toLowerCase(),previewPath=location.pathname==='/preview/'||location.pathname==='/preview',route=location.hash.slice(2).split('?')[0].split('/')[0];if(APP.hiddenRoutes?.includes(route)||(!allowed('courses')&&/^#\/club\/?(?:\?|$)/.test(location.hash))){location.replace('#/');return}tpUpdateNavigation(route);if((host==='tatamiplus.ir'||host==='www.tatamiplus.ir'||document.documentElement.hasAttribute('data-tp-django-preview'))&&previewPath&&['server','login','register','role','password-reset','set-password','blog','store','product','cart','checkout','coaches','academy','instructor','coach-apply','coach-application','courses','episode','club','clubs','gyms','gems','profile','my-profile','orders'].includes(route))return;if(R.p==='#/online-coach'&&location.hash.split('?')[0]!=='#/online-coach'&&typeof stopOnlineCoachCamera==='function')stopOnlineCoachCamera(false);if(APP.fixed&&APP.home&&!location.hash){location.hash='#/'+APP.home;return}const qp=new URLSearchParams(location.search+'&'+(location.hash.split('?')[1]||'')).get('role');if(!APP.fixed&&RN[qp]&&qp!=role){role=qp;S('role',qp)}const h=location.hash.split('?')[0].replace('#/','').split('/'),k=h[0];
const mx=MAXSEG[k],ok=mx!==undefined&&allowed(k)&&location.hash.length<=400&&(h.length-1<=mx||(mx==0&&h.length==2&&h[1]==='')),v=ok?views[k]:views.nf;{const p=location.hash.split('?')[0],a=$('#app');if(a!==tpLocalApp)a.replaceWith(tpLocalApp);tpLocalApp.removeAttribute('aria-busy');delete tpLocalApp.dataset.loading;tpLocalApp.toggleAttribute('data-enter',R.p!==p);R.p=p}tpLocalApp.innerHTML=v(/^\d+$/.test(h[1]||'')?+h[1]:NaN,h[1]);if(typeof tpRevealInView==='function')tpRevealInView($('#app'));if((k==='clubs'||k==='club')&&typeof tpClubInitMap==='function')setTimeout(()=>tpClubInitMap(document.getElementById(k==='clubs'?'tp-clubs-map':'tp-club-detail-map')),0);if(k=='dashboard')obs();document.title=PT?PT.t+' | تاتامی پلاس':'تاتامی پلاس';{const m=document.querySelector('meta[name=description]');if(m&&PT)m.content=PT.d}PT=null;const drawer=$('#mnd');if(drawer?.open)drawer.close();authUI();save();
if(!f&&k==='store'&&new URLSearchParams(location.hash.split('?')[1]||'').get('focus')==='1')f='fq';if(f){const e=$('#'+f);if(e){e.focus();e.setSelectionRange&&e.setSelectionRange(e.value.length,e.value.length)}}else scrollTo(0,0);sc()}
function sc(){const c=$('#cine');if(!c||matchMedia('(prefers-reduced-motion:reduce)').matches)return;const r=c.getBoundingClientRect(),p=Math.min(3,Math.max(0,-r.top/(c.offsetHeight-innerHeight)*3));c.querySelectorAll('.sc').forEach((e,i)=>{const d=p-(i+.5),o=Math.max(0,1-Math.abs(d)*1.7);e.style.opacity=o;e.style.transform=`translateY(${d*-50}px) scale(${.92+o*.08})`;e.style.pointerEvents=o>.5?'auto':'none'})}
{const d=$('#mnd'),b=$('#mnb');if(d&&b&&d.showModal){b.addEventListener('click',()=>{d.showModal();b.setAttribute('aria-expanded','true')});d.addEventListener('close',()=>b.setAttribute('aria-expanded','false'));d.addEventListener('click',e=>{if(e.target===d||e.target.closest('a'))d.close()});$('#mnx').addEventListener('click',()=>d.close())}else if(b)b.hidden=true}
addEventListener('hashchange',()=>R());addEventListener('scroll',sc,{passive:true});R();
if('serviceWorker' in navigator&&/^https?:$/.test(location.protocol)&&APP.fixed&&!window.__ARTIFACT__){
 const registerTatamiServiceWorker=()=>{
  const container=navigator.serviceWorker;
  if(!container||typeof container.register!=='function')return;
  let registrationPromise;
  try{
   registrationPromise=container.register(new URL('sw.js',document.baseURI),{scope:'./'});
  }catch(error){
   console.error('[Tatami SW] registration failed',error);
   return;
  }
  if(!registrationPromise||typeof registrationPromise.then!=='function')return;
  registrationPromise.then(registration=>{
   if(!registration||typeof registration.addEventListener!=='function')return;
   const notice=document.getElementById('tp-pwa-update-notice');
   const dismiss=document.getElementById('tp-pwa-update-dismiss');
   if(!notice||!dismiss)return;
   let dismissedWorker=null;
   const workerFor=key=>{
    try{return registration?.[key]||null}catch{return null}
   };
   const renderUpdateNotice=()=>{
    try{
     const waiting=workerFor('waiting');
     const active=workerFor('active');
     const controller=container.controller||null;
     const updateReady=!!(waiting&&active&&controller===active);
     notice.hidden=!updateReady||waiting===dismissedWorker;
    }catch{
     notice.hidden=true;
    }
   };
   const watchInstallingWorker=worker=>{
    if(worker&&typeof worker.addEventListener==='function')worker.addEventListener('statechange',renderUpdateNotice);
   };
   watchInstallingWorker(workerFor('installing'));
   registration.addEventListener('updatefound',()=>{
    watchInstallingWorker(workerFor('installing'));
    renderUpdateNotice();
   });
   dismiss.addEventListener('click',()=>{
    dismissedWorker=workerFor('waiting');
    notice.hidden=true;
   });
   renderUpdateNotice();
  }).catch(error=>console.error('[Tatami SW] registration failed',error));
 };
 if(document.readyState==='complete')registerTatamiServiceWorker();
 else addEventListener('load',registerTatamiServiceWorker,{once:true});
}
