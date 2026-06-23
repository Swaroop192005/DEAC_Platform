import asyncio
import os
import sys

sys.path.append(r"e:\Users\swaroop.naik\RIL_BOT\DEAC_Platform")

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

from backend.core.api_connector import DashboardAPIConnector
from backend.core.analytics_engine import AnalyticsEngine
from backend.core.query_translator import QueryTranslator
from backend.models import QueryPlan, QueryIntent, QueryOperation, QueryFilter, FilterOperator

async def test_case_insensitive():
    connector = DashboardAPIConnector()
    print("Fetching rows for Civil MTO (report 9)...")
    rows = await connector.collect_all_data("9")
    print(f"Loaded {len(rows)} rows.")
    
    engine = AnalyticsEngine()
    engine.load_data(rows, "9")
    
    # 1. Test case-insensitive EQUAL_TO
    plan_z415 = QueryPlan(
        intent=QueryIntent.QUERY,
        report="9",
        columns=["QUANTITY"],
        operation=QueryOperation.SUM,
        filters=[
            QueryFilter(column="UNIT", operator=FilterOperator.EQUAL_TO, value="z415")  # Lowercase!
        ]
    )
    
    translator = QueryTranslator()
    sql_z415 = translator.translate(plan_z415)
    print("\nTranslated SQL (for z415 filter):")
    print(sql_z415)
    
    result_z415 = engine.execute_plan(plan_z415)
    print("\nExecution Result (z415):")
    print("Rows:", result_z415.rows)
    print("Total Rows:", result_z415.total_rows)
    print("NL Summary:", result_z415.natural_language_summary)
    
    # 2. Test case-insensitive CONTAINS (LIKE)
    plan_contains = QueryPlan(
        intent=QueryIntent.QUERY,
        report="9",
        columns=["UNIT"],
        operation=QueryOperation.COUNT,
        filters=[
            QueryFilter(column="UNIT", operator=FilterOperator.CONTAINS, value="z41")  # Lowercase contains!
        ]
    )
    sql_contains = translator.translate(plan_contains)
    print("\nTranslated SQL (for CONTAINS z41 filter):")
    print(sql_contains)
    
    result_contains = engine.execute_plan(plan_contains)
    print("\nExecution Result (CONTAINS z41):")
    print("Rows:", result_contains.rows)
    
if __name__ == "__main__":
    asyncio.run(test_case_insensitive())
