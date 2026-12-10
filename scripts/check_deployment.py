"""Read-only deployment checks; never opens a camera connection or starts a container."""
import argparse
import base64
from configparser import ConfigParser
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import socket
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from region_calibration import CalibrationStore, camera_key, load_source_map


def command_path(command, flag):
    if (not isinstance(command, list) or command.count(flag) != 1
            or any(token != flag and token.startswith("--") and flag.startswith(token.partition("=")[0])
                   for token in command)):
        raise ValueError(f"Worker argument must occur exactly once: {flag}")
    index = command.index(flag) + 1
    if index >= len(command):
        raise ValueError(f"Missing worker argument value: {flag}")
    return command[index]


def mounted_path(volumes, container_path):
    path = PurePosixPath(container_path)
    candidates = [v for v in volumes if path.is_relative_to(v["target"])]
    if not candidates:
        raise ValueError("Required input is not in a bind mount")
    volume = max(candidates, key=lambda v: len(v["target"]))
    source = Path(volume["source"]).resolve()
    result = (source / path.relative_to(volume["target"])).resolve()
    if not result.is_relative_to(source):
        raise ValueError("Input path escapes its bind mount")
    return result


def sources(path):
    rows = [s.strip() for s in path.read_text(encoding="utf-8-sig").splitlines()
            if s.strip() and not s.lstrip().startswith("#")]
    if not rows or len(set(rows)) != len(rows):
        raise ValueError("Source list must be nonempty and unique")
    return rows


def relay_config(root):
    path = (root / "config/raw-relay.json").resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Raw relay configuration escapes this repository")
    return json.loads(path.read_text())


def upstream(root, url):
    parsed = urlsplit(url)
    if (parsed.hostname or "").lower().rstrip(".") != "raw-relay":
        return url
    if parsed.hostname != "raw-relay":
        raise ValueError("Use the canonical raw-relay RTSP URL")
    if parsed.scheme != "rtsp" or parsed.port != 8554 or parsed.query or parsed.fragment:
        raise ValueError("Use the canonical raw-relay RTSP URL")
    config = relay_config(root)
    route = config["paths"].get(parsed.path.lstrip("/"))
    if not route or route.get("sourceOnDemand") is not True:
        raise ValueError("Raw relay route must exist and use on-demand source activation")
    source = route.get("source", "")
    origin = urlsplit(source)
    if origin.scheme not in {"rtsp", "rtsps"} or not origin.hostname or origin.hostname == "raw-relay":
        raise ValueError("Raw relay must forward an explicit original RTSP source, not itself or an HTTP preview")
    return source


def shared_capture_paths(production, paths, sessions):
    """Require actual RTSP readers from the running production container."""
    if (not production or production.get("State", {}).get("Status") != "running"
            or production.get("State", {}).get("Health", {}).get("Status") != "healthy"
            or "--source-map" not in production.get("Config", {}).get("Cmd", [])):
        return set()
    network = production.get("NetworkSettings", {}).get("Networks", {}).get("huawei-infer-raw", {})
    addresses = {ip for ip in [network.get("IPAddress"), network.get("GlobalIPv6Address")] if ip}
    valid = {}
    for session in sessions:
        remote = session.get("remoteAddr", "").rsplit(":", 1)[0].strip("[]")
        if session.get("state") == "read" and remote in addresses:
            valid[session["id"]] = session.get("path")
    return {path["name"] for path in paths
            if path.get("available", path.get("ready", False))
            and any(reader.get("type") == "rtspSession"
                    and valid.get(reader.get("id")) == path["name"]
                    for reader in path.get("readers") or [])}


