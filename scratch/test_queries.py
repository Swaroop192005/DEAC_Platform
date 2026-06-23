import urllib.request
import json
import sys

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
    session_id = "test_verification_session"
    user_id = "demo_user"
    report_id = "ELECTRICAL_BULK_MTO"
    report_name = "Electrical Bulk MTO"

    print("Selecting report...")
    select_resp = post_json(f"{base_url}/chat/select-report", {
        "session_id": session_id,
        "user_id": user_id,
        "report_id": report_id,
        "report_name": report_name,
        "domain": "MTO",
        "subdomain": "Electrical"
    })
    print("Report selected response:", select_resp.get("message"))

    queries = [
        "Show top 10 units by total quantity",
        "Count records by discipline",
        "Show discipline distribution",
        "Find missing values in QUANTITY column",
        "Show total quantity for discipline E",
        "List all unique units",
        "Show quantity summary by area",
    ]

    print("\n=== TESTING SUGGESTED QUESTIONS ===")
    for q in queries:
        print(f"\nUser Question: {q}")
        try:
            resp = post_json(f"{base_url}/chat", {
                "session_id": session_id,
                "user_id": user_id,
                "message": q
            })
            print(f"Response Intent: {resp.get('intent')}")
            print(f"Response Message:\n{resp.get('message')}")
            if resp.get("result"):
                print("Result rows returned:", len(resp["result"]["rows"]))
            else:
                print("No execution result.")
        except Exception as e:
            print(f"Error executing query: {e}")

if __name__ == "__main__":
    main()
