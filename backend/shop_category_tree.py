"""A single active-category hierarchy for public Shop navigation and descendant filtering."""
from core import db

def _visible_category_rows(rows):
    by_id={row['id']:row for row in rows if row.get('status')=='active'}
    visible={}
    def valid(id,trail):
        if id in visible:return visible[id]
        if id in trail:return False
        row=by_id.get(id)
        if not row:return False
        parent=row.get('parent_id')
        result=not parent or valid(parent,trail|{id})
        visible[id]=bool(result)
        return visible[id]
    return [row for row in rows if valid(row['id'],set())] if rows else []

async def active_categories():
    rows=await db.product_categories.find({'status':'active'},
        {'_id':0,'id':1,'parent_id':1,'title':1,'slug':1,'description':1,'seo_title':1,'seo_description':1,'image':1,'order':1,'status':1}
    ).sort([('order',1),('title.en',1)]).limit(500).to_list(500)
    return _visible_category_rows(rows)

def nested_categories(rows):
    children={}
    for row in rows:
        children.setdefault(row.get('parent_id') or '',[]).append(row)
    def visit(parent='',trail=frozenset()):
        result=[]
        for row in children.get(parent,[]):
            if row['id'] in trail:continue
            result.append({**row,'children':visit(row['id'],trail|{row['id']})})
        return result
    return visit()

async def descendants_of(category_id):
    rows=await active_categories()
    indexed={r['id']:r for r in rows}
    if category_id not in indexed:return []
    children={}
    for row in rows:
        children.setdefault(row.get('parent_id'),[]).append(row['id'])
    result=[];pending=[category_id]
    while pending and len(result)<=500:
        id=pending.pop(0)
        if id in result:continue
        result.append(id);pending.extend(children.get(id,[]))
    return result

def category_by_slug(rows, slug):
    """Return only publicly active categories with an unbroken ancestor chain."""
    by_id={row['id']:row for row in rows}
    row=next((value for value in rows if value.get('slug')==slug),None)
    if row is None:return None
    ancestors=[];parent=row.get('parent_id');seen={row['id']}
    while parent:
        if parent in seen:return None
        seen.add(parent)
        ancestor=by_id.get(parent)
        if not ancestor:return None
        ancestors.insert(0,ancestor)
        parent=ancestor.get('parent_id')
    children=next((item.get('children',[]) for item in nested_categories(rows)
        if item['id']==row['id']),None)
    # Non-root categories need a recursive lookup into the nested tree.
    if children is None:
        def lookup(nodes):
            for candidate in nodes:
                if candidate['id']==row['id']:return candidate.get('children',[])
                result=lookup(candidate.get('children',[]))
                if result is not None:return result
            return None
        children=lookup(nested_categories(rows)) or []
    return {'category':row,'ancestors':ancestors,'children':children}


def validate_category_reorder(siblings, items):
    """Validate an exact, revision-checked sibling permutation before writing."""
    if len(items)!=len(siblings) or len(items)>500:
        return False
    seen=set()
    current={row['id']:row for row in siblings}
    for item in items:
        id=item['id']
        if id in seen or id not in current or item['revision']!=current[id].get('revision',1):
            return False
        seen.add(id)
    return len(seen)==len(siblings)
