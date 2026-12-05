import {ResponsiveDisclosure} from './ResponsiveDisclosure';
﻿import {MapPin,X,GitCompareArrows} from 'lucide-react';
import {Place,Session} from './types';
export function ComparisonTray({places,busy,onRemove,onCompare}:{places:Place[];busy:boolean;onRemove:(p:Place)=>void;onCompare:(topic:'general'|'lunch'|'dinner')=>void}){
 if(!places.length)return null;
 return <section className="comparison-tray" aria-label="待对比地点"><b><GitCompareArrows size={16}/>地点对比</b><div>{places.map(p=><button key={p.id} disabled={busy} onClick={()=>onRemove(p)}>{p.name}<X size={13}/></button>)}</div><span>{places.length<2?'再选一个地点即可比较':'比较内容：'}</span>{(['general','lunch','dinner'] as const).map((v,i)=><button key={v} className="outline" disabled={busy||places.length<2} onClick={()=>onCompare(v)}>{['地点信息','附近午餐','附近晚餐'][i]}</button>)}</section>
}
export function PlaceComparison({session,onPick}:{session:Session;onPick:(p:Place)=>void}){
 const c=session.place_comparison;if(!c||c.day!==session.active_day)return null;
 return <ResponsiveDisclosure label="地点对比结果" detail={c.place_ids.length+' 个地点'}><section className="place-comparison" aria-label="地点对比结果"><header><GitCompareArrows size={18}/><div><h3>{c.topic==='general'?'地点对比':'分别看看各自附近'}</h3><p>各列对应同一查询中心；未知信息会保留为空，不自动选用。</p></div></header><div className="place-comparison-grid">{c.place_ids.map(id=>{const p=session.place_archive[id];if(!p)return null;const minutes=session.stop_settings[id]?.minutes??session.visit_recommendations?.flatMap(g=>g.choices).find(v=>v.place_id===id)?.minutes;return <article key={id}><button onClick={()=>onPick(p)}><MapPin size={15}/><b>{p.name}</b></button><dl><dt>地址</dt><dd>{p.address||'待核实'}</dd><dt>类型</dt><dd>{p.category.replaceAll(';',' · ')}</dd><dt>参考人均</dt><dd>{p.cost?'¥'+p.cost:'暂无消费数据'}</dd><dt>停留建议</dt><dd>{minutes?'约 '+minutes+' 分钟，可调整':'待确定'}</dd><dt>门票</dt><dd>{p.ticket_price||'待核实'}</dd><dt>营业时段</dt><dd>{p.opening||'待核实'}</dd></dl>{c.topic!=='general'&&<small>下面的{c.topic==='lunch'?'午餐':'晚餐'}组以此地点为中心，距离与餐厅逐组对应。</small>}</article>})}</div></section></ResponsiveDisclosure>
}
