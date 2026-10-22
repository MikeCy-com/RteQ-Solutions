"""Bilingual reviewed Blog content uses the shared editorial workflow."""
from core import db, now


async def initialize_blog():
    await db.blog_posts.create_index('slug', unique=True, sparse=True)
    await db.blog_posts.create_index([('publication.category_id', 1), ('publication.order', 1)])
    await db.blog_categories.create_index('slug', unique=True, sparse=True)

    if await db.schema_versions.find_one({'id': 'blog-editorial-v1'}, {'_id': 1}):
        return

    blog_nav = {
        'id': 'blog', 'label_key': 'blog',
        'label': {'en': 'Blog', 'el': 'Ιστολόγιο'},
        'path': '/blog', 'icon': 'book', 'visible': True, 'permission': None,
    }
    await db.settings.update_one(
        {'id': 'site', 'public_nav.id': {'$ne': 'blog'}},
        {'$push': {'public_nav': blog_nav}, '$inc': {'version': 1}},
    )
    await db.site_drafts.update_one(
        {'id': 'site', 'data.public_nav.id': {'$ne': 'blog'}},
        {'$push': {'data.public_nav': blog_nav}, '$inc': {'revision': 1}},
    )
    await db.settings.update_one({'id': 'site'}, {'$set': {
        'labels.en.blog': 'Blog', 'labels.el.blog': 'Ιστολόγιο',
        'labels.en.blog_posts': 'Blog posts', 'labels.el.blog_posts': 'Άρθρα ιστολογίου',
        'labels.en.blog_categories': 'Blog categories', 'labels.el.blog_categories': 'Κατηγορίες ιστολογίου',
    }})
    await db.site_drafts.update_one({'id': 'site'}, {'$set': {
        'data.labels.en.blog': 'Blog', 'data.labels.el.blog': 'Ιστολόγιο',
        'data.labels.en.blog_posts': 'Blog posts', 'data.labels.el.blog_posts': 'Άρθρα ιστολογίου',
        'data.labels.en.blog_categories': 'Blog categories', 'data.labels.el.blog_categories': 'Κατηγορίες ιστολογίου',
    }})
    await db.schema_versions.update_one(
        {'id': 'blog-editorial-v1'},
        {'$setOnInsert': {'id': 'blog-editorial-v1', 'applied_at': now()}},
        upsert=True,
    )
