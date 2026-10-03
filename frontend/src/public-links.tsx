import React from 'react';
import {Link,LinkProps,useLocation} from 'react-router-dom';
import {useApp} from './context';
export function localizedPath(path:string,language:string){if(!path.startsWith('/')||/^\/(portal|workspace|login|register|setup|payment)(\/|\?|$)/.test(path))return path;const bare=path.replace(/^\/el(?=\/|$)/,'')||'/';return language==='el'?'/el'+(bare==='/'?'':bare):bare;}
export const PublicLink=({to,...props}:LinkProps)=>{const{language}=useApp();return <Link to={typeof to==='string'?localizedPath(to,language):to} {...props}/>;};