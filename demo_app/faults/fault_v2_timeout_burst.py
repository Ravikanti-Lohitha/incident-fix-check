from demo_app.load_test import run_load


def main() -> None:
    print("Injecting fault: v2.0 high-concurrency timeout burst...")
    stats = run_load(total=200, workers=50, amount=100.0)
    print(stats)


if __name__ == "__main__":
    main()