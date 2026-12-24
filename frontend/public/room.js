if(window.THREE)try{
const T3=THREE,cv=document.getElementById('room'),small=innerWidth<700;
const R=new T3.WebGLRenderer({canvas:cv,antialias:true});R.setPixelRatio(Math.min(devicePixelRatio,small?1.5:1.75));
R.shadowMap.enabled=true;R.shadowMap.type=T3.PCFSoftShadowMap;R.toneMapping=T3.ACESFilmicToneMapping;R.toneMappingExposure=1.02;
const sc=new T3.Scene();sc.background=new T3.Color('#bfe6f3');
{const e=new T3.Scene();e.background=new T3.Color('#a9b6ba');const p=(c,i,x,y,z,w,h)=>{const m=new T3.Mesh(new T3.PlaneGeometry(w,h),new T3.MeshBasicMaterial({color:new T3.Color(c).multiplyScalar(i),side:2}));m.position.set(x,y,z);m.lookAt(0,0,0);e.add(m)};
p('#fff',5,0,4,-7,9,5);p('#ffe2c0',2,6,2,2,4,4);p('#7fd0ea',2,-6,2,2,5,4);sc.environment=new T3.PMREMGenerator(R).fromScene(e,.04).texture}
const M=(c,r=.6,m=0,o={})=>new T3.MeshStandardMaterial({color:c,roughness:r,metalness:m,envMapIntensity:.55,...o});
const add=(g,m,x=0,y=0,z=0,p=sc)=>{const o=new T3.Mesh(g,m);o.position.set(x,y,z);o.castShadow=o.receiveShadow=true;p.add(o);return o};
const box=(w,h,d,m,x,y,z,p)=>add(new T3.BoxGeometry(w,h,d),m,x,y,z,p);
const rbox=(w,h,d,r,m,x,y,z,p)=>{const s=new T3.Shape(),a=w/2-r,b=h/2-r;s.absarc(a,b,r,0,Math.PI/2);s.absarc(-a,b,r,Math.PI/2,Math.PI);s.absarc(-a,-b,r,Math.PI,1.5*Math.PI);s.absarc(a,-b,r,1.5*Math.PI,2*Math.PI);
 const e=Math.min(.06,d/3,r*.9),g=new T3.ExtrudeGeometry(s,{depth:d-2*e,bevelSize:e,bevelThickness:e,bevelOffset:-e,bevelSegments:5,curveSegments:14});g.translate(0,0,-d/2+e);return add(g,m,x,y,z,p)};
const cyl=(a,b,h,m,x,y,z,p,n=40)=>add(new T3.CylinderGeometry(a,b,h,n),m,x,y,z,p);
const rod=(a,b,r,m,p=sc)=>{const A=new T3.Vector3(...a),B=new T3.Vector3(...b),o=cyl(r,r,A.distanceTo(B),m,0,0,0,p,20);o.position.copy(A).lerp(B,.5);o.quaternion.setFromUnitVectors(new T3.Vector3(0,1,0),B.sub(A).normalize());add(new T3.SphereGeometry(r*1.5,18,12),m,...a,p);return o};
const white=M('#fbf8f2',.45),wood=M('#c98f58',.55),coral=M('#e8573f',.38),steel=M('#dfe6e8',.22,.85),blue=M('#4fb4d6',.75),cream=M('#f4e9d8',.8),leaf=M('#3f8f5a',.6,0,{side:2});
// Floor
{const c=document.createElement('canvas');c.width=c.height=512;const x=c.getContext('2d');for(let j=0;j<4;j++)for(let i=0;i<4;i++){x.fillStyle=(i+j)%2?'#efe2cd':'#e3cfb1';x.fillRect(i*128,j*128,128,128)}x.strokeStyle='#d4bd9b';x.lineWidth=2;for(let i=0;i<=4;i++){x.strokeRect(i*128,-2,0,516);x.strokeRect(-2,i*128,516,0)}
const t=new T3.CanvasTexture(c);t.colorSpace=T3.SRGBColorSpace;t.wrapS=t.wrapT=T3.RepeatWrapping;t.repeat.set(3,6);t.anisotropy=8;const f=add(new T3.PlaneGeometry(12,24),M('#fff',.32,0,{map:t}),0,0,-2);f.rotation.x=-Math.PI/2;f.castShadow=false}
box(.2,4.4,24,blue,-5,2.2,-2);box(.2,4.4,24,cream,5,2.2,-2);box(10.200,.2,24,M('#fffaf2',.9),0,4.4,-2).castShadow=false;
box(.06,.16,24,white,-4.88,.08,-2);box(.06,.16,24,white,4.88,.08,-2);
// End window and view
{const W=M('#fffdf8',.5);box(10,.7,.3,W,0,.35,-12);box(10,.7,.3,W,0,4.05,-12);for(const x of[-4.9,-1.650,1.650,4.9])box(.18,3,.3,W,x,2.2,-12);
const bg=(c,x,y,z,s)=>{const m=new T3.Mesh(new T3.SphereGeometry(1,32,20),new T3.MeshBasicMaterial({color:c,toneMapped:false}));m.position.set(x,y,z);m.scale.set(...s);sc.add(m)};
bg('#93c9a2',-9,-1,-34,[16,7,3]);bg('#73b487',10,-1.500,-30,[15,7,3]);bg('#4f9d6c',-1,-2.500,-26,[13,5.2,3]);bg('#fff',-8,10,-40,[4.500,1.100,1]);bg('#fff',-5,10.700,-40,[2.600,1.200,1]);bg('#fff',8,9,-40,[5,1.200,1])}
// Reception
{const g=new T3.Group();g.position.set(2.500,0,.6);g.rotation.y=-.35;sc.add(g);rbox(3.2,1.05,.9,.12,white,0,.55,0,g);for(let i=0;i<25;i++)box(.06,.86,.05,wood,-1.44+i*.12,.52,.47,g);rbox(3.5,.1,1.1,.05,wood,0,1.12,0,g);
rbox(.72,.46,.04,.04,M('#0b2f3d',.25),.6,1.52,0,g);cyl(.03,.03,.2,steel,.6,1.24,0,g);cyl(.11,.09,.2,coral,-1.1,1.27,.1,g);for(let i=0;i<7;i++){const l=add(new T3.SphereGeometry(.09,14,10),leaf,-1.1+Math.sin(i*2.4)*.13,1.5+i*.035,.1+Math.cos(i*2.4)*.13,g);l.scale.set(1,.55,1)}}
// Pendants
for(let i=0;i<3;i++){const x=1.300+i*1.100,z=.95-i*.4;cyl(.012,.012,1.3,steel,x,3.7,z);const s=add(new T3.SphereGeometry(.27,36,20,0,7,0,Math.PI/2),M('#e8573f',.4,0,{side:2}),x,2.9,z);add(new T3.SphereGeometry(.12,20,14),new T3.MeshBasicMaterial({color:'#fff4d6'}),x,2.93,z).castShadow=false}
// Sofa and plants
{const s=M('#2b8fb5',.8);rbox(2.4,.34,.95,.14,s,-3.750,.42,-.2).rotation.y=Math.PI/2;rbox(2.4,.8,.3,.14,s,-4.5,.85,-.2).rotation.y=Math.PI/2;for(const z of[-1.3,.9])rbox(.95,.6,.3,.14,s,-3.85,.55,z);for(const[z,c]of[[-.75,coral],[.4,cream]])rbox(.5,.5,.18,.1,c,-4.2,.85,z).rotation.set(0,Math.PI/2,.0)}
const plant=(x,z,k)=>{cyl(.3*k,.22*k,.55*k,white,x,.275*k,z);for(let i=0;i<13;i++){const a=i*2.4,h=(1+(i%4)*.22)*k,s=new T3.Shape();s.moveTo(0,0);s.quadraticCurveTo(.2*k,h*.55,0,h);s.quadraticCurveTo(-.2*k,h*.55,0,0);const o=add(new T3.ShapeGeometry(s,10),leaf,x,.5*k,z);o.rotation.set(.2+(i%3)*.22,a,0,'YXZ')}};
plant(-4.2,2.3,1.15);plant(4.1,-1.900,1.3);plant(-4.1,-10.8,1.4);
// Treatment chair
const ch=new T3.Group();ch.position.set(-.9,0,-5.2);ch.rotation.y=.62;sc.add(ch);
cyl(.62,.7,.1,steel,0,.05,0,ch);cyl(.16,.2,.5,white,0,.32,0,ch);rbox(.9,.2,.5,.08,white,0,.6,0,ch);
{const pad=(w,l,x,y,z,r)=>{const o=rbox(w,l,.2,.16,coral,x,y,z,ch);o.rotation.x=r;return o};pad(.82,.95,0,.8,.1,-Math.PI/2);pad(.74,1.05,0,.68,.98,-Math.PI/2+.32);pad(.8,1.2,0,1.17,-.72,-.92);const h=pad(.42,.34,0,1.62,-1.27,-.8);
for(const s of[-1,1]){rod([s*.5,.72,-.1],[s*.5,1.02,-.15],.035,steel,ch);rbox(.13,.09,.62,.04,white,s*.5,1.06,.02,ch)}}
// Lamp and tray arms
rod([-.95,0,-.8],[-.95,2.5,-.8],.05,white,ch);rod([-.95,2.5,-.8],[-.2,2.85,-.5],.04,white,ch);rod([-.2,2.85,-.5],[0,2.4,-.5],.03,steel,ch);
{const l=new T3.Group();l.position.set(0,2.34,-.5);l.rotation.x=.25;ch.add(l);rbox(.62,.3,.14,.13,white,0,0,0,l).rotation.x=Math.PI/2;for(const x of[-.16,.16]){const d=add(new T3.CircleGeometry(.1,28),new T3.MeshBasicMaterial({color:'#fffbe6'}),x,-.08,0,l);d.rotation.x=Math.PI/2;d.castShadow=false}}
rod([-.95,1.1,-.8],[-1.05,1.1,.1],.035,steel,ch);rbox(.75,.5,.05,.08,white,-1.05,1.14,.35,ch).rotation.x=-Math.PI/2;for(let i=0;i<5;i++)rod([-1.300+i*.12,1.2,.2],[-1.300+i*.12,1.2,.5],.011,steel,ch);
{const s=cyl(.24,.24,.12,M('#2b8fb5',.6),1.35,.62,-.9,ch);cyl(.03,.03,.5,steel,1.35,.33,-.9,ch);cyl(.26,.3,.05,steel,1.35,.04,-.9,ch)}
// Cabinets along the cream wall
{for(let i=0;i<4;i++){rbox(1.2,.95,.6,.04,white,4.55,.5,-4.2-i*1.25).rotation.y=-Math.PI/2;box(.03,.03,.4,steel,4.2,.78,-4.2-i*1.25)}rbox(5.1,.08,.72,.03,wood,4.52,1.02,-6.07).rotation.y=-Math.PI/2;
for(let k=0;k<2;k++)box(.4,.06,4.6,wood,4.68,1.9+k*.62,-6.07);const cs=['#e8573f','#fbf8f2','#4fb4d6','#f2b84b'];for(let i=0;i<18;i++){const h=.16+(i*7%5)*.045,k=i%2;cyl(.07,.07,h,M(cs[i%4],.35),4.65,1.94+k*.62+h/2,-4-i*.24,sc,24)}}
// Molar sculpture
{const g=new T3.Group();g.position.set(2.300,0,-9.2);sc.add(g);cyl(.72,.78,.9,wood,0,.45,0,g,64);cyl(.8,.8,.06,white,0,.93,0,g,64);
const en=new T3.MeshPhysicalMaterial({color:'#fffdf6',roughness:.16,clearcoat:1,clearcoatRoughness:.08,envMapIntensity:.8});
const s=new T3.SphereGeometry(1,96,72),p=s.attributes.position;for(let i=0;i<p.count;i++){let x=p.getX(i),y=p.getY(i),z=p.getZ(i);const q=v=>Math.sign(v)*Math.pow(Math.abs(v),.72);let X=q(x)*.62,Z=q(z)*.56,Y=y*.52;
 if(y>0){const c=(Math.cos(X*8.6-Math.PI)+Math.cos(Z*9.4-Math.PI))*.25;Y=Math.min(Y,.38+.08*y)+c*.17*Math.pow(y,.6)}else{X*=1+y*.22;Z*=1+y*.22}p.setXYZ(i,X,Y,Z)}s.computeVertexNormals();add(s,en,0,1.93,0,g);
for(const[a,b]of[[-1,-1],[1,-1],[-1,1],[1,1]]){const c=new T3.CatmullRomCurve3([[.2,1.75,.18],[.27,1.45,.23],[.27,1.2,.23],[.21,.97,.18]].map(v=>new T3.Vector3(v[0]*a,v[1],v[2]*b))),t=new T3.TubeGeometry(c,30,.2,24),u=t.attributes.position,v=new T3.Vector3;for(let i=0;i<=30;i++){const o=c.getPointAt(i/30),f=1.15-.72*i/30;for(let j=0;j<=24;j++){const k=i*25+j;v.fromBufferAttribute(u,k).sub(o).multiplyScalar(f).add(o);u.setXYZ(k,v.x,v.y,v.z)}}t.computeVertexNormals();add(t,en,0,0,0,g)}}
// Round wall art
for(const[z,r,c]of[[-5.2,.62,'#e8573f'],[-6.4,.36,'#f2b84b'],[-6,.24,'#fbf8f2'],[-8.4,.5,'#fbf8f2']]){const o=cyl(r,r,.06,M(c,.6),-4.86,2.3+(z==-6?.72:0),z,sc,56);o.rotation.z=Math.PI/2}
sc.add(new T3.HemisphereLight('#e9f7ff','#d9b98f',1.15));
const sun=new T3.DirectionalLight('#ffe9c9',3.1);sun.position.set(-5,8,-19);sun.target.position.set(1,0,-4);sun.castShadow=true;sun.shadow.mapSize.set(small?1024:2048,small?1024:2048);Object.assign(sun.shadow.camera,{left:-11,right:11,top:12,bottom:-12,near:1,far:40});sun.shadow.bias=-.0006;sun.shadow.normalBias=.03;sc.add(sun,sun.target);
const fill=new T3.PointLight('#fff1dc',14,14);fill.position.set(0,3.6,2);sc.add(fill);const f2=new T3.PointLight('#fff1dc',12,12);f2.position.set(.5,3.7,-5);sc.add(f2);
R.shadowMap.autoUpdate=false;R.shadowMap.needsUpdate=true;
const cam=new T3.PerspectiveCamera(46,1,.1,90);
// One camera stop per section
const V=a=>a.map(p=>new T3.Vector3(...p)),pos=V([[-1.700,1.75,7.4],[-1.4,1.7,2.8],[1.600,1.75,-1.7],[.7,1.65,-4.6],[.1,1.75,-5.9]]),aim=V([[-.1,1.45,0],[-1.7,1.2,-4],[-1.7,1.05,-5.6],[2.7,1.5,-8.6],[2.300,1.55,-9.6]]);
const cp=new T3.CatmullRomCurve3(pos),ca=new T3.CatmullRomCurve3(aim),secs=[...document.querySelectorAll('[data-cam]')],still=matchMedia('(prefers-reduced-motion:reduce)');
let stops=[],cur=0,goal=0,run=0;
const measure=()=>{const mx=document.documentElement.scrollHeight-innerHeight;stops=secs.map((s,i)=>i?Math.min(mx,s.offsetTop+s.offsetHeight/2-innerHeight/2):0)};
const where=()=>{const y=scrollY;let i=0;while(i<stops.length-2&&y>stops[i+1])i++;return(i+Math.min(1,Math.max(0,(y-stops[i])/Math.max(1,stops[i+1]-stops[i]))))/(stops.length-1)};
const paint=()=>{cam.position.copy(cp.getPoint(cur));cam.lookAt(ca.getPoint(cur));R.render(sc,cam)};
const tick=()=>{cur+=(goal-cur)*.11;if(Math.abs(goal-cur)<.0004){cur=goal;run=0}else run=requestAnimationFrame(tick);paint()};
const go=()=>{if(still.matches)return;goal=where();if(!run)run=requestAnimationFrame(tick)};
const size=()=>{const w=innerWidth,h=innerHeight;R.setSize(w,h,false);cam.aspect=w/h;cam.fov=w<h?62:46;cam.updateProjectionMatrix();measure();if(!still.matches)cur=goal=where();paint()};
addEventListener('scroll',go,{passive:true});addEventListener('resize',size);const so=new ResizeObserver(()=>{measure();go()});so.observe(document.body);size();
}catch(e){console.warn('3D background unavailable',e)}
