from demo_app.load_test import run_load

if __name__ == "__main__":
    print("Injecting fault: Connection pool exhaustion (traffic spike)...")
    run_load(url="http://127.0.0.1:8001", total=300, workers=40)