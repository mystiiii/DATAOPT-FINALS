"""
Exports the authoritative AdventureWorks2019 analytical tables/views from the live
SQL Server instance into a compact, indexed, read-only SQLite database for 24/7
cloud hosting (e.g. Render Free Tier) when a local SQL Server instance is unreachable.

Usage:
    .venv/bin/python scripts/export_adventureworks_sqlite.py
"""
import os
import sys
import sqlite3
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from reports.services.db_helper import get_connection

OUT_PATH = BASE_DIR / 'data' / 'adventureworks2019_readonly.db'

TABLES = [
    (
        'Sales.SalesOrderHeader',
        'SELECT SalesOrderID, OrderDate, SubTotal, TotalDue, CustomerID, TerritoryID, BillToAddressID FROM Sales.SalesOrderHeader',
        [
            'CREATE INDEX idx_soh_id ON "Sales.SalesOrderHeader"(SalesOrderID)',
            'CREATE INDEX idx_soh_cust ON "Sales.SalesOrderHeader"(CustomerID)',
            'CREATE INDEX idx_soh_terr ON "Sales.SalesOrderHeader"(TerritoryID)',
            'CREATE INDEX idx_soh_addr ON "Sales.SalesOrderHeader"(BillToAddressID)',
            'CREATE INDEX idx_soh_date ON "Sales.SalesOrderHeader"(OrderDate)',
        ],
    ),
    (
        'Sales.SalesOrderDetail',
        'SELECT SalesOrderID, SalesOrderDetailID, ProductID, OrderQty, UnitPrice, UnitPriceDiscount, LineTotal FROM Sales.SalesOrderDetail',
        [
            'CREATE INDEX idx_sod_soh ON "Sales.SalesOrderDetail"(SalesOrderID)',
            'CREATE INDEX idx_sod_prod ON "Sales.SalesOrderDetail"(ProductID)',
        ],
    ),
    (
        'Sales.Customer',
        'SELECT CustomerID, PersonID, StoreID, TerritoryID FROM Sales.Customer',
        [
            'CREATE INDEX idx_cust_id ON "Sales.Customer"(CustomerID)',
            'CREATE INDEX idx_cust_person ON "Sales.Customer"(PersonID)',
            'CREATE INDEX idx_cust_store ON "Sales.Customer"(StoreID)',
        ],
    ),
    (
        'Sales.Store',
        'SELECT BusinessEntityID, Name FROM Sales.Store',
        ['CREATE INDEX idx_store_id ON "Sales.Store"(BusinessEntityID)'],
    ),
    (
        'Sales.SalesTerritory',
        'SELECT TerritoryID, Name, [Group] FROM Sales.SalesTerritory',
        ['CREATE INDEX idx_terr_id ON "Sales.SalesTerritory"(TerritoryID)'],
    ),
    (
        'Sales.vStoreWithDemographics',
        'SELECT BusinessEntityID, Specialty, BusinessType FROM Sales.vStoreWithDemographics',
        ['CREATE INDEX idx_vstore_id ON "Sales.vStoreWithDemographics"(BusinessEntityID)'],
    ),
    (
        'Sales.vPersonDemographics',
        'SELECT BusinessEntityID, YearlyIncome, Occupation FROM Sales.vPersonDemographics',
        ['CREATE INDEX idx_vperson_id ON "Sales.vPersonDemographics"(BusinessEntityID)'],
    ),
    (
        'Person.Person',
        'SELECT BusinessEntityID, FirstName, LastName FROM Person.Person',
        ['CREATE INDEX idx_person_id ON "Person.Person"(BusinessEntityID)'],
    ),
    (
        'Person.Address',
        'SELECT AddressID, StateProvinceID FROM Person.Address',
        [
            'CREATE INDEX idx_addr_id ON "Person.Address"(AddressID)',
            'CREATE INDEX idx_addr_sp ON "Person.Address"(StateProvinceID)',
        ],
    ),
    (
        'Person.StateProvince',
        'SELECT StateProvinceID, Name, CountryRegionCode FROM Person.StateProvince',
        [
            'CREATE INDEX idx_sp_id ON "Person.StateProvince"(StateProvinceID)',
            'CREATE INDEX idx_sp_cr ON "Person.StateProvince"(CountryRegionCode)',
        ],
    ),
    (
        'Person.CountryRegion',
        'SELECT CountryRegionCode, Name FROM Person.CountryRegion',
        ['CREATE INDEX idx_cr_code ON "Person.CountryRegion"(CountryRegionCode)'],
    ),
    (
        'Production.Product',
        'SELECT ProductID, Name, ProductNumber, ProductSubcategoryID, StandardCost, ListPrice FROM Production.Product',
        [
            'CREATE INDEX idx_prod_id ON "Production.Product"(ProductID)',
            'CREATE INDEX idx_prod_sub ON "Production.Product"(ProductSubcategoryID)',
        ],
    ),
    (
        'Production.ProductSubcategory',
        'SELECT ProductSubcategoryID, ProductCategoryID, Name FROM Production.ProductSubcategory',
        [
            'CREATE INDEX idx_ps_id ON "Production.ProductSubcategory"(ProductSubcategoryID)',
            'CREATE INDEX idx_ps_cat ON "Production.ProductSubcategory"(ProductCategoryID)',
        ],
    ),
    (
        'Production.ProductCategory',
        'SELECT ProductCategoryID, Name FROM Production.ProductCategory',
        ['CREATE INDEX idx_pc_id ON "Production.ProductCategory"(ProductCategoryID)'],
    ),
    (
        'Production.ProductCostHistory',
        'SELECT ProductID, StartDate, EndDate, StandardCost FROM Production.ProductCostHistory',
        ['CREATE INDEX idx_pch_prod ON "Production.ProductCostHistory"(ProductID)'],
    ),
    (
        'Production.WorkOrder',
        'SELECT WorkOrderID, ProductID, ScrapReasonID, OrderQty, ScrappedQty, StartDate FROM Production.WorkOrder',
        [
            'CREATE INDEX idx_wo_prod ON "Production.WorkOrder"(ProductID)',
            'CREATE INDEX idx_wo_sr ON "Production.WorkOrder"(ScrapReasonID)',
        ],
    ),
    (
        'Production.ScrapReason',
        'SELECT ScrapReasonID, Name FROM Production.ScrapReason',
        ['CREATE INDEX idx_sr_id ON "Production.ScrapReason"(ScrapReasonID)'],
    ),
    (
        'Purchasing.Vendor',
        'SELECT BusinessEntityID, Name FROM Purchasing.Vendor',
        ['CREATE INDEX idx_vend_id ON "Purchasing.Vendor"(BusinessEntityID)'],
    ),
    (
        'Purchasing.PurchaseOrderHeader',
        'SELECT PurchaseOrderID, VendorID, OrderDate, SubTotal, Freight, TotalDue FROM Purchasing.PurchaseOrderHeader',
        ['CREATE INDEX idx_poh_vend ON "Purchasing.PurchaseOrderHeader"(VendorID)'],
    ),
]


