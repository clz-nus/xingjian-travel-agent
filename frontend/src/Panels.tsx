import {readStored,writeStored} from './browserStorage';
import {ReactNode,useEffect,useRef,useState} from 'react';
import {GripHorizontal,Minus,Plus,X,Maximize2,ArrowLeft} from 'lucide-react';
export function FloatPanel({title,children,onClose,onBack,initialX=20,initialY=86,width=310,height=370,id}:{title:string;children:ReactNode;onClose?:()=>void;onBack?:()=>void;initialX?:number;initialY?:number;width?:number;height?:number;id:string}){
 const saved=()=>{try{const v=JSON.parse(readStored('xingjian:ui3:layout:'+id)||'null');return v&&[v.pos?.x,v.pos?.y,v.size?.w,v.size?.h].every(Number.isFinite)?v:null}catch{return null}};
 const [pos,setPos]=useState(()=>saved()?.pos||{x:initialX,y:window.innerWidth<650?Math.max(118,initialY):initialY});
 const [size,setSize]=useState(()=>saved()?.size||{w:width,h:height});
 const [fold,setFold]=useState(false),panel=useRef<HTMLElement>(null),cleanup=useRef(()=>{});
 useEffect(()=>{writeStored('xingjian:ui3:layout:'+id,JSON.stringify({pos,size}))},[id,pos,size]);
 useEffect(()=>{
  const parent=panel.current?.parentElement;if(!parent)return;
  const clamp=()=>{const b=parent.getBoundingClientRect();setPos((p:{x:number;y:number})=>({x:Math.max(8,Math.min(p.x,b.width-120)),y:Math.max(75,Math.min(p.y,b.height-100))}))};
  if(typeof ResizeObserver==='undefined')return;
  const observer=new ResizeObserver(clamp);observer.observe(parent);clamp();
  return()=>{observer.disconnect();cleanup.current()};
 },[]);
 function drag(e:React.PointerEvent,resize=false){
  if((e.target as HTMLElement).closest('button'))return;
  e.preventDefault();cleanup.current();
  const el=e.currentTarget as HTMLElement;el.setPointerCapture(e.pointerId);
  const bounds=panel.current!.parentElement!.getBoundingClientRect();
  const px=e.clientX,py=e.clientY,ox=pos.x,oy=pos.y,ow=size.w,oh=size.h;
  const track=(v:PointerEvent)=>resize?
   setSize({w:Math.max(250,Math.min(bounds.width-ox-8,ow+v.clientX-px)),h:Math.max(150,Math.min(bounds.height-oy-8,oh+v.clientY-py))}):
   setPos({x:Math.max(8,Math.min(bounds.width-Math.min(size.w,bounds.width-16)-8,ox+v.clientX-px)),y:Math.max(75,Math.min(bounds.height-70,oy+v.clientY-py))});
  const end=()=>{el.removeEventListener('pointermove',track);el.removeEventListener('pointerup',end);el.removeEventListener('pointercancel',end)};
  cleanup.current=end;
  el.addEventListener('pointermove',track);el.addEventListener('pointerup',end);el.addEventListener('pointercancel',end);
 }
 return <aside ref={panel} className={'float-panel '+(fold?'folded':'')} style={{left:pos.x,top:pos.y,width:size.w,height:fold?45:size.h}} data-panel={id}>
  <header className="float-title" onPointerDown={e=>drag(e)}><GripHorizontal size={15}/>{onBack&&<button className="inspector-back" aria-label="返回推荐列表" onClick={onBack}><ArrowLeft size={15}/></button>}<strong>{title}</strong><button aria-label={fold?'展开面板':'收起面板'} onClick={()=>setFold(!fold)}>{fold?<Plus size={14}/>:<Minus size={14}/>}</button>{onClose&&<button aria-label="关闭面板" onClick={onClose}><X size={15}/></button>}</header>
  {!fold&&<><div className="float-body">{children}</div><div role="separator" tabIndex={0} aria-label="调整面板尺寸" className="resize-corner" onPointerDown={e=>drag(e,true)} onKeyDown={e=>{if(e.key==='ArrowRight')setSize({...size,w:size.w+20});if(e.key==='ArrowLeft')setSize({...size,w:Math.max(250,size.w-20)});if(e.key==='ArrowDown')setSize({...size,h:size.h+20});if(e.key==='ArrowUp')setSize({...size,h:Math.max(150,size.h-20)})}}><Maximize2 size={13}/></div></>}
 </aside>
}
