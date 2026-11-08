import {resolveRteqAccent,RTEQ_AMBER} from './brand-accent';

test('legacy site orange is upgraded to the shared RTEQ amber without changing saved CMS data',()=>{
 expect(resolveRteqAccent('#F97316')).toBe(RTEQ_AMBER);
 expect(resolveRteqAccent('#f97316')).toBe(RTEQ_AMBER);
 expect(resolveRteqAccent(undefined)).toBe(RTEQ_AMBER);
});
test('intentionally customized brand colours remain supported',()=>{
 expect(resolveRteqAccent('#18A999')).toBe('#18A999');
});
