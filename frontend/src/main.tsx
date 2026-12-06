import {ResponsiveDisclosure} from './ResponsiveDisclosure';
import React,{useEffect,useLayoutEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Navigation,Map as MapIcon,Route,Compass,MessageCircle,Utensils,Car,Footprints,MapPin,Search,Send,Square,Plus,X,Check,Bookmark,Clock,Settings2,ChevronUp,ChevronDown,ArrowRight,ArrowLeft,GripVertical,Pencil,GitCompareArrows,RotateCcw,LocateFixed,CheckCircle2,PanelLeftClose,PanelLeftOpen,AlertCircle} from 'lucide-react';
import {MapCanvas} from './MapCanvas';
import {FloatPanel} from './Panels';
import {request,Place,Message,Plan,Session,Profile,StopSetting,TripBrief,BrowseContext} from './types';
import {ComparisonTray,PlaceComparison} from './PlaceComparison';
import {KnowledgeRecommendations,SourceLinks} from './KnowledgeRecommendations';
import {VisitSuggestions} from './VisitSuggestions';
import {PlacePhoto,PlaceInfo,MealGroups} from './PlaceInfo';
import {StopEditor} from './StopEditor';
import {TripSurvey} from './TripSurvey';
import {ArchiveLibrary,DayLoad,ScheduleFeedback} from './PlanningTools';
import {WeatherBadge,NearbyBadge} from './CompactInfo';
import {ArrivalOptions} from './ArrivalOptions';
import {PersonalDock} from './PersonalSpace';
import {ExportMenu} from './ExportMenu';
import {FreeNodeDialog} from './FreeNodeDialog';
import {TransportChain} from './TransportChain';
import {MoveStopDialog} from './MoveStopDialog';
import {visiblePlan,isAdministrative,JourneyBoundaries,timeLabel} from './visiblePlan';
import {AddPlaceDialog,Addition} from './AddPlaceDialog';
import {readStored,writeStored} from './browserStorage';
import {AppBoundary} from './AppBoundary';
import {SessionHistory} from './SessionHistory';
import {normalizeSession} from './types';
import './style.css';
import './ui-refinement.css';

