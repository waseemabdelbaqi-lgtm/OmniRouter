# Deploying OmniRouter

OmniRouter ships as one Docker image (the `Dockerfile` at the repo root) that runs unchanged on
Google Cloud Run, Render, Fly.io, Railway or any other Docker host. This guide covers what every host
needs, then the exact steps for each.

## What every host needs

| Requirement | Why |
|---|---|
| A long-running container, with one instance always on and CPU available between requests | At startup OmniRouter loads API keys from Firestore and keeps a live Firestore listener running in the background. Scale-to-zero or CPU throttling makes new keys take effect late, and a cold start delays the first request. |
| Long HTTP requests, streamed without buffering | Claude Code requests are streamed responses that can stay open for many minutes. |
| HTTPS | Claude Code sends your OmniRouter key with every request. |
| The secrets below, set as the host's secrets | Never bake them into the image or commit them. |

The image listens on `$PORT` (default `8080`), runs as a non-root user, and answers health checks on `GET /`.

### Configuration

| Variable | Required | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | Used for `/v1/messages` (Claude Code) and the Claude chat models |
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `TOGETHER_API_KEY`, `STABILITY_API_KEY` | Yes | All providers are initialized at startup |
| Firebase service-account key | Yes | Either `FIREBASE_CREDENTIALS_PATH` (path to the key file, for hosts that mount secret files) or `FIREBASE_CREDENTIALS_JSON` (the key's JSON text, raw or base64, for hosts that only have environment variables). The JSON variable wins if both are set. |
| `OMNI_MAX_TOKENS` | Recommended | Per-user lifetime token limit (default `100000`, which Claude Code uses up within a few turns) |

`.env.example` lists every variable. `firebase-credentials.example.json` shows the key file's format.

## Run the image locally

```bash
docker build -t omnirouter .
docker run --rm -p 8000:8080 --env-file .env \
  -e FIREBASE_CREDENTIALS_JSON="$(cat firebase-credentials.json)" \
  omnirouter
```

OmniRouter is then at `http://localhost:8000`. Passing the key as `FIREBASE_CREDENTIALS_JSON` avoids
file-permission problems with the container's non-root user.

## Choosing a host

| | Google Cloud Run | Render | Fly.io | Railway |
|---|---|---|---|---|
| Config in this repo | None (command-line flags below) | `render.yaml` | `fly.toml` | `.railway/railway.ts` |
| Cheapest setup that stays on | About $45/month (1 vCPU, 512 MiB, instance-based billing) | $7/month (`0.5c-512mb` plan) | About $3.69 per 30 days (`shared-cpu-1x`, 512 MB; needs a card on file) | Hobby plan, $5/month including $5 of usage |
| Why the free option doesn't work | Scales to zero and throttles CPU between requests | Sleeps after 15 minutes without traffic | Without a card, Machines stop after 5 minutes | Free-plan services sleep |
| Longest single request | 60 minutes | Not documented | Not documented | 15 minutes, and closed after 5 minutes with no data |
| Firebase key | Secret Manager, mounted as a file | `FIREBASE_CREDENTIALS_JSON` (base64) | `FIREBASE_CREDENTIALS_JSON` (Fly secret) | `FIREBASE_CREDENTIALS_JSON` (base64, sealed) |

Prices are list prices for one always-on instance at the time of writing; check each host's pricing
page. In testing OmniRouter used about 120 MB of memory idle and under 175 MB with 20 concurrent
streams, so 512 MB is enough.

A deploy or a secret change replaces the container. Requests in flight get the host's drain window
to finish (5 minutes on Render and Fly.io and 15 on Railway, as configured below), and longer ones
are cut, so deploy between long Claude Code sessions.

### Before you start

Run the commands below from the repo root. They read your keys from shell variables and from
`firebase-credentials.json`, so no secret appears on a command line, in shell history or in the repo.
Load the keys from your local `.env` (never commit it) first:

```bash
set -a; . ./.env; set +a
```

This puts the server's `ANTHROPIC_API_KEY` in your shell. When you're done deploying, open a new
terminal or run `unset ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY TOGETHER_API_KEY STABILITY_API_KEY`
(the `claude-local` and `claude-hosted` functions also drop it, since Claude Code would send it instead
of your OmniRouter key).

zsh on macOS doesn't accept `#` comments in pasted commands by default; run `setopt interactivecomments`
first, or leave the comments out.

## Google Cloud Run

You need the `gcloud` CLI and a Google Cloud project with billing enabled.

```bash
PROJECT_ID=your-project-id
REGION=us-central1
gcloud config set project "$PROJECT_ID"
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

# 1. Store the secrets in Secret Manager
for name in ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY TOGETHER_API_KEY STABILITY_API_KEY; do
  printf '%s' "$(printenv "$name")" | gcloud secrets create "$(echo "$name" | tr 'A-Z_' 'a-z-')" --data-file=-
done
gcloud secrets create firebase-credentials --data-file=firebase-credentials.json

# 2. Create a service account that can read them
gcloud iam service-accounts create omnirouter-run
SA="omnirouter-run@$PROJECT_ID.iam.gserviceaccount.com"
for s in anthropic-api-key openai-api-key gemini-api-key together-api-key stability-api-key firebase-credentials; do
  gcloud secrets add-iam-policy-binding "$s" --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
done

# 3. Let Cloud Build build from source
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$PROJECT_NUMBER-compute@developer.gserviceaccount.com" --role=roles/run.builder

# IAM changes can take a minute or two to apply. If step 4 fails with a permission
# or not-found error, wait a minute and run it again.

# 4. Build the Dockerfile and deploy
gcloud run deploy omnirouter --source . --region "$REGION" \
  --service-account "$SA" \
  --no-invoker-iam-check \
  --min 1 --no-cpu-throttling --cpu 1 --memory 512Mi \
  --timeout 3600 \
  --set-env-vars OMNI_MAX_TOKENS=10000000,FIREBASE_CREDENTIALS_PATH=/secrets/firebase/firebase-credentials.json \
  --set-secrets ANTHROPIC_API_KEY=anthropic-api-key:1,OPENAI_API_KEY=openai-api-key:1,GEMINI_API_KEY=gemini-api-key:1,TOGETHER_API_KEY=together-api-key:1,STABILITY_API_KEY=stability-api-key:1,/secrets/firebase/firebase-credentials.json=firebase-credentials:latest

# 5. Get the URL
gcloud run services describe omnirouter --region "$REGION" --format='value(status.url)'
```

What the deploy flags do:

- `--min 1` and `--no-cpu-throttling` keep one instance running with CPU between requests. You need
  both: Cloud Run's defaults scale to zero and starve the Firestore listener of CPU.
- `--timeout 3600` raises the request limit from the default 5 minutes to the maximum of 60, so long
  Claude Code requests aren't cut off. If `gcloud` rejects 3600, use 3599.
- `--no-invoker-iam-check` makes the URL public. Claude Code can't send Google identity tokens;
  OmniRouter's own API key check protects the service. Setting it needs the Cloud Run Admin role.
- The Firebase key is mounted as a file in its own directory. Never mount it under `/app`: a mount
  hides everything already in its directory, including the app.
- Don't set `PORT` (Cloud Run sets it) or `--use-http2` (streaming relies on HTTP/1.1).

The API keys are pinned to version 1 because environment-variable secrets are read only when an
instance starts. To rotate one, add a version and point the service at it. Use the `--update-*`
flags for changes: `--set-*` replaces the whole list.

```bash
printf '%s' "$ANTHROPIC_API_KEY" | gcloud secrets versions add anthropic-api-key --data-file=-
gcloud run services update omnirouter --region "$REGION" --update-secrets ANTHROPIC_API_KEY=anthropic-api-key:2
```

## Render

`render.yaml` is a Render Blueprint for one Docker web service on the `0.5c-512mb` paid plan. The Free
plan sleeps after 15 minutes without traffic, which stops the Firestore listener, so don't use it.

1. Push the repo, including `render.yaml`, to GitHub. If you want a region other than `oregon`, change
   it in `render.yaml` first: it can't be changed after the service exists.
2. Copy the Firebase key as one line of base64:

   ```bash
   base64 < firebase-credentials.json | tr -d '\n' | pbcopy                        # macOS
   base64 < firebase-credentials.json | tr -d '\n' | xclip -selection clipboard   # Linux
   ```

3. In the Render Dashboard choose **New > Blueprint**, connect the repo and pick the branch. Render
   reads `render.yaml` and asks for each secret: the five provider keys, and `FIREBASE_CREDENTIALS_JSON`
   (paste the base64). Then choose **Deploy Blueprint**.
4. The URL is on the service page: `https://<service-name>.onrender.com`.

Notes:

- Render asks for the secret values only when the Blueprint first creates the service. To change one
  later, open the service's **Environment** page.
- `render.yaml` sets `PORT=8080` to match the image (Render's default is 10000), and gives in-flight
  requests 300 seconds, the maximum, to finish when the service restarts.
- Render redeploys on every push to the branch, which cuts requests that run longer than the
  300-second drain window. Turn off auto-deploy
  on the service's settings page if that gets in the way.
- Render doesn't document a maximum request duration. Check a long stream (see
  [Check a deployment](#check-a-deployment)) before relying on it.
- To check the file before deploying, run `render blueprints validate render.yaml` with the Render CLI.

## Fly.io

`fly.toml` runs one always-on Machine (`shared-cpu-1x`, 512 MB). You need `flyctl` and a Fly.io
account with a card on file: without one, Fly stops Machines after 5 minutes.

```bash
fly auth login
# Pick a globally unique app name and set it as app = "..." in fly.toml
fly apps create <your-app-name>
fly config validate --strict

# Secrets are stored encrypted and reach the app as environment variables
for name in ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY TOGETHER_API_KEY STABILITY_API_KEY; do
  printf '%s' "$(printenv "$name")" | fly secrets set "$name=-"
done
cat firebase-credentials.json | fly secrets set FIREBASE_CREDENTIALS_JSON=-

fly deploy --ha=false
fly status
```

The URL is `https://<your-app-name>.fly.dev`.

Notes:

- `--ha=false` creates one Machine instead of the default two. If two already exist, run
  `fly scale count 1`.
- `auto_stop_machines = "off"` in `fly.toml` keeps the Machine running when there's no traffic. Fly's
  autostop only sees incoming requests, not the Firestore listener.
- Fly's proxy compresses responses that have no `Content-Encoding` header, and buffers them to do it.
  OmniRouter marks its streams `Content-Encoding: none` so they pass through as they're produced.
- After the first deploy, each `fly secrets set` restarts the Machine.
- `kill_timeout = 300` (the maximum) gives requests in flight 5 minutes to finish on a deploy, and
  `wait_timeout = "10m"` makes `fly deploy` wait long enough for that.
- Fly doesn't document the units of `idle_timeout` (set to 600). After deploying, check that a Claude
  Code request with a long pause, such as extended thinking, still completes.

## Railway

Railway's older `railway.json` / `railway.toml` config files are deprecated and new services can't use
them, so OmniRouter's config is Railway Infrastructure as Code in `.railway/railway.ts`. You need the
Railway CLI, Node.js and the Hobby plan or higher (Free-plan services sleep).

```bash
npm install -g @railway/cli
railway login
railway init --name omnirouter         # creates the project and links this folder
npm install --no-save railway          # the SDK .railway/railway.ts imports (node_modules is gitignored)
railway config plan                    # preview: should create the omnirouter service
railway config apply
railway service omnirouter             # link this folder to the new service

for name in ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY TOGETHER_API_KEY STABILITY_API_KEY; do
  printf '%s' "$(printenv "$name")" | railway variable set "$name" --stdin --skip-deploys --service omnirouter
done
base64 < firebase-credentials.json | tr -d '\n' \
  | railway variable set FIREBASE_CREDENTIALS_JSON --stdin --skip-deploys --service omnirouter

railway up --service omnirouter
railway domain --service omnirouter --port 8080   # prints the public https://....up.railway.app URL
```

Then, in the Railway dashboard:

- Seal each of the six secret variables (**⋮ > Seal**). Sealed values reach the app but can't be read
  back. Sealing can't be undone.
- Check that **Settings > Deploy > Serverless** is off.

Notes:

- `.railway/railway.ts` lists the six secret names under `variables.ignore`, so `railway config apply`
  never deletes them and never needs their values.
- Railway closes any request after 15 minutes, or after 5 minutes with no data. Claude Code requests
  normally finish well within that.
- `RAILWAY_DEPLOYMENT_DRAINING_SECONDS=900` lets requests in flight finish when you redeploy
  (Railway's default is 0 seconds).
- Don't accept Railway's suggestion to import variables from `.env.example`: it holds placeholders.

## Check a deployment

Use your OmniRouter key (see [Using OmniRouter with Claude Code](claude_code.md)) and your host's URL:

```bash
export OMNI_KEY="<your OmniRouter key>"
OMNI_URL=https://<your-omnirouter-host>     # no trailing slash

curl -sS "$OMNI_URL/"                       # expect HTTP 200 and a small JSON body

curl -sSN "$OMNI_URL/v1/messages" \
  -H "x-api-key: $OMNI_KEY" -H "content-type: application/json" \
  -d '{"model":"claude-sonnet-4-5","max_tokens":300,"stream":true,
       "messages":[{"role":"user","content":"Count from 1 to 40, one number per line."}]}'
```

Use any Claude model your Anthropic key can access. The `event:` lines should arrive a few at a time
while the model writes. If they all appear at once at the end, something between you and OmniRouter
is buffering the stream.

## Connect Claude Code

Put your host's URL into the `claude-hosted` function from
[Using both a local and a hosted OmniRouter](claude_code.md#using-both-a-local-and-a-hosted-omnirouter):

```bash
claude-hosted() { env -u ANTHROPIC_API_KEY ANTHROPIC_BASE_URL="https://<your-omnirouter-host>" ANTHROPIC_AUTH_TOKEN="$OMNI_KEY" claude "$@"; }
```

| Host | URL |
|---|---|
| Google Cloud Run | Printed by `gcloud run services describe omnirouter --region "$REGION" --format='value(status.url)'` |
| Render | `https://<service-name>.onrender.com` |
| Fly.io | `https://<your-app-name>.fly.dev` |
| Railway | The `https://....up.railway.app` URL from `railway domain` |

Always use `https://`. On Railway, for example, a plain-HTTP request is redirected and arrives as a
`GET`, which fails.

The provided configs set `OMNI_MAX_TOKENS` to 10,000,000 tokens per user (lifetime). Change it in
your host's config if you want a different limit.
