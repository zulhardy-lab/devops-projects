# template-test

A copy of [`apps/template`](../template/README.md), made to test that a new app goes from pull request to DEV and
PRD. It shows the template's "It works" page.

On the author's homelab: **DEV** `http://template-test.192.168.0.104.nip.io` and **PRD**
`http://template-test.192.168.0.103.nip.io` (after approval). These addresses work on the home network only.

## Run and test it

Needs Python 3. From the repository root:

```bash
python3 apps/template-test/app/server.py
python3 -m unittest discover -s apps/template-test/tests
```

## Remove it

Deleting this folder doesn't remove what is already running: the `template-test-dev` and `template-test-prd`
namespaces and the published image are removed by hand.
