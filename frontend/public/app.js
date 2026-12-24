{
const $=s=>document.querySelector(s),rs=n=>'₹'+n.toLocaleString('en-IN');
const S=[['Check-up and advice','General',300,'A full look and a clear plan'],['Digital X-ray','General',250,'See what the eye cannot'],['Cleaning and polishing','General',1000,'Removes tartar and stains'],['Tooth filling','Treatment',1200,'Tooth-coloured repair'],['Root canal','Treatment',4500,'Ends deep tooth pain'],['Tooth removal','Treatment',1000,'Including wisdom teeth'],['Gum treatment','Treatment',2500,'For bleeding or swollen gums'],['Crown and bridge','Replacement',4000,'Covers or replaces a tooth'],['Dental implant','Replacement',25000,'A fixed new tooth'],['Dentures','Replacement',12000,'Full or partial sets'],['Teeth whitening','Cosmetic',6000,'Several shades brighter'],['Veneers','Cosmetic',8000,'Reshape your smile'],['Braces','Alignment',30000,'Straightens teeth over time'],['Clear aligners','Alignment',60000,'Nearly invisible trays'],["Children's dentistry",'General',500,'Patient, friendly first visits'],['Same-day pain relief','Treatment',500,'When it cannot wait']];
const cats=['All',...new Set(S.map(s=>s[1]))];
$('#cats').innerHTML=cats.map((c,i)=>`<button class="btn glass" aria-pressed="${!i}">${c}</button>`).join('');
const list=c=>$('#list').innerHTML=S.map((s,i)=>c=='All'||s[1]==c?`<li class="glass solid"><h3>${s[0]}</h3><p>${s[3]}</p><button data-i="${i}" aria-label="Book ${s[0]}"><b>${rs(s[2])}</b><span>Book</span></button></li>`:'').join('');
list('All');
$('#cats').onclick=e=>{const b=e.target.closest('button');if(!b)return;for(const x of $('#cats').children)x.setAttribute('aria-pressed',x==b);list(b.textContent)};
$('#svc').innerHTML=S.map((s,i)=>`<option value="${i}">${s[0]}, from ${rs(s[2])}</option>`).join('');
$('#list').onclick=e=>{const b=e.target.closest('button');if(b){$('#svc').value=b.dataset.i;sum();$('#book').scrollIntoView()}};
const T=['10:00','11:00','12:00','13:00','17:00','17:30','18:00','18:30','19:00','19:30','20:00','20:30'],now=new Date(),days=[];
for(let i=0;days.length<6;i++){const d=new Date(now.getFullYear(),now.getMonth(),now.getDate()+i);if(d.getDay()&&(i||now.getHours()<20))days.push(d)}
let day=0,time='';
const t12=t=>{const[h,m]=t.split(':');return(h%12||12)+':'+m+(h<12?' am':' pm')},fd=(d,o)=>d.toLocaleDateString('en-IN',o);
const free=(d,t,i)=>{const[h,m]=t.split(':'),x=new Date(days[d]);x.setHours(h,m);return x>new Date()&&(days[d].getDate()*7+i*5)%4!=0};
function draw(){$('#days').innerHTML=days.map((d,i)=>`<button type="button" data-i="${i}" aria-pressed="${i==day}">${fd(d,{weekday:'short'})}<br>${fd(d,{day:'numeric',month:'short'})}</button>`).join('');
 $('#times').innerHTML=T.map((t,i)=>`<button type="button" data-t="${t}" aria-pressed="${t==time}" ${free(day,t,i)?'':'disabled'}>${t12(t)}</button>`).join('');sum()}
function sum(){const s=S[$('#svc').value];$('#st').textContent='Your visit';$('#note').textContent='Nothing is sent or saved. This form shows how booking will work.';
 $('#dl').innerHTML=`<dt>Treatment</dt><dd>${s[0]}</dd><dt>When</dt><dd>${fd(days[day],{weekday:'long',day:'numeric',month:'long'})}${time?', '+t12(time):''}</dd><dt>Starts from</dt><dd>${rs(s[2])}</dd>`}
$('#days').onclick=e=>{const b=e.target.closest('button');if(b){day=+b.dataset.i;time='';draw();$('#days').children[day].focus()}};
$('#times').onclick=e=>{const b=e.target.closest('button');if(b){time=b.dataset.t;draw();$(`[data-t="${time}"]`).focus()}};
$('#svc').onchange=sum;
$('#f').onsubmit=e=>{e.preventDefault();if(!time){$('#note').textContent='Pick a time to finish.';$('#times button:not(:disabled)')?.focus();return}
 $('#st').textContent=`Thank you, ${$('#nm').value.trim()}`;$('#note').textContent='Demo booking complete. No real appointment was made.'};
draw();
// Edge refraction, Chromium only; other browsers keep the frosted glass above.
if(window.chrome&&innerWidth>640){const lens=el=>{const w=el.offsetWidth,h=el.offsetHeight,r=Math.min(30,h/2),b=20,k=.5,c=document.createElement('canvas');c.width=w*k;c.height=h*k;
 const x=c.getContext('2d'),d=x.createImageData(c.width,c.height);
 for(let j=0,p=0;j<c.height;j++)for(let i=0;i<c.width;i++,p+=4){const px=i/k-w/2,py=j/k-h/2,qx=Math.abs(px)-w/2+r,qy=Math.abs(py)-h/2+r,ax=Math.max(qx,0),ay=Math.max(qy,0),l=Math.hypot(ax,ay),s=l+Math.min(Math.max(qx,qy),0)-r;
  let nx=l?ax/l:(qx>qy?1:0),ny=l?ay/l:(qx>qy?0:1);const a=Math.pow(Math.max(0,1+s/b),2)*127;d.data[p]=128-Math.sign(px)*nx*a;d.data[p+1]=128-Math.sign(py)*ny*a;d.data[p+2]=128;d.data[p+3]=255}
 x.putImageData(d,0,0);const id=el.dataset.lens||(el.dataset.lens='lens'+$('#lenses').children.length);document.getElementById(id)?.remove();
 $('#lenses').insertAdjacentHTML('beforeend',`<filter id="${id}" x="0" y="0" width="${w}" height="${h}" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feImage href="${c.toDataURL()}" width="${w}" height="${h}" preserveAspectRatio="none" result="m"/><feDisplacementMap in="SourceGraphic" in2="m" scale="70" xChannelSelector="R" yChannelSelector="G"/></filter>`);
 el.style.backdropFilter=`url(#${id}) blur(5px) saturate(1.6)`};
 const lo=new ResizeObserver(es=>es.forEach(e=>lens(e.target)));document.querySelectorAll('.lens').forEach(e=>lo.observe(e))}
}
