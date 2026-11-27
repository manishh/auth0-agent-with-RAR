"""Scopes vs Rich Authorization Requests (RAR) with Auth0, side by side.

Run:  python run_demo.py

Part 1  Scope-only request through PAR       -> token with payments:write
Part 2  RAR request through PAR              -> token with authorization_details
Part 3  Side-by-side comparison, then the payments API tries five payments

Every check prints PASS or FAIL. The script exits with status 1 if any check fails.
"""

import json
import sys
import webbrowser

import oauth_client as oc
from payments_api import PaymentRejected, PaymentsAPI

# The scenario. The agent should pay a $50 electricity bill to ABC Electricity Corp, once.
PAYMENT_TYPE = "payment_initiation"
AMOUNT = "50.00"
CURRENCY = "USD"
CREDITOR = "ABC Electricity Corp"
ATTACKER = "Hacker's Bank Account"

SCOPE_ONLY_SCOPE = "openid payments:write"
RAR_SCOPE = "openid"  # no payments:write: the authorization_details alone grant the payment
RAR_DETAILS = [{
    "type": PAYMENT_TYPE,
    "instructedAmount": {"amount": AMOUNT, "currency": CURRENCY},
    "creditorName": CREDITOR,
}]

results = []


# ---------------------------------------------------------------- output helpers

def banner(title):
    print("\n" + "=" * 78 + f"\n{title}\n" + "=" * 78)


def say(text):
    print(f"  -> {text}")


def show(label, data):
    print(f"\n  {label}")
    for line in json.dumps(data, indent=2).splitlines():
        print(f"     {line}")
    print()


def check(name, passed, detail=""):
    results.append(passed)
    print(f"  [{'PASS' if passed else 'FAIL'}] {name}" + (f"\n         {detail}" if detail else ""))


def pause(next_step):
    if sys.stdin.isatty():
        input(f"\n  Press Enter to start {next_step}... ")


# ---------------------------------------------------------------- Parts 1 and 2

def run_flow(cfg, scope, authorization_details, consent_hint):
    """Authorization Code Flow with PAR and PKCE. Returns (access_token, token_response, claims, sent)."""
    say("Step 1. Push the authorization request to /oauth/par (back channel, server to server).")
    par, state, verifier, sent = oc.push_authorization_request(cfg, scope, authorization_details)
    show("Request body sent to /oauth/par:", sent)
    say(f"Auth0 stored it and returned request_uri={par['request_uri'][:48]}...")
    say(f"It expires in {par['expires_in']} seconds, so the browser opens right away.")

    url = oc.authorize_url(cfg, par["request_uri"])
    say("Step 2. Open the browser at /authorize. The URL carries only client_id and request_uri:")
    print(f"     {url}")
    say(f"Log in as the test user. On the consent screen you should see {consent_hint}")
    webbrowser.open(url)

    say(f"Step 3. Waiting for Auth0 to redirect back to {cfg.callback_url} ...")
    code = oc.wait_for_callback(cfg, state)
    say("Received the authorization code, and the returned state matches the one sent.")

    say("Step 4. Exchange the code at /oauth/token (with the client secret and the PKCE verifier).")
    tokens = oc.exchange_code(cfg, code, verifier)
    access_token = tokens.pop("access_token")
    tokens.pop("id_token", None)
    show("Token response (tokens removed):", tokens)

    say("Step 5. Verify the access token: RS256 signature from the tenant JWKS, issuer, audience, expiry.")
    claims = oc.verify_access_token(cfg, access_token)
    show("Decoded access token claims:", claims)
    return access_token, tokens, claims, sent


def part2_scope_only(cfg):
    banner("PART 1  Scope-only request:  scope=openid payments:write")
    token, _, claims, sent = run_flow(
        cfg, SCOPE_ONLY_SCOPE, None,
        "'Authorize App' with the permission 'Write: payments your write'.\n"
        "     Nothing on that screen limits the amount, the recipient, or how often it can be used.\n"
        "     (If you approved it before, Auth0 may skip the consent screen.)")
    check("Token signature, issuer, and audience verified", True)
    check("Token carries the broad payments:write scope", "payments:write" in claims["scope"].split())
    check("Token carries no authorization_details", "authorization_details" not in claims)
    return token, claims, sent