def _coerce(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def main():
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = OUT_PATH.with_suffix('.db.tmp')
    if tmp_path.exists():
        tmp_path.unlink()

    mssql_conn = get_connection()
    sq_conn = sqlite3.connect(str(tmp_path))
    sq_conn.execute('PRAGMA journal_mode = OFF;')
    sq_conn.execute('PRAGMA synchronous = OFF;')

    total_rows = 0
    try:
        with mssql_conn.cursor() as cur:
            for table_name, select_sql, indexes in TABLES:
                cur.execute(select_sql)
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                col_defs = ', '.join(f'"{c}"' for c in cols)
                sq_conn.execute(f'CREATE TABLE "{table_name}" ({col_defs});')
                placeholders = ', '.join('?' for _ in cols)
                coerced = [tuple(_coerce(v) for v in r) for r in rows]
                if coerced:
                    sq_conn.executemany(
                        f'INSERT INTO "{table_name}" VALUES ({placeholders});',
                        coerced,
                    )
                for idx_sql in indexes:
                    sq_conn.execute(idx_sql)
                total_rows += len(coerced)
                print(f'Exported {table_name}: {len(coerced):,} rows')
        sq_conn.commit()
        sq_conn.execute('VACUUM;')
    finally:
        mssql_conn.close()
        sq_conn.close()

    os.replace(tmp_path, OUT_PATH)
    size_mb = OUT_PATH.stat().st_size / (1024 * 1024)
    print(f'\nDone! Wrote {OUT_PATH} ({total_rows:,} rows, {size_mb:.2f} MB)')


if __name__ == '__main__':
    main()
