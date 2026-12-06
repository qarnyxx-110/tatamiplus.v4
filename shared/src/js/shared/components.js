const bar=(p,c='',l='پیشرفت')=>`<div class="bar" role="progressbar" aria-valuenow="${p}" aria-valuemin="0" aria-valuemax="100" aria-label="${l}"><i style="width:${p}%;${c}"></i></div>`,tg=(t,k='')=>`<span class="tag ${k}">${t}</span>`;
const act=id=>document.querySelectorAll('.d-n button').forEach(b=>b.setAttribute('aria-current',b.dataset.t==id));
const go=id=>{const e=document.getElementById(id);if(!e)return;e.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});act(id)};
const obs=()=>{if(typeof IntersectionObserver=='undefined')return;const o=new IntersectionObserver(es=>es.forEach(e=>e.isIntersecting&&act(e.target.id)),{rootMargin:'-15% 0px -75% 0px'});document.querySelectorAll('.d-s[data-nav]').forEach(e=>o.observe(e))};
const st=(ic,t,v,n,d)=>`<div class="sc2"><span class="ic" aria-hidden="true">${ic}</span><div><div class="mu sm">${t}</div><div class="sv">${v}</div><div class="sm mu">${d?`<bdi class="up">${d}</bdi> `:''}${n||''}</div></div></div>`;
const sec=(id,t,b,nav=1)=>`<section id="${id}" class="d-s" ${nav?'data-nav':''} aria-labelledby="h-${id}"><h2 id="h-${id}">${t}</h2>${b}</section>`;
const rec=(t,m,s)=>`<div class="rec"><b>${t}</b>${m.map(x=>`<span>${x}</span>`).join('')}${s||''}</div>`;
const emp=(t,d,l,h)=>`<div class="tp-state"><b>${t}</b><p class="sm">${d}</p>${l?(h.startsWith('javascript:')?`<button class="btn s o" onclick="${h.slice(11)}">${l}</button>`:`<a class="btn s o" href="${h}">${l}</a>`):''}</div>`;
const lst=(a,f,t,d)=>a.length?a.map(f).join(''):emp(t,d);
const qa=a=>sec('qa','دسترسی سریع',`<div class="d-qa">${a.filter(x=>!x[1].startsWith('#/')||allowed(x[1].slice(2).split('/')[0])).map(x=>{const L2=x[1][0]=='#',at=L2?`href="${x[1]}"`:`type="button" onclick="go('${x[1]}')"`,tag=L2?'a':'button';return`<${tag} class="qa" ${at}><span class="ic" aria-hidden="true">${x[3]}</span><span><b>${x[0]}</b><span class="sm mu" style="display:block">${x[2]}</span></span></${tag}>`}).join('')}</div>`,0);
const cols=(a,l,t)=>`<div class="cols" role="img" aria-label="${t}">${a.map((v,i)=>`<div><i style="height:${Math.round(v*.85)}px"></i><span>${l[i]}</span></div>`).join('')}</div>`;
const DAYS=['ش','ی','د','س','چ','پ','ج'],MON=['مهر','آبان','آذر','دی','بهمن','اسفند'];
const tpErrorEscape=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const nfp=(t,h='#/',l='بازگشت به صفحه اصلی')=>{
 const title=tpErrorEscape(t);
 const target=typeof h==='string'&&/^#\/[a-z0-9/_-]*$/i.test(h)?h:'#/';
 const related=target!=='#/'?'<a class="tp-error-action tp-error-action--secondary" href="'+target+'">'+tpErrorEscape(l)+'</a>':'';
 return `<section class="tp-error-page tp-error-page--404" data-nf data-error-code="404" aria-labelledby="tp-error-title">
 <div class="tp-error-frame">
  <div class="tp-error-copy">
   <div class="tp-error-kicker"><span class="tp-error-kicker-mark" aria-hidden="true">TP</span><span>TATAMI PLUS</span><i aria-hidden="true"></i><span>ROUTE NOT FOUND</span></div>
   <p class="tp-error-code" aria-hidden="true">۴۰۴</p>
   <h1 id="tp-error-title">${title}</h1>
   <p class="tp-error-description">این مسیر روی تشک‌های تاتامی پیدا نشد. شاید نشانی تغییر کرده یا اشتباه وارد شده باشد.</p>
   <div class="tp-error-actions">
    <a class="tp-error-action tp-error-action--primary" href="#/">بازگشت به صفحه اصلی</a>
    ${related}
   </div>
   <p class="tp-error-foot"><span aria-hidden="true">✦</span> هر مسابقه‌ای یک شروع دوباره دارد.</p>
  </div>
  <div class="tp-error-art" aria-hidden="true">
   <svg viewBox="0 0 640 500" role="presentation" focusable="false">
    <defs>
     <linearGradient id="tp-error-blue" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6f9cff"/><stop offset="1" stop-color="#244dc8"/></linearGradient>
     <linearGradient id="tp-error-gold" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#f8df86"/><stop offset="1" stop-color="#c59a37"/></linearGradient>
     <radialGradient id="tp-error-glow"><stop offset="0" stop-color="#315fca" stop-opacity=".42"/><stop offset="1" stop-color="#315fca" stop-opacity="0"/></radialGradient>
     <pattern id="tp-error-mat" width="34" height="34" patternUnits="userSpaceOnUse"><path d="M0 0H34M0 0V34" fill="none" stroke="#8aa7ef" stroke-opacity=".14" stroke-width="1"/></pattern>
    </defs>
    <circle cx="328" cy="244" r="220" fill="url(#tp-error-glow)"/>
    <g class="tp-error-orbit">
     <ellipse cx="328" cy="250" rx="226" ry="182" fill="none" stroke="#6f91df" stroke-opacity=".18" stroke-width="1.5" stroke-dasharray="5 12"/>
     <path d="M113 250a215 172 0 0 1 430 0" fill="none" stroke="url(#tp-error-blue)" stroke-width="3" stroke-linecap="round"/>
    </g>
    <g transform="translate(0 10)">
     <ellipse cx="326" cy="385" rx="238" ry="70" fill="#101a30" stroke="#5577bd" stroke-opacity=".48" stroke-width="2"/>
     <ellipse cx="326" cy="385" rx="210" ry="54" fill="url(#tp-error-mat)" stroke="#d8b65c" stroke-opacity=".72" stroke-width="2"/>
     <ellipse cx="326" cy="385" rx="162" ry="38" fill="none" stroke="#6d8ed4" stroke-opacity=".42" stroke-width="2"/>
     <path d="M92 385H560M326 315V455" stroke="#6d8ed4" stroke-opacity=".18" stroke-width="1.5"/>
    </g>
    <g class="tp-error-judoka" stroke-linecap="round" stroke-linejoin="round">
     <circle cx="346" cy="112" r="30" fill="#d9b99a" stroke="#f0d7b8" stroke-width="4"/>
     <path d="M328 148Q293 162 275 204L250 266Q246 279 260 286L282 297Q294 302 301 289L330 236L370 273L395 321Q404 335 418 327L439 315Q451 307 443 294L405 227Q392 191 369 169L365 151Z" fill="#d9e3f7" stroke="#f7fafc" stroke-width="5"/>
     <path d="M330 158L360 210L388 168" fill="none" stroke="#244dc8" stroke-width="13"/>
     <path d="M313 222L360 238" fill="none" stroke="#d1a947" stroke-width="11"/>
     <path d="M282 290L236 332Q222 344 235 355L254 370Q266 379 279 365L330 322" fill="none" stroke="#d9b99a" stroke-width="22"/>
     <path d="M413 322L462 347Q477 355 469 370L457 391Q448 404 431 392L389 362" fill="none" stroke="#d9b99a" stroke-width="22"/>
     <path d="M315 292L300 343L268 383Q257 399 273 411L294 424Q309 433 320 416L364 365Q377 347 375 326L371 281" fill="#244dc8" stroke="#7296e8" stroke-width="5"/>
     <path d="M375 286L399 340L439 371Q456 384 443 401L428 420Q417 435 400 420L346 378Q328 364 329 342" fill="#1e3c92" stroke="#7296e8" stroke-width="5"/>
     <path d="M306 205L357 220" stroke="#f5d477" stroke-width="6"/>
    </g>
    <path d="M98 150Q160 92 218 123" fill="none" stroke="#d4ae53" stroke-width="3" stroke-linecap="round" stroke-dasharray="2 12"/>
    <circle cx="104" cy="150" r="6" fill="#edce78"/>
    <circle cx="540" cy="160" r="7" fill="#7097f0"/>
    <path d="M503 123l9 15 15 9-15 9-9 15-9-15-15-9 15-9Z" fill="#d7b35c" opacity=".8"/>
   </svg>
   <span class="tp-error-art-label">THE WAY BACK IS ONE MOVE AWAY</span>
  </div>
 </div>
</section>`;
};

