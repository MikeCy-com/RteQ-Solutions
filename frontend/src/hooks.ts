import {useEffect,useLayoutEffect,useRef} from 'react';

/** Run a resource effect for explicit serializable keys, using the latest committed callback.
 * Avoids both stale closures and repeat fetches caused by recreated event/error callbacks.
 * Dependencies here are resource identities (route IDs, filters, locale), not functions.
 */
export function useResourceEffect(effect:()=>void|(()=>void), keys:readonly unknown[]) {
  const latest=useRef(effect);
  useLayoutEffect(()=>{latest.current=effect;});
  const resourceKey=JSON.stringify(keys);
  useEffect(()=>latest.current(),[resourceKey]);
}