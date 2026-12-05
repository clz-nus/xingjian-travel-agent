import {Component,ReactNode,ErrorInfo} from 'react';
function safe(text:string){return text.replace(/(key|jscode|token|authorization)=([^&\s]+)/gi,'$1=[redacted]').slice(0,2500)}
function recover(fresh=false,mapOff=false){
 const url=new URL(location.href);
 if(fresh)url.searchParams.set('fresh','1');
 if(mapOff)url.searchParams.set('map','off');
 location.assign(url.toString());
}
export class AppBoundary extends Component<{children:ReactNode;area?:'app'|'map'},{failed:boolean;id:string;message:string;attempt:number}>{
 state={failed:false,id:'',message:'',attempt:0};
 static getDerivedStateFromError(){return {failed:true}}
 componentDidCatch(error:Error,info:ErrorInfo){
  const id='ui-'+Date.now().toString(36),message=safe(error.message||'Unknown UI error');
  this.setState({id,message});
  console.error('[travel-ui:'+id+']',message);
  void fetch('/api/v1/ui-errors',{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',
   body:JSON.stringify({id,message,stack:safe((error.stack||'')+'\n'+(info.componentStack||'')),area:this.props.area||'app'})}).catch(()=>{});
 }
 render(){
  if(this.state.failed){
   if(this.props.area==='map')return <div className="map-loading" role="alert"><h3>地图暂时无法显示</h3><p>聊天和行程仍可继续使用。</p><button className="primary" onClick={()=>this.setState(s=>({failed:false,attempt:s.attempt+1}))}>重试地图</button><details><summary>诊断信息 {this.state.id}</summary><p>{this.state.message}</p></details></div>;
   return <main className="startup-error" role="alert"><h1>工作区需要恢复</h1><p>历史行程仍保存在本机，可以先打开一个新工作区，再从“历史行程”选择恢复。</p><div className="recovery-actions"><button onClick={()=>recover(true)}>打开新工作区</button><button onClick={()=>recover(true,true)}>先关闭地图进入</button><button onClick={()=>location.reload()}>重新加载</button></div><details><summary>诊断信息 {this.state.id}</summary><p>{this.state.message}</p></details></main>;
  }
  return <div className={this.props.area==='map'?'map-boundary':'app-boundary'} key={this.state.attempt}>{this.props.children}</div>;
 }
}
