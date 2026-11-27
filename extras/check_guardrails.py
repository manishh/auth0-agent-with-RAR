"""Optional: watch Auth0 refuse two things the RAR demo relies on.

Run from the repo root:  python extras/check_guardrails.py

No browser, no login, no token. It sends two requests straight to Auth0.

Check 1  authorization_details sent to /authorize without PAR is refused.
         Passes only when the app has "Require Pushed Authorization Requests (PAR)" on.
         With it off, Auth0 returns a different error ("...please use it in PAR instead").
Check 2  A PAR request with an authorization_details type the API did not register is refused.

The expected error texts were captured on a real tenant on 2026-11-26. If Auth0
rewords a message, the check reports FAIL even though the guardrail still works.
Each check prints PASS or FAIL, and the script exits with status 1 if any fails.
"""

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import oauth_client as oc  # noqa: E402

PAYMENT_DETAILS = [{
    "type": "payment_initiation",
    "instructedAmount": {"amount": "50.00", "currency": "USD"},
    "creditorName": "ABC Electricity Corp",
}]
UNREGISTERED_TYPE = "account_information"  # not registered on the API

EXPECTED_NO_PAR_ERROR = ("invalid_request", "The usage of Pushed Authorization Requests is required by the configuration")
EXPECTED_UNREGISTERED_ERROR = ("invalid_authorization_details",
                               "authorization_details indexes 0 are not permitted by the resource server configuration")

results = []


def say(text):
    print(f"  -> {text}")


def check(name, passed, expected, got):
    results.append(passed)
    print(f"  [{'PASS' if passed else 'FAIL'}] {name}")
    print(f"         Expected: {expected}")
    print(f"         {'==' if passed else '!='} Got: {got}")


def authorize_without_par(cfg, scope, authorization_details):
    """Call /authorize directly (front channel, no PAR) and return Auth0's error.

    Auth0 answers with a redirect to the callback URL that carries `error` and
    `error_description`. The redirect is read, not followed.
    """
    query = urlencode({
        "client_id": cfg.client_id,
        "response_type": "code",
        "redirect_uri": cfg.callback_url,
        "audience": cfg.audience,
        "scope": scope,
        "authorization_details": json.dumps(authorization_details),
    })
    response = requests.get(
        f"https://{cfg.domain}/authorize?{query}",
        allow_redirects=False,
        timeout=oc.HTTP_TIMEOUT_SECONDS,
    )
    returned = parse_qs(urlparse(response.headers.get("Location", "")).query)
    return (
        response.status_code,
        returned.get("error", [None])[0],
        returned.get("error_description", [None])[0],
    )


def main():
    cfg = oc.load_config()
    print(f"\nChecking Auth0 guardrails on {cfg.domain} (no browser needed)\n")

    say("Check 1. Sending authorization_details to /authorize, in the browser URL, without PAR.")
    status, error, description = authorize_without_par(cfg, "openid", PAYMENT_DETAILS)
    say(f"Auth0 answered HTTP {status} with error={error!r}, error_description={description!r}")
    check("Auth0 refuses /authorize without PAR", (error, description) == EXPECTED_NO_PAR_ERROR,
          EXPECTED_NO_PAR_ERROR, (error, description))

    print()
    say(f"Check 2. Pushing a RAR request with type {UNREGISTERED_TYPE!r}, which is not registered on the API.")
    name = "Auth0 refuses an authorization_details type the API does not register"
    try:
        oc.push_authorization_request(cfg, "openid", [{"type": UNREGISTERED_TYPE}])
        check(name, False, EXPECTED_UNREGISTERED_ERROR, "PAR succeeded")
    except oc.OAuthError as exc:
        say(f"Auth0 answered HTTP {exc.status} with error={exc.error!r}, error_description={exc.description!r}")
        check(name, (exc.error, exc.description) == EXPECTED_UNREGISTERED_ERROR,
              EXPECTED_UNREGISTERED_ERROR, (exc.error, exc.description))

    print(f"\nRESULT  {sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
