// Original sagittal study. Each row describes the two edges of a cross-section
// and the apparent curvature of its front surface in projection.
import fs from 'node:fs'
const shade = ['#043ba5','#0969e4','#2293ff','#74c9ff','#38a4ff','#0960db','#032d93']
function gradient(id,x,y,colors){
 return '<linearGradient id="'+id+'" x2="'+x+'" y2="'+y+'">'+colors.map((c,i)=>'<stop offset="'+(i/(colors.length-1)).toFixed(5)+'" stop-color="'+c+'"/>').join('')+'</linearGradient>'
}
let svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 630 580"><defs>'+
 gradient('v',1,0,shade)+gradient('h',0,1,shade.slice().reverse())+
 gradient('d',.83,.32,shade)+gradient('s',.9,-.08,shade.slice().reverse())+
 '<radialGradient id="floor"><stop stop-color="#1355b0" stop-opacity=".23"/><stop offset="1" stop-color="#368df1" stop-opacity="0"/></radialGradient></defs>'
svg+='<ellipse cx="305" cy="548" rx="220" ry="21" fill="url(#floor)"/><ellipse cx="235" cy="519" rx="166" ry="13" fill="url(#floor)"/>'
const pt = p=>p.map(v=>Math.round(v*10)/10).join(' ')
function curve(points,move='M'){
 let path=move+pt(points[0])
 for(let i=1;i<points.length;i++){
  const a=points[i-1],b=points[i],prev=points[i-2]||a,next=points[i+1]||b
  const ctrl=(p,q)=>p.map((v,j)=>v+(b[j]-q[j])/6)
  path+='C'+pt(ctrl(a,prev))+' '+pt(b.map((v,j)=>v-(next[j]-a[j])/6))+' '+pt(b)
 }
 return path
}
function mesh(rows,g,n=12,space=8) {
 const section=([x,y,u,v,dx,dy],f)=>[x+(u-x)*f+4*f*(1-f)*dx,y+(v-y)*f+4*f*(1-f)*dy]
 const line=f=>rows.map(r=>section(r,f))
 const rim=curve(line(0))+curve(line(1).reverse(),'L')+'Z'
 let grid=''
 for(let j=1;j<n;j++)grid+=curve(line((1-Math.cos(Math.PI*j/n))/2))
 for(let i=1;i<rows.length;i++){
  const a=rows[i-1],b=rows[i]
  const count=Math.max(1,Math.round(Math.hypot(...section(b,.5).map((v,j)=>v-section(a,.5)[j]))/space))
  for(let j=0;j<count;j++){
   const [x,y,u,v,dx,dy]=a.map((v,k)=>v+(b[k]-v)*j/count)
   grid+='M'+pt([x,y])+'Q'+pt([(x+u)/2+dx*2,(y+v)/2+dy*2])+' '+pt([u,v])
  }
 }
 svg+='<path fill="url(#'+g+')" d="'+rim+'"/><path fill="none" stroke="#d9f6ff" stroke-opacity=".52" stroke-width=".74" d="'+grid+'"/>'
}
function arm(){
 mesh([[388,145,385,168,2,0],[370,121,367,185,10,0],[347,119,346,188,10,0],[326,128,323,181,9,1],[291,134,285,186,7,0],[244,144,242,181,7,-1],[221,143,217,181,5,-1],[193,145,192,183,5,-1],[146,154,145,178,3,-1],[118,156,116,176,2,0],[99,157,96,181,2,0],[83,161,81,181,1,0],[62,167,62,174,0,0],[56,169,56,174,0,0]],'h',11,8)
 svg+='<path d="M61 173l29-1 14-3m-33 9 21-2 8-2" fill="none" stroke="#0b55b7"/>'
}
function shin(){
 mesh([[267,317,293,320,0,-3],[250,336,305,330,1,7],[257,360,310,349,0,8],[274,390,334,375,0,10],[295,426,353,405,0,8],[317,459,355,444,0,6],[333,496,363,488,0,4],[331,514,364,507,0,4],[340,522,355,521,0,0]],'s',12)
 mesh([[240,542,240,539,0,0],[257,551,253,530,3,1],[291,553,286,522,3,1],[327,550,315,500,5,1],[354,553,341,509,5,0],[378,551,366,494,4,0],[385,543,379,519,0,0]],'h',9,7)
 svg+='<path fill="#0747af" d="M239 540q17 10 68 4l78-5-1 10q-3 8-65 4-57 6-78-5z"/><path d="M241 544q30 11 81 4l62-4M308 511l17 4m-24 1 18 4m-26 0 19 4" fill="none" stroke="#72c7ff" stroke-width="2"/>'
}
function thigh(){
 mesh([[251,338,254,352,0,0],[268,314,280,365,6,0],[298,307,306,370,8,0],[329,298,342,375,8,-1],[382,286,385,385,9,0],[429,281,427,391,11,0],[467,279,463,392,13,0],[501,295,499,380,9,0],[520,322,520,352,2,0],[522,335,522,342,0,0]],'h',16)
}
svg+='<g fill="none" opacity=".74"><g transform="translate(-66 -31) skewX(-2)">'
shin();thigh()
svg+='</g><g transform="translate(-34 -30) rotate(4 350 150)">'
arm()
svg+='</g></g>'
shin()
mesh([[304,124,348,91,3,2],[289,155,383,108,6,12],[291,198,424,156,6,16],[309,223,444,194,7,16],[344,253,455,229,6,16],[363,282,479,257,8,14],[367,302,505,289,7,12],[389,340,520,320,2,14],[445,369,510,359,0,0]],'d',19,9)
thigh()
mesh([[266,89,330,66,4,6],[282,116,338,85,5,10],[290,141,353,95,5,10],[302,161,373,111,4,12],[320,173,374,138,0,0]],'d',11)
mesh([[264,26,286,23,0,0],[250,34,307,24,2,5],[238,53,320,36,0,9],[239,69,326,54,1,11],[244,80,326,72,1,11],[238,96,321,85,1,8],[250,99,311,95,1,7],[250,106,297,105,1,5],[254,112,289,114,2,4],[260,122,281,121,0,2],[265,124,273,124,0,0]],'v',15,7)
svg+='<path d="M242 74l16 1-13 5m5 26 12-1m30-33q14-12 12 2t-11 18" stroke="#125ac8" fill="none" stroke-width="1.8"/>'
arm()
svg+='</svg>'
fs.writeFileSync('public/assets/squat.svg',svg)