type Page='map'|'itinerary'|'nearby'|'transport';
const nav=[{id:'map',title:'地图规划',icon:MapIcon},{id:'itinerary',title:'行程详情',icon:Route},{id:'nearby',title:'周边推荐',icon:Utensils},{id:'transport',title:'交通安排',icon:Car}] as const;
const transportName=(p:Profile)=>p.transport==='driving'?'驾车':'步行';
function App(){
 const [historyOpen,setHistoryOpen]=useState(false),[surveyOpen,setSurveyOpen]=useState(false),[libraryOpen,setLibraryOpen]=useState(false);
 const surveySeen=useRef(new Set<string>()),loadedFocus=useRef('');
 const storageKey=useRef('xingjian:ui3:unconnected:active-session');
 const [s,setS]=useState<Session|null>(null),[page,setCurrentPage]=useState<Page>('map'),[caps,setCaps]=useState<any>(null);
 const scrollPositions=useRef<Partial<Record<Page,number>>>({});
 const saveScroll=()=>{const el=document.querySelector('.work-area > .itinerary-page,.work-area > .refinement-page,.work-area > .transport-workspace');if(el)scrollPositions.current[pageRef.current]=el.scrollTop};
 useLayoutEffect(()=>{const el=document.querySelector('.work-area > .itinerary-page,.work-area > .refinement-page,.work-area > .transport-workspace');if(el)el.scrollTop=scrollPositions.current[page]||0},[page]);
 const viewEpoch=useRef(0);
 const pageRef=useRef<Page>('map'),pageHistory=useRef<Page[]>([]),inspectorReturn=useRef<'results'|'nearby'|'saved'>('results');
 const [inspector,setInspector]=useState<'results'|'nearby'|'saved'|'detail'>('results');
 function setPage(next:Page){if(pageRef.current!==next){viewEpoch.current++;saveScroll();pageHistory.current.push(pageRef.current);pageHistory.current=pageHistory.current.slice(-40);pageRef.current=next;setCurrentPage(next);history.pushState({...history.state,xingjianPage:next,xingjianChat:false,xingjianSession:stateRef.current?.id,xingjianDepth:pageHistory.current.length},'')}}
 function goBack(){if(history.state?.xingjianDepth>0){history.back();return}const previous=pageHistory.current.pop()||'map';pageRef.current=previous;setCurrentPage(previous)}
 useEffect(()=>{history.replaceState({...history.state,xingjianPage:'map',xingjianChat:false,xingjianDepth:0},'');const restore=(e:PopStateEvent)=>{viewEpoch.current++;saveScroll();const next=(!e.state?.xingjianSession||e.state.xingjianSession===stateRef.current?.id)&&nav.some(n=>n.id===e.state?.xingjianPage)?e.state.xingjianPage:'map';pageRef.current=next;pageHistory.current=pageHistory.current.slice(0,e.state?.xingjianDepth||0);setCurrentPage(next);const point=stateRef.current?.place_archive[e.state?.xingjianFocus];setInspector(e.state?.xingjianInspector==='detail'&&point?'detail':'results');if(point)setFocus(point);mobileRef.current=e.state?.xingjianChat?'chat':'work';setMobileView(mobileRef.current)};addEventListener('popstate',restore);return()=>removeEventListener('popstate',restore)},[]);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [chat,setChat]=useState(window.innerWidth>900),[split,setSplit]=useState(350),[draft,setDraft]=useState(''),[refs,setRefs]=useState<Place[]>([]);
 const [query,setQuery]=useState(''),[focus,setFocus]=useState<Place|null>(null),[tab,setTab]=useState<'latest'|'saved'>('latest'),[candidates,setCandidates]=useState(true),[fit,setFit]=useState(0);
 const [settings,setSettings]=useState(false),[form,setForm]=useState<Profile|null>(null);
 const [anchor,setAnchor]=useState(''),[previews,setPreviews]=useState<Record<string,{base_revision:number;plan:Plan}>>({});
 const [pendingText,setPendingText]=useState(''),[pendingUser,setPendingUser]=useState(''),[status,setStatus]=useState('');
 const [mobile,setMobileView]=useState<'work'|'chat'>('work');const mobileRef=useRef<'work'|'chat'>('work');
 function setMobile(value:'work'|'chat'|((old:'work'|'chat')=>'work'|'chat')){const next=typeof value==='function'?value(mobileRef.current):value;if(next===mobileRef.current)return;viewEpoch.current++;mobileRef.current=next;setMobileView(next);if(window.innerWidth<=700){if(next==='chat')history.pushState({...history.state,xingjianChat:true,xingjianPage:pageRef.current},'');else if(history.state?.xingjianChat)history.back()}}
 const [moveTarget,setMoveTarget]=useState('');
 const [freeAfter,setFreeAfter]=useState<string|null>(null);
 const [recommendationPreview,setRecommendationPreview]=useState<any>(null);
 const [editing,setEditing]=useState<{message:Message;index:number;references:Place[]}|null>(null),[editDraft,setEditDraft]=useState('');
 const [compareSelection,setCompareSelection]=useState<Place[]>([]);const compareTokens=useRef<Record<string,string>>({});
 const [addition,setAddition]=useState<Addition|null>(null);
 const insertionChat=useRef(new Set<string>());
 const [detailLoading,setDetailLoading]=useState(false),[detailError,setDetailError]=useState(''),[browseContext,setBrowseContext]=useState<BrowseContext|null>(null);
 const browseRef=useRef<BrowseContext|null>(null),browseToken=useRef(''),focusGeneration=useRef(0),browseAbort=useRef<AbortController|null>(null);
 const browseScope=(value:Session)=>value.id+':'+value.active_day+':'+JSON.stringify(value.trip_brief);
 const stateRef=useRef<Session|null>(null),running=useRef(false),stream=useRef<EventSource|null>(null),turn=useRef(''),stopRequested=useRef(false),bottom=useRef<HTMLDivElement>(null);
 useEffect(()=>{const dismiss=(e:KeyboardEvent)=>{if(e.key!=='Escape'||e.defaultPrevented)return;if(addition)setAddition(null);else if(moveTarget)setMoveTarget('');else if(freeAfter!==null)setFreeAfter(null);else if(settings)setSettings(false);else if(surveyOpen)setSurveyOpen(false);else if(historyOpen)setHistoryOpen(false);else if(libraryOpen)setLibraryOpen(false);else if(editing){setEditing(null);setEditDraft('')}else if(mobile==='chat')setMobile('work');else if(inspector==='detail'){if(history.state?.xingjianInspector==='detail'&&history.state?.xingjianDepth>0)goBack();else setInspector(inspectorReturn.current);}else return;e.preventDefault()};addEventListener('keydown',dismiss);return()=>removeEventListener('keydown',dismiss)},[addition,moveTarget,freeAfter,settings,surveyOpen,historyOpen,libraryOpen,editing,mobile,inspector]);
 const apply=(raw:Session)=>{
  const v=normalizeSession(raw);
  if(stateRef.current&&v.id!==stateRef.current.id){scrollPositions.current={};pageHistory.current=[];pageRef.current='map';setCurrentPage('map');history.replaceState({...history.state,xingjianPage:'map',xingjianChat:false,xingjianSession:v.id,xingjianDepth:0},'');setMobile('work');setEditing(null);setEditDraft('');setCompareSelection([]);compareTokens.current={}}
  const resetFocus=!!stateRef.current&&(v.id!==stateRef.current.id||v.profile.city!==stateRef.current.profile.city||v.active_day!==stateRef.current.active_day);
  if(stateRef.current&&(v.id!==stateRef.current.id||v.profile.city!==stateRef.current.profile.city||JSON.stringify(v.stop_ids)!==JSON.stringify(stateRef.current.stop_ids)||v.active_day!==stateRef.current.active_day)){setQuery('');browseAbort.current?.abort();browseRef.current=null;setBrowseContext(null);browseToken.current='';loadedFocus.current=''}
  stateRef.current=v;setS(v);writeStored(storageKey.current,v.id);
  setRefs(old=>old.filter(p=>v.places.some(x=>x.id===p.id)));
  setFocus(old=>!resetFocus&&old?(browseRef.current?.scope_key===browseScope(v)?browseRef.current.places.find(p=>p.id===old.id):null)||v.place_archive[old.id]||null:null);
  setAnchor(old=>v.places.some(p=>p.id===old)?old:v.stop_ids.find(id=>!isAdministrative(v.place_archive[id])&&(v.stop_settings[id]?.day||1)===v.active_day)||v.selected_ids.find(id=>!isAdministrative(v.place_archive[id]))||v.candidate_ids.find(id=>!isAdministrative(v.place_archive[id]))||'');
 };
 useEffect(()=>{let active=true;(async()=>{try{
  const c=await request('/capabilities');if(!active)return;
  if(c.app!=='travel-agent'||c.ui_protocol!==11||!c.storage_id)throw new Error('当前后端需要更新：请重新运行出行项目启动脚本。');
  setCaps(c);storageKey.current='xingjian:ui3:'+c.storage_id+':active-session';
  const listing=await request('/conversations');
  const id=readStored(storageKey.current),freshRequested=new URLSearchParams(location.search).get('fresh')==='1';
  const entry=(listing.sessions||[]).find((item:any)=>item.id===id&&item.recoverable);
  let v;
  if(entry&&!freshRequested){
   try{v=await request('/conversations/'+entry.id)}catch{v=await request('/conversations',{mode:c.default_mode})}
  }else v=await request('/conversations',{mode:c.default_mode});
  if(freshRequested){const url=new URL(location.href);url.searchParams.delete('fresh');history.replaceState(null,'',url.toString())}
  if(active){apply(v);if(v.meal_suggestions?.some((group:any)=>group.needs_refresh)){await run(async()=>{const updated=await request('/conversations/'+v.id+'/refresh-derived',{expected_revision:v.revision});if(active)apply(updated)})}}
 }catch(e){if(active)setError((e as Error).message)}})();return()=>{active=false;stream.current?.close()};},[]);
 useEffect(()=>{if(!addition&&s?.pending_insertions.length){const item=s.pending_insertions.find(item=>!insertionChat.current.has(item.id));if(!item)return;const place=s.place_archive[item.place_id];if(place){setError('');setAddition({place,day:item.day,meal_group_id:item.meal_group_id,pending_id:item.id})}}},[s?.id,s?.revision,addition]);
 useEffect(()=>{if(s&&!s.onboarding_completed&&!surveySeen.current.has(s.id)){surveySeen.current.add(s.id);setSurveyOpen(true)}},[s?.id]);
 useEffect(()=>{browseAbort.current?.abort();browseRef.current=null;browseToken.current='';setBrowseContext(null);setDetailError('');loadedFocus.current='';},[s?.id,s?.active_day,JSON.stringify(s?.trip_brief)]);
 useEffect(()=>()=>{browseAbort.current?.abort();focusGeneration.current++},[]);
 useEffect(()=>{if(focus&&s&&(!focus.details_loaded||s.trip_brief.auto_recommendations)){const key=browseScope(s)+':'+focus.id;if(loadedFocus.current!==key){loadedFocus.current=key;loadFocus(focus)}}},[focus?.id,busy,s?.id,JSON.stringify(s?.trip_brief)]);
 useEffect(()=>{bottom.current?.scrollIntoView({behavior:'smooth',block:'end'});},[s?.messages,pendingText,status,chat]);
 useEffect(()=>{if(!notice)return;const t=setTimeout(()=>setNotice(''),4500);return()=>clearTimeout(t)},[notice]);
 function current(){if(!stateRef.current)throw new Error('正在连接服务');return stateRef.current}
 async function run(fn:()=>Promise<void>){
  if(running.current)return;running.current=true;setRecommendationPreview(null);setBusy(true);setError('');
  try{await fn()}catch(e){setError((e as Error).message)}finally{running.current=false;setBusy(false)}
 }
 async function refresh(){await run(async()=>{apply(await request('/conversations/'+current().id));setNotice('已恢复最新行程')})}
 async function fresh(mode=s?.mode||'demo'){
  if(mode==='live'&&(!caps?.map_configured||!caps?.search_configured)){setError('请先配置高德网页与 Web服务 Key');return}
  await run(async()=>{apply(await request('/conversations',{mode}));setRefs([]);setFocus(null);setPreviews({});setPage('map');setNotice('已开始新计划')});
 }
 async function search(q=query,near=''){
  if(!q.trim())return;
  await run(async()=>{
   const v=current();
   const r=await request('/conversations/'+v.id+'/places?q='+encodeURIComponent(q)+'&city='+encodeURIComponent(v.profile.city)+(near?'&near='+encodeURIComponent(near):''));
   apply(r.state);setTab('latest');setInspector('results');setCandidates(true);setPreviews({});
   setNotice(r.results.length?'已替换为本轮 '+r.results.length+' 个候选':'没有找到地点，上轮候选已清空');
  });
 }
 async function select(p:Place,want=true,reference=false){
  await run(async()=>{const v=current();
   if(!v.selected_ids.includes(p.id)||!want)apply(await request('/conversations/'+v.id+'/selection',{expected_revision:v.revision,place_id:p.id,selected:want,context_token:browseToken.current}));
   if(reference){setRefs(old=>old.some(x=>x.id===p.id)?old:[...old,p].slice(0,8));setChat(true);setMobile('chat')}
   else setNotice(want?'已暂存，后续搜索会保留这个地点':'已取消暂存');
  });
 }
 async function revise(ids:string[],profile?:Profile,stopSettings?:Record<string,StopSetting>,briefPatch?:Partial<TripBrief>){
  await run(async()=>{const v=current();
   const updated=await request('/conversations/'+v.id+'/revisions',{expected_revision:v.revision,stop_ids:ids,profile:profile||v.profile,stop_settings:stopSettings,brief_patch:briefPatch,context_token:browseToken.current});
   apply(updated);setPreviews({});setSettings(false);setSurveyOpen(false);loadedFocus.current='';
   setNotice('已保存修改，地图与行程时间同步更新');
   if(!v.onboarding_completed||updated.profile.city!==v.profile.city)setPage('map');else if(stopSettings||briefPatch||profile){setPage('itinerary');setMobile('work')}
  });
 }
 function add(p:Place){if(s&&!s.stop_ids.includes(p.id)){setError('');const choice=s.visit_recommendations?.flatMap(g=>g.choices).find(c=>c.place_id===p.id);setAddition({place:p,day:choice?.day||s.active_day,context_token:browseToken.current})}}
 function move(i:number,j:number){if(!s||j<0||j>=dayIds.length)return;const order=[...dayIds];order.splice(j,0,order.splice(i,1)[0]);let cursor=0;revise(s.stop_ids.map(id=>dayIds.includes(id)?order[cursor++]:id))}

 async function confirm(accept=true){
  await run(async()=>{const v=current();const updated=await request('/conversations/'+v.id+'/confirmation',{expected_revision:v.revision,proposal_id:v.pending_change?.id||'',accept});apply(updated);setPreviews({});setNotice(accept?'已标记当前安排，仍可随时修改':'已取消修改');if(accept&&updated.confirmed)setPage('itinerary')});
 }
 function profileForm(){if(s){setForm({...s.profile});setSettings(true)}}
 async function send(text=draft,editMessageId=''){
  if(editing&&!editMessageId){setNotice('请先保存或取消正在编辑的消息');return}
  if(!text.trim()||running.current||!s)return;
  if(editMessageId)setRecommendationPreview({active_day:s.active_day,visit_recommendations:[],meal_suggestions:[],meal_result_ids:[],place_comparison:null,places:[]});
  const initialView=viewEpoch.current;
  const canNavigate=()=>viewEpoch.current===initialView;
  turn.current='';stopRequested.current=false;
  running.current=true;setBusy(true);setError('');setStatus('正在理解你的安排…');setPendingText('');setPendingUser(text);
  try{
   const v=current(),r=await request('/conversations/'+v.id+'/turns',{text,edit_message_id:editMessageId,references:(editMessageId?(editing?.references||[]):refs.length?refs:focus?[focus]:[]).map(p=>({kind:'place',ref_id:p.id})),context_token:editMessageId?'':browseToken.current,expected_revision:v.revision,client_request_id:crypto.randomUUID()});
   if(!editMessageId)setDraft('');
   turn.current=r.turn_id;
   const es=new EventSource('/api/v1/turns/'+r.turn_id+'/events');
   stream.current=es;
   let committed=false, recovering=false, reconnecting=false;
   let recoveryTimer:ReturnType<typeof setTimeout>|undefined;
   let focusResult:Place|null=null;
   const seen=new Set<string>();
   const active=()=>stream.current===es;
   const clearRecovery=()=>{clearTimeout(recoveryTimer);recoveryTimer=undefined};
   const finish=()=>{
    if(!active())return;
    clearRecovery();es.close();stream.current=null;turn.current='';running.current=false;
    setRecommendationPreview(null);setBusy(false);setStatus('');setPendingText('');setPendingUser('');
   };
   const applyCommitted=(next:Session)=>{
    committed=true;apply(next);setRefs([]);setPreviews({});
    if(editMessageId){setEditing(null);setEditDraft('');setNotice('已从编辑处重新生成，后续旧内容已替换')}
    if(next.pending_change){setChat(true);setNotice('有一项行程修改等待你确认')}
    if(canNavigate()&&next.last_search&&JSON.stringify(next.candidate_ids)!==JSON.stringify(v.candidate_ids)){
     setTab('latest');setInspector('results');setCandidates(true);
    }
   };
   const recover=async()=>{
    if(!active()||recovering)return;
    recovering=true;
    try{
     const latest=normalizeSession(await request('/conversations/'+v.id));
     if(!active()||!reconnecting)return;
     if(latest.messages.some(message=>message.turn_id===r.turn_id)){
      if(!committed||latest.revision>current().revision)applyCommitted(latest);
      finish();setNotice('已恢复本轮回复和最新行程');
     }else if(es.readyState===EventSource.CLOSED){
      finish();
      if(!committed){if(!editMessageId)setDraft(text);setError('本轮连接已结束。请查看最新行程后再重试。')}
     }
    }catch{
     if(active()&&reconnecting&&es.readyState===EventSource.CLOSED){
      finish();
      if(!committed){if(!editMessageId)setDraft(text);setError('连接暂未恢复。请在网络恢复后刷新行程，核对本轮状态。')}
     }
    }finally{recovering=false}
   };
   const noteConnection=()=>{
    if(!active()||!reconnecting)return;
    reconnecting=false;clearRecovery();setStatus('已重新连接，正在接收本轮结果…');
   };
   es.onopen=noteConnection;
   es.addEventListener('update',raw=>{
    if(!active())return;
    noteConnection();
    const e=JSON.parse((raw as MessageEvent).data);if(seen.has(e.event_id))return;seen.add(e.event_id);
    if(e.type==='recommendations.preview')setRecommendationPreview(e.payload);
    if(e.type==='conversation.rewound'){browseAbort.current?.abort();focusGeneration.current++;setFocus(null);setBrowseContext(null);browseRef.current=null;browseToken.current='';loadedFocus.current='';setPreviews({});setRecommendationPreview(null);setCompareSelection([]);compareTokens.current={};setAddition(null);setRefs([])}
    if(e.type==='task.progress')setStatus(e.payload.message);
    if(e.type==='workspace.navigate'&&['map','itinerary','nearby','transport'].includes(e.payload.page)){
     if(canNavigate()){
      setPage(e.payload.page);setMobile('work');
      if(e.payload.panel==='results'){setFocus(null);setInspector('results');setCandidates(true)}
      else if(e.payload.page==='map'&&focusResult)pick(focusResult);
      if(e.payload.phase==='committed'&&e.payload.reason)setNotice(e.payload.reason);
     }else setNotice('本轮结果已就绪，可从对话打开');
    }
    if(e.type==='turn.started')setStatus(e.payload.message);
    if(e.type==='assistant.text.delta')setPendingText(e.payload.text);
    if(e.type==='itinerary.committed')applyCommitted(e.payload.state);
    if(e.type==='map.focus'){
     focusResult=stateRef.current?.place_archive[e.payload.place_id]||null;
     if(focusResult&&canNavigate()&&pageRef.current==='map')setFocus(focusResult);
    }
    if(e.type==='turn.failed'){setError(e.payload.message);if(!editMessageId)setDraft(text);finish()}
    if(e.type==='turn.completed')finish();
   });
   es.onerror=()=>{
    if(!active())return;
    reconnecting=true;setStatus('连接中断，正在恢复本轮回复…');
    if(es.readyState===EventSource.CLOSED){clearRecovery();void recover()}
    else if(recoveryTimer===undefined)recoveryTimer=setTimeout(()=>{recoveryTimer=undefined;void recover()},12000);
   };
   if(stopRequested.current)await stop();
  }catch(e){
   setError((e as Error).message);turn.current='';running.current=false;
   setBusy(false);setStatus('');setRecommendationPreview(null);setPendingUser('');
  }
 }
 async function stop(){
  stopRequested.current=true;setStatus('正在停止…');
  if(!turn.current)return;
  try{await request('/turns/'+turn.current+'/cancel')}
  catch(e){stopRequested.current=false;setError((e as Error).message);setStatus('仍在接收本轮结果…')}
 }
 function pick(p:Place){if(!p)return;viewEpoch.current++;const inMap=pageRef.current==='map';if(inspector!=='detail')inspectorReturn.current=inspector;if(inMap&&inspector!=='detail'){pageHistory.current.push('map');history.pushState({...history.state,xingjianPage:'map',xingjianInspector:'detail',xingjianFocus:p.id,xingjianSession:stateRef.current?.id,xingjianDepth:pageHistory.current.length},'')}setFocus(p);setInspector('detail');setCandidates(true);setPage('map');history.replaceState({...history.state,xingjianInspector:'detail',xingjianFocus:p.id},'')}
 async function loadFocus(p:Place){
  const v=stateRef.current;if(!v)return;
  const scope=browseScope(v),generation=++focusGeneration.current;
  browseAbort.current?.abort();const controller=new AbortController();browseAbort.current=controller;
  setDetailLoading(true);setDetailError('');
  try{
   const result=await request('/conversations/'+v.id+'/browse/'+encodeURIComponent(p.id)+(browseToken.current?'?context_token='+encodeURIComponent(browseToken.current):''),undefined,{signal:controller.signal});
   if(generation!==focusGeneration.current||!stateRef.current||browseScope(stateRef.current)!==scope)return;
   if(!result?.place||!Array.isArray(result.places))throw new Error('地点预览未完成，请重试');
   const context={...result,scope_key:scope} as BrowseContext;browseRef.current=context;browseToken.current=context.context_token;setBrowseContext(context);setFocus(old=>old?.id===p.id?context.place:old);
  }catch(e){if((e as Error).name!=='AbortError'&&generation===focusGeneration.current)setDetailError((e as Error).message)}finally{if(generation===focusGeneration.current)setDetailLoading(false)}
 }

 async function switchDay(day:number){await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/active-day',{expected_revision:v.revision,day}));setFocus(null);loadedFocus.current=''})}
 async function refreshMeals(){await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/refresh-derived',{expected_revision:v.revision}));setNotice('已按当前路线更新餐饮推荐');setPage('nearby');setMobile('work')})}
 async function applySegment(pid:string,mode:'walking'|'driving'){await revise(current().stop_ids,undefined,{[pid]:{transport:mode}})}
 function discussSegment(from:Place,to:Place){setRefs([from,to]);setDraft('帮我比较 '+from.name+' 到 '+to.name+' 这一段的出行方式');setChat(true);setMobile('chat')}
 async function refreshWeather(){await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/weather',{expected_revision:v.revision}))})}
 async function respondLoad(action:'accept'|'move'){await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/day-load',{expected_revision:v.revision,day:v.active_day,action}));setPreviews({});setPage('itinerary');setMobile('work')})}
 async function archiveTrip(){await run(async()=>{const v=current();await request('/conversations/'+v.id+'/archive',{expected_revision:v.revision});setNotice('已收藏这份行程，可以在左下角收藏中查看和引用')})}
 async function referenceArchive(id:string){await run(async()=>{const v=await request('/conversations',{mode:s?.mode||'demo',reference_archive_id:id});apply(v);setRefs([]);setFocus(null);setPreviews({});setPage('map');setSurveyOpen(true)})}

 function chooseMeal(kind:string,pid:string){const v=current(),group=v.meal_suggestions.find(g=>g.id===kind),place=v.place_archive[pid];if(!place)return;setError('');setAddition({place,day:group?.day||1,meal_group_id:kind})}
 async function confirmAddition(day:number,position:'start'|'after',afterId:string,kind:'visit'|'meal'|'rest'){
  if(!addition)return;const intent=addition;
  await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/insert-stop',{expected_revision:v.revision,place_id:intent.place.id,day,position,after_id:afterId,kind,meal_group_id:intent.meal_group_id||'',pending_id:intent.pending_id||'',context_token:intent.context_token||''}));setAddition(null);setFocus(intent.place);setPreviews({});setNotice('已按选择的位置加入，路线和时间已重算');setPage('itinerary');setMobile('work')});
 }
 function discussAddition(){if(!addition)return;const item=addition;if(item.pending_id)insertionChat.current.add(item.pending_id);const meal=s?.meal_suggestions.find(g=>g.id===item.meal_group_id);setAddition(null);setRefs([item.place]);setDraft('把'+item.place.name+(meal?'作为'+meal.label:'')+'加入第'+item.day+'天，放在');setChat(true);setMobile('chat')}
 async function cancelAddition(){if(addition?.pending_id){const pending=addition.pending_id;await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/cancel-insertion',{expected_revision:v.revision,pending_id:pending}));setAddition(null)})}else setAddition(null)}
 const names=(ids:string[])=>ids.map(id=>s?.place_archive[id]?.name||'地点').join(' → ');
 const visible=s?(tab==='latest'?s.candidate_ids:s.selected_ids).map(id=>s.place_archive[id]).filter(Boolean):[];
 const suggestionSession:Session|null=s&&recommendationPreview?{...s,active_day:recommendationPreview.active_day||s.active_day,knowledge_recommendations:recommendationPreview.knowledge_recommendations,meal_result_ids:recommendationPreview.meal_result_ids,place_comparison:recommendationPreview.place_comparison,visit_recommendations:recommendationPreview.visit_recommendations||[],meal_suggestions:recommendationPreview.meal_suggestions||[],place_archive:{...s.place_archive,...Object.fromEntries((recommendationPreview.places||[]).map((p:Place)=>[p.id,p]))}}:s;
 function chooseVisit(place:Place,day:number){setError('');setAddition({place,day})}
 const dayIds=s?s.stop_ids.filter(id=>(s.stop_settings[id]?.day||1)===s.active_day&&!isAdministrative(s.place_archive[id])):[];
 const daily=s?.plan?.days?.find(d=>d.day===s.active_day);
 const rawDayPlan=s?.plan?{...s.plan,...daily,stops:daily?.stops||s.plan.stops.filter(stop=>(stop.day||1)===s.active_day),legs:daily?.legs||s.plan.legs.filter(leg=>dayIds.includes(leg.from_id)&&dayIds.includes(leg.to_id))}:null;
 const dayPlan=s?visiblePlan(s,rawDayPlan):null;
 const activeBrowse=s&&browseContext?.scope_key===browseScope(s)?browseContext:null;
 const placeLookup={...s?.place_archive,...Object.fromEntries((activeBrowse?.places||[]).map(p=>[p.id,p]))};
 const nearby=activeBrowse?{anchor_id:activeBrowse.anchor_id,groups:activeBrowse.groups,notes:activeBrowse.notes}:s?.nearby_recommendations||{};
 const mapPlaces=s?Array.from(new Map([...s.places.filter(p=>!s.stop_ids.includes(p.id)||dayIds.includes(p.id)||s.selected_ids.includes(p.id)),...(activeBrowse?.places||[]),...(focus?[focus]:[])].map(p=>[p.id,placeLookup[p.id]||p])).values()):[];

 function toggleCompare(p:Place){setCompareSelection(old=>{if(old.some(v=>v.id===p.id)){delete compareTokens.current[p.id];return old.filter(v=>v.id!==p.id)}if(old.length>=4){setNotice('一次可对比2–4个地点');return old}compareTokens.current[p.id]=browseToken.current;return [...old,p]})}
 async function comparePlaces(topic:'general'|'lunch'|'dinner'){
  await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/compare-places',{expected_revision:v.revision,place_ids:compareSelection.map(p=>p.id),day:v.active_day,topic,context_tokens:Array.from(new Set(Object.values(compareTokens.current).filter(Boolean)))}));setPage('nearby');setMobile('work');setCompareSelection([]);compareTokens.current={};setPreviews({})})
 }
 function card(p:Place){
  return <article className={'place-card '+(focus?.id===p.id?'focused':'')} key={p.id} draggable onDragStart={e=>e.dataTransfer.setData('text/place-id',p.id)}>
   <PlacePhoto place={p} compact/><button className="place-main" onClick={()=>pick(p)}><span className="place-symbol"><MapPin size={18}/></span><span><b>{p.name}</b><small>{p.category.split(';')[0]} · {p.address||p.source}</small></span></button>
   <p className="place-preview">{p.description||p.category.replaceAll(';',' · ')+'；点击查看介绍、图片和攻略入口'}</p><small className="place-personal-reason">{p.recommendation_reasons?.slice(0,2).join('；')}</small><small className="place-price">{p.cost?'参考人均 ¥'+p.cost+' · ':''}{p.ticket_price?'门票 '+p.ticket_price:'门票待核实'}</small>
   <div className="place-actions"><button disabled={busy} className={compareSelection.some(v=>v.id===p.id)?'active':''} aria-label={'对比 '+p.name} onClick={()=>toggleCompare(p)}><GitCompareArrows size={14}/>对比</button><button aria-label={'暂存 '+p.name} disabled={busy} className={s?.selected_ids.includes(p.id)?'active':''} onClick={()=>select(p,!s?.selected_ids.includes(p.id))}><Bookmark size={14}/>{s?.selected_ids.includes(p.id)?'已暂存':'暂存'}</button><button disabled={busy} onClick={()=>select(p,true,true)}><MessageCircle size={14}/>问助手</button><button disabled={busy||s?.stop_ids.includes(p.id)} onClick={()=>add(p)}><Plus size={14}/>{s?.stop_ids.includes(p.id)?'已在行程':'加入'}</button></div>
  </article>
 }
 const proposal=s?.pending_change;
 return <div className="app">
  <header className="topbar"><button className="brand" onClick={()=>setPage('map')}><span><Navigation size={23}/></span><strong>行间</strong><small>旅行规划空间</small></button>
   <div className="progress"><span>地点与灵感</span><i/><span className="current">随时调整安排</span><i/><span>地图与行程同步</span></div>
   <div className="top-actions"><button className="outline" disabled={busy||!s} onClick={()=>setSurveyOpen(true)} aria-label="出行偏好"><Settings2 size={16}/><span>出行偏好</span></button>{s&&<ExportMenu id={s.id} revision={s.revision}/>}<select aria-label="数据模式" value={s?.mode||'demo'} disabled={busy||!s} onChange={e=>fresh(e.target.value as 'live'|'demo')}><option value="live">真实地图</option><option value="demo">演示模式</option></select><button aria-label="新计划" className="outline" disabled={busy||!s} onClick={()=>fresh()}><Plus size={15}/><span>新计划</span></button></div>
  </header>
  {error&&<div className="error-banner" role="alert"><AlertCircle size={16}/><span>{error}</span><button disabled={busy} onClick={refresh}>恢复最新状态</button><button onClick={()=>setError('')} aria-label="关闭提示"><X size={16}/></button></div>}
  {notice&&<div className="toast" role="status"><Check size={15}/>{notice}</div>}
  <div className="workspace">
   <nav className="rail" aria-label="工作区导航">{nav.map(n=><button key={n.id} aria-current={page===n.id?'page':undefined} className={page===n.id?'active':''} onClick={()=>{setPage(n.id);setMobile('work')}}><n.icon size={20}/><span>{n.title}</span></button>)}<div className="rail-bottom"><button className={chat?'active':''} onClick={()=>{setChat(!chat);setMobile(mobile==='chat'?'work':'chat')}}><MessageCircle size={20}/><span>规划助手</span></button></div></nav>
   <aside className={'chat-panel '+(chat?'shown':'')+' '+(mobile==='chat'?'mobile-chat':'')} style={{width:split}}>
    <div className="chat-head"><span className="assistant-avatar"><Compass size={22}/></span><div><b>一起，边聊边安排</b><small>随时修改，安排同步到每个视图</small></div><button aria-label="收起对话" onClick={()=>{setChat(false);setMobile('work')}}><PanelLeftClose size={18}/></button></div>
    <div className="messages">
     {!s?.messages.length&&<div className="welcome"><span className="welcome-icon"><Compass size={43} strokeWidth={1}/></span><h2>从一个想法，<br/>慢慢排成旅程。</h2><p>告诉我城市、日期和兴趣。<br/>地点、用餐、时间和交通，<br/>都可以随时修改。</p>{['帮我找适合这次旅行的景点','比较一下往返交通和附近美食'].map(t=><button disabled={busy||!s} key={t} onClick={()=>send(t)}>{t}<ArrowRight size={14}/></button>)}</div>}
     {s?.messages.slice(0,busy&&editing?editing.index+1:undefined).map((m,i)=>m.kind==='day_feedback'||m.engine==='日程评价'?<ScheduleFeedback key={m.id||i} day={m.day||1} text={m.text} severity={m.severity} busy={busy} onView={()=>{switchDay(m.day||1);setPage('itinerary');setMobile('work')}}/>:<div className={'message '+m.role} key={m.id||i}><div className="message-heading"><small>{m.role==='user'?'你':'行间助手'}</small>{m.role==='user'&&m.id&&<button aria-label={'编辑消息 '+(i+1)} disabled={busy} onClick={()=>{setEditing({message:m,index:i,references:(m.references||[]).map(id=>m.reference_places?.find(p=>p.id===id)||s?.place_archive[id]).filter(Boolean) as Place[]});setEditDraft(m.text)}}><Pencil size={13}/><span>编辑</span></button>}</div>{m.references?.length&&editing?.index!==i?<div className="message-refs">{m.references.map(id=>{const p=s.place_archive[id]||m.reference_places?.find(x=>x.id===id);return <button key={id} disabled={busy||!p} onClick={()=>p&&select(p,true,true)}><MapPin size={12}/>{p?.name||'历史地点'}</button>})}</div>:null}{editing?.index===i?<div className="message-edit">{!!editing.references.length&&<div className="message-edit-refs">{editing.references.map(p=><button key={p.id} disabled={busy} aria-label={'移除引用 '+p.name} onClick={()=>setEditing(old=>old?{...old,references:old.references.filter(v=>v.id!==p.id)}:null)}><MapPin size={12}/>{p.name}<X size={12}/></button>)}</div>}<textarea aria-label="编辑消息内容" value={editDraft} disabled={busy} onChange={e=>setEditDraft(e.target.value)}/><small>保存后，这条消息之后的回复、推荐和计划变更会被替换。</small><div><button className="outline" disabled={busy} onClick={()=>{setEditing(null);setEditDraft('')}}>取消编辑</button><button className="primary" disabled={busy||!editDraft.trim()} onClick={()=>send(editDraft,editing.message.id)}>保存并重新生成</button></div></div>:<p>{m.text}</p>}<SourceLinks sources={m.sources}/>{!!m.views?.length&&<div className="message-refs result-views">{m.views.filter(v=>v.day<=s.trip_brief.days).map(v=><button className="outline" key={v.page+v.day} disabled={busy} onClick={async()=>{if(v.day!==s.active_day){await switchDay(v.day);if(stateRef.current?.active_day!==v.day)return}setPage(v.page);setMobile('work');if(v.panel==='results'){setInspector('results');setCandidates(true)}}}>第 {v.day} 天 · {v.label}<ArrowRight size={12}/></button>)}</div>}{m.attachments?.filter(a=>a.url.startsWith('/api/v1/')).map(a=><a className="chat-download" key={a.url} href={a.url}>{a.title}</a>)}</div>)}
     {pendingUser&&<div className="message user"><small>你</small><p>{pendingUser}</p></div>}
     {pendingText&&<div className="message assistant"><small>行间助手</small><p>{pendingText}</p></div>}
     {status&&<div className="working" role="status"><span/>{status}</div>}
     {recommendationPreview&&page!=='nearby'&&(
      recommendationPreview.visit_recommendations?.some((group:{choices:unknown[]})=>group.choices.length)||
      recommendationPreview.meal_suggestions?.some((group:{place_ids:string[]})=>group.place_ids.length)||
      recommendationPreview.knowledge_recommendations?.choices.length||
      recommendationPreview.place_comparison?.places.length
     )?<button className="text-link" onClick={()=>{setPage('nearby');setMobile('work')}}>查看已找到的备选<ArrowRight size={12}/></button>:null}
     {proposal&&<section className="confirmation-card"><span className="eyebrow">等待你的确认</span><h3>{proposal.confirm?'确定当前行程':'行程修改提议'}</h3><p>{proposal.summary}</p><dl><dt>日期</dt><dd>{proposal.profile.date||'尚未填写'}</dd><dt>时间</dt><dd>{proposal.profile.start_time}—{proposal.profile.end_time}</dd><dt>交通</dt><dd>{transportName(proposal.profile)}</dd></dl><p className="proposal-stops">{names(proposal.stop_ids)||'清空站点'}</p><small>确认前，地图和已保存安排保持不变。</small><div><button className="primary" disabled={busy} onClick={()=>confirm()}>确认并同步</button><button disabled={busy} onClick={()=>confirm(false)}>取消修改</button></div></section>}
     <div ref={bottom}/>
    </div>
    <div className="composer" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const aid=e.dataTransfer.getData('text/trip-archive-id');if(aid){const title=e.dataTransfer.getData('text/trip-archive-title');run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/reference',{expected_revision:v.revision,archive_id:aid}));setDraft('参考收藏「'+title+'」，');setChat(true)});return}const p=placeLookup[e.dataTransfer.getData('text/place-id')];if(p)select(p,true,true)}}>
     {refs.length>0&&<div className="reference-chips">{refs.map(p=><span key={p.id}><MapPin size={12}/>{p.name}<button aria-label={'移除引用 '+p.name} onClick={()=>setRefs(refs.filter(x=>x.id!==p.id))}><X size={12}/></button></span>)}</div>}
     <textarea aria-label="出行需求" placeholder={proposal?'可以直接回复“确认”，或继续调整…':refs.length?'围绕这些地点，想问些什么？':'例如：把开始时间改成 10:00'} value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send()}}}/>
     <div><small>拖入地点 · Enter 发送</small>{busy&&pendingUser?<button className="send" onClick={stop} aria-label="停止生成"><Square size={17}/></button>:<button className="send" onClick={()=>send()} disabled={busy||!draft.trim()||!s} aria-label="发送消息"><Send size={17}/></button>}</div>
    </div>
   </aside>
   {chat&&<div role="separator" tabIndex={0} aria-label="调整聊天宽度" aria-orientation="vertical" className="splitter" onKeyDown={e=>{if(e.key==='ArrowLeft')setSplit(Math.max(280,split-20));if(e.key==='ArrowRight')setSplit(Math.min(560,split+20))}} onPointerDown={e=>e.currentTarget.setPointerCapture(e.pointerId)} onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))setSplit(Math.min(560,Math.max(280,e.clientX-82)))}}/>}
   <section className={'work-area '+(mobile==='chat'?'mobile-hidden':'')}>
    <header className="work-head"><div className="page-title"><button className="module-back" aria-label="返回上一模块" disabled={page==='map'&&!pageHistory.current.length} onClick={goBack}><ArrowLeft size={17}/><span>返回</span></button><button className="chat-toggle" aria-label="打开规划助手" onClick={()=>{setChat(!chat);setMobile('chat')}}>{chat?<PanelLeftClose size={18}/>:<PanelLeftOpen size={18}/>}</button><div><h1>{nav.find(n=>n.id===page)?.title}</h1><p>{s?(s.profile.city||'目的地待确定'):'正在连接'}<span> / </span>{s?.profile.date||'日期待确定'}<span> / </span><b className={s?.confirmed?'confirmed':'draft'}>{s?.confirmed?'已标记的安排':'随时可调整'}</b></p></div></div><ResponsiveDisclosure label="行程操作" className="work-actions-menu"><div className="work-actions"><button onClick={profileForm} disabled={busy||!s} className="outline"><Settings2 size={15}/>行程设置</button>{s?.stop_ids.length&&!s.confirmed?<button className="primary" disabled={busy} onClick={()=>confirm()}><Check size={15}/>标记当前安排</button>:s?.confirmed?<span className="confirmed-tag"><CheckCircle2 size={15}/>已同步</span>:null}</div></ResponsiveDisclosure></header>
    {s&&<div className="day-bar"><div>{Array.from({length:s.trip_brief.days},(_,i)=><button key={i} className={s.active_day===i+1?'active':''} disabled={busy} onClick={()=>switchDay(i+1)}>第 {i+1} 天{ s.plan?.days?.[i]?.date&&<small>{s.plan.days[i].date.slice(5)}</small>}</button>)}</div><div className="day-bar-tools"><NearbyBadge anchor={focus} groups={nearby.anchor_id===focus?.id?nearby.groups||{}:{}} places={placeLookup} onPick={pick} onExpand={()=>{setPage('map');setInspector('nearby');setCandidates(true)}}/><WeatherBadge session={s} busy={busy} onRefresh={refreshWeather}/><button className="trip-summary" onClick={()=>setSurveyOpen(true)}>{!s.onboarding_completed?'同行与偏好待填写':[(s.trip_brief.adults+s.trip_brief.seniors+s.trip_brief.children)+' 人',s.trip_brief.pets?s.trip_brief.pets+' 宠物':'',s.trip_brief.styles.join(' / ')].filter(Boolean).join(' · ')}</button></div></div>}
    <ComparisonTray places={compareSelection} busy={busy} onRemove={toggleCompare} onCompare={comparePlaces}/>
    {page==='map'?<div className="map-workspace">
     <AppBoundary area="map"><MapCanvas city={s?.profile.city||''} sessionId={s?.id||''} mode={new URLSearchParams(location.search).get('map')==='off'?'demo':s?.mode||'demo'} places={mapPlaces} plan={dayPlan?{...dayPlan,legs:dayPlan.raw_legs||dayPlan.legs}:null} stopIds={dayIds} focus={focus} onSelect={pick} fitVersion={fit}/></AppBoundary>

     <div className="map-tools"><form onSubmit={e=>{e.preventDefault();search()}}><Search size={17}/><input aria-label="搜索地点" placeholder={'搜索'+(s?.profile.city||'城市')+'的景点、餐厅…'} value={query} onChange={e=>setQuery(e.target.value)}/><button disabled={busy||!s||!query.trim()} className="primary">搜索</button></form><button className="map-tool" aria-label="查看全部地点" onClick={()=>{setFocus(null);setFit(fit+1)}}><LocateFixed size={18}/></button><button className="map-tool" onClick={()=>setCandidates(!candidates)}><Bookmark size={17}/>{candidates?'收起面板':'推荐与地点'}</button></div>
     {candidates&&s&&<FloatPanel id="map-inspector-v5" title={inspector==='detail'&&focus?focus.name:inspector==='nearby'?'周边推荐':inspector==='saved'?'暂存地点':'搜索结果'} onClose={()=>setCandidates(false)} onBack={inspector==='detail'?()=>{if(history.state?.xingjianInspector==='detail'&&history.state?.xingjianDepth>0)goBack();else setInspector(inspectorReturn.current)}:undefined} width={368} height={580} initialY={88}>
      <div className="inspector-tabs" role="tablist" aria-label="地点内容"><button role="tab" aria-selected={inspector==='results'} onClick={()=>setInspector('results')}>搜索结果 <small>{s.candidate_ids.length}</small></button><button role="tab" aria-selected={inspector==='nearby'} onClick={()=>setInspector('nearby')}>周边推荐 <small>{Object.values(nearby.groups||{}).flat().length}</small></button><button role="tab" aria-selected={inspector==='saved'} onClick={()=>setInspector('saved')}>暂存 <small>{s.selected_ids.length}</small></button>{focus&&<button role="tab" aria-selected={inspector==='detail'} onClick={()=>setInspector('detail')}>地点名片</button>}</div>
      {inspector==='detail'&&focus?<div className="inspector-detail"><PlaceInfo place={focus} loading={detailLoading}/>{detailError&&<p className="preview-error" role="alert">{detailError}<button className="text-link" onClick={()=>loadFocus(focus)}>重试预览</button></p>}<div className="detail-action-bar">{!focus.virtual&&<button className="outline" disabled={busy} onClick={()=>toggleCompare(focus)}><GitCompareArrows size={14}/>{compareSelection.some(p=>p.id===focus.id)?'取消对比':'加入对比'}</button>}<button className="primary" disabled={busy||s.stop_ids.includes(focus.id)} onClick={()=>add(focus)}><Plus size={15}/>{s.stop_ids.includes(focus.id)?'已加入行程':'加入当天行程'}</button><button className="outline" disabled={busy} onClick={()=>select(focus,true,true)}><MessageCircle size={15}/>带入对话</button></div></div>:inspector==='nearby'?<div className="inspector-nearby">{focus?<><p className="inspector-context">围绕 <b>{focus.name}</b></p>{detailError&&<p className="preview-error">{detailError}</p>}{detailLoading&&<p className="loading-inline" role="status">正在查找附近地点…</p>}{nearby.anchor_id===focus.id&&Object.entries(nearby.groups||{}).map(([kind,ids])=><details key={kind} open className="nearby-section"><summary>{kind==='food'?'周边美食':'周边景点'} <small>{ids.length}</small></summary><div className="inspector-list">{ids.map(id=>placeLookup[id]).filter(Boolean).map(card)}</div></details>)}{nearby.notes?.map((note,i)=><p className="panel-note" key={i}>{note}</p>)}</>:<div className="panel-empty"><MapPin size={26}/><p>先选择一个地点，查看它附近的推荐。</p></div>}</div>:<><p className="panel-note">{inspector==='saved'?'暂存的地点会持续保留，可随时加入行程。':'仅显示最近一次检索；点击地点查看名片。'}</p><div className="inspector-list">{(inspector==='saved'?s.selected_ids:s.candidate_ids).map(id=>s.place_archive[id]).filter(Boolean).map(card)}</div>{!(inspector==='saved'?s.selected_ids:s.candidate_ids).length&&<div className="panel-empty"><Compass size={25}/><p>{inspector==='saved'?'这里还没有暂存地点。':'搜索一个地点，开始探索。'}</p></div>}</>}
     </FloatPanel>}

     <div className="route-capsule"><div><span className="eyebrow">{s?.confirmed?'已确定的主行程':'正在编排的路线'}</span><p>{dayIds.length?names(dayIds):dayPlan?.boundary_legs?.length?'已安排城市间交通，查看行程时间与接驳。':'在地图上选好地点，路线会在这里串起来。'}</p></div><button className="primary" onClick={()=>setPage('itinerary')}>行程详情<ArrowRight size={15}/></button></div>
    </div>:page==='itinerary'?<div className="page-scroll itinerary-page">
     <div className="itinerary-title"><div><span className="eyebrow">YOUR DAY, AT A GLANCE</span><h2>{s?.profile.city||'目的地待确定'} · 第 {s?.active_day||1} 天</h2><p>{dayIds.length} 个站点 · {dayPlan?.start_time||s?.profile.start_time} 出发 · {dayPlan?.legs.length?'按各段交通安排':transportName(s?.profile||{transport:'walking'} as Profile)}</p></div><div><button className="outline" disabled={busy||!s} onClick={()=>setFreeAfter('')}><Plus size={15}/>自由节点</button><button disabled={busy||!s||s.revision<2} className="outline" onClick={()=>run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/undo',{expected_revision:v.revision}));setPreviews({})})}><RotateCcw size={15}/>撤销</button><button className="outline" onClick={()=>setPage('map')}><MapIcon size={15}/>地图查看</button></div></div>
     {suggestionSession&&<KnowledgeRecommendations session={suggestionSession} busy={busy} onPick={pick} onChoose={add}/>}
     {suggestionSession&&<PlaceComparison session={suggestionSession} onPick={pick}/>}
     {suggestionSession&&<VisitSuggestions session={suggestionSession} busy={busy} onPick={pick} onChoose={chooseVisit}/>}
     {s&&s.meal_suggestions.some(g=>(g.day||1)===s.active_day)&&<details className="dining-disclosure"><summary><Utensils size={16}/>午晚餐推荐<span>展开查看与选店</span></summary><MealGroups session={s} busy={busy} onRefresh={refreshMeals} onChoose={chooseMeal} onPick={pick}/></details>}
     {!s||!dayIds.length&&!dayPlan?.boundary_legs?.length?<div className="empty-page"><Route size={40}/><h3>还没有安排站点</h3><p>先从地图选择你想去的地方。</p><button className="primary" onClick={()=>setPage('map')}>去选地点<ArrowRight size={15}/></button></div>:<>
      {!!dayPlan?.warnings.filter(w=>/超过期望|无法在|步行约|耗时未知/.test(w)).length&&<div className="schedule-alert" role="status"><b>这些安排需要留意</b>{dayPlan!.warnings.filter(w=>/超过期望|无法在|步行约|耗时未知/.test(w)).map((w,i)=><p key={i}>{w}</p>)}<button className="text-link" onClick={()=>setPage('transport')}>比较交通方式</button></div>}
      <DayLoad session={s} busy={busy} onRespond={respondLoad}/>
      <JourneyBoundaries session={s} plan={dayPlan} onMove={setMoveTarget}/><div className="itinerary-stats"><div><small>活动日期</small><b>{daily?.date||s.profile.date||'待填写'}</b></div><div><small>预计结束</small><b>{dayPlan?.legs.some(l=>l.duration_s===null)?'交通待核实':dayPlan?.finish_time?timeLabel(dayPlan.finish_time,dayPlan.finish_day_offset):'待计算'}</b></div><div><small>当前阶段</small><b>{s.confirmed?'已标记，仍可修改':'持续编辑'}</b></div></div>
      <button className="free-node-insert" disabled={busy} onClick={()=>setFreeAfter('')}><Plus size={14}/>在当天开始加入自由节点</button><div className="day-timeline">{dayIds.map((id,i)=>{const p=s.place_archive[id],stop=dayPlan?.stops.find(x=>x.place_id===id),leg=i?dayPlan?.legs.find(l=>l.from_id===dayIds[i-1]&&l.to_id===id):null;return <React.Fragment key={id}>
       {leg&&<div className="leg-note"><span/>{leg.duration_s===null?'此段交通待查询，后续时刻暂排':({driving:'驾车 / 打车',walking:'步行',transit:'公共交通',rail:'动车 / 高铁',flight:'飞机',rest:'原地停留',mixed:'接驳交通'} as Record<string,string>)[leg.mode||'walking']+'约 '+(leg.duration_minutes??Math.ceil(leg.duration_s/60))+' 分钟'}{leg.duration_s!==null?' · 另留 '+(leg.buffer_minutes??10)+' 分钟缓冲':''}<small>{leg.source}{leg.distance_m!=null?' · '+(leg.distance_m/1000).toFixed(1)+' km':''}</small></div>}
       <article className="itinerary-stop" draggable={!busy} onDragStart={e=>e.dataTransfer.setData('text/stop-index',String(i))} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const raw=e.dataTransfer.getData('text/stop-index');if(raw!==''&&Number(raw)!==i)move(Number(raw),i)}}>
        <div className="time-column"><b>{stop?.arrival?timeLabel(stop.arrival,stop.arrival_day_offset):'—'}</b><small>{stop?.departure?timeLabel(stop.departure,stop.departure_day_offset):''}</small></div><span className="stop-number">{i+1}</span><div className="stop-content"><PlacePhoto place={p} compact/><span className="eyebrow">{p?.category.split(';')[0]}</span><button onClick={()=>{pick(p);setPage('map')}}><h3>{p?.name}</h3></button><p>{p?.address||'地址待确认'}</p><small><Clock size={13}/>停留约 {stop?.minutes??60} 分钟 · {p?.virtual?'原地自由安排':p?.opening||'开放时段待核实'}</small>{stop?.counts_toward_load===false&&<span className="load-exempt-tag">{({hotel:'住宿',origin:'起点',end:'终点',station:'候车',airport:'候机',custom:'自由安排',rest:'休息'} as Record<string,string>)[stop.kind||'']||(stop.load_category==='rest'?'休息':'用餐')} · 不计活动负荷</span>}{!!stop?.wait_minutes&&<small>到达后预留 {stop.wait_minutes} 分钟自由活动 / 休息，再开始本次游览</small>}{stop?.transport_pending&&<small className="time-warning">前序交通待查询，此处时间暂排</small>}<p className="stop-intro">{p?.description||p?.category.replaceAll(';',' · ')} · {p?.virtual?'自由时段，可编辑内容与时长':p?.ticket_price?'门票 '+p.ticket_price:'门票待核实'} <button className="text-link" onClick={()=>{pick(p);setPage('map')}}>查看图文与攻略</button>{!p.virtual&&<button className="text-link" aria-label={'对比 '+p.name} disabled={busy} onClick={()=>toggleCompare(p)}><GitCompareArrows size={13}/>{compareSelection.some(v=>v.id===p.id)?'取消对比':'加入对比'}</button>}</p><StopEditor key={id+':'+s.revision} kind={s.stop_settings[id]?.kind||'visit'} custom={!!p.virtual} note={s.stop_settings[id]?.note||''} minutes={stop?.minutes??60} notBefore={s.stop_settings[id]?.not_before||''} transport={s.stop_settings[id]?.transport||s.profile.transport} source={stop?.duration_source} reason={stop?.duration_reason} busy={busy} day={s.stop_settings[id]?.day||1} maxDay={s.trip_brief.days} onSave={value=>revise(s.stop_ids,undefined,{[id]:value})}/></div><div className="stop-controls"><GripVertical size={17}/><button className="position-button" aria-label={'调整位置 '+p?.name} disabled={busy} onClick={()=>setMoveTarget(id)}><Settings2 size={16}/><span>调整位置</span></button><button aria-label={'上移 '+p?.name} disabled={busy||i===0} onClick={()=>move(i,i-1)}><ChevronUp size={16}/></button><button aria-label={'下移 '+p?.name} disabled={busy||i===dayIds.length-1} onClick={()=>move(i,i+1)}><ChevronDown size={16}/></button><button aria-label={'移除 '+p?.name} disabled={busy} onClick={()=>revise(s.stop_ids.filter(x=>x!==id))}><X size={15}/></button></div>
       </article><button className="free-node-insert" disabled={busy} onClick={()=>setFreeAfter(id)}><Plus size={14}/>在这里加入自由节点</button></React.Fragment>})}</div>
      <div className="review-box"><div><CheckCircle2 size={25}/><h3>随时补充沿途餐厅，或调整出行方式</h3><p>告诉助手午晚餐偏好，或直接编辑每站时间；所有修改都保存并同步。</p></div><button className="primary" disabled={busy} onClick={()=>setPage('nearby')}>找附近吃的<ArrowRight size={15}/></button></div>
      <details className="assumptions"><summary>{dayPlan?.warnings.length||0} 项估算与待核实信息</summary>{dayPlan?.warnings.map((w,i)=><p key={i}>{w}</p>)}</details>
     </>}
    </div>:page==='nearby'?<div className="page-scroll refinement-page"><span className="eyebrow">AROUND YOUR JOURNEY</span><h2>沿途，挑些喜欢的。</h2><p className="lead">结合已选地点和这次的偏好，比较游玩与用餐备选，选好后再加入。</p><div className="nearby-search"><label>以此站为中心<select aria-label="周边搜索中心" value={anchor} onChange={e=>setAnchor(e.target.value)}>{s?.places.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label><div>{['餐厅','咖啡','公园'].map(q=><button className="outline" disabled={busy||!anchor} key={q} onClick={()=>search(q,anchor)}>{q==='餐厅'?<Utensils size={16}/>:<Compass size={16}/>}{q}</button>)}</div></div>
     {suggestionSession&&<KnowledgeRecommendations session={suggestionSession} busy={busy} onPick={pick} onChoose={add}/>}
     {suggestionSession&&<PlaceComparison session={suggestionSession} onPick={pick}/>}
     {suggestionSession&&<VisitSuggestions session={suggestionSession} busy={busy} onPick={pick} onChoose={chooseVisit}/>}
     {suggestionSession&&suggestionSession.meal_suggestions.some(g=>(g.day||1)===suggestionSession.active_day)&&<ResponsiveDisclosure label="午晚餐推荐" detail="按中心查看与选店"><MealGroups session={suggestionSession} busy={busy} onRefresh={refreshMeals} onChoose={chooseMeal} onPick={pick}/></ResponsiveDisclosure>}{s?.last_search?.query!=='用餐推荐'&&!s?.place_comparison&&!s?.knowledge_recommendations&&<><div className="recommendation-label"><h3>{s?.last_search?.near?'最近的周边结果':'选择类型，开始查找'}</h3><button className="text-link" onClick={()=>setPage('map')}>在地图上看<ArrowRight size={14}/></button></div>
     {s?.last_search?.near?<div className="recommendation-grid">{s.candidate_ids.map(id=>placeLookup[id]).filter(Boolean).map(card)}</div>:<div className="quiet-empty"><MapPin size={32}/><p>推荐围绕行程展开，不会自动堆入候选或行程。</p></div>}</>}
    </div>:s?<div className="transport-workspace"><ArrivalOptions session={s} busy={busy} onDateChange={async date=>{await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/revisions',{expected_revision:v.revision,stop_ids:v.stop_ids,profile:{...v.profile,date},context_token:browseToken.current}));setPreviews({});setPage('transport');setNotice('日期已保存，正在按交通所属天查询真实班次')})}} onApply={async optionId=>{await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/transport/apply',{expected_revision:v.revision,option_id:optionId}));setPreviews({});setNotice('已应用交通方案，接驳和时间已同步');setPage('itinerary');setMobile('work')})}} onDiscuss={(text,optionId)=>{if(optionId)run(async()=>{const v=current();await request('/conversations/'+v.id+'/transport/focus',{expected_revision:v.revision,option_id:optionId});setDraft(text+' 可以直接说“应用这个方案”。');setChat(true);setMobile('chat')});else{setDraft(text);setChat(true);setMobile('chat')}}}/><TransportChain onMove={setMoveTarget} onFree={id=>setFreeAfter(id)} onChoice={async(from,to,optionId)=>{await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/legs/apply',{expected_revision:v.revision,from_id:from,to_id:to,option_id:optionId}));setNotice('此段交通、接驳与时间已同步');setPage('itinerary');setMobile('work')})}} session={s} plan={dayPlan} ids={dayIds} busy={busy} onApply={applySegment} onInspect={pick} onDiscuss={discussSegment}/></div>:<div className="loading-inline">正在加载当前路线…</div>}

   </section>
  </div>
  <PersonalDock onDeleted={async id=>{if(stateRef.current?.id===id){apply(await request('/conversations',{mode:current().mode}));setRefs([]);setFocus(null);setPreviews({});setPage('map');setNotice('已删除当前行程，开始新的空白计划')}}} onNew={referenceArchive} session={s} busy={busy} onCollect={archiveTrip} onOpen={async id=>{apply(await request('/conversations/'+id));setRefs([]);setFocus(null);setPage('map')}} onReference={async(id,title)=>{await run(async()=>{const v=current();apply(await request('/conversations/'+v.id+'/reference',{expected_revision:v.revision,archive_id:id}));setDraft('参考收藏「'+title+'」，');setChat(true);setMobile('chat')})}}/>
  <button className="mobile-chat-toggle" onClick={()=>{setChat(true);setMobile(mobile==='chat'?'work':'chat')}}><MessageCircle size={18}/>{mobile==='chat'?'返回工作区':'询问助手'}</button>
  {s&&moveTarget&&<MoveStopDialog session={s} pid={moveTarget} onClose={()=>setMoveTarget('')} onSaved={updated=>{apply(updated);setPreviews({});setPage('itinerary');setMobile('work');setNotice('位置和后续时间已同步')}}/>}
  {s&&freeAfter!==null&&<FreeNodeDialog session={s} afterId={freeAfter} onClose={()=>setFreeAfter(null)} onSaved={updated=>{apply(updated);setPreviews({});setPage('itinerary');setMobile('work');setNotice('自由节点和后续时间已同步')}}/>}
  {s&&addition&&<AddPlaceDialog key={addition.pending_id||addition.place.id} addition={addition} session={s} busy={busy} error={error} onCancel={cancelAddition} onChat={discussAddition} onConfirm={confirmAddition}/>}
  {s&&surveyOpen&&<TripSurvey key={s.id} newTrip={!s.onboarding_completed} profile={s.profile} brief={s.trip_brief} busy={busy} onClose={()=>setSurveyOpen(false)} onSave={(profile,brief)=>revise(s.stop_ids,profile,undefined,brief)}/>}
  {libraryOpen&&<ArchiveLibrary onClose={()=>setLibraryOpen(false)} onReference={referenceArchive}/>}
  {historyOpen&&<SessionHistory currentId={s?.id||''} onClose={()=>setHistoryOpen(false)} onOpen={async id=>{
    const restored=await request('/conversations/'+id);apply(restored);setRefs([]);setFocus(null);setPreviews({});setPage('map');setNotice('已从服务端恢复历史行程');
  }}/>}
  {settings&&form&&<div className="modal-backdrop"><form className="settings-dialog" onSubmit={e=>{e.preventDefault();s&&revise(s.stop_ids,form)}}><div><h2>行程设置</h2><button type="button" aria-label="关闭设置" onClick={()=>setSettings(false)}><X size={20}/></button></div><p>保存后同步地图、行程与聊天上下文，之后仍可随时修改。</p><label>目的地城市<input aria-label="目的地城市" required value={form.city} onChange={e=>setForm({...form,city:e.target.value})}/></label><label>出游日期<input aria-label="出游日期" type="date" value={form.date} onChange={e=>setForm({...form,date:e.target.value})}/></label><div className="time-fields"><label>开始时间<input aria-label="开始时间" type="time" required value={form.start_time} onChange={e=>setForm({...form,start_time:e.target.value})}/></label><label>结束时间<input aria-label="结束时间" type="time" required value={form.end_time} onChange={e=>setForm({...form,end_time:e.target.value})}/></label></div><footer><button type="button" className="outline" onClick={()=>setSettings(false)}>取消</button><button className="primary" disabled={busy}>保存并同步</button></footer></form></div>}
 </div>;
}
createRoot(document.getElementById('root')!).render(<AppBoundary><App/></AppBoundary>);
