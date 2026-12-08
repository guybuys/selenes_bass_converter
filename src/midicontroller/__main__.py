def main() -> None:
    try:
        from midicontroller.ui.main_window import run
    except ImportError as exc:
        print("Missing dependency. Run: pip install -e .")
        print(exc)
        raise SystemExit(1) from exc
    raise SystemExit(run())


if __name__ == "__main__":
    main()
