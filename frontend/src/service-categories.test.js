import {serviceCategoryContent,serviceCategoryEditorDefaults} from './service-categories';

test('legacy vehicle categories keep their existing bilingual defaults in the editor and public page',()=>{
 const legacy={id:'marine',name:{en:'Marine',el:'Σκάφη'},image:'/brand/marine.jpg'};
 const publicCategory=serviceCategoryContent(legacy);
 const editorCategory=serviceCategoryEditorDefaults(legacy);
 expect(publicCategory.title).toEqual(legacy.name);
 expect(publicCategory.summary.en).toContain('Workshop technology');
 expect(publicCategory.details).toHaveLength(3);
 expect(publicCategory.image).toBe(legacy.image);
 expect(editorCategory.summary).toEqual(publicCategory.summary);
 expect(editorCategory.details).toEqual(publicCategory.details);
});

test('custom bilingual category data replaces fallback copy on the public service page',()=>{
 const custom={id:'marine-electronics',name:{en:'Marine electronics',el:'Ηλεκτρονικά σκαφών'},summary:{en:'Marine control systems',el:'Ναυτικά συστήματα ελέγχου'},details:[{en:'Diagnostics',el:'Διάγνωση'}],icon:'ship',enabled:true};
 const publicCategory=serviceCategoryContent(custom);
 expect(publicCategory.title).toEqual(custom.name);
 expect(publicCategory.summary).toEqual(custom.summary);
 expect(publicCategory.details).toEqual(custom.details);
 expect(publicCategory.icon).toBeTruthy();
});

test('an unrecognized category remains renderable with safe generic defaults',()=>{
 const publicCategory=serviceCategoryContent({id:'fleet-support',name:{en:'Fleet support',el:'Υποστήριξη στόλου'}});
 expect(publicCategory.summary.en).toContain('Explore RTEQ solutions');
 expect(publicCategory.icon).toBeTruthy();
});
