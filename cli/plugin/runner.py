"""Experimental local runner; not registered with OpenClaw."""
import hashlib
import json
import os
import secrets
import selectors
import signal
import subprocess
import sys
import time
import sandbox_journal
JOURNAL_DIR = None  # Set only by the validated contest profile.

CLI = None
IMAGE = None
SCRIPT = "/usr/local/lib/hearth/plan.py"
SCRIPT_HASH = '41721bf51d17d9098b8af494df43421548aa485d9050d811b3fb3bd0f1d9b4eb'
ENV = {}
INPUT_LIMIT = 32768
OUTPUT_LIMIT = 65536

EXPECTED_POLICY = {
    "version": 1,
    "filesystem_policy": {
        "include_workdir": True,
        "read_only": ["/bin", "/usr", "/lib", "/proc", "/dev/urandom", "/etc", "/var/log"],
        "read_write": ["/tmp", "/dev/null"],
    },
    "landlock": {"compatibility": "best_effort"},
}

class RunnerError(Exception):
    pass

def call(args, payload=b"", timeout=30):
    """Run a fixed CLI argument vector with bounded I/O and a deadline."""
    if CLI is None or IMAGE is None or JOURNAL_DIR is None:
        raise RunnerError("No validated contest profile")
    p = subprocess.Popen([CLI, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=ENV, start_new_session=True)
    sel = selectors.DefaultSelector()
    buffers = {"out": bytearray(), "err": bytearray()}
    offset = 0
    deadline = time.monotonic() + timeout
    try:
        for stream, label in ((p.stdout, "out"), (p.stderr, "err")):
            os.set_blocking(stream.fileno(), False)
            sel.register(stream, selectors.EVENT_READ, label)
        if payload:
            os.set_blocking(p.stdin.fileno(), False)
            sel.register(p.stdin, selectors.EVENT_WRITE, "in")
        else:
            p.stdin.close()
        while sel.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RunnerError("CLI timeout")
            for key, _ in sel.select(remaining):
                stream, label = key.fileobj, key.data
                if label == "in":
                    try:
                        sent = os.write(stream.fileno(), payload[offset:offset + 8192])
                        offset += sent
                    except BrokenPipeError:
                        offset = len(payload)
                    if offset == len(payload):
                        sel.unregister(stream)
                        stream.close()
                else:
                    chunk = os.read(stream.fileno(), 8192)
                    if not chunk:
                        sel.unregister(stream)
                        stream.close()
                    else:
                        buffers[label].extend(chunk)
                        if sum(map(len, buffers.values())) > OUTPUT_LIMIT:
                            raise RunnerError("CLI output limit exceeded")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RunnerError("CLI timeout")
        try:
            status = p.wait(timeout=remaining)
        except subprocess.TimeoutExpired as exc:
            raise RunnerError("CLI timeout") from exc
        return status, bytes(buffers["out"]), bytes(buffers["err"])
    finally:
        sel.close()
        if p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        for stream in (p.stdin, p.stdout, p.stderr):
            if stream and not stream.closed:
                stream.close()

def checked(args, payload=b"", timeout=30):
    status, out, _ = call(args, payload, timeout)
    if status:
        raise RunnerError("OpenShell operation failed")
    return out

def cleanup(name):
    checked(["sandbox", "delete", name], timeout=30)
    for _ in range(3):
        response = json.loads(checked(["sandbox", "list", "-o", "json"], timeout=15), object_pairs_hook=unique_object, parse_constant=reject_constant)
        if not isinstance(response, dict) or response.get("next_page_token") != "":
            raise RunnerError("incomplete sandbox list")
        listing = response.get("sandboxes")
        if not isinstance(listing, list):
            raise RunnerError("unexpected sandbox list")
        if any(not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"] or any(c.isspace() for c in item["name"]) for item in listing):
            raise RunnerError("unexpected sandbox list entry")
        if all(item.get("name") != name for item in listing):
            return
        time.sleep(1)
    raise RunnerError("deletion remains pending")

def verify_environment(meta, name):
    effective = json.loads(checked(["policy", "get", "--full", "-o", "json", name]))
    admission = meta.get("configuration_admission", {})
    identity = [c for c in meta.get("conditions", []) if isinstance(c, dict) and c.get("type") == "WorkloadIdentity"]
    if (meta.get("policy_source") != "sandbox" or
            meta.get("annotations", {}).get("internal.openshell.ai/isolation-backend") != "openshell-sandbox" or
            len(identity) != 1 or identity[0].get("status") != "True" or
            identity[0].get("reason") != "DriverResolved" or
            identity[0].get("message") != "Resolved workload UID:GID is 1000:1000"):
        raise RunnerError("sandbox identity mismatch")
    if (effective.get("sandbox") != name or effective.get("status") != "effective" or
            effective.get("scope") != "sandbox" or effective.get("policy") != EXPECTED_POLICY or
            meta.get("policy") != EXPECTED_POLICY or
            not effective.get("hash") or effective.get("hash") != admission.get("policy_hash") or
            not effective.get("config_revision") or
            effective.get("config_revision") != admission.get("config_revision")):
        raise RunnerError("sandbox policy mismatch")


def calculate(payload):
    name = "hp-" + secrets.token_hex(8)
    try:
        lease = sandbox_journal.reserve(JOURNAL_DIR, name)
    except Exception as exc:
        raise RunnerError("journal unavailable; inspect before retry") from exc
    created = False
    try:
        try:
            status, _, _ = call(["sandbox", "create", "--name", name,
                "--from", IMAGE, "--no-auto-providers", "--no-tty",
                "--detach", "--", "sleep", "300"], timeout=120)
        except Exception as exc:
            raise RunnerError("creation uncertain; inspect " + name) from exc
        if status:
            raise RunnerError("creation failed; inspect " + name)
        created = True
        meta = json.loads(checked(["sandbox", "get", "-o", "json", name]))
        if (meta.get("name") != name or meta.get("phase") != "Ready" or
                meta.get("configuration_admission", {}).get("state") != "accepted"):
            raise RunnerError("sandbox not ready")
        verify_environment(meta, name)
        prefix = ["sandbox", "exec", "--timeout", "15", "--no-tty",
                  "--no-login-shell", name, "--"]
        checksum = checked(prefix + ["sha256sum", SCRIPT], timeout=20)
        if checksum.decode("ascii").split() != [SCRIPT_HASH, SCRIPT]:
            raise RunnerError("script hash mismatch")
        out = checked(prefix + ["python3", SCRIPT], payload, timeout=20)
        result = json.loads(out)
        if not isinstance(result, dict):
            raise RunnerError("unexpected plan result")
        return result
    finally:
        try:
            if created:
                try:
                    cleanup(name)
                    lease.finish_after_observed_cleanup()
                except Exception as exc:
                    raise RunnerError("cleanup unresolved; inspect " + name) from exc
        finally:
            lease.close()

def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = value
    return obj

def reject_constant(value):
    raise ValueError("non-finite number")

def main():
    payload = sys.stdin.buffer.read(INPUT_LIMIT + 1)
    if not payload or len(payload) > INPUT_LIMIT:
        raise RunnerError("invalid input length")
    try:
        obj = json.loads(payload, object_pairs_hook=unique_object,
                         parse_constant=reject_constant)
    except (ValueError, UnicodeDecodeError) as exc:
        raise RunnerError("invalid JSON") from exc
    if not isinstance(obj, dict):
        raise RunnerError("expected JSON object")
    result = calculate(payload)
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))

def interrupted(signum, frame):
    raise RunnerError("interrupted")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        main()
    except RunnerError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        sys.exit(1)
    except Exception:
        print('{"error":"unexpected runner failure"}', file=sys.stderr)
        sys.exit(1)

