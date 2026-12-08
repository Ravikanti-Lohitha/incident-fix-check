from demo_app.load_test import run_load


def main() -> None:
    print("Injecting fault: Zero payment amounts (amount=0.0)...")
    stats = run_load(total=25, workers=5, amount=0.0)
    print(stats)


if __name__ == "__main__":
    main()