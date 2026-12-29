# Consultation form — how enquiries reach Helen

The form on the site posts to `/api/enquiry`. Caddy passes that to `enquiry.py`,
which runs as a systemd service on the VPS and listens on 127.0.0.1:8787.

Every enquiry is **saved to disk first**, then emailed through
[Resend](https://resend.com). If email is down or not configured, nothing is
lost: the service retries every 2 minutes and sends the whole backlog as soon as
it can.

    /var/lib/soundmedicinehub/pending/   waiting to be emailed
    /var/lib/soundmedicinehub/sent/      emailed successfully

## Setting up Resend

1. Create an account at resend.com. **Sign up with findyourvoiceandroar@gmail.com**
   — that matters for step 3.
2. Go to API Keys, create one with "Sending access". Copy it (shown once).
3. Pick your sending address:
   - **To get going today, with no DNS at all:** leave `MAIL_FROM` as
     `Sound Medicine Hub <onboarding@resend.dev>`. Resend lets that address send
     only to the email you signed up with — so it works for
     findyourvoiceandroar@gmail.com and nowhere else. Fine for an enquiry inbox.
   - **Better, for deliverability:** in Resend go to Domains and add
     `send.soundmedicinehub.com` (a subdomain, so the main
     `@soundmedicinehub.com` mailbox is untouched). Add the DNS records it shows,
     wait for "Verified", then set
     `MAIL_FROM="Sound Medicine Hub <enquiries@send.soundmedicinehub.com>"`.
4. On the VPS, write the config:

       sudo install -m 600 /dev/null /etc/soundmedicinehub.env
       sudo nano /etc/soundmedicinehub.env

   Contents:

       RESEND_API_KEY=re_xxxxxxxxxxxxxxxxxxxx
       MAIL_TO=findyourvoiceandroar@gmail.com
       MAIL_FROM=Sound Medicine Hub <onboarding@resend.dev>

5. Restart and watch it drain the backlog:

       sudo systemctl restart soundmedicinehub-enquiry
       sudo journalctl -u soundmedicinehub-enquiry -f

   You want `email configured: True`, then an `emailed ...` line per enquiry.

`MAIL_TO` takes a comma-separated list if more than one person should get them.
The enquirer's own address is set as Reply-To, so replying in Gmail goes
straight back to them.

## Deploying a change to this service

    cd /var/www/soundmedicinehub && sudo git pull
    sudo systemctl restart soundmedicinehub-enquiry

## Reading enquiries without email

    sudo cat /var/lib/soundmedicinehub/pending/*.json
    sudo cat /var/lib/soundmedicinehub/sent/*.json

## If emails stop arriving

`journalctl -u soundmedicinehub-enquiry` logs the reason verbatim from Resend,
e.g. `Resend 403: {"message":"Domain not verified"}` or a 401 for a bad key.
Nothing is deleted on failure — fix the cause and the backlog goes out.
