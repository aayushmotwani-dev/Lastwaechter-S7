// Lastwaechter frame: [kW with control off, kW automatic, shed events, over limit: 1 off, 2 automatic, 3 both].
// One frame is one 15-minute interval.
function view(f,i){
 const [off,auto,sheds,over]=f,L=run().limit;
 return {alarm:over&2?['alarm',t(['Automatik über dem Grenzwert','Automatic control over the limit'])]:
  over?['info',t(['Ohne Regelung läge dieses Intervall über dem Grenzwert','With control off this interval would be over the limit'])]:null,metrics:[
  [t(['Intervall','Interval']),PAGE.clock[i]+'-'+PAGE.clock[i+1]],
  [t(['Ohne Regelung','Control off']),num(off,1)+' kW'],
  [t(['Automatik','Automatic']),num(auto,1)+' kW'],
  [t(['Grenzwert','Limit']),L+' kW'],
  [t(['Abwürfe im Intervall','Shed events in interval']),sheds]]}
}
function clock(i){return PAGE.clock[i]}
function paint(){const f=run().frames[Math.floor(pos)];closeView?flow(f):graph(run().frames,Math.floor(pos))}
function graph(data,i){
 const c=cv.getContext('2d'),d=window.devicePixelRatio||1,L=run().limit,top=PAGE.ymax;
 cv.width=cv.clientWidth*d;cv.height=cv.clientHeight*d;
 const w=cv.width/d,h=cv.height/d,X=j=>44+j*(w-66)/96,Y=v=>h-32-v*(h-56)/top;
 c.scale(d,d);c.fillStyle='#E8E8E8';c.fillRect(0,0,w,h);
 c.font='12px "Segoe UI",Arial,sans-serif';c.fillStyle=C.ink;
 for(let n=0;n<=top;n+=50){c.fillText(n,10,Y(n)+4);c.fillStyle='#C8C8C8';c.fillRect(40,Y(n),w-58,1);c.fillStyle=C.ink}
 c.fillText('kW',10,14);
 for(let j=0;j<=96;j+=16)c.fillText(PAGE.clock[j],X(j)-14,h-10);
 c.setLineDash([6,4]);c.strokeStyle=C.ink;c.lineWidth=1.5;
 c.beginPath();c.moveTo(40,Y(L));c.lineTo(w-18,Y(L));c.stroke();
 c.fillText(t(['Grenzwert ','Limit '])+L+' kW',w-130,Y(L)-6);
 for(const [a,col,width,dash] of [[0,C.mid,2,[4,3]],[1,C.ink,2.5,[]]]){
  c.setLineDash(dash);c.beginPath();c.strokeStyle=col;c.lineWidth=width;
  data.forEach((v,j)=>{c.lineTo(X(j),Y(v[a]));c.lineTo(X(j+1),Y(v[a]))});c.stroke()
 }
 c.setLineDash([]);
 const legend=[[C.mid,t(['- - ohne Regelung','- - control off'])],[C.ink,t(['\u2501 Automatik','\u2501 automatic'])]];
 legend.forEach(([col,s],k)=>{c.fillStyle=col;c.fillText(s,60+k*140,14)});
 c.fillStyle=C.dark;c.fillRect(X(pos),20,2,h-52);
 c.fillStyle=data[i][3]&2?C.alarm:C.ink;c.beginPath();c.arc(X(pos),Y(data[i][1]),5,0,Math.PI*2);c.fill()
}
function flow(f){
 const {box:b,label:Lb}=rig(cv,870,365,.19,.52),[off,auto,sheds,over]=f,L=run().limit;
 b(-300,-85,0,92,25,90,C.dark);
 for(let x of [-328,-272])b(x,-60,0,9,175,10,C.mid);
 for(let y of [55,88,114])b(-300,y,0,134,6,12,C.dark);
 Lb(-300,140,0,t(['Netz','Grid']),C.ink,21);
 b(-65,-57,0,430,8,24,C.light);
 for(let i=0;i<9;i++)b(-240+((i*46+pos*18)%384),-48,0,11,6,13,C.dark);
 b(250,-86,0,235,104,121,C.light);
 for(let x of [180,230,280]){b(x,17,-32,23,56,25,C.dark);b(x,-52,65,33,38,5,C.mid)}
 Lb(240,110,0,t(['Werk','Factory']),C.ink,21);
 for(let [x,v,col,s,bit] of [[-98,off,C.mid,t(['Ohne','Off']),1],[15,auto,C.dark,'Auto',2]]){
  const bad=bit===2&&over&2;
  b(x,-32,0,57,v,44,bad?C.alarm:col);
  Lb(x,v-13,0,(over&bit?'\u25B2 ':'')+num(v,1),bad?C.alarm:C.ink,19);Lb(x,-52,48,s,C.ink,18)
 }
 b(-41,-32+L,0,200,2,60,C.ink,.45);Lb(-200,-38+L,0,t(['Grenzwert','Limit'])+' '+L+' kW',C.ink,14);
 Lb(-38,-106,40,'kW, '+PAGE.clock[Math.floor(pos)],C.ink,19);
 Lb(236,-99,91,t(['Abwürfe ','Shed events '])+sheds,C.ink,17)
}
