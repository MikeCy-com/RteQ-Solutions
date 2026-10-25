import React,{useEffect,useRef,useState} from 'react';

declare global { interface Window { google?:any; } }

let mapsLoad:Promise<void>|null=null;
function loadMaps(key:string):Promise<void>{
 if(window.google?.maps)return Promise.resolve();
 if(mapsLoad)return mapsLoad;
 mapsLoad=new Promise((resolve,reject)=>{
  const existing=document.querySelector<HTMLScriptElement>('script[data-rteq-google-maps]');
  const script=existing||document.createElement('script');
  const loaded=()=>window.google?.maps?resolve():reject(new Error('Google Maps did not load.'));
  const failed=()=>reject(new Error('Google Maps could not load.'));
  script.addEventListener('load',loaded,{once:true});script.addEventListener('error',failed,{once:true});
  if(!existing){script.dataset.rteqGoogleMaps='true';script.src=`https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(key)}&v=weekly`;script.async=true;script.defer=true;document.head.appendChild(script);}
 });
 return mapsLoad;
}

export default function PartnerGoogleMap({locations,selectedId,onSelect,language}:{locations:any[];selectedId:string;onSelect:(id:string)=>void;language:string}){
 const apiKey=process.env.REACT_APP_GOOGLE_MAPS_API_KEY||'';const mapNode=useRef<HTMLDivElement>(null),map=useRef<any>(null),markers=useRef<any[]>([]),info=useRef<any>(null);
 const[ready,setReady]=useState(false),[failed,setFailed]=useState(false);
 useEffect(()=>{let live=true;if(!apiKey)return;loadMaps(apiKey).then(()=>{if(live)setReady(true);}).catch(()=>{if(live)setFailed(true);});return()=>{live=false;};},[apiKey]);
 useEffect(()=>{
  if(!ready||!mapNode.current||!window.google?.maps)return;
  const mapsApi=window.google.maps;
  if(!map.current){map.current=new mapsApi.Map(mapNode.current,{center:{lat:35.1264,lng:33.4299},zoom:8,mapTypeControl:true,streetViewControl:false,fullscreenControl:true,gestureHandling:'cooperative'});info.current=new mapsApi.InfoWindow();}
  const currentMap=map.current;
  markers.current.forEach(marker=>{mapsApi.event.clearInstanceListeners(marker);marker.setMap(null);});markers.current=[];
  const selected=locations.find(row=>row.id===selectedId);
  if(selected)currentMap.panTo({lat:selected.latitude,lng:selected.longitude});
  locations.forEach(location=>{
   const marker=new mapsApi.Marker({map:currentMap,position:{lat:location.latitude,lng:location.longitude},title:location.name?.[language]||location.name?.en||'',label:location.partner_type==='distributor'?'D':'W'});
   const content=document.createElement('div');content.className='partner-map-info';const title=document.createElement('strong');title.textContent=location.name?.[language]||location.name?.en||'';content.appendChild(title);
   for(const value of [location.city?.[language]||location.city?.en,location.address?.[language]||location.address?.en,location.phone])if(value){const line=document.createElement('div');line.textContent=value;content.appendChild(line);}
   const show=()=>{onSelect(location.id);info.current.setContent(content);info.current.open({map:currentMap,anchor:marker});};
   marker.addListener('click',show);marker.addListener('mouseover',show);markers.current.push(marker);
   if(location.id===selectedId){info.current.setContent(content);info.current.open({map:currentMap,anchor:marker});}
  });
  return()=>{markers.current.forEach(marker=>{mapsApi.event.clearInstanceListeners(marker);marker.setMap(null);});markers.current=[];};
 },[ready,locations,selectedId,language,onSelect]);
 if(apiKey&&!failed)return <div ref={mapNode} className="partner-google-map" data-testid="partner-google-map" role="region" aria-label={language==='el'?'Χάρτης συνεργατών Google':'Google map of partner centres'}>{!ready&&<div className="partner-map-loading">{language==='el'?'Φόρτωση χάρτη…':'Loading Google Maps…'}</div>}</div>;
 const active=locations.find(row=>row.id===selectedId);const query=active?`${active.latitude},${active.longitude}`:'Cyprus';
 return <iframe className="partner-google-map" data-testid="partner-google-map" title={language==='el'?'Χάρτης συνεργατών στην Κύπρο':'Partner centres in Cyprus map'} src={`https://www.google.com/maps?q=${encodeURIComponent(query)}&z=${active?12:8}&output=embed`} loading="lazy" referrerPolicy="no-referrer-when-downgrade" allowFullScreen/>;
}
