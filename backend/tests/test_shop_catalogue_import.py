"""CS-Cart product exports must import as safe RTEQ drafts, including tool-bound updates."""
import asyncio
import os
from decimal import Decimal
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_shop_catalogue_import_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import shop_catalogue_import as imp
import shop_product_deletion
from shop_catalog import Product
from shop_taxonomy import Definition


def test_semicolon_cscart_export_uses_legacy_ids_and_splits_updates_from_tools():
    csv_text=('Product id;Product name;Category;SEO name;Price;List price;Features;Short description;Quantity;Detailed image\n'
              '292;ArtiDiag Pro;Software & Firmware;artidiag-pro;235.00;0.00;Brand: E[Topdon];<p>1-year update</p>;10;1/exim/backup/images/update.png\n'
              '307;ArtiDiag Pro;Vehicle Diagnostics///Mid-Level Diagnostic Tools;artidiag-pro;499.00;0.00;Brand: E[Topdon];<p>Diagnostic device</p>;10;1/exim/backup/images/tool.png\n'
              '315;V2200Plus;Power Solutions///Battery Testers;v2200plus;119.00;0.00;;<p>Battery</p>;10;\n'
              '326;V2200Plus;Power Solutions///Jump Starters;v2200plus;119.00;0.00;;<p>Battery</p>;10;\n')
    rows,kind=imp.parse_rows(csv_text)
    assert kind=='cs-cart'
    assert len(rows)==3
    updates=[r for r in rows if r['product_type']=='update_license']
    assert updates[0]['sku']=='LEGACY-292'
    assert updates[0]['eligible_tool_skus']=='LEGACY-307'
    assert updates[0]['slug']!='artidiag-pro'
    assert updates[0]['price_minor']=='23500'
    assert rows[1]['product_type']=='physical'
    assert rows[2]['external_id']=='315|326'
    assert 'Jump Starters' in rows[2]['category_path']
    assert rows[0]['description_en']=='1-year update'
    assert rows[0]['source_image_path']=='1/exim/backup/images/update.png'


def test_normalized_price_and_source_data_are_explicit_and_never_invent_tax_images_or_stock():
    source='sku,name_en,name_el,product_type,price_minor,currency,brand_name,category_path,eligible_tool_skus,source_stock_quantity,source_image_path\n'
    source+='RTEQ-TOPDON-ONE-PRO,TOPDON ONE Pro,,physical,410000,EUR,TOPDON,Vehicle Diagnostics > Integrated Diagnostic Tools,,10,1/exim/backup/images/a.png\n'
    records,kind=imp.parse_rows(source)
    assert kind=='normalized'
    row=imp.classify(records[0])
    assert row['price_minor']==410000
    assert row['source_metadata']['source_stock_quantity']=='10'
    assert row['source_metadata']['source_image_path']=='1/exim/backup/images/a.png'
    product=imp.make_product(row)
    assert product.image==''
    assert not product.stock_tracking
    assert product.price_minor==410000
    assert product.price_includes_tax is False
    assert product.title.get('el','')==''


def test_limited_import_must_reject_malformed_compatibility_price_and_support_scope():
    normal={'sku':'TEST-01','slug':'test-01','name_en':'Sample',
            'product_type':'physical','price_minor':'0','currency':'EUR',
            'category_path':'Diagnostics','brand_name':'TOPDON'}
    assert imp.classify(normal)['price_minor']==0
    for patch in ({'price_minor':'100.25'},{'price_minor':'-100'},
                  {'product_type':'update_license','support_scope':'both'},
                  {'product_type':'support_license','support_scope':'none'},
                  {'eligible_tool_skus':'TOOL-1|TOOL-1'}):
        with pytest.raises(ValueError):
            imp.classify({**normal,**patch})


def test_support_product_and_bundles_have_explicit_scopes():
    support=Product(title={'en':'Support'},slug='support-license',sku='SUPPORT-1',
                    product_type='support_license',support_scope='both',
                    support_duration_days=365,price_minor=25000)
    assert support.support_scope=='both'
    bundle=Product(title={'en':'Update + support'},slug='update-support',
                   sku='BUNDLE-1',product_type='bundle',support_scope='both',
                   bundle_components=[{'product_id':'license-1'},{'product_id':'support-1'}])
    assert len(bundle.bundle_components)==2
    with pytest.raises(ValidationError):
        Product(title={'en':'Device'},slug='device',sku='DEVICE-1',
                product_type='physical',support_scope='customer')


def test_definition_has_tool_customer_and_combined_scope():
    for scope in ('tool','customer','both'):
        definition=Definition(title={'en':'Support'},slug='support-'+scope,
                entitlement_kind='support',duration_days=365,
                support_scope=scope,requires_tool=scope in ('tool','both'))
        assert definition.support_scope==scope


def test_shop_import_never_treats_customer_points_as_tuning_wallet_points():
    rows=imp.legacy_rows([{
        'Product id':'551','Product name':'ArtiDiag Tool','Category':'Vehicle Diagnostics///DIY Tools',
        'Price':'59.00','List price':'0.00','Pay by points':'Y','Quantity':'10',
    }])
    item=imp.classify(rows[0])
    assert item['source_metadata']['source_pay_by_points']=='Y'
    assert item['price_minor']==5900
    assert 'points' not in item


def test_delete_guard_blocks_products_referenced_by_orders_licenses_or_bundles(monkeypatch):
    class Collection:
        def __init__(self,name):self.name=name
        async def find_one(self,query,projection,session=None):
            if self.name=='checkout_orders':
                assert {'items.product_id':'tool-1'} in query['$or']
                return {'id':'order-1'}
            return None
    class FakeDb:
        def __getitem__(self,name):return Collection(name)
    monkeypatch.setattr(shop_product_deletion,'db',FakeDb())
    result=asyncio.run(shop_product_deletion.deletion_blockers('tool-1'))
    assert result==['checkout_orders']


def test_delete_requires_reason_and_exact_sku_input():
    model=shop_product_deletion.DeleteProductRequest(revision=3,confirm_sku='TOOL-1',
                                                    reason='Duplicate unused import')
    assert model.confirm_sku=='TOOL-1'
    with pytest.raises(ValidationError):
        shop_product_deletion.DeleteProductRequest(revision=3,confirm_sku='TOOL-1',reason='no')


def test_normalized_catalogue_import_accepts_euros_and_keeps_legacy_minor_columns():
    euro_csv=('sku,name_en,product_type,price_eur,list_price_eur,currency,brand_name,category_path\n'
              'EUR-TOOL-01,Euro Tool,physical,410.25,499.90,EUR,TOPDON,Diagnostics\n')
    records,kind=imp.parse_rows(euro_csv)
    assert kind=='normalized'
    row=imp.classify(records[0])
    assert row['price_minor']==41025
    assert row['list_price_minor']==49990

    legacy={'sku':'OLD-TOOL-01','slug':'old-tool-01','name_en':'Legacy Tool',
            'product_type':'physical','price_minor':'41025','currency':'EUR',
            'category_path':'Diagnostics','brand_name':'TOPDON'}
    assert imp.classify(legacy)['price_minor']==41025

    with pytest.raises(ValueError):
        imp.classify({**legacy,'price_eur':'410.25'})
    with pytest.raises(ValueError):
        imp.classify({**legacy,'price_minor':'','price_eur':'410.256'})
