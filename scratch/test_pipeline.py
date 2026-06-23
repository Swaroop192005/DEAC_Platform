import asyncio
import os
import sys

sys.path.append(r"e:\Users\swaroop.naik\RIL_BOT\DEAC_Platform")

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

from backend.db.sqlite_store import SQLiteStore
from backend.core.api_connector import DashboardAPIConnector
from backend.core.metadata_discovery import MetadataDiscovery
from backend.core.llm_client import get_llm_client
from backend.core.export_engine import ExportEngine
from backend.core.orchestrator import ConversationOrchestrator
from backend.models import ChatRequest, ExportFormat, ExportItem

async def run_pipeline():
    print("======================================================================")
    print("   DEAC Pipeline End-to-End Verification (conversational updates)")
    print("======================================================================")

    store = SQLiteStore()
    connector = DashboardAPIConnector()
    discovery = MetadataDiscovery(connector=connector, store=store)
    llm = get_llm_client()
    export_engine = ExportEngine()
    
    orchestrator = ConversationOrchestrator(
        store=store,
        connector=connector,
        discovery=discovery,
        llm=llm,
        export_engine=export_engine
    )

    session_id = "pipeline_test_session_new"
    user_id = "demo_user"
    report_id = "9" # Civil MTO (15,244 rows)
    
    # Clean previous messages and cache for clean context
    with store._conn() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM metadata_cache WHERE report_id = ?", (report_id,))
    
    # 1. Select Report 9
    print(f"\n[Step 1] Selecting report ID {report_id}...")
    res = await orchestrator.handle_message(ChatRequest(
        session_id=session_id,
        user_id=user_id,
        message=f"Select Report {report_id}"
    ))
    print("Bot Reply:")
    print(res.message)
    print(f"Suggestions generated: {res.suggestions}")

    # Helper function to send and format a conversation turn
    async def chat_turn(prompt_num: int, user_message: str):
        print(f"\n[Prompt {prompt_num}] User: {user_message}")
        req = ChatRequest(
            session_id=session_id,
            user_id=user_id,
            message=user_message
        )
        response = await orchestrator.handle_message(req)
        print("-" * 50)
        print("Bot Response:")
        print(response.message)
        if response.result and response.result.duckdb_sql:
            print(f"Executed SQL: {response.result.duckdb_sql}")
        print("-" * 50)
        return response

    # 2. Ask prompt 1: Record Count
    res1 = await chat_turn(1, "How many records are present in the Civil MTO report?")

    # 3. Ask prompt 2: Total Quantity by Discipline
    res2 = await chat_turn(2, "What is the total quantity for each discipline?")

    # 4. Ask prompt 3: Filter query
    res3 = await chat_turn(3, "Show all entries where the SHOP_OR_FIELD column equals 'F' limit to 5")

    # 5. Export result as PDF
    print("\n[Step 5] Triggering PDF export for the conversation turns...")
    
    # We will simulate a consolidated export using the results from the 3 queries
    export_items = []
    
    if res1.result:
        export_items.append(ExportItem(query="How many records are present in the Civil MTO report?", result=res1.result))
    if res2.result:
        export_items.append(ExportItem(query="What is the total quantity for each discipline?", result=res2.result))
    if res3.result:
        export_items.append(ExportItem(query="Show all entries where the SHOP_OR_FIELD column equals 'F' limit to 5", result=res3.result))

    session = store.get_session(session_id)
    report_name = "Civil MTO"
    
    pdf_path = export_engine.export(
        fmt=ExportFormat.PDF,
        result=res3.result, # Single fallback result if no items, but we pass items
        report_name=report_name,
        session_id=session_id,
        user_id=user_id,
        items=export_items
    )
    
    print("\n[SUCCESS] PDF Export Generated successfully!")
    print(f"File Path: {pdf_path}")
    print(f"File Size: {os.path.getsize(pdf_path)} bytes")
    
    # Verify file can be read and is not empty
    if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 0:
        print("Verification PASSED: PDF is generated and has a valid size.")
    else:
        print("Verification FAILED: PDF is empty or missing.")

if __name__ == "__main__":
    asyncio.run(run_pipeline())
