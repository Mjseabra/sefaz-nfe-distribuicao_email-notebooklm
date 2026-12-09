#!/usr/bin/env python3
"""Keeps the NotebookLM session alive and self-heals batches held after an auth failure.

Strategies combined:
A. Proactive scheduled renewal — checks auth TTL and refreshes *before* expiry.
C. Persistent native session / multiple profiles — rotates storage_state profiles so a
   single invalidated session does not block the pipeline.
D. Automatic reprocessing of held batches — reconcile() runs whenever the session is
   valid, not only on the False->True transition.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

CLI = os.environ.get("NOTEBOOKLM_CLI", "/home/ubuntu/.venvs/notebooklm/bin/notebooklm")
NOTEBOOK_ID = os.environ.get("NOTEBOOKLM_ID", "00934ae7-9818-4fa4-a698-2249cd5270f9")
DAEMON = os.environ.get("NFE_DAEMON_URL", "http://172.19.0.1:8555")
STATE_FILE = Path(os.environ.get("WATCHDOG_STATE", "/home/ubuntu/.nfe-notebooklm-watchdog.json"))
TELEGRAM_TARGET = os.environ.get("TELEGRAM_TARGET", "telegram:123456789")
HERMES_SEND = ("docker", "exec", "-i", "hermes-agent", "/opt/hermes/bin/hermes", "send", "--json", "--to", TELEGRAM_TARGET)
RUN_TIMEOUT = 300

# TTL thresholds (seconds)
EARLY_WARNING_TTL = int(os.environ.get("NOTEBOOKLM_EARLY_WARNING_TTL", "86400"))   # 24 h
RENEW_TTL_THRESHOLD = int(os.environ.get("NOTEBOOKLM_RENEW_TTL_THRESHOLD", "43200"))  # 12 h

# Profiles to rotate through (persistent storage_state sessions)
_PROFILES_ENV = os.environ.get("NOTEBOOKLM_PROFILES", "default,secondary")
PROFILES = [p.strip() for p in _PROFILES_ENV.split(",") if p.strip()] or ["default"]


def run(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=RUN_TIMEOUT)


def telegram(message):
    try:
        subprocess.run(HERMES_SEND, input=message, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        print("telegram delivery failed", file=sys.stderr)


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {"auth_ok": True}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state))


def cli_auth_check():
    """Return (auth_ok, expires_at, ttl_seconds, error) from the NotebookLM CLI."""
    result = run([CLI, "auth", "check", "--test", "--passive", "--json"])
    if result.returncode != 0:
        return False, None, None, (result.stderr or result.stdout or "auth check failed").strip()
    try:
        data = json.loads(result.stdout)
    except (ValueError, json.JSONDecodeError):
        data = {}
    auth_ok = bool(data.get("auth_ok", result.returncode == 0))
    expires_at = data.get("expires_at") or data.get("expires") or None
    ttl_seconds = data.get("ttl_seconds")
    if expires_at and ttl_seconds is None:
        try:
            from datetime import datetime, timezone
            expires_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            ttl_seconds = int((expires_dt - datetime.now(timezone.utc)).total_seconds())
        except Exception:
            ttl_seconds = None
    return auth_ok, expires_at, ttl_seconds, None if auth_ok else (data.get("error") or "auth check failed")


def cli_auth_refresh(profile):
    """Renew the session for a given profile. Returns (ok, stdout, stderr)."""
    args = [CLI]
    if profile:
        args.extend(["--profile", profile])
    args.extend(["auth", "refresh", "--verify"])
    result = run(args)
    return result.returncode == 0, (result.stdout or "").strip(), (result.stderr or "").strip()


def existing_drive_ids():
    result = run([CLI, "source", "list", "-n", NOTEBOOK_ID, "--json"])
    if result.returncode:
        raise RuntimeError("source list failed")
    return {s.get("drive_document_id") for s in json.loads(result.stdout).get("sources", [])}


def daemon(path, token, payload=None):
    import urllib.request

    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        DAEMON + path,
        data=data,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method="POST" if payload is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def reconcile(flux_b, operator):
    batches = daemon("/api/queue/list?state=approved", flux_b).get("batches", [])
    for batch in batches:
        if batch.get("delivery_status") != "needs_reconciliation":
            continue
        items = batch.get("items", [])
        states = {i.get("delivery", {}).get("notebooklm") for i in items}
        if states != {"uncertain"}:
            continue
        if any(i.get("delivery", {}).get(s) != "succeeded" for i in items for s in ("email", "google_drive")):
            continue
        drive_ids = {}
        for failure in batch.get("delivery_failures", []):
            for entry in failure.get("items", []):
                if entry.get("drive_file_id"):
                    drive_ids[entry["title"]] = entry["drive_file_id"]
        if any(i.get("title") not in drive_ids for i in items):
            continue
        present = existing_drive_ids()
        for item in items:
            file_id = drive_ids[item["title"]]
            if file_id in present:
                continue
            added = run([CLI, "source", "add-drive", file_id, item["title"], "--mime-type", "pdf", "-n", NOTEBOOK_ID])
            if added.returncode:
                raise RuntimeError("add-drive failed for " + item["title"])
        daemon(
            "/api/queue/resolve",
            operator,
            {"batch_id": batch["batch_id"], "action": "record_step", "step": "notebooklm", "outcome": "succeeded"},
        )
        daemon("/api/queue/resolve", flux_b, {"batch_id": batch["batch_id"], "action": "complete"})
        telegram(
            "O login do NotebookLM voltou e o lote %s foi concluído automaticamente "
            "(%d documento(s) vinculados ao caderno)." % (batch["batch_id"], len(items))
        )


def main():
    state = load_state()
    previously_ok = bool(state.get("auth_ok", True))

    auth_ok, expires_at, ttl_seconds, error = cli_auth_check()

    # --- A: proactive early warning before expiry ---
    if auth_ok and ttl_seconds is not None and ttl_seconds < EARLY_WARNING_TTL:
        if not state.get("early_warning_sent"):
            hours = max(1, ttl_seconds // 3600)
            telegram(
                "Atenção: a sessão do NotebookLM expira em aproximadamente %d hora(s) "
                "(TTL ~%ds). Renovando proativamente antes do vencimento." % (hours, ttl_seconds)
            )
            state["early_warning_sent"] = True
            save_state(state)

    # --- A + C: renew automatically when missing or close to expiry, rotating profiles ---
    needs_renewal = (not auth_ok) or (ttl_seconds is not None and ttl_seconds < RENEW_TTL_THRESHOLD)
    refreshed = False
    if needs_renewal:
        last_error = None
        for profile in PROFILES:
            ok, stdout, stderr = cli_auth_refresh(profile)
            if ok:
                refreshed = True
                break
            last_error = stderr or stdout or "refresh failed for profile " + profile

        if not refreshed:
            if previously_ok:
                telegram(
                    "Atenção: a renovação automática do NotebookLM falhou em todos os perfis "
                    "(%s). Os e-mails e o Drive continuam funcionando; só o vínculo com o "
                    "NotebookLM está parado." % ", ".join(PROFILES)
                )
            state["auth_ok"] = False
            state["early_warning_sent"] = False
            save_state(state)
            print("auth refresh failed for all profiles:", last_error, file=sys.stderr)
            return 1

        # Re-check after refresh
        auth_ok, expires_at, ttl_seconds, error = cli_auth_check()

    # --- A + D: when session is valid, reconcile held batches and clear flags ---
    if auth_ok:
        if not previously_ok:
            telegram("O login do NotebookLM foi restabelecido.")
        state["auth_ok"] = True
        state["early_warning_sent"] = False
        if needs_renewal and refreshed:
            state["last_renewed_at"] = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
        save_state(state)

        flux_b = os.environ.get("QUEUE_FLOW_B_TOKEN", "")
        operator = os.environ.get("QUEUE_OPERATOR_TOKEN", "")
        if flux_b and operator:
            try:
                reconcile(flux_b, operator)
            except Exception as error:
                print("reconcile failed:", repr(error), file=sys.stderr)
                return 2
    else:
        state["auth_ok"] = False
        state["early_warning_sent"] = False
        save_state(state)

    return 0


if __name__ == "__main__":
    sys.exit(main())
