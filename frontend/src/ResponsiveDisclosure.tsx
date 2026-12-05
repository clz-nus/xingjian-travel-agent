import {ReactNode,useEffect,useState} from 'react';
export function ResponsiveDisclosure({label,detail,children,className=''}:{label:string;detail?:string;children:ReactNode;className?:string}){
 const [compact,setCompact]=useState(()=>typeof matchMedia==='function'&&matchMedia('(max-width:700px)').matches),[expanded,setExpanded]=useState(false);
 useEffect(()=>{if(typeof matchMedia!=='function')return;const media=matchMedia('(max-width:700px)'),update=()=>setCompact(media.matches);media.addEventListener('change',update);update();return()=>media.removeEventListener('change',update)},[]);
 return <details className={'responsive-disclosure '+className} open={!compact||expanded} onToggle={e=>{if(compact)setExpanded(e.currentTarget.open)}}><summary><b>{label}</b>{detail&&<small>{detail}</small>}<span aria-hidden="true">⌄</span></summary><div className="disclosure-content">{children}</div></details>;
}
