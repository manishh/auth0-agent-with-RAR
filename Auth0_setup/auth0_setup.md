# Auth0 setup for the RAR demo

This guide prepares an Auth0 tenant for the demo. The demo sends two authorization requests through Pushed Authorization Requests (PAR). One asks for the broad `payments:write` scope. The other uses Rich Authorization Requests (RAR) to ask for one specific payment of $50 to "ABC Electricity Corp".

Dashboard labels can change over time. If a label differs slightly in your tenant, look for the closest match.

## Before you start

- **Plan.** Auth0 documents PAR as a [Highly Regulated Identity (HRI)](https://auth0.com/docs/secure/highly-regulated-identity#pushed-authorization-requests-par) feature. It needs an Enterprise plan with the HRI add-on, or a trial that includes it.
- **Custom domain.** The consent screen can show the amount and recipient only through a consent partial, and [Auth0 requires a custom domain](https://auth0.com/docs/get-started/authentication-and-authorization-flow/authorization-code-flow/authorization-code-flow-with-rar#configure-rar-for-the-authorization-code-flow) to set one. You need a domain you control, such as a throwaway subdomain, and access to its DNS settings. Step 6 covers the setup.

## Step 1. Enable PAR on the tenant

1. Go to **Settings > Advanced**.
2. Under **Settings**, turn on **Allow Pushed Authorization Requests (PAR)**.

![Settings > Advanced with "Allow Pushed Authorization Requests (PAR)" turned on](../media/enable-PAR.png)

## Step 2. Create the API

1. Go to **Applications > APIs** and select **+ Create API**.
2. Fill in the dialog.

   | Field | Value |
   | - | - |
   | Name | `Agent Payments API` |
   | Identifier | `https://RAR-demo.example.com` |
   | JSON Web Token (JWT) Profile | `RFC 9068` |
   | JSON Web Token (JWT) Signing Algorithm | `RS256` |
   | Access policy for user flows (User-Delegated Access) | **Per-app authorization** |
   | Access policy for client flows (Client Access) | **No apps allowed** |

3. Select **Create**.

The identifier doesn't need to resolve, and Auth0 never calls it. However, it cannot be changed later. It is case-sensitive, and a trailing slash makes it a different identifier, so copy it exactly. The demo verifies tokens against the tenant's public keys, which requires `RS256`. **Per-app authorization** means an application can request only the scopes and RAR types listed in its client grant (step 7).

> **RFC 9068**: The RFC 9068 profile adds a `jti` claim (a unique ID) to every access token (JWT). The default `Auth0` profile has no `jti`. The demo's payments API uses it to enforce "once", by remembering each `jti` that has paid. The RFC 9068 profile also names the client ID claim `client_id` instead of `azp`, and the demo does not use either. In testing, `authorization_details` still appears in the access token under this profile. If you already created the API, change the profile under **Access Token Settings** on its **Settings** tab and select **Save**.

![The Create API dialog](../media/create-API.png)

## Step 3. Adjust the API settings

On the API's **Settings** tab, set the following and select **Save**.

| Setting | Value | Why |
| - | - | - |
| Allow Skipping User Consent | Off | The scope-only request should also show a consent screen. |
| Allow Offline Access | Off | The demo needs no refresh tokens. |
| Enable RBAC | Off | Permissions come from the client grant and the request. |
| JSON Web Encryption (JWE) | Off | With JWE, the token response keeps only the `type` of each RAR object, and the demo cannot decode the token. |
| Consent policy (under Access Settings) | Standard | The default. It shows the browser consent prompt for RAR requests. |

![API Access Settings with Standard consent policy and "Allow Skipping User Consent" off](../media/API-RBAC-skip-user-consent.png)

## Step 4. Add the scope and register the RAR type

On the API's **Permissions** tab, do both of the following.

1. Add a permission named `payments:write` with the description `Make payments on the user's behalf`, then select **Add**.
2. Under **Add an Authorization Details type**, enter `payment_initiation` and select **+Add**. The type then appears under **List of Authorization Details Types**.

Auth0 checks only the `type` of each `authorization_details` object against this list. It does not check the other fields. Hence it is important that your application implements it. This demo's payment API (stub) validates the amount, currency, and recipient itself.

![API permissions tab showing `payments:write` and `payment_initiation`](../media/API-permissions.png)

## Step 5. Create the application

1. Go to **Applications > Applications** and select **+ Create Application**.
2. Name it `RAR Demo Agent`, choose **Regular Web Applications**, and select **Create**. PAR supports only First-party applications.
3. On the **Settings** tab, set the following and select **Save**.

   | Setting | Value |
   | - | - |
   | Allowed Callback URLs | `http://localhost:3000/callback` |
   | Require Pushed Authorization Requests (PAR) (under Authorization Requests) | On |
   | Advanced Settings > Grant Types | Only **Authorization Code** checked |

4. On the **Credentials** tab, keep the authentication method on **Client Secret**. Auth0 recommends Private Key JWT for production, but Client Secret keeps the demo short.
5. On the **Connections** tab, keep **Username-Password-Authentication** enabled.

The `localhost` callback URL is for local testing only. With PAR required, Auth0 rejects any authorization request that skips PAR.

![Application settings with "Require Pushed Authorization Requests (PAR)" turned on and grants](../media/application-PAR-and-grant-types.png)

## Step 6. Add a custom domain

Auth0 accepts a consent partial (step 7) only when the tenant has at least one custom domain. The custom domain also serves the login and consent pages under your own hostname.

> **Note:** As of November 2026, custom domain access on a free trial tenant is an Early Access feature, and it needs a credit card on file. Auth0's custom domain documentation says that a free custom domain requires a valid credit card for verification and fraud prevention, and that the card is not charged.

1. Go to **Branding > Custom Domains**.
2. Enter a throwaway subdomain of a domain you control. This guide uses `rar-demo.reclusivecoder.com` (REPLACE with your own). A tenant can have only one custom domain.
3. Choose **Auth0-managed certificates** and select **Add Domain**. Auth0 then creates and renews the certificate (every three months), so the only DNS change is one CNAME record. Leave **Metadata** empty, because the demo does not use it.
4. Add the CNAME record that Auth0 shows at your DNS provider.

   | Field | Value |
   | - | - |
   | Type | `CNAME` |
   | Name | The custom domain shown by Auth0. Cloudflare needs only the subdomain label, such as `rar-demo`. |
   | Target | The CNAME value shown by Auth0 |
   | Proxy status (Cloudflare) | **DNS only** |

   A proxied record (the orange cloud in Cloudflare) leaves the domain pending indefinitely, so turn the proxy off. Keep the record in place after verification, because Auth0 needs it when the certificate renews.

5. Back in Auth0, select **Verify**. Verification can take a few minutes, and the domain is ready one to two minutes after that. If verification fails, wait at least 4 hours before you try again, and do not recreate the domain.

![Verified Custom Domain](../media/custom-domain-verified.png)

## Step 7. Configure the client grant, page template, and consent screen (Management API)

At the time of writing, the Auth0 Dashboard didn't offer these settings via UI:

- The **Application Access** grant dialog does not list `authorization_details` types.
- The **Custom Text** editor does not list the `customized-consent` prompt that Auth0 shows for RAR requests.
- Auth0 documents the Management API as the only way to set a Universal Login page template.

All calls below can run in the browser from the Management API reference pages, so no extra tools are needed.

1. Get a Management API token from **Applications > APIs > Auth0 Management API > API Explorer**. The token needs the `create:client_grants`, `update:branding`, and `update:prompts` scopes. Treat it like a password. In testing, the calls worked fine against the tenant's `*.auth0.com` domain (not the custom domain).

2. **Create the client grant.** Open [Create client grant](https://auth0.com/docs/api/management/v2/client-grants/post-client-grants), paste the token, and send this body with `REPLACE_CLIENT_ID` replaced by the application's Client ID.

   ```json
   {
     "client_id": "REPLACE_CLIENT_ID",
     "audience": "https://RAR-demo.example.com",
     "subject_type": "user",
     "scope": ["payments:write"],
     "authorization_details_types": ["payment_initiation"]
   }
   ```

   If a grant for this application and API already exists, update it with [Update client grant](https://auth0.com/docs/api/management/v2/client-grants/patch-client-grants-by-id), sending only the `scope` and `authorization_details_types` fields. The response should show both values and `"allow_all_scopes": false`.

3. **Set the page template.** Consent partials need a custom page template. Open [Set template for New Universal Login](https://auth0.com/docs/api/management/v2/branding/put-universal-login) and send this body.

   ```json
   {
     "template": "<!DOCTYPE html>{% assign resolved_dir = dir | default: \"auto\" %}<html lang=\"{{locale}}\" dir=\"{{resolved_dir}}\"><head><title>{{ prompt.screen.texts.pageTitle }}</title>{%- auth0:head -%}</head><body class=\"_widget-auto-layout\">{%- auth0:widget -%}</body></html>"
   }
   ```

   The `<title>` element shows the screen's `pageTitle` text as the browser tab title. Without it, the tab has no title.

4. **Set the consent text.** Open [Set custom text for a prompt](https://auth0.com/docs/api/management/v2/prompts/put-custom-text-by-language), set `prompt` to `customized-consent` and `language` to `en`, and send this body.

   ```json
   {
     "customized-consent": {
       "pageTitle": "Approve a payment",
       "title": "${clientName} is asking to make a payment on your behalf.",
       "acceptButtonText": "Approve payment",
       "declineButtonText": "Decline"
     }
   }
   ```

   This screen accepts only these four keys. The text is fixed, applies to every RAR request in the tenant, and cannot show values from the request. `${clientName}` becomes the application name (`RAR Demo Agent`).

5. **Set the consent partial.** This is a crucial setting for specific payment details shown in a RAR consent dialog. Open [Set partials for a prompt](https://auth0.com/docs/api/management/v2/prompts/put-partials), set `prompt` to `customized-consent`, and send this body.

   ```json
   {
     "customized-consent": {
       "form-content": "<p>Pay <b>{{ transaction.params.authorization_details[0].instructedAmount.amount }} {{ transaction.params.authorization_details[0].instructedAmount.currency }}</b> to <b>{{ transaction.params.authorization_details[0].creditorName }}</b>.</p>"
     }
   }
   ```

   Auth0 fills this template with the first `authorization_details` object of the request, so the user sees the exact amount and recipient. The text appears below the custom title. The template names the fields of the `payment_initiation` type, so a different type needs its own partial.

   > **Warning.** The template renders only the first entry. If a request carries more entries, Auth0 still copies all of them into the token, and the user does not see the extra ones on the consent screen. The demo's payments API therefore rejects any token that does not contain exactly one entry.

![RAR consent screen showing the custom title, the amount and recipient ("Pay 50.00 USD to ..."), and the "Approve payment" button](../media/RAR-customized-consent.png)

## Step 8. Create a test user

1. Go to **User Management > Users** and select **+ Create User**.
2. Choose the **Username-Password-Authentication** connection. Use a throwaway email address and a password you use nowhere else.
3. Go to **Authentication > Database > Username-Password-Authentication** and turn on **Disable Sign Ups**. Strangers then cannot create accounts on the demo tenant.

The application authorization screen hides permissions that the user has already granted. If you don't see permissions on the authorization screen, revoke the app on the user's **Authorized Applications** tab.


## Step 9. Copy the values into `.env`

| Variable | Where to find it |
| - | - |
| `AUTH0_DOMAIN` | The custom domain from step 6, without `https://`. Do not copy the `*.auth0.com` domain from the application settings. |
| `AUTH0_CLIENT_ID` | Application **Settings > Client ID** |
| `AUTH0_CLIENT_SECRET` | Application **Settings > Client Secret**. Keep it only in `.env`. |
| `AUTH0_AUDIENCE` | API **Settings > Identifier**, copied exactly |
| `AUTH0_CALLBACK_URL` | `http://localhost:3000/callback`, matching Allowed Callback URLs |

Auth0 issues tokens with the `iss` of the domain used for the request. In testing, the access tokens carried `https://<your custom domain>/` as `iss`, and the demo derives its issuer and JWKS checks from `AUTH0_DOMAIN`.

`.env` is listed in `.gitignore`. Never commit it, and never paste the client secret into notes or chat.

---

## Known limitations

- **Consent screen values need a custom domain.** Without one, setting the consent partial fails with `403 operation_not_supported` ("This feature requires at least one custom domain to be configured for the tenant."). Custom text cannot fill the gap. It supports variables such as `${clientName}` but has none for `authorization_details`. The demo still runs without a custom domain, but the RAR consent screen then shows only the fixed custom text (without specific payment details).
- **RAR requires PAR.** Auth0 rejects `authorization_details` sent directly to `/authorize`.

## Clean up after the demo

- Delete the test user.
- Rotate or delete the application's client secret, or delete the application.
- Delete the API if you no longer need it.
- Remove the custom domain from the tenant and delete its CNAME record at your DNS provider.

## References

- [Configure Rich Authorization Requests (RAR)](https://auth0.com/docs/get-started/apis/configure-rich-authorization-requests)
- [Authorization Code Flow with RAR](https://auth0.com/docs/get-started/authentication-and-authorization-flow/authorization-code-flow/authorization-code-flow-with-rar)
- [Configure Pushed Authorization Requests (PAR)](https://auth0.com/docs/get-started/applications/configure-par)
- [Application Access to APIs: Client Grants](https://auth0.com/docs/get-started/applications/application-access-to-apis-client-grants)
- [Custom Domains](https://auth0.com/docs/customize/custom-domains)
- [Configure Custom Domains with Auth0-Managed Certificates](https://auth0.com/docs/customize/custom-domains/auth0-managed-certificates)
- [Customize Universal Login Page Templates](https://auth0.com/docs/customize/login-pages/universal-login/customize-templates)
- [RFC 9396, OAuth 2.0 Rich Authorization Requests](https://www.rfc-editor.org/rfc/rfc9396.html)

---
