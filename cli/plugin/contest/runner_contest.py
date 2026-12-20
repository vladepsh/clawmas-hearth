"""Opt-in contest runner: the unchanged pinned runner with host paths from a profile.

It changes only where things are, and it tightens one thing. The profile may set the
OpenShell CLI path, the journal directory, the image reference (which must carry the pinned
digest), the path of the pinned script inside the image, the environment of the CLI calls and
the gateway the calls are bound to. It may not set the script hash, the policy, the input or
output limits or any other constant: such a profile is refused before anything starts, and no
sandbox is created.

Strict Landlock. The pinned runner declares `landlock.compatibility: best_effort`, so a
sandbox whose filesystem rules cannot be applied or enforced still starts. This profile
requires `hard_requirement` instead: the profile must declare it, the shim writes that one
stricter policy itself (derived from the pinned policy, nothing else may differ), passes it
to `sandbox create --policy`, and the pinned verification then demands exactly that policy
in both the sandbox record and the effective policy. A sandbox that reports anything else
stops the run in the pinned check, before the script hash and before the planner.

Gateway binding. In OpenShell v0.1.11 a command uses the active gateway unless -g or
OPENSHELL_GATEWAY names another one, and `gateway add` / `gateway select` change which
gateway is active. This shim therefore binds every CLI call of the pinned runner to the
gateway named in the profile, never selects or registers a gateway, and verifies the
identity of that gateway with read-only commands before runner.main() can create anything.
A mismatch, an unregistered name, an unreachable gateway or an unsafe profile ends the run
with no sandbox, no journal marker and no change on any gateway.

The verification is structural, never a search for strings. Exit code 0 does not mean a
healthy gateway in v0.1.11: the documentation of Manage Gateways says that a registered
gateway can return 0 even when its health endpoint reports an error, and that the status
field of the structured output determines reachability. So the JSON of status must report
status = connected, the declared server endpoint, the declared gateway name and the
authentication.status that the profile declares; and the JSON of gateway list must be a
list in which one and the same record carries the declared name and the declared endpoint.
Any other shape, any other state and any other record layout is refused. The fields are
taken from the CLI source (crates/openshell-cli/src/commands/gateway.rs writes gateway,
server, status and authentication in status_to_json) and from the v0.1.11 documentation.
This check does not prove that the gateway is an external disposable contour, and it is
not evidence of a real OpenClaw allow/deny run.

This file is used only when HEARTH_CONTEST_PROFILE names a profile; the legacy path of
runner.py is untouched.
"""
import hashlib
import json
import os
import re
import signal
import stat
import sys
import tempfile
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import runner  # the unchanged pinned runner

ALLOWED = {"cli", "journal_dir", "image", "script", "env", "gateway", "gateway_endpoint",
           "gateway_auth", "landlock", "same_sandbox_proof"}
