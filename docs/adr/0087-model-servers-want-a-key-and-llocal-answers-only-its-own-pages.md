# ADR-0087: The model servers want a key, and llocal answers only its own pages

- Date: 2026-11-16
- Status: Accepted

## Context

llocal, llama-swap and the llama.cpp servers listen on 127.0.0.1 only, but a web page open in the browser can still send
requests there. Checked on 2026-11-16: llama-swap answered every origin with `Access-Control-Allow-Origin: *`, so a page
could use the models and read the answers; llama.cpp echoed any origin; llocal sent no CORS headers but took any POST,
because a browser sends a `text/plain` POST without asking first. Restricting llama-swap's CORS stopped the reading, but a
blind `text/plain` POST still reached a model. Strata and ComfyUI already refuse requests from other sites themselves.

## Decision

- One key, `LLOCAL_API_KEY`, in the Windows user's environment (`api_key` in `app/config.py` makes it on first use and
  keeps it in `HKCU\Environment`, so other programs read it the same way). It is never written into a file llocal makes.
- Programs outside llocal get keys of their own in `models.yaml`'s `apiKeys`, llama-swap's own option, so each can be
  taken out alone; llocal puts its key first and hands the whole list to the llama.cpp servers too.
- llama-swap checks it (`apiKeys: ['${env.LLOCAL_API_KEY}', …]` in the generated `swap.yaml`) on every route, its own page
  included, and passes it on unchanged; the llama.cpp servers get the same key from `LLAMA_API_KEY` in llama-swap's
  environment, so it is not on their command lines.
- Everything llocal sends to llama-swap carries `Authorization: Bearer <key>` (`swap_headers`); the agent relay puts
  llocal's key in place of whatever key an agent sends, so agent sessions need no key of their own.
- llama-swap's CORS allows only its own page (`security.cors.allowedOrigins`).
- llocal and the phone's server refuse a request addressed to a host name other than `localhost` or an IP address (a
  site's name pointed at this PC), and anything but a GET sent from a page of another origin (`from_another_site`).

## Rejected

- A key only between llama-swap and llama.cpp, so clients need none: llama-swap adds keys only for remote peers, not for
  the servers it starts.
- CORS alone: it stops reading answers, not a blind POST that loads a model and burns the graphics card.
- The key in `settings.json` or in `swap.yaml`: programs outside llocal could not find it, and a file can be shared by
  mistake; the user's environment is where such programs look.
- A key on llocal's own server: its page, the phone and the agents' tool server would all need it, while refusing other
  sites' pages and host names closes the same hole.

## Consequences

- A program outside llocal sends the key: `Authorization: Bearer %LLOCAL_API_KEY%`, or OpenCode's `"apiKey":
  "{env:LLOCAL_API_KEY}"`; it reaches the models through llama-swap or a llama.cpp port alike.
- llama-swap's own page asks for the key.
- A program started before the key was made sees it only after it restarts.
