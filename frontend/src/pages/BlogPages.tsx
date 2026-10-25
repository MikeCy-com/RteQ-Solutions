import React,{useState} from 'react';
import {ArrowRight} from 'lucide-react';
import {useParams} from 'react-router-dom';
import {useApp} from '../context';
import {api} from '../api';
import {useResourceEffect} from '../hooks';
import {PublicLink as A} from '../public-links';
import {Empty} from '../components/Elements';
import {PageSectionsView} from '../components/CmsPageContent';
import {ArticleCard,NotFound,PublicSEO} from './PublicV2';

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
 return <div className="v2-content-page" data-testid="blog-page"><PublicSEO/><span className="ref-eyebrow">RTEQ SOLUTIONS · {t('blog')}</span><h1 data-testid="blog-title">{category?local(category.title):t('blog')}</h1><p className="library-description">{category?local(category.description):language==='el'?'Νέα, οδηγοί και ενημερώσεις από την RTEQ.':'News, guides and updates from RTEQ.'}</p>{category?.sections?.length>0&&<PageSectionsView sections={category.sections} local={local}/ >}
  {categories.length>0&&<div className="knowledge-category-links"><A to="/blog" data-testid="blog-category-all" className={!category?'active':''}>{language==='el'?'Όλα':'All posts'}</A>{categories.map(c=><A key={c.id} data-testid={`blog-category-${c.slug}`} to={'/blog/category/'+c.slug} className={category?.id===c.id?'active':''}>{local(c.title)}</A>)}</div>}
  {posts.length?<div className="library-grid">{posts.map(post=>{const selected=categories.find(c=>c.id===post.category_id);return <ArticleCard key={post.id} article={{...post,category:selected?local(selected.title):''}}/>;})}</div>:<Empty title={language==='el'?'Δεν υπάρχουν ακόμη άρθρα':'No blog posts yet'} detail={language==='el'?'Επιστρέψτε σύντομα για νέες ενημερώσεις.':'Check back soon for updates.'} action={<A className="ref-button" to="/contact">{t('contact')}<ArrowRight size={15}/></A>}/>}
 </div>;
}

export const BlogLibrary=()=> <BlogContent/>;
export const BlogCategoryPage=()=>{const{slug=''}=useParams();return <BlogContent categorySlug={slug}/>;};
