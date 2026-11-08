#!/usr/bin/env python3
"""Read-only RTEQ Shop staging verification with actual live catalogue data.

Usage:
  python3 scripts/shop_staging_smoke.py --base-url https://YOUR-STAGING-HOST
No authentication, mutations, customer records or financial workflows are accessed.
"""
import argparse,json,sys
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,urlopen
from urllib.error import URLError,HTTPError


def get(url,timeout=12):
    req=Request(url,headers={'User-Agent':'RTEQ-Shop-Staging-ReadOnly-Audit/1.0'})
    with urlopen(req,timeout=timeout) as response:
        body=response.read(4_000_001)
        if len(body)>4_000_000:raise ValueError('Response too large')
        return response.status,response.headers.get('Content-Type',''),body


def audit(base,limit=12):
    parsed=urlsplit(base)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('A public HTTPS staging URL without credentials is required')
    base=base.rstrip('/')+'/'
    problems=[];notes=[];images=[];categories=[];products=[]
    report={'base_url':base,'categories':0,'products':0,'images_checked':0,
            'languages':['en','el'],'issues':problems,'notes':notes,'status':'FAIL'}
    def fetch(path):
        url=urljoin(base,path.lstrip('/'))
        try:return get(url)
        except (HTTPError,URLError,ValueError,OSError) as exc:
            problems.append({'path':path,'problem':'unreachable: '+str(exc)[:150]})
            return None
    health=fetch('/api/health')
    if health:
        try:
            row=json.loads(health[2])
            if row.get('status')!='ok':problems.append({'path':'/api/health','problem':'health status is not ok'})
        except (ValueError,UnicodeError):
            problems.append({'path':'/api/health','problem':'health response is not valid JSON'})
    for path,locale in (('/shop','en'),('/el/shop','el')):
        response=fetch(path)
        if response:
            if response[0]!=200:problems.append({'path':path,'problem':'HTTP status '+str(response[0])})
            if 'text/html' not in response[1]:problems.append({'path':path,'problem':'Not an HTML page'})
            if b'<html' not in response[2].lower():problems.append({'path':path,'problem':'No HTML document'})
    tree=fetch('/api/v1/shop/public-categories')
    if tree:
        try:categories=json.loads(tree[2])
        except ValueError:problems.append({'path':'categories','problem':'invalid JSON'})
    if not isinstance(categories,list):problems.append({'path':'categories','problem':'expected list'});categories=[]
    flat=[];seen=set()
    def flatten(nodes,parent=None):
        for row in nodes:
            if not isinstance(row,dict):problems.append({'path':'categories','problem':'malformed category'});continue
            ident=row.get('id')
            if not ident or ident in seen:problems.append({'path':'categories','problem':'duplicate/missing ID'});continue
            seen.add(ident)
            if (row.get('parent_id') or None)!=parent:
                problems.append({'path':'categories','problem':'incorrect nesting for '+str(ident)})
            for lang in ('en','el'):
                if not str((row.get('title') or {}).get(lang,'')).strip():
                    problems.append({'path':'categories','problem':'missing '+lang+' name for '+str(ident)})
            if row.get('status')!='active':
                problems.append({'path':'categories','problem':'nonactive public category '+str(ident)})
            flat.append(row)
            if row.get('image'):images.append(row['image'])
            flatten(row.get('children') or [],ident)
    flatten(categories)
    report['categories']=len(flat)
    if not flat:problems.append({'path':'categories','problem':'no actual published categories to verify'})
    catalog=fetch('/api/v1/public/content/products?limit=200')
    if catalog:
        try:products=json.loads(catalog[2])
        except ValueError:problems.append({'path':'products','problem':'invalid JSON'})
    if not isinstance(products,list):problems.append({'path':'products','problem':'expected list'});products=[]
    report['products']=len(products)
    if not products:problems.append({'path':'products','problem':'no actual published products to verify'})
    for row in products:
        for lang in ('en','el'):
            if not str((row.get('title') or {}).get(lang,'')).strip():
                problems.append({'path':'products','problem':'missing '+lang+' title for '+str(row.get('id'))})
        if row.get('image'):images.append(row['image'])
        for gallery in row.get('gallery') or []:
            if gallery:images.append(gallery)
        for cat_id in row.get('category_ids') or []:
            if cat_id not in seen:notes.append('Product '+str(row.get('id'))+' references an inactive or missing category: '+str(cat_id))
    for row in flat[:min(8,len(flat))]:
        slug=row.get('slug')
        if not slug:problems.append({'path':'categories','problem':'missing slug'});continue
        result=fetch('/api/v1/shop/public-categories/'+slug)
        if result:
            try:
                detail=json.loads(result[2])
                if detail.get('category',{}).get('id')!=row['id']:
                    problems.append({'path':slug,'problem':'category landing API mismatch'})
            except ValueError:problems.append({'path':slug,'problem':'invalid landing JSON'})
        for prefix in ('','/el'):
            res=fetch(prefix+'/shop/category/'+slug)
            if res and (res[0]!=200 or 'text/html' not in res[1]):
                problems.append({'path':prefix+'/shop/category/'+slug,'problem':'category landing HTML unavailable'})
    checked=0
    for image in dict.fromkeys(images):
        if checked>=limit:break
        if not isinstance(image,str) or not (image.startswith('/') or image.startswith('https://')):
            problems.append({'path':'image','problem':'unsupported product image URL'})
            continue
        url=urljoin(base,image.lstrip('/')) if image.startswith('/') else image
        if urlsplit(url).scheme!='https':problems.append({'path':'image','problem':'non-HTTPS image'});continue
        try:
            status,ctype,_=get(url,timeout=12)
            if status!=200 or not ctype.lower().startswith('image/'):
                problems.append({'path':url,'problem':'image not served as image'})
            checked+=1
        except (HTTPError,URLError,ValueError,OSError) as exc:
            problems.append({'path':url,'problem':'image inaccessible: '+str(exc)[:150]})
            checked+=1
    report['images_checked']=checked
    if not images:problems.append({'path':'images','problem':'no actual product/category images to verify'})
    report['status']='PASS' if not problems else 'FAIL'
    return report


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--base-url',required=True,help='HTTPS origin of the staging deployment')
    parser.add_argument('--images',type=int,default=12,help='Maximum distinct images to GET (0-50)')
    args=parser.parse_args()
    try:report=audit(args.base_url,max(0,min(50,args.images)))
    except ValueError as exc:
        print(json.dumps({'status':'FAIL','error':str(exc)},indent=2));return 2
    print(json.dumps(report,indent=2,ensure_ascii=False))
    return 0 if report['status']=='PASS' else 1


if __name__=='__main__':sys.exit(main())
