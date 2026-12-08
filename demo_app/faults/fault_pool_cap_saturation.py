from demo_app.load_test import run_load


def main() -> None:
    print("Injecting fault: Pool cap saturation (exceeding MAX_POOL_CAP=8)...")
    stats = run_load(total=160, workers=25, amount=75.0)
    print(stats)


if __name__ == "__main__":
    main()