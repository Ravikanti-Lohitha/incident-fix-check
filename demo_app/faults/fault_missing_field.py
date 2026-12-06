import httpx

if __name__ == "__main__":
    print("Injecting fault: Missing required field (amount)...")
    codes = []
    for i in range(20):
        r = httpx.post("http://127.0.0.1:8001/pay", json={"user_id": f"u{i}"}, timeout=5.0)
        codes.append(r.status_code)
    print({"total": len(codes), "unprocessable_422": codes.count(422)})