def verified_offline_paths(root, production, paths, online_paths):
    """Offline admission proves loaded relay inputs, never working video or FPS."""
    proof_path = root / "config/shared-capture-proof.json"
    if not online_paths or not proof_path.exists():
        return set()
    proof = json.loads(proof_path.read_text())
    if (production["Image"] != proof["image"] or production["Config"]["Cmd"] != proof["command"]
            or production["Config"].get("Entrypoint") != proof["entrypoint"]
            or production["Config"].get("User") != proof["user"]):
        raise ValueError("Production runtime differs from the reviewed shared-capture image/command")
    command = production["Config"]["Cmd"]
    mounts = [{"source": m["Source"], "target": m["Destination"]} for m in production["Mounts"]]
    if not any(m["Destination"] == "/config" and m["RW"] is False for m in production["Mounts"]):
        raise ValueError("Production source/map must use a read-only config mount")
    internal = [command_path(command, flag) for flag in ["--sources-file", "--source-map"]]
    files = [mounted_path(mounts, name) for name in internal]
    if set(map(str, files)) != set(proof["files"]):
        raise ValueError("Production source/map paths differ from the reviewed inputs")
    started = datetime.strptime(production["State"]["StartedAt"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    expected = [proof["files"][str(file)] for file in files]
    for file, digest in zip(files, expected):
        stat = file.stat()
        if max(stat.st_mtime, stat.st_ctime) >= started or hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError("Production source/map changed since the reviewed startup")
    code = "import hashlib,sys;print(' '.join(hashlib.sha256(open(p,'rb').read()).hexdigest() for p in sys.argv[1:]))"
    actual = subprocess.run(["docker", "exec", production["Id"], "python3", "-c", code] + internal,
                            check=True, capture_output=True, text=True).stdout.split()
    if actual != expected:
        raise ValueError("Production container source/map readback does not match")
    urls = sources(files[0])
    load_source_map(files[1], urls)
    if len(urls) != proof["source_count"]:
        raise ValueError("Production source count differs from the reviewed startup")
    if any(urlsplit(url).scheme != "rtsp" or urlsplit(url).netloc != "raw-relay:8554" for url in urls):
        raise ValueError("Reviewed production inputs must all use the canonical raw relay")
    configured = {urlsplit(url).path.lstrip("/") for url in urls}
    return {p["name"] for p in paths if p["name"] in configured
            and p.get("available") is False}


def check_relay_runtime(root, production=None):
    config = relay_config(root)
    user = next(u for u in config["authInternalUsers"] if u["user"] == "preflight")
    token = base64.b64encode((user["user"] + ":" + user["pass"]).encode()).decode()
    def get(path):
        request = Request("http://127.0.0.1:19997/v3/" + path,
                          headers={"Authorization": "Basic " + token})
        with urlopen(request, timeout=5) as response:
            return json.load(response)
    configured = {p["name"]: p for p in get("config/paths/list")["items"]}
    if set(configured) != set(config["paths"]):
        raise ValueError("Running raw-relay paths differ from the repository configuration")
    for name, route in config["paths"].items():
        if (configured[name].get("source") != route["source"]
                or configured[name].get("sourceOnDemand") is not True):
            raise ValueError("Running raw-relay source/on-demand configuration differs")
    active = get("paths/list")["items"]
    sessions = get("rtspsessions/list")["items"] if production is not None else []
    verified = shared_capture_paths(production, active, sessions)
    offline = verified_offline_paths(root, production, active, verified) if production is not None else set()
    return {"paths": len(configured), "ready": sum(bool(p.get("available", p.get("ready", False))) for p in active),
            "readers": sum(len(p.get("readers") or []) for p in active), "production_paths": sorted(verified), "verified_offline_paths": sorted(offline)}


def check_deployment(root, config, production, raw_relay=False, verified_shared_paths=frozenset()):
    root = root.resolve()
    if config.get("name") != "huawei-infer" or set(config["services"]) != {"worker"}:
        raise ValueError("Expected the huawei-infer worker project only")
    worker = config["services"]["worker"]
    if worker.get("network_mode") == "host":
        raise ValueError("Worker must not use the host network")
    devices = worker["deploy"]["resources"]["reservations"]["devices"]
    if len(devices) != 1 or devices[0].get("device_ids") != ["2"]:
        raise ValueError("Test worker must explicitly select host GPU 2")
    production_devices = production["HostConfig"].get("DeviceRequests") or []
    if not production_devices or any(not d.get("DeviceIDs") or d.get("Count") == -1
            or any(not g.isdecimal() for g in d["DeviceIDs"]) for d in production_devices):
        raise ValueError("Cannot prove production GPU isolation; explicit host GPU indices are required")
    production_gpus = {g for d in production_devices for g in d["DeviceIDs"]}
    if "2" in production_gpus:
        raise ValueError("Production currently uses GPU 2")
    volumes = worker["volumes"]
    production_paths = [Path(m["Source"]).resolve() for m in production["Mounts"]]
    for volume in volumes:
        path = Path(volume["source"]).resolve()
        if volume.get("type") != "bind" or not path.is_relative_to(root) or not path.is_dir():
            raise ValueError("Every worker bind source must be a real directory inside this repository")
        if not volume.get("read_only") and any(
                path.is_relative_to(p) or p.is_relative_to(path) for p in production_paths):
            raise ValueError("Writable worker mounts must not overlap production mounts")
    mounts = {v["target"]: v for v in volumes}
    for target in ["/config", "/app/models", "/runtime", "/data"]:
        if target not in mounts:
            raise ValueError(f"Missing required mount: {target}")
    if not all(mounts[t].get("read_only") for t in ["/config", "/app/models"]):
        raise ValueError("Configuration and models must be mounted read-only")
    if any(mounts[t].get("read_only") for t in ["/runtime", "/data"]):
        raise ValueError("Runtime and data must remain writable")
    if len({Path(v["source"]).resolve() for v in mounts.values()}) != len(mounts):
        raise ValueError("Worker mounts must use separate directories")
    ports = worker["ports"]
    published = [int(p["published"]) for p in ports]
    reserved = {18090, 18096, 18097, 18098}
    reserved.update(int(p["HostPort"]) for bindings in production["HostConfig"].get("PortBindings", {}).values()
                    for p in bindings or [])
    if ({p["target"] for p in ports} != {8000, 8001, 8002} or len(ports) != 3
            or len(set(published)) != 3 or any(not 1 <= p <= 65535 or p in reserved for p in published)
            or any(p.get("protocol", "tcp") != "tcp" for p in ports)):
        raise ValueError("Use three distinct TCP preview ports outside the production ports")
    command = worker["command"]
    for flag, target in [("--events-db", "/data"), ("--calibration-writable", "/runtime")]:
        path = PurePosixPath(command_path(command, flag))
        if path == PurePosixPath(target) or not path.is_relative_to(target):
            raise ValueError(f"{flag} must be a file under writable {target}")
        if not mounted_path(volumes, str(path)).parent.is_dir():
            raise ValueError(f"Parent directory for {flag} does not exist")
    test_sources = sources(mounted_path(volumes, command_path(command, "--sources-file")))
    prod_volumes = [{"source": m["Source"], "target": m["Destination"]} for m in production["Mounts"]]
    prod_sources = sources(mounted_path(prod_volumes, command_path(production["Config"]["Cmd"], "--sources-file")))
    production_hosts = {(urlsplit(upstream(root, u)).hostname or "").lower().rstrip(".") for u in prod_sources}
    overlap = []
    for index, url in enumerate(test_sources, 1):
        parsed = urlsplit(url)
        if parsed.scheme not in {"rtsp", "rtsps"} or not parsed.hostname:
            raise ValueError("Live input must be raw RTSP; production HTTP previews are not accepted")
        if raw_relay and (parsed.hostname != "raw-relay" or parsed.port != 8554):
            raise ValueError("Raw-relay mode requires canonical raw-relay:8554 inputs for every source")
        origin = urlsplit(upstream(root, url))
        shared = (parsed.hostname == "raw-relay" and url in prod_sources
                  and parsed.path.lstrip("/") in verified_shared_paths)
        if not shared and origin.hostname.lower().rstrip(".") in production_hosts:
            overlap.append(index)
    if overlap:
        raise ValueError("Input or raw-relay upstream shares production camera/NVR hosts at source lines " + ",".join(map(str, overlap)))
    stores = [CalibrationStore(mounted_path(volumes, command_path(command, flag)))
              for flag in ["--calibration-writable", "--calibration-overrides", "--calibration-file"]]
    map_flag = any(token.startswith("--") and "--source-map".startswith(token.partition("=")[0]) for token in command)
    identity_path = mounted_path(volumes, command_path(command, "--source-map")) if map_flag else None
    identities = load_source_map(identity_path, test_sources)
    for index, url in enumerate(test_sources, 1):
        if identity_path is not None and identities[url] != upstream(root, url):
            raise ValueError("Source identity must match the verified original upstream")
        key = camera_key(identities[url], None)
        calibration = next((value for store in stores if (value := store.get(key)) is not None), None)
        if not calibration or not calibration.get("roi") or not (
                calibration.get("line") and calibration.get("direction")
                or calibration.get("lines") and calibration.get("directions")):
            raise ValueError(f"Missing effective ROI/finish/direction at source line {index}; remap camera keys when URLs change")
    model_root = Path(mounts["/app/models"]["source"]).resolve()
    manifest = json.loads((model_root / "manifest.json").read_text())
    if not {"best_b10.engine", "classes.json"} <= manifest.keys():
        raise ValueError("Model manifest must include best_b10.engine and classes.json")
    for name, record in manifest.items():
        path = (model_root / name).resolve()
        if not path.is_relative_to(model_root) or hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
            raise ValueError("Model manifest verification failed")
    ini = ConfigParser()
    ini.read(root / "deploy/deepstream/primary.txt")
    if ini.getint("property", "interval", fallback=0) != 0:
        raise ValueError("Primary detector interval must be 0 for full-frame detection")
    return {"sources": len(test_sources), "gpu": "2", "ports": published}


def check_ports(ports):
    with ExitStack() as stack:
        for port in ports:
            address = port.get("host_ip") or "0.0.0.0"
            family = socket.AF_INET6 if ":" in address else socket.AF_INET
            listener = stack.enter_context(socket.socket(family, socket.SOCK_STREAM))
            listener.bind((address, int(port["published"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-relay", action="store_true", help="Check the candidate raw-stream distribution deployment")
    args = parser.parse_args()
    compose = ["docker", "compose"]
    if args.raw_relay:
        compose += ["-f", "compose.yaml", "-f", "compose.raw-worker.yaml"]
    try:
        config = json.loads(subprocess.run(compose + ["config", "--format", "json"],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        production = json.loads(subprocess.run(["docker", "inspect", "huawei-production-worker-1"],
                                capture_output=True, text=True, check=True).stdout)[0]
        relay = check_relay_runtime(ROOT, production) if args.raw_relay else {}
        if args.raw_relay:
            print("RAW_RELAY: " + json.dumps(relay), flush=True)
        result = check_deployment(ROOT, config, production, raw_relay=args.raw_relay,
                                  verified_shared_paths=frozenset(relay.get("production_paths", []) + relay.get("verified_offline_paths", [])))
        check_ports(config["services"]["worker"]["ports"])
    except (ValueError, KeyError, IndexError, OSError, subprocess.SubprocessError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print("PASS: " + json.dumps(result) + "; source capacity, relay upstream and live FPS still require verification")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
