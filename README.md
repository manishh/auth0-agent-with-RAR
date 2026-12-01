# Rich Authorization Requests (RAR) with Auth0

## Why AI agents need RAR (Scope vs RAR)

OAuth scopes such as `payments:write` name a category of access, like making payments, but they cannot say which payment, for how much, or to whom. A token with that scope can send any amount to anyone, any number of times, which makes it more like a blank check. 

**Rich Authorization Requests** (RAR, defined in [RFC 9396](https://www.rfc-editor.org/rfc/rfc9396.html)) add an `authorization_details` parameter, a JSON array that describes the exact action, such as *"pay 50.00 USD to ABC Electricity Corp"*. Auth0 allows you to show those details to the user on the consent screen, and it copies them into the access token. Your API then enforces them, and it rejects any payment that differs from what the user approved. 

This repo contains a small Python demo that sends two requests through Pushed Authorization Requests (PAR). One asks for the plain OAuth scope and the other uses RAR. The demo compares the consent screens and tokens, and allows a demo payments API to try five payments with each token.

## The demo at a glance

```mermaid
sequenceDiagram
    autonumber
    participant A as 🤖 Agent<br/>(run_demo.py)
    participant U as 🙋 User<br/>(browser)
    participant Z as 🔐 Auth0
    participant P as 💳 Payments API

    A->>Z: 📮 PAR request over the back channel<br/>scope + authorization_details
    Z-->>A: 🎟️ request_uri (valid for 30 seconds)
    A->>U: 🌐 Open /authorize with only the request_uri
    U->>Z: 🔑 Log in and 👀 read the consent screen
    Z-->>A: 🔁 Redirect to localhost with a code
    A->>Z: 🔄 Exchange the code (plus PKCE verifier)
    Z-->>A: 🪙 Access token that carries authorization_details
    A->>P: 💸 Pay 50.00 USD to ABC Electricity Corp
    P-->>A: ✅ Accepted once, ❌ refused if anything differs
```

The demo runs this flow twice and compares the results.

| | Scope-only (the blank check) | RAR (the exact payment) |
| - | - | - |
| Request | `scope=openid payments:write` | `scope=openid` plus `authorization_details` |
| Consent screen | "Write: payments your write" | "RAR Demo Agent is asking to make a payment on your behalf. Pay 50.00 USD to ABC Electricity Corp." |
| Access token | `scope` has `payments:write`, no details | `scope` is `openid`, `authorization_details` contains specific payment details |
| Payments API | Accepts 5000.00 USD to a stranger | Accepts only 50.00 USD to ABC Electricity Corp, once |

## Before you start

- **Python 3.10 or later** (tested with 3.12) and a browser.
- **An Auth0 tenant with PAR and RAR.** Auth0 documents PAR as a Highly Regulated Identity feature, which needs an Enterprise plan with that add-on, or a trial that includes it.
- **A custom domain**, only for the consent screen to show the amount and payee (from `authorization_details`). Auth0's docs say a free [custom domain needs a valid credit card on file for verification](https://auth0.com/docs/customize/custom-domains#how-it-works), and that the card is not charged. Without a custom domain, the demo still runs, but the RAR consent screen shows only fixed text. Tokens and enforcement work the same.

## Setup

1. **Configure Auth0** by following [Auth0_setup/auth0_setup.md](Auth0_setup/auth0_setup.md). 
2. **Install the dependencies.**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. **Create `.env`** next to `run_demo.py`. Copy `.env.example` and replace each `REPLACE_...` value.

   | Variable | Value |
   | - | - |
   | `AUTH0_DOMAIN` | Your custom domain, without `https://` |
   | `AUTH0_CLIENT_ID` | Client ID of the application |
   | `AUTH0_CLIENT_SECRET` | Client secret of the application |
   | `AUTH0_AUDIENCE` | API identifier, exactly as registered (case-sensitive, no trailing slash) |
   | `AUTH0_CALLBACK_URL` | `http://localhost:3000/callback`, equal to the application's Allowed Callback URLs |

   `.env` is in `.gitignore`. Never commit it. If a value is missing, the demo stops and lists what to fix.

## Run it

```bash
python run_demo.py
```

1. **Part 1, scope-only.** Press Enter and the browser opens. Log in as the test user and approve the "Authorize App" screen.
2. **Part 2, RAR.** Press Enter again. The consent screen now shows the payment, so check the amount and the payee, then approve.
3. **Part 3, comparison.** No browser is needed. The demo prints a side-by-side table, then the payments API tries five payments.

The run takes about 2-3 minutes. The script exits with status 0 when every check passes and 1 when any check fails.

Auth0 hides permissions that the user already approved. For a fresh scope-only consent screen, revoke the app first on the test user's **Authorized Applications** tab.

## What the output looks like

Each step prints what is happening. Excerpts are trimmed, and IDs and domains are replaced with placeholders. Part 2 sends the exact payment over the back channel.

```text
-> Step 1. Push the authorization request to /oauth/par (back channel, server to server).

Request body sent to /oauth/par:
   {
     "audience": "https://RAR-demo.example.com",
     "scope": "openid",
     "authorization_details": [
       {
         "type": "payment_initiation",
         "instructedAmount": { "amount": "50.00", "currency": "USD" },
         "creditorName": "ABC Electricity Corp"
       }
     ],
     "client_secret": "(sent, hidden here)"
     ...
   }

-> Step 2. Open the browser at /authorize. The URL carries only client_id and request_uri:
   https://login.example.com/authorize?client_id=...&request_uri=urn%3Aietf%3A...
```

The access tokens differ in the claims that matter.

```text
Scope-only token          "scope": "openid payments:write"
RAR token                 "scope": "openid"
                          "authorization_details": [ { "type": "payment_initiation", ... } ]
```

Part 3 ends with the comparison and the five payments. Every line shows the expected and actual outcome.

```text
                                  SCOPE-ONLY                                RAR
  Request scope                   openid payments:write                     openid
  Request authorization_details   (none)                                    payment_initiation: 50.00 USD to ABC Electricity Corp
  Token scope                     openid payments:write                     openid
  Token authorization_details     (none)                                    same as requested
  What the token allows           any amount, anyone, any number of times   only what the API accepts below

  [PASS] Scope-only token pays 5000.00 USD to Hacker's Bank Account  <- the blank check
         Expected: Accepted == Got: Accepted
  [PASS] RAR token pays 500.00 USD to ABC Electricity Corp
         Expected: Rejected (amount_mismatch) == Got: Rejected (amount_mismatch)
  [PASS] RAR token pays 50.00 USD to Hacker's Bank Account
         Expected: Rejected (creditor_mismatch) == Got: Rejected (creditor_mismatch)
  [PASS] RAR token pays 50.00 USD to ABC Electricity Corp
         Expected: Accepted == Got: Accepted
  [PASS] RAR token pays 50.00 USD to ABC Electricity Corp again
         Expected: Rejected (already_used) == Got: Rejected (already_used)

RESULT  12/12 checks passed
```

## How the code works

```text
auth0-agent-with-RAR/
├── run_demo.py                  # the demo, start here
├── oauth_client.py              # talks to Auth0 (PAR, callback, tokens)
├── payments_api.py              # the demo payments API that enforces the details
├── extras/check_guardrails.py   # optional, shows two Auth0 refusals
├── Auth0_setup/auth0_setup.md   # Auth0 tenant setup
├── .env.example                 # the five settings
└── requirements.txt             # pinned dependencies
```

The [run_demo.py](run_demo.py) file holds the scenario as constants at the top (the payment type, amount, payee, and the two scopes). Its `run_flow` function runs the same five steps for both requests, and the printed `Step 1` to `Step 5` lines match them.

| Function in [oauth_client.py](oauth_client.py) | What it does |
| - | - |
| `load_config` | Reads `.env` and stops with a clear list of missing settings |
| `push_authorization_request` | Sends the request to `/oauth/par` with PKCE and a random `state` |
| `authorize_url` | Builds the browser URL, which carries only the `client_id` and the `request_uri` |
| `wait_for_callback` | Runs a one-shot local web server, catches the redirect, and checks `state` |
| `exchange_code` | Swaps the code for tokens at `/oauth/token` |
| `verify_access_token` | Checks the signature, issuer, audience, and expiry with the tenant's public keys |

**The payments API** ([payments_api.py](payments_api.py)) verifies the token and then applies one rule.

- If the token has no `authorization_details`, the `payments:write` scope allows any payment.
- If the token has `authorization_details`, it must contain exactly one entry. The consent screen shows only the first entry, so the API must not honor any other entry.
- That entry must match the payment on amount, currency, and payee, and the token can pay only once.
- Auth0 checks only the `type` of each object, so this API also validates the other fields against a strict schema.
- The API remembers each used token by its `jti` claim (a unique token ID). Auth0 adds `jti` when the API uses the RFC 9068 JWT profile, which the setup guide selects.

## Security choices

- Secrets live only in `.env`. The demo hides the client secret, and it never prints a raw token.
- PAR sends the request over the back channel, so the browser URL never carries the payment details.
- PKCE (S256) and a random `state` protect the code flow, and the demo rejects a callback with a different `state`.
- The callback server listens on `127.0.0.1` only (with Python's built-in `HTTPServer`), serves one request, and gives up after 180 seconds.
- Tokens are verified with PyJWT against the tenant's JWKS. The algorithm is pinned to `RS256`, and issuer and audience are checked.
- The application can request only what its client grant lists (Per-app authorization).

## Demo-only shortcuts

These keep the demo small, and a production system should replace them.

- The callback URL uses `http://localhost`. Production needs `https`.
- The app authenticates with a client secret. Auth0 recommends Private Key JWT for production.
- The payments API runs inside the demo process, and its record of used `jti` values lives in memory. A real API should keep that record in a database until the tokens expire.
- The test user, the throwaway custom domain, and the single-user console flow are for testing only.

## Optional: check Auth0's guardrails

```bash
python extras/check_guardrails.py
```

This needs no browser. It shows Auth0 refusing two things the demo relies on, and it is not needed for the tutorial.

```text
[PASS] Auth0 refuses /authorize without PAR
[PASS] Auth0 refuses an authorization_details type the API does not register
RESULT  2/2 checks passed
```

The first check passes only if the app requires PAR. The script compares Auth0's exact error texts, captured on 2026-11-27, so a reworded message can fail a check even when the guardrail still works.

## Troubleshooting

| What you see | Likely cause and fix |
| - | - |
| `Configuration error. Fix these settings in .env` | `.env` is missing, sits in the wrong folder (it belongs next to `run_demo.py`), still has `REPLACE` placeholders, or `AUTH0_DOMAIN` includes `https://`. |
| `invalid_authorization_details` with "not permitted by the client grant configuration" | The application's client grant lacks the `payment_initiation` type. See step 7 of the setup guide. |
| `invalid_authorization_details` with "not permitted by the resource server configuration" | The type is not registered on the API. See step 4 of the setup guide. |
| `403 operation_not_supported` when setting the consent partial | The tenant has no custom domain. See step 6 of the setup guide. |
| RAR consent screen shows only Accept and Decline | The consent text and partial are not set. See step 7 of the setup guide. |
| Scope-only consent screen does not list `payments:write`, or does not appear | The user already approved it. Revoke the app on the user's **Authorized Applications** tab. |
| `[FAIL] Callback step` with `error='timeout'` | No redirect arrived within 180 seconds. Check that **Allowed Callback URLs** equals `AUTH0_CALLBACK_URL` exactly and that port 3000 is free. |
| Auth0 reports an expired or invalid request after the browser opens | The `request_uri` lives 30 seconds. Let the demo open the browser, because copying the URL by hand is too slow. |
| A token check fails on the audience | `AUTH0_AUDIENCE` must equal the API identifier exactly, including capital letters. |
| `API: rejected (token has no jti claim ...)` in Part 3 | The API's **JSON Web Token (JWT) Profile** is still `Auth0`. Set it to `RFC 9068` (step 2 of the setup guide). |
| `API: rejected (expected exactly one authorization_details entry)` in Part 3 | The RAR token carries more than one entry. The demo sends exactly one, so check that `RAR_DETAILS` in `run_demo.py` still holds a single entry. |
| `extras/check_guardrails.py` fails its first check | **Require Pushed Authorization Requests (PAR)** is off for the application. |

## Clean up

For better security, please follow these steps after your demo:

- Delete the test user.
- Rotate or delete the application's client secret, or delete the application.
- Delete the API if you no longer need it.
- Remove the custom domain from the tenant and delete its CNAME record at your DNS provider.

## Learn more

- [RFC 9396, OAuth 2.0 Rich Authorization Requests](https://www.rfc-editor.org/rfc/rfc9396.html)
- [RFC 9126, OAuth 2.0 Pushed Authorization Requests](https://www.rfc-editor.org/rfc/rfc9126.html)
- [Auth0, Configure Rich Authorization Requests](https://auth0.com/docs/get-started/apis/configure-rich-authorization-requests)
- [Auth0, Authorization Code Flow with RAR](https://auth0.com/docs/get-started/authentication-and-authorization-flow/authorization-code-flow/authorization-code-flow-with-rar)
- [Auth0, Configure Pushed Authorization Requests](https://auth0.com/docs/get-started/applications/configure-par)

---

