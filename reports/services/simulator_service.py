from .db_helper import execute_query


def get_simulator_products():
    """
    Returns AdventureWorks products with live ListPrice, StandardCost, historical
    sales volume, realized discount rate, and factory scrap rate for the Deal &
    Pricing Simulator tool.
    """
    sql = """
    WITH SalesAgg AS (
        SELECT
            sod.ProductID,
            SUM(sod.OrderQty) AS UnitsSold,
            SUM(sod.OrderQty * sod.UnitPrice) AS GrossSales,
            SUM(sod.OrderQty * sod.UnitPrice * sod.UnitPriceDiscount) AS DiscountLoss,
            SUM(sod.LineTotal) AS NetRevenue,
            CASE WHEN SUM(sod.OrderQty * sod.UnitPrice) > 0
                 THEN ROUND((SUM(sod.OrderQty * sod.UnitPrice * sod.UnitPriceDiscount) / SUM(sod.OrderQty * sod.UnitPrice)) * 100, 2)
                 ELSE 0 END AS AvgDiscountPct,
            CASE WHEN SUM(sod.OrderQty) > 0
                 THEN ROUND(SUM(sod.LineTotal) / SUM(sod.OrderQty), 2)
                 ELSE 0 END AS AvgRealizedPrice
        FROM Sales.SalesOrderDetail sod
        GROUP BY sod.ProductID
    ),
    ScrapAgg AS (
        SELECT
            wo.ProductID,
            SUM(wo.OrderQty) AS WorkOrderQty,
            SUM(wo.ScrappedQty) AS TotalScrappedQty
        FROM Production.WorkOrder wo
        GROUP BY wo.ProductID
    )
    SELECT
        p.ProductID,
        p.Name AS ProductName,
        p.ProductNumber,
        COALESCE(pc.Name, 'Uncategorized') AS Category,
        COALESCE(ps.Name, 'General') AS Subcategory,
        p.ListPrice,
        p.StandardCost,
        COALESCE(sa.UnitsSold, 0) AS UnitsSold,
        COALESCE(sa.GrossSales, 0) AS GrossSales,
        COALESCE(sa.DiscountLoss, 0) AS DiscountLoss,
        COALESCE(sa.NetRevenue, 0) AS NetRevenue,
        COALESCE(sa.AvgDiscountPct, 0) AS AvgDiscountPct,
        COALESCE(sa.AvgRealizedPrice, p.ListPrice) AS AvgRealizedPrice,
        COALESCE(sc.TotalScrappedQty, 0) AS TotalScrappedQty,
        CASE WHEN COALESCE(sc.WorkOrderQty, 0) > 0
             THEN ROUND((CAST(COALESCE(sc.TotalScrappedQty, 0) AS FLOAT) / sc.WorkOrderQty) * 100, 2)
             ELSE 0 END AS ScrapRatePct
    FROM Production.Product p
    LEFT JOIN Production.ProductSubcategory ps ON ps.ProductSubcategoryID = p.ProductSubcategoryID
    LEFT JOIN Production.ProductCategory pc ON pc.ProductCategoryID = ps.ProductCategoryID
    LEFT JOIN SalesAgg sa ON sa.ProductID = p.ProductID
    LEFT JOIN ScrapAgg sc ON sc.ProductID = p.ProductID
    WHERE p.ListPrice > 0 AND p.StandardCost > 0
    ORDER BY COALESCE(sa.NetRevenue, 0) DESC, p.ListPrice DESC;
    """
    return execute_query(sql)


