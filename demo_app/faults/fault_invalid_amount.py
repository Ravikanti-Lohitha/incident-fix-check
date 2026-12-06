from demo_app.load_test import run_load

if __name__ == "__main__":
    print("Injecting fault: Invalid negative payment amounts...")
    run_load(url="http://127.0.0.1:8001", total=30, workers=5, amount=-50.0)