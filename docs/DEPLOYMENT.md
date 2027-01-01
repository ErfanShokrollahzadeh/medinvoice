# Self-hosted demonstration runbook

This is a planning example for a private synthetic showcase. Nothing here provisions a server. The example has not been exercised against a live host. Do not use real records. Run the isolated verification first.

## Boundaries

Use a dedicated host and private Compose network. Allow public traffic only through a maintained TLS reverse proxy. Keep Django and Next bound to loopback and block external access to PostgreSQL, Redis and health endpoints. Redis has no published port and this example trusts its private network. Use a dedicated authenticated broker with TLS before crossing host or trust boundaries. The local Compose database role is privileged for test database creation. Provision a separate runtime role and migration role with appropriate database grants before hosting. Do not mount a Docker socket in the application.

Create a separate private environment file outside the repository with new random values for DJANGO_SECRET_KEY, POSTGRES_USER, POSTGRES_DB and POSTGRES_PASSWORD. Set MEDINVOICE_ENV to deployment, DJANGO_DEBUG to 0, DJANGO_ALLOWED_HOSTS to `127.0.0.1,backend,invoice.example.org` and DJANGO_TRUSTED_ORIGINS to `https://invoice.example.org`. Replace the example hostname. Never reuse local users, volumes or passwords. The override selects Gunicorn and secure cookies. The seed command and known demo usernames are disabled. Set an explicit Compose project name to isolate volumes.

```sh
export MEDINVOICE_ENV_FILE=/etc/medinvoice/private.env
stack() {
  docker compose --env-file "$MEDINVOICE_ENV_FILE" -p medinvoice-showcase \
    -f compose.yaml -f compose.deploy.yaml "$@"
}
stack config --quiet
stack build
stack up -d --wait db redis
stack run --rm --no-deps storage
stack run --rm --no-deps backend python manage.py check --deploy
stack run --rm --no-deps backend python manage.py migrate --plan
stack run --rm --no-deps backend python manage.py migrate --noinput
stack up -d --wait
```

Run migrations once per release, with writes paused after a backup. Use a dedicated, non-demo user and the Staff group. Collect Django static files with `python manage.py collectstatic --noinput` into a dedicated bind mount at /app/staticfiles if exposing an internal admin site. Never serve /app/private. The public proxy should deny /admin/, /health/ and /static/ unless separately secured.

## HTTPS example

Use a valid certificate and renewal process. Redirect HTTP to HTTPS. Strip inbound forwarded headers and overwrite the scheme at the trusted proxy. Example Nginx HTTPS server fragments follow.

```nginx
server_name invoice.example.org;
client_max_body_size 6m;
location /api/ {
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_pass http://127.0.0.1:8000;
}
location /health/ { return 404; }
location /admin/ { return 404; }
location /static/ { return 404; }
location / {
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_pass http://127.0.0.1:3000;
}
```

Add rate limits for login, uploads and extraction. Validate proxy redirects, cookies and same-origin PDF embedding. Django trusts the HTTPS header only because the backend port is private. The example uses a short HSTS lifetime. Django's deploy check warns about subdomains and preload. Leave both off until the domain owner validates every affected hostname and understands preload obligations.

## Persistence, backups and recovery

PostgreSQL stores business data and job state. The documents volume contains originals. The broker volume stores Redis AOF. For a consistent backup, stop incoming writes, drain the worker, stop web, recovery and workers, and leave PostgreSQL online. Store backups outside the repository with restricted permissions and encryption. The shell commands below assume the stack function above.

```sh
umask 077
backup=$(mktemp -d)
stack stop frontend backend recovery worker
stack exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$backup/database.dump"
stack run --rm --no-deps -T backend tar -C /app/private -cf - . > "$backup/documents.tar"
stack up -d --wait
```

Check command exit codes and test restores on an isolated database and empty volume. Use pg_restore and restore the corresponding document archive with UID 10001 ownership. Restore neither old worker processes nor stale broker deliveries into a new live environment. Reconcile pending jobs using the recovery service and investigate failures before retrying. Verify invoice counts, file hashes, permissions and reconciliation totals. Roll back an incompatible migration by restoring a matched database, document backup and previous image set in isolation.

Monitor /health/ for web and database, and /health/?full=1 privately for Redis and a responding Celery worker. Ping alone does not prove end-to-end extraction. Monitor the recovery service, lease age, failure rate, disk usage and backup age. The Python dependency pins have no artifact hashes, base images are tag-pinned and the OS package index moves. Review advisories, image digests and dependency inventories before considering a release.
