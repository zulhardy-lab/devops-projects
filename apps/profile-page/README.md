# Profile page

Zulhardy's personal site: a Flask app with a profile, a blog (the author publishes), comments (signed-in visitors),
replies (author only), registration and login. Data is kept in SQLite.

On the author's homelab: **UAT** `http://profile-page.192.168.0.120.nip.io` and **PRD**
`http://profile-page.192.168.0.121.nip.io` (after approval). These addresses work on the home network only.

## Run it

Needs Python 3. From `apps/profile-page/app`:

```bash
pip install -r requirements.txt
SECRET_KEY=any-long-random-string AUTHOR_USERNAME=zulhardy \
  DATABASE_URI=sqlite:///local.db flask --app flask_app run
```

## Test it

```bash
bash apps/profile-page/tests/unit.sh
```

## Configuration

| Variable | Meaning |
|---|---|
| `SECRET_KEY` | Signs sessions and CSRF tokens. The app refuses to start without one. In the container, if it is unset, `entrypoint.sh` generates one on first start and keeps it in `/data/secret_key` |
| `AUTHOR_USERNAME` | The one account that can publish, edit and delete posts and reply to comments. Set to `zulhardy` in `k8s/20-deployment.yaml` |
| `DATABASE_URI` | Defaults to `sqlite:////data/comments.db` in the container |

## How it runs on Kubernetes

- One pod, `Recreate` strategy: SQLite allows one writer and the PVC is `ReadWriteOnce`.
- The 1 Gi volume `profile-page-data` is mounted at `/data` (database and session key). Deleting the namespace or
  the PVC deletes the posts, comments and accounts.
- UAT and PRD each have their own volume, so they have separate accounts and content. Register on the site, then
  register the username in `AUTHOR_USERNAME` (`zulhardy`) to get author rights.
- The pipeline cannot create Kubernetes Secrets, hence the generated session key.