def search_entities(query, is_supervisor=False, is_manager=False, limit_per_group=5):
    """
    Parameterized, role-scoped global search across AdventureWorks2019 entities:
    - Products & Territories: all authenticated roles
    - Customers: Supervisor, Manager, Administrator
    - Vendors: Manager, Administrator
    """
    term = (query or '').strip()
    if len(term) < 2:
        return {'products': [], 'territories': [], 'customers': [], 'vendors': []}

    like_val = f"%{term}%"
    results = {'products': [], 'territories': [], 'customers': [], 'vendors': []}

    # Products (all roles; scoped to sold products so clicking opens a live match in Sales)
    prod_sql = f"""
    SELECT TOP ({int(limit_per_group)})
        p.ProductID,
        p.Name AS ProductName,
        p.ProductNumber,
        COALESCE(pc.Name, 'Uncategorized') AS Category,
        p.ListPrice,
        SUM(sod.LineTotal) AS TotalRevenue
    FROM Production.Product p
    JOIN Sales.SalesOrderDetail sod ON sod.ProductID = p.ProductID
    LEFT JOIN Production.ProductSubcategory ps ON ps.ProductSubcategoryID = p.ProductSubcategoryID
    LEFT JOIN Production.ProductCategory pc ON pc.ProductCategoryID = ps.ProductCategoryID
    WHERE p.Name LIKE ? OR p.ProductNumber LIKE ? OR pc.Name LIKE ?
    GROUP BY p.ProductID, p.Name, p.ProductNumber, pc.Name, p.ListPrice
    ORDER BY TotalRevenue DESC, p.Name ASC;
    """
    results['products'] = execute_query(prod_sql, (like_val, like_val, like_val)) or []

    # Territories (all roles)
    terr_sql = f"""
    SELECT TOP ({int(limit_per_group)})
        st.TerritoryID,
        st.Name AS TerritoryName,
        st.[Group] AS TerritoryGroup,
        COUNT(soh.SalesOrderID) AS TotalOrders,
        COALESCE(SUM(soh.TotalDue), 0) AS TotalRevenue
    FROM Sales.SalesTerritory st
    LEFT JOIN Sales.SalesOrderHeader soh ON soh.TerritoryID = st.TerritoryID
    WHERE st.Name LIKE ? OR st.[Group] LIKE ?
    GROUP BY st.TerritoryID, st.Name, st.[Group]
    ORDER BY TotalRevenue DESC;
    """
    results['territories'] = execute_query(terr_sql, (like_val, like_val)) or []

    # Customers (Supervisor+)
    if is_supervisor:
        cust_sql = f"""
        SELECT TOP ({int(limit_per_group)})
            c.CustomerID,
            COALESCE(p.FirstName + ' ' + p.LastName, s.Name) AS CustomerName,
            CASE WHEN c.StoreID IS NOT NULL THEN 'Store (B2B)' ELSE 'Individual (B2C)' END AS CustomerType,
            COUNT(soh.SalesOrderID) AS Orders,
            COALESCE(SUM(soh.TotalDue), 0) AS TotalSpent
        FROM Sales.Customer c
        JOIN Sales.SalesOrderHeader soh ON soh.CustomerID = c.CustomerID
        LEFT JOIN Person.Person p ON p.BusinessEntityID = c.PersonID
        LEFT JOIN Sales.Store s ON s.BusinessEntityID = c.StoreID
        WHERE (p.FirstName + ' ' + p.LastName) LIKE ? OR s.Name LIKE ?
        GROUP BY c.CustomerID, p.FirstName, p.LastName, s.Name, c.StoreID
        ORDER BY TotalSpent DESC;
        """
        results['customers'] = execute_query(cust_sql, (like_val, like_val)) or []

    # Vendors (Manager+; matched to active purchasing vendors in Cost report)
    if is_manager:
        vend_sql = f"""
        SELECT TOP ({int(limit_per_group)})
            v.BusinessEntityID AS VendorID,
            v.Name AS VendorName,
            COUNT(poh.PurchaseOrderID) AS PurchaseOrdersCount,
            COALESCE(SUM(poh.TotalDue), 0) AS TotalSpent
        FROM Purchasing.Vendor v
        JOIN Purchasing.PurchaseOrderHeader poh ON poh.VendorID = v.BusinessEntityID
        WHERE v.Name LIKE ?
        GROUP BY v.BusinessEntityID, v.Name
        ORDER BY TotalSpent DESC;
        """
        results['vendors'] = execute_query(vend_sql, (like_val,)) or []

    return results
