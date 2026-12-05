import {useEffect,useState} from 'react';
import {X,History,MapPin,Calendar,ArrowRight} from 'lucide-react';
import {request} from './types';
type Summary={id:string;city:string;date:string;stop_count:number;message_count:number;confirmed:boolean;recoverable:boolean;mode:string};
export function SessionHistory({onClose,onOpen,currentId}:{onClose:()=>void;onOpen:(id:string)=>Promise<void>;currentId:string}){
 const [items,setItems]=useState<Summary[]>([]),[error,setError]=useState(''),[loading,setLoading]=useState(true),[busy,setBusy]=useState('');
 useEffect(()=>{let active=true;request('/conversations').then(data=>{if(active)setItems(data.sessions||[])}).catch(e=>{if(active)setError(e.message)}).finally(()=>{if(active)setLoading(false)});return()=>{active=false}},[]);
 return <div className="modal-backdrop"><section className="settings-dialog history-dialog" role="dialog" aria-label="历史行程"><header><div><History size={21}/><h2>历史行程</h2></div><button aria-label="关闭历史行程" onClick={onClose}><X size={19}/></button></header><p>记录从本机服务读取。浏览器只保存当前选择，不缓存整份行程。</p>{loading&&<p>正在读取…</p>}{error&&<p role="alert">{error}</p>}<div className="history-list">{items.map(item=><button key={item.id} disabled={!!busy||!item.recoverable} className={item.id===currentId?'active':''} onClick={async()=>{setBusy(item.id);setError('');try{await onOpen(item.id);onClose()}catch(e){setError((e as Error).message)}finally{setBusy('')}}}><span><b><MapPin size={14}/>{item.city} · {item.stop_count||0} 站</b><small><Calendar size={12}/>{item.date||'日期待确定'} · {item.message_count||0} 条消息 · {item.confirmed?'已确定':'草案'}</small></span><span>{item.id===currentId?'当前':busy===item.id?'读取中':'查看'}</span></button>)}</div>{!loading&&!items.length&&<p>还没有保存的行程。</p>}</section></div>;
}
