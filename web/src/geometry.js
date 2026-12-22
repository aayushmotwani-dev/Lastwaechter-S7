// Display only. Orthographic projection of cuboids in world coordinates, y up.
// Greys for equipment, colour only for abnormal states (see HMI-Style.md).
const C={ink:'#1A1A1A',dark:'#505050',mid:'#8C8C8C',light:'#B4B4B4',pale:'#C8C8C8',alarm:'#B00020',warn:'#F2C200',green:'#2E9E4F'};
function rig(canvas,w,h,angle=.32,elevation=.52){
 const c=canvas.getContext('2d'),d=window.devicePixelRatio||1;
 const W=Math.round(canvas.clientWidth*d),H=Math.round(canvas.clientHeight*d);
 if(canvas.width!==W||canvas.height!==H){canvas.width=W;canvas.height=H}
 const k=Math.min(W/w,H/h);
 c.setTransform(k,0,0,k,W/2,H/2);
 c.fillStyle='#E8E8E8';c.fillRect(-W/k,-H/k,2*W/k,2*H/k);
 const P=(x,y,z)=>[x*Math.cos(angle)-z*Math.sin(angle),(z*Math.cos(angle)+x*Math.sin(angle))*Math.sin(elevation)-y*Math.cos(elevation)];
 function poly(points,color){
  c.beginPath();for(let p of points)c.lineTo(...P(...p));c.closePath();c.fillStyle=color;c.fill()
 }
 function box(x,y,z,a,b,r,color,alpha=1){
  const l=x-a/2,u=x+a/2,f=z+r/2,t=z-r/2,m=y+b;
  c.globalAlpha=alpha;
  const side=[[u,y,t],[u,m,t],[u,m,f],[u,y,f]],front=[[l,y,f],[l,m,f],[u,m,f],[u,y,f]];
  poly(side,color);poly(side,'#0000003a');poly(front,color);poly(front,'#0000001a');
  poly([[l,m,t],[u,m,t],[u,m,f],[l,m,f]],color);
  c.globalAlpha=1
 }
 function label(x,y,z,s,color=C.ink,size=14){
  c.font='bold '+size+'px "Segoe UI",Arial,sans-serif';c.textAlign='center';c.fillStyle=color;c.fillText(s,...P(x,y,z))
 }
 for(let i=-750;i<=750;i+=50){
  box(i,-88,0,.7,0,1600,'#D2D2D2');box(0,-88,i,1600,0,.7,'#D2D2D2')
 }
 return {box,label,c,P}
}
