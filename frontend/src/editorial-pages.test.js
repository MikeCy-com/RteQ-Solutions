import {readFileSync} from 'fs';
import {join} from 'path';

const source=(file)=>readFileSync(join(__dirname,file),'utf8');

test('event detail back navigation uses a genuine left arrow, not a rotated right chevron',()=>{
 const event=source('pages/PublicExpansion.tsx');
 const css=source('editorial-pages.css');
 expect(event).toContain('data-testid="event-back-top"><ArrowLeft');
 expect(event).toContain('to="/events" data-testid="event-back-top"');
 expect(event).toContain('event-editorial-bottom-back');
 expect(css).toContain('.event-editorial-back svg,.event-editorial-bottom-back svg');
 expect(css).toContain('transform:none!important');
});

test('event detail preserves localized registration links, status and CMS body sections',()=>{
 const event=source('pages/PublicExpansion.tsx');
 expect(event).toContain('event.registration_url&&event.event_status===\'scheduled\'');
 expect(event).toContain('event.sections?.length>0');
 expect(event).toContain('event-editorial-facts');
 expect(event).toContain('event-detail-body');
 expect(event).toContain('href={localizedPath(event.registration_url,language)}');
 expect(event).toContain('import {PublicLink as A,localizedPath}');
});

test('blog journal retains CMS categories, featured links, all remaining posts and empty state',()=>{
 const blog=source('pages/BlogPages.tsx');
 expect(blog).toContain('const featured=posts[0],remaining=posts.slice(1)');
 expect(blog).toContain('data-testid="blog-featured-image"');
 expect(blog).toContain('remaining.map(post=>');
 expect(blog).toContain('blog-category-all');
 expect(blog).toContain('No blog posts yet');
 expect(source('editorial-pages.css')).toContain('prefers-reduced-motion:reduce');
});