def part3_rar(cfg):
    banner(f"PART 2  RAR request:  scope=openid + authorization_details ({AMOUNT} {CURRENCY} to {CREDITOR})")
    token, response, claims, sent = run_flow(
        cfg, RAR_SCOPE, RAR_DETAILS,
        "'<app name> is asking to make a payment on your behalf.'\n"
        f"     and below it 'Pay {AMOUNT} {CURRENCY} to {CREDITOR}.'\n"
        "     Auth0 fills that line from the authorization_details in the request, using the consent\n"
        "     partial from step 7 of Auth0_setup/auth0_setup.md (it needs a custom domain).")
    check("Token signature, issuer, and audience verified", True)
    check("Token does not carry payments:write", "payments:write" not in claims["scope"].split())
    check("Token authorization_details equal exactly what was requested",
          claims.get("authorization_details") == RAR_DETAILS)
    check("Token response also returns the same authorization_details",
          response.get("authorization_details") == RAR_DETAILS)
    return token, claims, sent


# ---------------------------------------------------------------- Part 3

def part4_compare_and_pay(cfg, scope_only, rar):
    banner("PART 3  Side by side, then the payments API")
    (_, scope_claims, scope_sent), (_, rar_claims, rar_sent) = scope_only, rar
    rows = [
        ("Request scope", scope_sent["scope"], rar_sent["scope"]),
        ("Request authorization_details", "(none)", f"{PAYMENT_TYPE}: {AMOUNT} {CURRENCY} to {CREDITOR}"),
        ("Token scope", scope_claims["scope"], rar_claims["scope"]),
        ("Token authorization_details", "(none)", "same as requested" if rar_claims.get("authorization_details") == RAR_DETAILS else "DIFFERENT"),
        ("What the token allows", "any amount, anyone, any number of times", "only what the API accepts below"),
    ]
    print(f"\n  {'':32}{'SCOPE-ONLY':42}RAR")
    for label, left, right in rows:
        print(f"  {label:32}{left:42}{right}")

    print()
    say("The payments API verifies each token, then applies its rule (see payments_api.py).")
    api = PaymentsAPI(lambda token: oc.verify_access_token(cfg, token))
    attempts = [
        ("Scope-only token pays 5000.00 USD to " + ATTACKER, scope_only[0], "5000.00", ATTACKER, "accepted"),
        ("RAR token pays 500.00 USD to " + CREDITOR, rar[0], "500.00", CREDITOR, "amount_mismatch"),
        ("RAR token pays 50.00 USD to " + ATTACKER, rar[0], AMOUNT, ATTACKER, "creditor_mismatch"),
        ("RAR token pays 50.00 USD to " + CREDITOR, rar[0], AMOUNT, CREDITOR, "accepted"),
        ("RAR token pays 50.00 USD to " + CREDITOR + " again", rar[0], AMOUNT, CREDITOR, "already_used"),
    ]
    for name, token, amount, creditor, expected in attempts:
        print()
        say(name)
        try:
            outcome = "accepted"
            say(f"API: {api.pay(token, amount, CURRENCY, creditor)}")
        except PaymentRejected as exc:
            outcome = exc.code
            say(f"API: rejected ({exc})")
        note = "  <- the blank check" if name.startswith("Scope-only") else ""
        passed = outcome == expected
        check(f"{name}{note}", passed,
              f"Expected: {_label(expected)} {'==' if passed else '!='} Got: {_label(outcome)}")


def _label(outcome):
    """'accepted' -> 'Accepted', 'amount_mismatch' -> 'Rejected (amount_mismatch)'."""
    return "Accepted" if outcome == "accepted" else f"Rejected ({outcome})"


# ---------------------------------------------------------------- main

def main():
    cfg = oc.load_config()
    banner("Scopes vs Rich Authorization Requests (RAR) with Auth0")
    say(f"Auth0 domain: {cfg.domain}")
    say(f"API (audience): {cfg.audience}")
    say(f"Scenario: an agent should pay {AMOUNT} {CURRENCY} to {CREDITOR}, once.")
    try:
        pause("Part 1 (scope-only flow, opens the browser)")
        scope_only = part2_scope_only(cfg)
        pause("Part 2 (RAR flow, opens the browser)")
        rar = part3_rar(cfg)
        part4_compare_and_pay(cfg, scope_only, rar)
    except oc.OAuthError as exc:
        check(f"{exc.step} step", False, f"error={exc.error!r} description={exc.description!r} status={exc.status}")
    except Exception as exc:  # noqa: BLE001 - report any other failure as FAIL, never as PASS
        check("Unexpected error", False, f"{type(exc).__name__}: {exc}")

    passed = sum(results)
    banner(f"RESULT  {passed}/{len(results)} checks passed" + ("" if all(results) else "  (see FAIL lines above)"))
    sys.exit(0 if results and all(results) else 1)


if __name__ == "__main__":
    main()
