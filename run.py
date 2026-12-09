import os
import re
import socket
import subprocess
import uvicorn


def get_candidate_ips() -> list[tuple[str, str]]:
    """Return labeled IPv4 addresses (prioritizing Wi-Fi / Ethernet over virtual adapters)."""
    results: list[tuple[str, str]] = []
    try:
        out = subprocess.check_output(["ipconfig"], text=True, errors="ignore")
        current_adapter = "Réseau"
        for line in out.splitlines():
            stripped = line.strip()
            if stripped and not line.startswith(" ") and stripped.endswith(":"):
                current_adapter = stripped.rstrip(":")
            elif "IPv4" in line:
                m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                if m:
                    ip = m.group(1)
                    if not ip.startswith(("127.", "169.254.")):
                        results.append((current_adapter, ip))
    except Exception:
        pass

    if not results:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                results.append(("Réseau local", s.getsockname()[0]))
        except OSError:
            pass

    def priority(item: tuple[str, str]) -> int:
        name = item[0].lower()
        if "wi-fi" in name or "wifi" in name:
            return 0
        if "ethernet" in name and "radmin" not in name and "2" not in name:
            return 1
        if "tailscale" in name:
            return 2
        if "192.168.137." in item[1]:
            return 3
        return 4

    results.sort(key=priority)
    return results


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    ips = get_candidate_ips()
    print("\n====================================================")
    print("  Bulle — Application de messagerie mobile")
    print("====================================================")
    print(f"  Sur ce PC : http://localhost:{port}")
    if ips:
        print("\n  Sur votre téléphone (ouvrez dans Chrome / Safari) :")
        for idx, (label, ip) in enumerate(ips):
            star = "  <-- recommandé (Wi-Fi)" if idx == 0 else ""
            print(f"    • http://{ip}:{port}  ({label}){star}")
    else:
        print(f"  Sur téléphone : http://127.0.0.1:{port}")
    print("\n  (Gardez cette fenêtre ouverte pendant l'utilisation)")
    print("====================================================\n")
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=False)
