"""Domain rules: webmail providers, multi-part suffixes, email-service providers."""

# Webmail providers: mail from these domains is (usually) from individual people,
# not companies. Left out of the report unless include_personal=True.
PERSONAL_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
    "yahoo.com", "ymail.com", "icloud.com", "me.com", "mac.com", "aol.com",
    "proton.me", "protonmail.com", "pm.me", "tutanota.com", "tuta.io", "gmx.de",
    "gmx.net", "gmx.at", "gmx.ch", "web.de", "t-online.de", "freenet.de", "posteo.de",
    "mailbox.org", "orange.fr", "free.fr", "laposte.net", "sfr.fr", "wanadoo.fr",
    "libero.it", "virgilio.it", "alice.it", "tiscali.it", "seznam.cz", "wp.pl",
    "o2.pl", "onet.pl", "interia.pl", "telenet.be", "skynet.be", "ziggo.nl",
    "kpnmail.nl", "home.nl", "telia.com", "hotmail.de", "hotmail.fr", "hotmail.it",
    "hotmail.es", "yahoo.de", "yahoo.fr", "yahoo.it", "yahoo.es", "fastmail.com",
    "zoho.com", "yandex.com", "yandex.ru", "mail.ru", "hey.com",
}

# Second-level suffixes where the "company" part is three labels deep (shop.co.uk).
MULTI_PART_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "com.au", "net.au", "org.au",
    "co.nz", "co.jp", "ne.jp", "com.br", "com.mx", "com.ar", "com.tr", "co.za",
    "com.cn", "com.hk", "com.sg", "co.in", "co.il", "co.kr", "com.pl", "com.es",
    "com.pt", "co.at", "or.at", "gv.at", "com.gr", "com.cy", "com.mt", "co.hu",
}

# Email-service providers (ESPs): companies send through these, so the From
# domain names the ESP rather than the company. Editable; extend as needed.
ESP_DOMAINS = {
    "amazonses.com", "sendgrid.net", "sendgrid.com", "mailchimp.com", "mcsv.net",
    "mailchimpapp.net", "mailchimpapp.com", "mandrillapp.com", "mailgun.org",
    "mailgun.net", "postmarkapp.com", "sparkpostmail.com", "sparkpostmail.net",
    "createsend.com", "klaviyomail.com", "sendinblue.com", "mailjet.com",
    "mailersend.net", "constantcontact.com", "hubspotemail.net",
}


def base_domain(domain):
    """mail.news.amazon.de -> amazon.de ; shop.example.co.uk -> example.co.uk"""
    parts = domain.lower().strip(".").split(".")
    if len(parts) <= 2:
        return ".".join(parts)
    if ".".join(parts[-2:]) in MULTI_PART_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def is_esp(domain):
    """True for known ESP domains, including Campaign Monitor's cmail1.com ... cmailNN.com."""
    if domain in ESP_DOMAINS:
        return True
    return (domain.startswith("cmail") and domain.endswith(".com")
            and domain[len("cmail"):-len(".com")].isdigit())
