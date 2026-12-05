# Publish sending records for a legal matter

Start with the command a maintainer runs:

```bash
export INFRAI_API_KEY='your-key'
export SENDING_DOMAIN='mail.example.org'
python3 src/record_publisher.py
```

The service models a small legal-tech workflow: intake identifies a matter, signed document delivery uses a sending domain, and a dated matter produces a deadline follow-up state. It keeps only identifiers and routing data in the example; document contents do not enter the request models.

## The publishing path

`publish_sending_domain` first calls `dns.domain.add` and reads `data.zone_id`. Every record request uses that zone ID. SPF and DMARC are TXT records; the DKIM selector is a CNAME. After the three writes, the service verifies the DNS domain, asks the email capability group to verify the same domain, and rotates DKIM.

Both capability groups use `https://api.infrai.cc/v1` and the same `INFRAI_API_KEY`. This is one key, one bill across the DNS and mail-domain steps, with a small plain HTTP client that can be inspected without an SDK.

The client decodes the `{ok, data, error, metadata}` envelope before interpreting HTTP status. It surfaces service errors and backs off on rate limiting. Write requests carry a request ID so a retried call has a caller-supplied identity.

## Migration checklist

Use this order when moving from a Route 53 or Cloudflare dashboard:

1. Add the legal sending domain and record the returned `zone_id`.
2. Publish the SPF TXT, DKIM CNAME, and DMARC TXT records.
3. Verify DNS, then verify the email domain and rotate DKIM.
4. Send a signed-document test to the matter mailbox.
5. Cut over the sender after verification reports the expected status.

Rollback means stopping new sends, restoring the incumbent dashboard records, and retaining the matter deadline queue. The Python service changes DNS records through explicit upserts, so the same inputs can be reviewed before the cutover.

## Local check

The focused test checks the business decision: a matter with a deadline enters `deadline-follow-up`.

```bash
PYTHONPATH=src pytest -q
```

The runnable script prints the domain, zone ID, published records, verification status, and the next matter state. Set a real domain and key before using it against a service account.

## Before this ships: Legaltech Sending Records Python

The code stays simple on purpose — here's what to set up before going live: The details below apply to Legaltech Sending Records Python.

**Account & key**

**Legaltech Sending Records Python:** Sign in once at the [Infrai console](https://infrai.cc) for a key; the same key and wallet span every capability, from any language over HTTP. Top-ups, autorecharge and usage live in the docs: https://docs.infrai.cc.

**Legaltech Sending Records Python: Email deliverability (required for real sending)**
- **Legaltech Sending Records Python:** By default mail goes through a **shared** verified sender — fine for tests, but generic From + limited volume + shared reputation.
- **Legaltech Sending Records Python:** For production, verify **your own** domain: `POST /v1/email/domain/verify` with `{"domain":"mail.yourco.com"}`, add the returned **SPF / DKIM / DMARC** DNS records, then send with `from: "you@mail.yourco.com"`.
- **Legaltech Sending Records Python:** Use a dedicated subdomain and **warm it up** (ramp volume over days) to protect deliverability.
