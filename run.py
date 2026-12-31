"""Interactive launcher: prompts for one or more photo folders, starts the local
dashboard server, and opens it pre-filled in your browser.

  python run.py
"""
import os, subprocess, sys, time, urllib.parse, webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", 8765))


def prompt_folders():
    print("\n=== Claude Photo Organizer ===")
    print("Enter one or more photo folder paths (one per line).")
    print("Press Enter on a blank line when done (or leave empty to choose inside the dashboard):\n")
    folders = []
    while True:
        try:
            line = input(f"  Folder {len(folders) + 1}: ").strip().strip('"').strip("'")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            break
        full = os.path.abspath(os.path.expanduser(line))
        if not os.path.isdir(full):
            print(f"    Folder not found: {full}")
            continue
        if full not in folders:
            folders.append(full)
            print(f"    Added: {full}")
    return folders


def main():
    folders = prompt_folders()
    dest = ""
    if folders:
        default_dest = (
            os.path.join(os.path.dirname(folders[0].rstrip("/\\")), "Sorted Photos")
            if len(folders) > 1
            else folders[0].rstrip("/\\") + " (sorted)"
        )
        try:
            chosen = input(f"\nOutput folder for sorted copies [{default_dest}]: ").strip().strip('"').strip("'")
        except (EOFError, KeyboardInterrupt):
            chosen = ""
        dest = os.path.abspath(os.path.expanduser(chosen)) if chosen else default_dest

    url = f"http://127.0.0.1:{PORT}/"
    if folders:
        q = {"sources": "\n".join(folders), "dest": dest}
        url += "?" + urllib.parse.urlencode(q)

    server_py = os.path.join(ROOT, "scripts", "server.py")
    proc = subprocess.Popen([sys.executable, server_py], cwd=ROOT)
    time.sleep(1.0)
    print(f"\nOpening dashboard: {url}")
    print("Press Ctrl+C to stop the server.\n")
    webbrowser.open(url)
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()


if __name__ == "__main__":
    main()