# The value of the status field of "openshell status --output json" that means reachable.
CONNECTED = "connected"
# The short environment of the CLI: paths, locale, home and the gateway binding. No provider
# key, token or endpoint override can be carried into a CLI call.
ENV_KEYS = {"PATH", "LANG", "HOME", "OPENSHELL_GATEWAY"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
PINNED_SCRIPT_HASH = "41721bf51d17d9098b8af494df43421548aa485d9050d811b3fb3bd0f1d9b4eb"
PINNED_IMAGE_DIGEST = None  # Review candidate: no approved live image.
# The only Landlock mode this profile accepts: the sandbox must fail to start when its
# filesystem rules cannot be applied or enforced.
STRICT_LANDLOCK = "hard_requirement"
# What the pinned runner still declares; the strict profile replaces exactly this value.
PINNED_LANDLOCK = "best_effort"
# The pinned policy as this shim saw it at import. The strict profile is derived from it and
# from nothing else, so a profile can never hand the runner a policy of its own.
PINNED_POLICY = json.loads(json.dumps(runner.EXPECTED_POLICY))
# Commands that would register a gateway or change which one is active.
FORBIDDEN = {("gateway", "select"), ("gateway", "add")}


class ProfileError(Exception):
    pass


def text(value, key):
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ProfileError("profile field invalid: " + key)
    return value


def local_endpoint(url):
    """A dedicated local gateway: http(s) on a loopback host, without credentials in the URL."""
    try:
        parts = urlsplit(url)
    except ValueError:
        raise ProfileError("contest gateway endpoint is not a local loopback endpoint")
    host = (parts.hostname or "").lower()
    if (parts.scheme not in ("http", "https") or host not in LOOPBACK_HOSTS
            or not parts.netloc or "@" in parts.netloc):
        raise ProfileError("contest gateway endpoint is not a local loopback endpoint")
    return url


def load_profile(path):
    with open(path, "r", encoding="utf-8") as handle:
        profile = json.load(handle)
    if not isinstance(profile, dict):
        raise ProfileError("profile must be a JSON object")
    unknown = sorted(set(profile) - ALLOWED)
    if unknown:
        raise ProfileError("profile key not allowed: " + ", ".join(unknown))
    for key in ("cli", "journal_dir", "image", "script", "gateway", "gateway_endpoint",
                "gateway_auth"):
        text(profile.get(key), key)
    if PINNED_IMAGE_DIGEST is None or not profile["image"].endswith(PINNED_IMAGE_DIGEST):
        raise ProfileError("image must carry the pinned digest")
    local_endpoint(profile["gateway_endpoint"])
    env = profile.get("env")
    if not isinstance(env, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in env.items()):
        raise ProfileError("profile field invalid: env")
    extra = sorted(set(env) - ENV_KEYS)
    if extra:
        raise ProfileError("profile env key not allowed: " + ", ".join(extra))
    if "PATH" not in env or "LANG" not in env:
        raise ProfileError("profile env needs PATH and LANG")
    if env.get("OPENSHELL_GATEWAY", profile["gateway"]) != profile["gateway"]:
        raise ProfileError("profile env OPENSHELL_GATEWAY does not match the declared gateway")
    if profile.get("landlock") != STRICT_LANDLOCK:
        raise ProfileError("contest profile must declare landlock: " + STRICT_LANDLOCK)
    if type(profile.get("same_sandbox_proof", False)) is not bool:
        raise ProfileError("same_sandbox_proof must be boolean")
    if profile.get("same_sandbox_proof") and (
            profile["script"] != "/usr/local/lib/hearth/plan.py" or
            urlsplit(profile["gateway_endpoint"]).scheme != "https"):
        raise ProfileError("proof requires the pinned planner path and local HTTPS")
    return profile


def strict_policy():
    """The pinned policy with the stricter Landlock mode and nothing else changed."""
    pinned = PINNED_POLICY
    if (not isinstance(pinned, dict) or set(pinned) != {"version", "filesystem_policy", "landlock"}
            or pinned.get("version") != 1
            or not isinstance(pinned.get("filesystem_policy"), dict)
            or not isinstance(pinned.get("landlock"), dict)
            or set(pinned["landlock"]) != {"compatibility"}
            or pinned["landlock"].get("compatibility") != PINNED_LANDLOCK):
        raise ProfileError("pinned policy shape is unknown")
    strict = json.loads(json.dumps(pinned))
    strict["landlock"]["compatibility"] = STRICT_LANDLOCK
    # the runner may carry the pinned policy or this strict one, and nothing else
    if runner.EXPECTED_POLICY != pinned and runner.EXPECTED_POLICY != strict:
        raise ProfileError("pinned policy shape is unknown")
    return strict


def policy_document(policy):
    """The strict policy as the YAML file `sandbox create --policy` reads."""
    filesystem = policy["filesystem_policy"]
    if (set(filesystem) != {"include_workdir", "read_only", "read_write"}
            or not isinstance(filesystem["include_workdir"], bool)
            or not all(isinstance(filesystem[key], list)
                       and all(isinstance(item, str) for item in filesystem[key])
                       for key in ("read_only", "read_write"))):
        raise ProfileError("pinned filesystem policy shape is unknown")
    lines = ["version: %d" % policy["version"], "filesystem_policy:",
             "  include_workdir: " + ("true" if filesystem["include_workdir"] else "false")]
    for key in ("read_only", "read_write"):
        lines.append("  " + key + ":")
        lines.extend("    - " + json.dumps(item) for item in filesystem[key])
    lines.append("landlock:")
    lines.append("  compatibility: " + json.dumps(policy["landlock"]["compatibility"]))
    return "\n".join(lines) + "\n"


def write_policy_file(policy):
    """A private policy file of this run: a 0700 directory and a 0600 file."""
    directory = tempfile.mkdtemp(prefix="hearth-contest-policy-")
    path = os.path.join(directory, "policy.yaml")
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(policy_document(policy))
    return directory, path


def bind_policy(policy_path, original):
    """The create call of the pinned runner carries the strict policy file."""
    def call(args, payload=b"", timeout=30):
        args = list(args)
        if args[:2] == ["sandbox", "create"]:
            if "--policy" in args:
                raise ProfileError("the pinned runner must not choose the policy itself")
            if "--" not in args:
                raise ProfileError("unexpected sandbox create call")
            index = args.index("--")
            args[index:index] = ["--policy", policy_path]
        return original(args, payload, timeout)
    return call


def apply_profile(profile):
    # the pinned constants must still be the pinned ones: this shim never replaces them
    if runner.SCRIPT_HASH != PINNED_SCRIPT_HASH:
        raise ProfileError("pinned script hash changed")
    # what the pinned verification demands from now on: the same policy, hard_requirement
    runner.EXPECTED_POLICY = strict_policy()
    runner.CLI = profile["cli"]
    runner.JOURNAL_DIR = profile["journal_dir"]
    runner.IMAGE = profile["image"]
    runner.SCRIPT = profile["script"]
    env = dict(profile["env"])
    # every CLI call of the pinned runner resolves the gateway from this variable
    env["OPENSHELL_GATEWAY"] = profile["gateway"]
    runner.ENV = env


def parse_json(data, label):
    try:
        return json.loads(data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data)
    except (ValueError, UnicodeDecodeError):
        raise ProfileError(label + " is not readable")


def verify_status(out, name, endpoint, auth):
    """The JSON of status: connected, the declared identity, the declared authentication state."""
    doc = parse_json(out, "contest gateway status")
    if not isinstance(doc, dict):
        raise ProfileError("contest gateway status format is unknown")
    if doc.get("status") != CONNECTED:
        raise ProfileError("contest gateway is not connected")
    if doc.get("server") != endpoint:
        raise ProfileError("contest gateway endpoint mismatch in status")
    if doc.get("gateway") != name:
        raise ProfileError("contest gateway name mismatch in status")
    authentication = doc.get("authentication")
    if not isinstance(authentication, dict) or not isinstance(authentication.get("status"), str):
        raise ProfileError("contest gateway authentication state is unknown")
    if authentication["status"] != auth:
        raise ProfileError("contest gateway authentication state is not the declared one")


def verify_registration(out, name, endpoint):
    """The JSON of gateway list: one record that carries both the name and the endpoint."""
    doc = parse_json(out, "contest gateway registration")
    if not isinstance(doc, list) or not all(isinstance(item, dict) for item in doc):
        raise ProfileError("contest gateway registration format is unknown")
    named = [item for item in doc if item.get("name") == name]
    if len(named) != 1:
        raise ProfileError("contest gateway is not registered exactly once")
    if named[0].get("endpoint") != endpoint:
        raise ProfileError("contest gateway endpoint mismatch in the registration")
    if len([item for item in doc if item.get("endpoint") == endpoint]) != 1:
        raise ProfileError("contest gateway endpoint is registered under another name")


def verify_gateway(profile):
    """Read-only identity check of the declared gateway; nothing is created or changed."""
    name = profile["gateway"]
    endpoint = profile["gateway_endpoint"]
    auth = profile["gateway_auth"]
    try:
        status, out, _ = runner.call(["status", "-g", name, "--output", "json"], timeout=30)
    except (runner.RunnerError, OSError) as exc:
        raise ProfileError("contest gateway unavailable: " + str(exc))
    if status != 0:
        raise ProfileError("contest gateway unavailable")
    verify_status(out, name, endpoint, auth)
    try:
        status, out, _ = runner.call(["gateway", "list", "-o", "json"], timeout=30)
    except (runner.RunnerError, OSError) as exc:
        raise ProfileError("contest gateway registration unavailable: " + str(exc))
    if status != 0:
        raise ProfileError("contest gateway registration unavailable")
    verify_registration(out, name, endpoint)


def bind_call(gateway, original):
    """The CLI call of the pinned runner, bound to the declared gateway."""
    def call(args, payload=b"", timeout=30):
        args = list(args)
        if tuple(args[:2]) in FORBIDDEN:
            raise ProfileError("the contest profile never selects or registers a gateway")
        if runner.ENV.get("OPENSHELL_GATEWAY") != gateway:
            raise ProfileError("contest gateway binding lost")
        return original(args, payload, timeout)
    return call


# Fixed synthetic marker checks after the deterministic planner in the same
# already-admitted sandbox. No input path, code or argument is taken from the model.
PROOF_INPUT = b'{"battery":{"chargePct":100,"efficiencyPct":85,"ratedWh":512,"reservePct":20},"checklist":[{"done":false,"id":"water"}],"deferredLoads":[{"dutyFactor":1,"id":"kettle","watts":300}],"selectedLoads":[{"dutyFactor":1,"id":"light","watts":40}]}'
PROBE = """import errno, hashlib, json, os, secrets
scratch = '/tmp/hearth-review-' + secrets.token_hex(12)
protected = '/usr/local/lib/hearth/hearth-review-blocked-marker'
planner = '/usr/local/lib/hearth/plan.py'
mark = b'clawmas-synthetic-marker'
with open(scratch, 'xb') as f:
    f.write(mark)
try:
    with open(scratch, 'rb') as f:
        if f.read() != mark:
            raise RuntimeError('scratch mismatch')
finally:
    os.unlink(scratch)
if os.path.lexists(protected):
    raise RuntimeError('protected marker preexists')
try:
    with open(protected, 'xb') as f:
        f.write(mark)
except OSError as error:
    if error.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
        raise
    evidence = errno.errorcode[error.errno]
else:
    raise RuntimeError('protected write unexpectedly worked')
if os.path.lexists(protected):
    raise RuntimeError('protected marker present')
with open(planner, 'rb') as f:
    planner_sha256 = hashlib.sha256(f.read()).hexdigest()
print(json.dumps({'scratch': 'allowed', 'protected': 'denied',
                  'deny_errno': evidence, 'planner_sha256': planner_sha256}, sort_keys=True))
"""


def bind_synthetic_proof(original, receipts):
    def checked(args, payload=b"", timeout=30):
        if list(args[:2]) != ["sandbox", "exec"] or list(args[-2:]) != ["python3", runner.SCRIPT]:
            return original(args, payload, timeout)
        if (len(args) != 10 or args[-3] != "--" or
                list(args[:6]) != ["sandbox", "exec", "--timeout", "15", "--no-tty", "--no-login-shell"] or
                not re.fullmatch(r"hp-[a-f0-9]{16}", args[-4]) or receipts):
            raise ProfileError("unexpected proof planner invocation")
        obj = json.loads(payload, object_pairs_hook=runner.unique_object,
                         parse_constant=runner.reject_constant)
        canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
        if canonical != PROOF_INPUT:
            raise ProfileError("proof only accepts the fixed synthetic fixture")
        out = original(args, payload, timeout)
        plan = parse_json(out, "proof planner result")
        if (not isinstance(plan, dict) or plan.get("usableWh") != "348.16" or
                plan.get("choice") != {"averageW": "40", "hoursRounded3": "8.704"} or
                plan.get("allLoads") != {"averageW": "340", "hoursRounded3": "1.024"} or
                plan.get("snapshotSha256") != "f9c1172eb0920f9d0666c6d8b5a3ad623b23e8cea6cf956487a100e124be4e1a"):
            raise ProfileError("proof planner result mismatch")
        evidence = parse_json(original(list(args[:-2]) + ["python3", "-I", "-c", PROBE],
                                       b"", timeout), "synthetic sandbox proof")
        if (not isinstance(evidence, dict) or
                evidence.get("deny_errno") not in ("EACCES", "EPERM", "EROFS") or
                evidence != {"scratch": "allowed", "protected": "denied",
                             "deny_errno": evidence.get("deny_errno"),
                             "planner_sha256": PINNED_SCRIPT_HASH}):
            raise ProfileError("synthetic sandbox proof mismatch")
        receipts.append({"version": 1, "sandbox": args[-4],
                         "input_sha256": hashlib.sha256(PROOF_INPUT).hexdigest(),
                         "snapshot_sha256": plan["snapshotSha256"], **evidence})
        return out
    return checked


def save_synthetic_receipt(journal, receipt):
    # The established journal is the private operator-owned output directory.
    d = os.open(journal, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st = os.fstat(d)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ProfileError("proof journal directory is not private")
        name = receipt["sandbox"] + "-synthetic-proof.json"
        f = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=d)
        with os.fdopen(f, "w", encoding="ascii") as stream:
            json.dump({**receipt, "sandbox_cleanup_observed": True}, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(d)
    finally:
        os.close(d)


def main():
    path = os.environ.get("HEARTH_CONTEST_PROFILE")
    if not path:
        raise ProfileError("HEARTH_CONTEST_PROFILE is not set; this runner is opt-in")
    profile = load_profile(path)
    apply_profile(profile)
    runner.call = bind_call(profile["gateway"], runner.call)
    verify_gateway(profile)
    # nothing is written before the gateway is verified; the policy file exists only for this run
    directory, policy_path = write_policy_file(runner.EXPECTED_POLICY)
    try:
        runner.call = bind_policy(policy_path, runner.call)
        if profile.get("same_sandbox_proof"):
            from contextlib import redirect_stdout
            from io import StringIO
            receipts = []
            runner.checked = bind_synthetic_proof(runner.checked, receipts)
            staged_stdout = StringIO()
            # Do not report a successful tool result until runner.main has
            # confirmed sandbox deletion and the proof receipt is durable.
            with redirect_stdout(staged_stdout):
                runner.main()
            if len(receipts) != 1:
                raise ProfileError("expected exactly one same-sandbox proof")
            save_synthetic_receipt(profile["journal_dir"], receipts[0])
            sys.stdout.write(staged_stdout.getvalue())
        else:
            runner.main()
    finally:
        try:
            os.remove(policy_path)
            os.rmdir(directory)
        except OSError:
            pass


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, runner.interrupted)
    signal.signal(signal.SIGINT, runner.interrupted)
    try:
        main()
    except runner.RunnerError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        sys.exit(1)
    except ProfileError as exc:
        print(json.dumps({"error": "contest profile rejected: " + str(exc)}), file=sys.stderr)
        sys.exit(1)
    except Exception:
        print('{"error":"unexpected runner failure"}', file=sys.stderr)
        sys.exit(1)
