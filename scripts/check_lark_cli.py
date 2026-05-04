import shutil
import subprocess


def main() -> None:
    exe = shutil.which("lark-cli")
    if not exe:
        print("lark-cli not found. Mock mode is ready; lark mode needs lark-cli installed.")
        return
    print(f"lark-cli found: {exe}")
    proc = subprocess.run(["lark-cli", "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(proc.stdout)
    if proc.stderr:
        print(proc.stderr)


if __name__ == "__main__":
    main()