let tpScrollRevealObserver=null;
function tpRevealInView(root=document.querySelector('#app')){
 if(tpScrollRevealObserver)tpScrollRevealObserver.disconnect();
 if(!root)return;
 const home=root.querySelector(':scope > .tp-home-hero');
 const nodes=root.querySelectorAll(home ? ':scope > section:not(.tp-home-hero)' : '.w>.d-s,.w>.grid>.card,.w>.pg>.card,.w .d-s .pg>.card,.w .d-s .grid>.card,.tp-product-grid>.tp-product-card,.tp-course-grid>.tp-course-card,.tp-coaches>li');
 const reduced=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
 if(reduced||typeof IntersectionObserver==='undefined'){nodes.forEach(node=>node.dataset.tpReveal='shown');return}
 const observer=new IntersectionObserver(entries=>entries.forEach(entry=>{if(!entry.isIntersecting)return;entry.target.dataset.tpReveal='entered';observer.unobserve(entry.target)}));
 tpScrollRevealObserver=observer;
 nodes.forEach((node,index)=>{const bounds=node.getBoundingClientRect();if(bounds.top<innerHeight){node.dataset.tpReveal='shown';return}if(!home)node.style.setProperty('--tp-reveal-delay',index%5*45+'ms');node.dataset.tpReveal='pending';observer.observe(node)});
}
