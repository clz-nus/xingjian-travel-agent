import {useEffect,useState} from 'react';
import {MapPin,Clock,ExternalLink,Utensils,Plus,Coffee,Trees,Landmark,Mountain} from 'lucide-react';
import {Place,Session} from './types';

const safe=(value?:string)=>!!value&&/^https?:\/\//i.test(value);
export function PlacePhoto({place,compact=false}:{place:Place;compact?:boolean}){
 const photo=place.photos?.find(p=>safe(p.url));
 const [failed,setFailed]=useState(false);
 useEffect(()=>{setFailed(false)},[photo?.url]);
 const category=place.category+' '+place.name;
 const Icon=/咖啡|饮品|奶茶|茶馆|酒吧|休息|自由安排/.test(category)?Coffee:/餐|美食|食堂|小吃/.test(category)?Utensils:/博物|展馆|文化/.test(category)?Landmark:/公园|绿地/.test(category)?Trees:/景|山|海/.test(category)?Mountain:MapPin;
 return <figure className={'poi-photo '+(compact?'compact':'')} data-has-photo={!!photo&&!failed}>
  {photo&&!failed?<img src={photo.url} alt={photo.title||place.name} loading="lazy" referrerPolicy="no-referrer" onError={()=>setFailed(true)}/>:<div className="poi-placeholder" role="img" aria-label={place.name+'暂无实景图片'}><Icon size={compact?25:40} strokeWidth={1.3}/>{!compact&&<span>暂无实景图片</span>}</div>}
  {!compact&&photo&&!failed&&<figcaption>{safe(photo.source_url)?<a href={photo.source_url} target="_blank" rel="noreferrer">{photo.source}</a>:photo.source}</figcaption>}
 </figure>;
}

export function PlaceInfo({place,loading=false}:{place:Place;loading?:boolean}){
 if(place.virtual)return <div className="poi-info"><PlacePhoto place={place}/><h2>{place.name}</h2><p>这是一段自由安排的时间，不单独指定地点，不计活动负荷。可以在行程页或聊天中修改内容、时长和前后位置。</p></div>;
 return <div className="poi-info"><PlacePhoto key={place.id} place={place}/><h2>{place.name}</h2><p className="poi-category">{place.category.replaceAll(';',' · ')}</p><p>{place.description||'介绍尚未获取，点击地点后会查询可用资料。'}</p>{place.description_source&&<small className="source-note">介绍来源：{safe(place.description_url)?<a href={place.description_url} target="_blank" rel="noreferrer">{place.description_source}</a>:place.description_source}</small>}
  {place.recommendation_reasons?.length?<div className="recommendation-reasons"><b>结合这次旅行</b>{place.recommendation_reasons.map((reason,i)=><p key={i}>{reason}</p>)}</div>:null}{loading&&<p role="status">正在获取图片与地点资料…</p>}<dl className="poi-facts"><dt>地址</dt><dd>{place.address||'待核实'}</dd><dt>营业时段</dt><dd>{place.opening||'未获取，请以官方公告为准'}</dd><dt>评分</dt><dd>{place.rating||'暂无'}</dd><dt>参考人均</dt><dd>{place.cost?'¥'+place.cost+'（高德参考，非门票报价）':'暂无消费数据'}</dd><dt>门票</dt><dd>{place.ticket_price||'待核实；人均消费不能当作门票价'}{place.ticket_source&&<small>{safe(place.ticket_url)?<a href={place.ticket_url} target="_blank" rel="noreferrer">{place.ticket_source}</a>:place.ticket_source}{place.ticket_checked_at?" · 核对 "+place.ticket_checked_at:""}</small>}</dd></dl>
  <div className="poi-reading">{(place.reading_links||[]).filter(l=>safe(l.url)).map(l=><a href={l.url} target="_blank" rel="noreferrer" key={l.url}><ExternalLink size={13}/>{l.title}</a>)}</div>
  {place.detail_notes?.map((note,i)=><small className="source-note" key={i}>{note}</small>)}<small className="source-note">{place.source}{place.fetched_at?' · 数据获取 '+new Date(place.fetched_at).toLocaleString('zh-CN'):''}</small>
 </div>
}
export function MealGroups({session,busy,onChoose,onPick,onRefresh}:{onRefresh?:()=>void;session:Session;busy:boolean;onChoose:(kind:string,pid:string)=>void;onPick:(p:Place)=>void}){
 const groups=session.meal_suggestions.filter(g=>(g.day||1)===session.active_day&&(!session.meal_result_ids||session.meal_result_ids.includes(g.id)));
 if(!groups.length)return null;
 return <section className={'meal-groups '+(groups.length>1&&groups.every(g=>g.kind===groups[0].kind)?'comparative':'')} aria-label="午晚餐推荐"><div className="section-caption"><Utensils size={18}/><h3>沿途用餐</h3><span>可随时选店或更换</span></div>{groups.map(group=><article className="meal-group" key={group.id}><header><div><b>{group.label} · {group.time}{group.comparison?' · '+(group.anchor_name||session.place_archive[group.anchor_id]?.name||'查询中心'):''}</b><small>{group.search_scope==='city'?(group.city||session.profile.city)+'市内备选':<>靠近{session.place_archive[group.anchor_id]?.name||'所选地点'} · {group.radius_m} 米内</>}</small></div><span>{group.status==='chosen'?'已加入行程':group.status==='review_required'?'需要复核':group.status==='stale'?'待刷新':'待选餐厅'}</span></header>{session.trip_brief.dietary&&<p className="meal-notice">饮食要求：{session.trip_brief.dietary} · 菜单与具体做法待向商家确认</p>}{group.notice&&<p className="meal-notice">{group.notice}</p>}{group.selected_id&&group.status==='review_required'&&<p>已选：{session.place_archive[group.selected_id]?.name}（请复核）</p>}{group.error&&<p>{group.error}</p>}{['stale','unavailable'].includes(group.status)&&onRefresh&&<button className="outline" disabled={busy} onClick={onRefresh}>按当前路线重新查询</button>}{!group.place_ids.length&&!group.error&&<p>范围内没有匹配餐厅，可以在聊天里扩大范围或换菜系。</p>}<div className="meal-options">{group.place_ids.map(pid=>{const p=session.place_archive[pid];if(!p)return null;const chosen=group.selected_id===pid&&session.stop_ids.includes(pid);return <div className="meal-option" key={pid}><button className="meal-poi" onClick={()=>onPick(p)}><PlacePhoto place={p} compact/><span><b>{p.name}</b><small>{(group.distances?.[pid]??p.nearby_distance_m)!=null?'距中心直线约 '+Math.round(group.distances?.[pid]??p.nearby_distance_m??0)+' 米':'距离待查询'}{p.cost?' · 人均 ¥'+p.cost:''}</small></span></button><button className={chosen?'outline':'primary'} disabled={busy||chosen} onClick={()=>onChoose(group.id,pid)}>{chosen?'已选':<><Plus size={13}/>选作{group.label}</>}</button></div>})}</div></article>)}</section>
}