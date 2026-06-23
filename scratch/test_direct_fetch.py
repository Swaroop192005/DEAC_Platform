import asyncio
import httpx
import time

url = "https://apigwhcdev.ril.com/CentralRWorks_NC_CommonService/1.0.0/api/CommonService/GetReportDetails"
token = "539d673f-7256-331c-9567-4e8bf723a5d9"
headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/json",
    "Content-Type": "application/json",
}

async def check_report(report_id):
    payload = {"REPORT_ID": report_id}
    print(f"--- Querying Report ID: {report_id} ---")
    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
            print(f"Status Code: {resp.status_code}")
            print(f"Time taken: {time.time() - start:.2f} seconds")
            try:
                data = resp.json()
                if isinstance(data, list):
                    print(f"Result length: {len(data)}")
                    if len(data) > 0:
                        print(f"First row keys: {list(data[0].keys())}")
                elif isinstance(data, dict):
                    rows = data.get("data") or data.get("rows") or data.get("result") or data.get("Data") or []
                    print(f"Result rows length: {len(rows)}")
                    if len(rows) > 0:
                        print(f"First row keys: {list(rows[0].keys())}")
                else:
                    print(f"Response: {data}")
            except Exception as e:
                print(f"JSON Parse/Print Error: {e}")
                print(f"Response Text: {resp.text[:500]}")
    except Exception as e:
        print(f"Error for report {report_id}: {repr(e)}")

if __name__ == "__main__":
    asyncio.run(check_report(901))
