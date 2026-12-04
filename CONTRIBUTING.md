# Contributing

1. Install the project and Chromium using the README quickstart.
2. Run `python -m unittest discover -s tests -v`.
3. Report issues with a minimal local fixture and its schema. Never include
   credentials, session cookies, or private pages.
4. Keep automated tests on local fixtures; don't add scraping of third-party
   sites to CI. Patches for anti-bot evasion or CAPTCHA bypass are out of scope.
