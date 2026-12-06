# The Dreadnought: demo

A small browser game. You command the *Ninth Bastion* for 5 days. You can only be in one place at a time, and
your officers interpret what you tell them.

## Run it

Needs Python 3. From the repository root:

```bash
python3 apps/dreadnought/app/server.py
```

Open <http://127.0.0.1:8080>. Add `?seed=7` to the address to replay a particular run.

On the author's homelab: **UAT** `http://dreadnought.192.168.0.120.nip.io` and **PRD**
`http://dreadnought.192.168.0.121.nip.io` (after approval). These addresses work on the home network only.

## Test it

Needs Python 3 and Node.js. There are no packages to install.

```bash
bash apps/dreadnought/tests/unit.sh
```

## How to play

1. Choose up to 2 standing orders.
2. Each day has 3 shifts. Click a place on the ship, then go to whoever is waiting.
3. Optionally send one order to another waiting matter. Whatever you leave, its officer decides.
4. After 5 days, or when the food runs out, face the hearing.

Orders can be changed once at the start of each day. A run is meant to take 15 to 20 minutes (not yet timed with
real players).

## What's where

| Path | What it holds |
|---|---|
| `app/static/js/cards.js` | The 12 events, 4 officers and 4 standing orders. Edit this to change the story |
| `app/static/js/rules.js` | Turns, food, the coolant fault, promises and endings. No screen code |
| `app/static/js/ui.js` | The screens |
| `app/static/index.html`, `app.css` | The ship drawing and the look |
| `app/server.py`, `app/Dockerfile` | Serves the files, and the container image |
| `chart/` | Helm chart: Deployment, Service and Ingress. The deploy renders it with `helm template`; `values-uat.yaml` and `values-prd.yaml` hold the address of each environment |
| `tests/` | Rule tests (including 2,000 random runs), server tests and the integration test |

## Where the demo differs from the paper test

- A message to another officer is one of that event's choices, not 8 free words. Bold officers add their own habit.
- Choices that need you in person can't be sent as messages.
- Only 4 standing orders.
- Deck 31 flooding is a choice you make (seal it or open it), and deaths lead to a memorial event.
- An empty shift is skipped.

## Not in the demo

Combat, politics, saving, progression and sound.
