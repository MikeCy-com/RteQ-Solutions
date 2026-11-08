/** Keep the closed support launcher above visible footer controls.
 * Coordinates are viewport relative; return null when the footer action row
 * does not overlap the launcher safe zone. */
export function footerSafeChatBottom(
 viewportHeight:number,actionsTop:number,actionsBottom:number,normalBottom:number
):number|null{
 if(!Number.isFinite(viewportHeight)||viewportHeight<=0)return null;
 if(!Number.isFinite(actionsTop)||!Number.isFinite(actionsBottom)||actionsBottom<=0||actionsTop>=viewportHeight)return null;
 const gap=14,launcherHeight=60;
 const clearance=Math.ceil(viewportHeight-actionsTop+gap);
 return clearance<=normalBottom?null:Math.min(Math.max(normalBottom,clearance),Math.max(normalBottom,viewportHeight-launcherHeight-gap));
}
