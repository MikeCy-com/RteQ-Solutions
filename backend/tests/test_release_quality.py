"""Offline release checks against the actual menus, public routes and SEO generator."""
import ast
import asyncio
import os
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock
from xml.etree import ElementTree

os.environ.setdefault('MONGO_URL', 'mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME', 'rteq_release_unit_tests')
os.environ.setdefault('APP_ORIGIN', 'http://localhost')
os.environ.setdefault('ENCRYPTION_KEY', 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import content_data
import seo
import shop_category_tree

FRONTEND = Path(__file__).resolve().parents[2] / 'frontend'


def test_bilingual_labels_are_unique_and_complete():
    tree = ast.parse(Path(content_data.__file__).read_text(encoding='utf-8-sig'))
    labels = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                  and any(getattr(target, 'id', None) == 'LABELS' for target in node.targets))
    keys = [ast.literal_eval(key) for key in labels.keys]
    assert len(set(keys)) == len(keys)
    for key, pair in content_data.LABELS.items():
        assert len(pair) == 2 and all(isinstance(s, str) and s.strip() for s in pair), key


def test_default_menus_brand_assets_and_static_seo_have_destinations():
    cfg = content_data.initial_config()
    router = (FRONTEND / 'src/AppRouter.tsx').read_text(encoding='utf-8')
    public = router.split('const publicRoutes=()=>', 1)[1].split('</>;', 1)[0]
    routes = {'/'} | {'/' + p for p in re.findall(r'path="([^"]+)"', public) if p != '*'}
    for path, pair in seo.STATIC.items():
        assert path in routes or any(re.fullmatch(re.sub(r':\w+', '[^/]+', route), path)
                                     for route in routes if ':' in route), path
        assert len(pair) == 2 and all(s.strip() for s in pair), path
    for prefix in ('/workspace', '/portal'):
        children = router.split('<Route path="' + prefix + '" element={<WorkspaceLayout/>}>', 1)[1].split('</Route>', 1)[0]
        routes.add(prefix)
        routes.update(prefix + '/' + p for p in re.findall(r'path="([^"]+)"', children))
    for menu in ('public_nav', 'portal_nav', 'admin_nav'):
        for item in cfg[menu]:
            assert item['path'] in routes, item
            for lang in ('en', 'el'):
                assert cfg['labels'][lang][item['label_key']].strip(), item
    for path in [cfg['brand']['logo'], cfg['brand']['hero_image'], *(c['image'] for c in cfg['categories'])]:
        assert (FRONTEND / 'public' / path.lstrip('/')).is_file(), path


def test_sitemap_and_shop_canonicals(monkeypatch):
    cfg = content_data.initial_config()
    cfg['composition'] = {'seo': {'index_enabled': True, 'default_description': 'Test',
                                 'og_image': '/brand/cars.jpg', 'page_metadata': {'/training': {'noindex': True}}}}

    async def find(*_):
        for slug in (None, '', 'bad/path', 'reader', 'reader'):
            yield {'publication': {'slug': slug} if slug is not None else {}}

    class Database:
        settings = SimpleNamespace(find_one=AsyncMock(return_value=cfg))
        redirects = SimpleNamespace(find_one=AsyncMock(return_value=None))

        def __getitem__(self, _name):
            return SimpleNamespace(find=find)

    monkeypatch.setattr(seo, 'db', Database())
    monkeypatch.setattr(seo, 'COLLECTIONS', {'products': 'products'})
    monkeypatch.setattr(seo, 'PREFIX', {'products': '/products/'})
    monkeypatch.setattr(seo, 'public_list', AsyncMock(return_value=[]))
    monkeypatch.setattr(shop_category_tree, 'active_categories', AsyncMock(return_value=[]))
    xml = ElementTree.fromstring(asyncio.run(seo.sitemap()).body)
    urls = [node.text for node in xml.findall('.//{*}loc')]
    assert len(set(urls)) == len(urls)
    for prefix in ('', '/el'):
        base = seo.ORIGIN + prefix
        assert base + '/products/reader' in urls
        assert base + '/shop' in urls
        for path in ('/products', '/training', '/products/bad/path'):
            assert base + path not in urls
        meta = asyncio.run(seo.metadata(prefix + '/products?category=reader'))
        assert meta['canonical'] == base + '/shop'
        assert {item['url'] for item in meta['alternates']} == {seo.ORIGIN + '/shop', seo.ORIGIN + '/el/shop'}
