import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import CmsDesignStudio from './CmsDesignStudio';
import {WEBSITE_THEME_DEFAULTS} from '../website-theme';

globalThis.IS_REACT_ACT_ENVIRONMENT=true;
test('website typography tab allows selecting a safe global font and reset',async()=>{
 const onChange=jest.fn(),host=document.createElement('div'),root=createRoot(host);
 await act(async()=>root.render(<CmsDesignStudio value={WEBSITE_THEME_DEFAULTS} language="en" onChange={onChange}/>));
 expect(host.querySelector('[data-testid="cms-design-studio"]')).not.toBeNull();
 expect(host.querySelector('[data-testid="cms-theme-preview"]')).not.toBeNull();
 const heading=host.querySelector('[data-testid="cms-theme-heading-font"]');
 await act(async()=>{heading.value='inter';heading.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(onChange).toHaveBeenCalledWith(expect.objectContaining({heading_font:'inter'}));
 await act(async()=>host.querySelector('[data-testid="cms-theme-reset"]').click());
 expect(onChange).toHaveBeenCalledWith(WEBSITE_THEME_DEFAULTS);
 await act(async()=>root.unmount());
});
