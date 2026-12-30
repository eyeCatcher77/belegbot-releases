"""Muster-Mails für ``--selbsttest-dkim``: erfunden, mit Wegwerfschlüsseln signiert (private Schlüssel nie gespeichert)."""

DOMAIN = "selbsttest.example.com"

_TEXT = b"""From: Muster Store <rechnung@selbsttest.example.com>
To: kunde@example.com
Subject: Ihre Rechnung MS-0000-0001
Date: Tue, 01 Dec 2026 09:15:00 +0100
Message-ID: <muster-1@selbsttest.example.com>
MIME-Version: 1.0
Content-Type: text/plain; charset=utf-8

Erfundene Rechnung, Gesamt 2,99 Euro
"""

_KOPF = b"""DKIM-Signature: v=1; a=%s; c=relaxed/relaxed;
 d=selbsttest.example.com; i=@selbsttest.example.com; q=dns/txt;
 s=test; t=1797457374; h=from : to : subject : date : message-id :
 mime-version : content-type;
 bh=yCqnqsng6dctAgHH+iPgaqYm+xxprhPzpOEEKTvoWhE=;
 b=%s
"""

MAILS = {
    "rsa-sha256": _KOPF % (b"rsa-sha256", b"""sBBzjS65KWfTn7mSTbjg/a6oRp8CZ6i023ybS3Eo0YWCOkwktLtWsX+8/PJ+CRHl7SRJw
 OqbGWXXSSGullB7h+8J5QpXMADoE8/XVcbbpC1oeVaaAQct5oeBmQcSVrqYvYU2FeKMszKP
 jCeDc9FezxtirqGvKXbKten0hz6qxDTfyzSU8v9LG9+jq7y/kFCcE6ZEJdSb1bGNtUh4h8D
 gMZ2nOApQk3zRYxxO4r4iHFVA9iSQ31IoEMBtZDHdkVSApfnuBnjDPbu8LPiBpiCvjlX/Wj
 e0g51OKZm6IhzvvKWzNxuHqKdoQ04S562Okj3G9hkUUS2dNVZXOdO2hKQPzg==""") + _TEXT,
    "ed25519-sha256": _KOPF % (b"ed25519-sha256", b"""ea3aDv7sC1EXjD9X8Rds+SzXJTU414NVuU9QJC0Jzx6I8vVZEFPCDzYGhtWxApwEj07CX
 O3KNrGX7h+zDWKKBQ==""") + _TEXT,
}

SCHLUESSEL = {          # öffentliche Schlüssel, wie sie im DNS stünden
    "rsa-sha256": b"v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA2/p8YP87SJ4SlS//BxwZZH4/qNOjVAHMRX1F2Qe"
                  b"HL3kvxQl9maTUplvKHwBSu2+XbiRV3J0PtKGaFw9Z+B/1FBRH1W52QmPPYGi7cl0Y5Rh0Bfd0ySCBb2UXseTHkYdFlcy9evJNO6Zs"
                  b"LUxhLQP5ERxE3Qf24VNuyJ1A+x6Y+0cyzFLKVikwsojyEj82xQ1+oqwVnovrfpqLb6lJSM05LkoCLhQvcJpSejbqbqPVzu36ER9Fa"
                  b"14nlXsvLYZqg0YAsRRERXIsh3vBD/SIgUsDbXJT1YLwbAq99/xIaWEX6FXHf4TTufNrKULwSuYvpr2yf3A2FizjfkhphS29P9x+9Q"
                  b"IDAQAB",
    "ed25519-sha256": b"v=DKIM1; k=ed25519; p=Qr4HYB3C/nfwi1Xm1kToK6mwdiT211jfgHkK0rWJXu0=",
}
