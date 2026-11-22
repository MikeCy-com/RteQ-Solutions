import React,{useState} from 'react';
import {ArrowRight,ArrowUpRight,BookOpen,ChevronRight} from 'lucide-react';
import {useParams} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PublicLink as A} from '../public-links';
import {Empty} from '../components/Elements';
import {PageSectionsView} from '../components/CmsPageContent';
import {ArticleCard,NotFound,PublicSEO} from './PublicV2';
import '../editorial-pages.css';

function BlogContent({categorySlug=''}:{categorySlug?:string}){
 const{local,language,t,error}=useApp();
 const[categories,setCategories]=useState<any[]>([]),[category,setCategory]=useState<any>(null),[posts,setPosts]=useState<any[]>([]),[missing,setMissing]=useState(false);
 useResourceEffect(()=>{api('/public/content/blog_categories').then(setCategories).catch(error);},[]);
 useResourceEffect(()=>{
  setCategory(null);setMissing(false);
  if(!categorySlug)return;
  api(`/public/content/blog_categories/${encodeURIComponent(categorySlug)}`).then(setCategory).catch((e:any)=>{setMissing(true);if(e.status!==404)error(e);});
 },[categorySlug]);
 useResourceEffect(()=>{
  if(categorySlug&&!category)return;
  const query=category?.id?'?category_id='+encodeURIComponent(category.id):'';
  api('/public/content/blog_posts'+query).then(setPosts).catch(error);
 },[category?.id,categorySlug]);
 if(missing)return <NotFound/>;
 const featured=posts[0],remaining=posts.slice(1);
 return <div className="v2-content-page rteq-blog-editorial" data-testid="blog-page"><PublicSEO/>
  <header className="blog-editorial-hero">
   <div className="blog-editorial-hero-copy">
    <span className="blog-editorial-overline"><span className="blog-editorial-pulse"/>RTEQ / {language==='el'?'ΙΣΤΟΛΟΓΙΟ':'JOURNAL'}</span>
    <h1 data-testid="blog-title">{category?local(category.title):(language==='el'?'Ιδέες που μας κινούν.':'Ideas in motion.')}</h1>
    <p>{category?local(category.description):(language==='el'?'Ιστορίες, τεχνικές γνώσεις και νέα από τον κόσμο του αυτοκινήτου και της RTEQ.':'Insights, practical knowledge and stories shaping the automotive world at RTEQ.')}</p>
    <div className="blog-editorial-hero-bottom"><span>{String(posts.length).padStart(2,'0')} {language==='el'?'ΔΗΜΟΣΙΕΥΣΕΙΣ':'STORIES'}</span><span>{language==='el'?'ΑΝΑΚΑΛΥΨΤΕ ΠΕΡΙΣΣΟΤΕΡΑ':'EXPLORE THE JOURNAL'} <ArrowRight size={15}/></span></div>
   </div>
   <div className="blog-editorial-graphic" aria-hidden="true"><span className="blog-editorial-orbit"/><span className="blog-editorial-graphic-mark">R/</span><span className="blog-editorial-graphic-label">RTEQ · {language==='el'?'ΓΝΩΣΗ':'INSIGHTS'}</span></div>
  </header>
  {category?.sections?.length>0&&<PageSectionsView sections={category.sections} local={local}/>}
  {categories.length>0&&<nav className="blog-editorial-categories" aria-label={language==='el'?'Κατηγορίες ιστολογίου':'Blog categories'}><A to="/blog" data-testid="blog-category-all" className={!category?'active':''}>{language==='el'?'Όλα τα άρθρα':'All stories'}<ChevronRight size={14}/></A>{categories.map(c=><A key={c.id} data-testid={`blog-category-${c.slug}`} to={'/blog/category/'+c.slug} className={category?.id===c.id?'active':''}>{local(c.title)}<ChevronRight size={14}/></A>)}</nav>}
  {featured&&<section className="blog-editorial-featured" aria-label={language==='el'?'Προτεινόμενο άρθρο':'Featured story'}>
   <A to={featured.path||'/blog/'+featured.slug} className="blog-editorial-featured-image" data-testid="blog-featured-image"><img src={featured.image||'/brand/technician.jpg'} alt={local(featured.alt)||local(featured.title)} loading="eager" decoding="async"/><span>{language==='el'?'ΣΤΟ ΠΡΟΣΚΗΝΙΟ':'IN FOCUS'}</span></A>
   <div className="blog-editorial-featured-copy"><span className="blog-editorial-story-label"><BookOpen size={17}/>{language==='el'?'ΠΡΟΤΕΙΝΟΜΕΝΟ ΑΡΘΡΟ':'FEATURED STORY'}</span><h2><A to={featured.path||'/blog/'+featured.slug}>{local(featured.title)}</A></h2><p>{local(featured.description)}</p><A className="blog-editorial-featured-action" to={featured.path||'/blog/'+featured.slug}>{language==='el'?'Διαβάστε το άρθρο':'Read the story'}<ArrowUpRight size={19}/></A></div>
  </section>}
  <section className="blog-editorial-feed">
   <div className="blog-editorial-feed-head"><div><span className="ref-eyebrow">RTEQ / {language==='el'?'ΑΡΘΡΑ':'JOURNAL'}</span><h2>{language==='el'?'Περισσότερα από την RTEQ':'More from RTEQ'}</h2></div><span>{String(remaining.length).padStart(2,'0')} / {String(posts.length).padStart(2,'0')}</span></div>
   {remaining.length?<div className="library-grid blog-editorial-grid">{remaining.map(post=>{const selected=categories.find(c=>c.id===post.category_id);return <ArticleCard key={post.id} article={{...post,category:selected?local(selected.title):''}}/>;})}</div>:!featured?<Empty title={language==='el'?'Δεν υπάρχουν ακόμη άρθρα':'No blog posts yet'} detail={language==='el'?'Επιστρέψτε σύντομα για νέες ενημερώσεις.':'Check back soon for updates.'} action={<A className="ref-button" to="/contact">{t('contact')}<ArrowRight size={15}/></A>}/>:<p className="blog-editorial-end">{language==='el'?'Περισσότερες ιστορίες σύντομα.':'More stories coming soon.'}</p>}
  </section>
 </div>;
}

export const BlogLibrary=()=> <BlogContent/>;
export const BlogCategoryPage=()=>{const{slug=''}=useParams();return <BlogContent categorySlug={slug}/>;};
