import urllib.request
import json
import os

def post_json(url, data):
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req) as response:
        return json.loads(response.read().decode("utf-8"))

def main():
    base_url = "http://localhost:8000/api"
    session_id = "test_export_session"
    user_id = "demo_user"
    report_id = "ELECTRICAL_BULK_MTO"
    report_name = "Electrical Bulk MTO"

    print("Selecting report...")
    post_json(f"{base_url}/chat/select-report", {
        "session_id": session_id,
        "user_id": user_id,
        "report_id": report_id,
        "report_name": report_name,
        "domain": "MTO",
        "subdomain": "Electrical"
    })

    print("Sending query to generate chart...")
    chat_resp = post_json(f"{base_url}/chat", {
        "session_id": session_id,
        "user_id": user_id,
        "message": "Show discipline distribution"
    })
    
    print("Chat response intent:", chat_resp.get("intent"))
    if chat_resp.get("result") and chat_resp["result"].get("chart_data"):
        print("Chart data points:", len(chat_resp["result"]["chart_data"]["data"]))
    else:
        print("No chart data in result.")

    print("\nRequesting PDF Export...")
    try:
        export_resp = post_json(f"{base_url}/export", {
            "session_id": session_id,
            "format": "pdf"
        })
        print("Export successful!")
        print("Download URL:", export_resp.get("file_url"))
    except Exception as e:
        print("Export failed:", e)

if __name__ == "__main__":
    main()
