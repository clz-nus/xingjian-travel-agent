import {ResponsiveDisclosure} from './ResponsiveDisclosure';
import {BookOpen,MapPin,Plus,ExternalLink} from 'lucide-react';
import {Place,Session,WebSource} from './types';
import {PlacePhoto} from './PlaceInfo';
export function SourceLinks({sources}:{sources?:WebSource[]}){
 const rows=(sources||[]).filter(s=>/^https?:\/\//i.test(s.url));
 if(!rows.length)return null;
 return <details className="web-sources"><summary><BookOpen size={14}/>网页来源 · {rows.length}</summary><ul>{rows.map(s=><li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer"><ExternalLink size={13}/>{s.title}</a><small>{s.site}{s.published_date?' · '+s.published_date:''}</small></li>)}</ul></details>;
}
export function KnowledgeRecommendations({session,busy,onPick,onChoose}:{session:Session;busy:boolean;onPick:(p:Place)=>void;onChoose:(p:Place)=>void}){
 const group=session.knowledge_recommendations;if(!group||group.day!==session.active_day||!group.choices.length)return null;
 return <ResponsiveDisclosure label="话题相关的周边地点" detail={group.choices.length+' 个备选'}><section className="knowledge-recommendations" aria-label="与话题相关的周边地点"><header><BookOpen size={18}/><div><h3>顺路了解，附近体验</h3><p>{group.topic}</p><small>这些地点与网页话题相关，尚未加入行程。</small></div></header><div className="knowledge-grid">{group.choices.map(c=>{const p=session.place_archive[c.place_id],anchor=session.place_archive[c.anchor_id];if(!p)return null;return <article key={c.place_id}><button className="knowledge-place" onClick={()=>onPick(p)}><PlacePhoto place={p} compact/><b>{p.name}</b></button><p><MapPin size={13}/>{anchor?.name||'已选行程点'}附近 · 直线约{c.distance_m}米</p><small>相关内容：{c.term} · 服务或活动是否开放需向场所确认</small><button className="outline" disabled={busy} onClick={()=>onChoose(p)}><Plus size={14}/>选择加入位置</button></article>})}</div>{group.notes?.map(n=><p key={n}>{n}</p>)}</section></ResponsiveDisclosure>;
}
