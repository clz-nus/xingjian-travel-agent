export type Place={administrative_anchor?:boolean;type_code?:string;virtual?:boolean;province?:string;adcode?:string;recommendation_reasons?:string[];id:string;name:string;location:number[];category:string;address:string;source:string;cost:string|null;rating:string|null;opening:string|null;suggested_minutes:number;city?:string;description?:string;description_source?:string;description_url?:string;photos?:{url:string;title:string;source:string;source_url?:string}[];ticket_price?:string|null;ticket_source?:string|null;ticket_url?:string;ticket_checked_at?:string;reading_links?:{title:string;url:string;kind:string}[];detail_notes?:string[];details_loaded?:boolean;fetched_at?:string;nearby_distance_m?:number};
export type StopSetting={journey?:{service_id?:string;service_number?:string;pending?:boolean;departure_time?:string;arrival_time?:string}|null;day?:number;minutes?:number|null;not_before?:string|null;note?:string;source?:string;kind?:'visit'|'lunch'|'dinner'|'breakfast'|'meal'|'rest'|'custom'|'hotel'|'origin'|'end'|'station'|'airport';transport?:'walking'|'driving'|'transit'|'rail'|'flight'|null};
export type MealGroup={city?:string;search_scope?:string;requested_scope?:string;anchor_name?:string;distances?:Record<string,number>;comparison?:boolean;day?:number;kind?:string;id:string;label:string;time:string;anchor_id:string;place_ids:string[];radius_m:number;status:string;selected_id?:string;error?:string;notice?:string;needs_refresh?:boolean};
export type TripBrief={adults:number;seniors:number;children:number;child_ages:number[];pets:number;pet_notes:string;days:number;styles:string[];purposes:string[];interests:string[];pace:string;budget_per_person:number|null;max_daily_hours:number;walking_limit_minutes:number;accessibility:boolean;dietary:string;avoid:string;accommodation:string;notes:string;auto_recommendations:boolean};
export const defaultBrief:TripBrief={adults:1,seniors:0,children:0,child_ages:[],pets:0,pet_notes:'',days:1,styles:['休闲'],purposes:[],interests:[],pace:'适中',budget_per_person:null,max_daily_hours:8,walking_limit_minutes:120,accessibility:false,dietary:'',avoid:'',accommodation:'',notes:'',auto_recommendations:true};
export type Assessment={status:string;score:number;summary:string;reasons:string[];needs_confirmation:boolean;acknowledged:boolean;fingerprint:string;suggestion?:{text:string;to_day:number;requires_extend:boolean}|null};
export type DayPlan={day:number;date:string;stops:Plan['stops'];legs:Plan['legs'];finish_time:string;warnings:string[];assessment:Assessment};
export type TripWeather={source:string;source_url:string;fetched_at?:string;message?:string;days?:{day:number;date:string;available:boolean;description?:string;temperature_max?:number;temperature_min?:number;precipitation_probability?:number;wind_max?:number;advice?:string[];message?:string}[]};
export type Profile={origin_city?:string;city:string;date:string;start_time:string;end_time:string;transport:'walking'|'driving'};
export type WebSource={id:string;title:string;url:string;site?:string;published_date?:string};
export type KnowledgeRecommendations={topic:string;day:number;anchor_ids:string[];choices:{place_id:string;anchor_id:string;distance_m:number;term:string}[];notes?:string[]};
export type Message={turn_id?:string;views?:{page:'map'|'nearby'|'transport'|'itinerary';day:number;label:string;panel?:string}[];kind?:string;day?:number;severity?:string;schedule_signature?:string;sources?:WebSource[];id?:string;role:string;text:string;references?:string[];reference_places?:Place[];engine?:string;attachments?:{title:string;url:string}[]};
export type Plan={start_time?:string;finish_day_offset?:number;raw_legs?:Plan['legs'];boundary_legs?:Plan['legs'];days?:DayPlan[];stops:{day?:number;place_id:string;arrival:string;departure:string;arrival_day_offset?:number;departure_day_offset?:number;minutes:number;transport_pending?:boolean;suggested_minutes?:number;duration_source?:string;duration_reason?:string;not_before?:string;wait_minutes?:number;kind?:string;counts_toward_load?:boolean;load_category?:string}[];legs:{from_id:string;to_id:string;points:number[][];source:string;duration_s:number|null;distance_m:number|null;duration_minutes?:number;buffer_minutes?:number;mode?:string}[];walking_m:number;finish_time:string;warnings:string[];status:string;transport:string};
export type Proposal={id:string;profile:Profile;stop_ids:string[];confirm:boolean;summary:string};
export type VisitSuggestion={city?:string;id:string;day:number;goal?:string;status:string;available_slots?:{start:string;end:string;minutes:number}[];choices:{place_id:string;day:number;minutes:number|null;reason:string;distance_m?:number|null}[];place_ids:string[]};
export type Session={knowledge_recommendations?:KnowledgeRecommendations;meal_result_ids?:string[];place_comparison?:{day:number;topic:string;place_ids:string[];places:Place[];group_ids:string[]};visit_recommendations?:VisitSuggestion[];pending_insertions:{id:string;place_id:string;day:number;meal_group_id?:string}[];trip_brief:TripBrief;active_day:number;onboarding_completed:boolean;weather:TripWeather;archive_references:{id:string;title:string}[];nearby_recommendations:{anchor_id?:string;groups?:Record<string,string[]>;notes?:string[]};id:string;revision:number;mode:'live'|'demo';profile:Profile;places:Place[];place_archive:Record<string,Place>;candidate_ids:string[];selected_ids:string[];stop_ids:string[];messages:Message[];plan:Plan|null;confirmed:boolean;pending_change:Proposal|null;last_search:{query:string;near:string;city:string}|null;stop_settings:Record<string,StopSetting>;meal_suggestions:MealGroup[];planning_notes:string[]};
export type BrowseContext={context_token:string;session_id:string;day:number;anchor_id:string;place:Place;places:Place[];groups:Record<string,string[]>;notes:string[];scope_key?:string};
export type Caps={map_configured:boolean;search_configured:boolean;model_configured:boolean;model:string;default_mode:'live'|'demo'};
export const api='/api/v1';
export async function request(path:string,body?:unknown,options:RequestInit={}){
 const response=await fetch(api+path,{...(body===undefined?{cache:'no-store' as RequestCache}:{cache:'no-store' as RequestCache,method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),...options});
 let data;
 try { data=await response.json(); }
 catch { throw new Error(response.status>=500?'服务暂时未能完成操作，请稍后重试；若仍失败，请刷新页面后再试。':'服务返回的数据无法读取，请刷新页面后重试。'); }
 if(!response.ok)throw new Error(typeof data?.detail==='string'?data.detail:data?.detail?.message||'操作未完成，请重试。');
 return data;
}

/** Compatibility at the API boundary, so an older saved trip cannot crash rendering. */
export function normalizeSession(raw:any):Session {
 if(!raw||typeof raw.id!=='string'||!raw.profile||typeof raw.profile!=='object')
  throw new Error('会话数据不完整，请重启后端后恢复最新状态。');
 const asArray=(v:any)=>Array.isArray(v)?v:[];
 const archive:Record<string,Place>={};
 const place=(p:any):Place|null=>{
  if(!p||typeof p.id!=='string'||!Array.isArray(p.location)||p.location.length!==2||!p.location.every((n:any)=>typeof n==='number'&&Number.isFinite(n)))return null;
  return {...p,name:typeof p.name==='string'?p.name:'地点',category:typeof p.category==='string'?p.category:'地点',
          address:typeof p.address==='string'?p.address:'',source:typeof p.source==='string'?p.source:'待核实',
          opening:p.opening||null,rating:p.rating||null,cost:p.cost||null,suggested_minutes:p.suggested_minutes||60};
 };
 const archived=raw.place_archive&&typeof raw.place_archive==='object'?Object.values(raw.place_archive):[];
 for(const p of [...archived,...asArray(raw.places)]){
  const valid=place(p);if(valid)archive[valid.id]=valid;
 }
 const ids=(v:any)=>Array.from(new Set(asArray(v).filter((id:any)=>typeof id==='string'&&archive[id]))) as string[];
 const candidate_ids=ids(Array.isArray(raw.candidate_ids)?raw.candidate_ids:asArray(raw.places).slice(-8).map((p:any)=>p?.id));
 const selected_ids=ids(raw.selected_ids),stop_ids=ids(raw.stop_ids);
 const meal_suggestions=asArray(raw.meal_suggestions).map((g:any)=>({...g,place_ids:ids(g.place_ids)}));
 const active=ids([...asArray(raw.knowledge_recommendations?.choices).map((c:any)=>c.place_id),...asArray(raw.place_comparison?.place_ids),...candidate_ids,...selected_ids,...stop_ids,...meal_suggestions.flatMap((g:any)=>g.place_ids),...asArray(raw.visit_recommendations).flatMap((g:any)=>ids(g.place_ids)),...Object.values(raw.nearby_recommendations?.groups||{}).flat(),...asArray(raw.pending_insertions).map((item:any)=>item.place_id)]);
 const plan=raw.plan&&typeof raw.plan==='object'?{
  ...raw.plan,stops:asArray(raw.plan.stops),legs:asArray(raw.plan.legs).map((l:any)=>({...l,points:asArray(l?.points)})),
  warnings:asArray(raw.plan.warnings),walking_m:raw.plan.walking_m||0
 }:null;
 const profile={city:'',origin_city:'',date:'',start_time:'09:00',end_time:'22:00',transport:'walking',...raw.profile};
 return {...raw,visit_recommendations:asArray(raw.visit_recommendations).map((g:any)=>({...g,choices:asArray(g.choices).filter((c:any)=>archive[c?.place_id])})),pending_insertions:asArray(raw.pending_insertions),trip_brief:{...defaultBrief,...raw.trip_brief},active_day:raw.active_day||1,onboarding_completed:raw.onboarding_completed??(stop_ids.length>0||asArray(raw.messages).length>0),weather:raw.weather||{},archive_references:asArray(raw.archive_references),nearby_recommendations:raw.nearby_recommendations||{},profile,places:active.map(id=>archive[id]).filter(p=>!(p as any).administrative_anchor&&!((/城市中心|行政区划|行政地名|区县级地名|市级地名|省级地名/.test(p.category)||p.type_code?.startsWith('1901')))),place_archive:archive,candidate_ids,selected_ids,stop_ids,
         stop_settings:raw.stop_settings||{},meal_suggestions,planning_notes:asArray(raw.planning_notes),messages:asArray(raw.messages),confirmed:raw.confirmed===true,pending_change:raw.pending_change||null,last_search:raw.last_search||null,plan};
}
