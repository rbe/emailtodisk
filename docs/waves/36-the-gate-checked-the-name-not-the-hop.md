# The gate checked the name, not the hop

Wave 36: the local-only gate already refused a non-loopback host; urllib
could still send a loopback POST through `HTTP_PROXY` or follow a 302 off
the machine. The opener now matches the verdict. Part of the development
log split described in [`docs/waves/README.md`](README.md).

---

The 22 August audit left the local-only gate as unknown, not clean
([§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)):
IPv6, punycode, a DNS name that would resolve to loopback, decimal/octal/hex
IP literals, `0.0.0.0`, userinfo@host, trailing dot, proxy and `OLLAMA_HOST`
env vars, redirects, and whether `openai_provider.py` has a gate and can be
selected from `config.json`. That list was not a product slice. It is the
constraint the rest of the pipeline is built on.

The hostname check was already fail-closed. Literal loopback
(`localhost`, `127.0.0.0/8`, `::1`, IPv4-mapped `::ffff:127.0.0.1`,
userinfo that still names a loopback host) is local. Decimal, octal, hex and
short IPv4 forms, `0.0.0.0`/`::`, a trailing dot, punycode, lookalikes, and
any DNS name — including one that would resolve to `127.0.0.1` — are not.
The check never looks the name up; `/etc/hosts` and split-DNS cannot launder
a remote host into the local set. Unparseable is not loopback ([bug 15](../bugs/llm.md)).
`openai` is in `PROVIDER_REGISTRY` and `llm.provider` will select it;
`create_provider` still refuses unless `allow_remote_providers` is set.
`OLLAMA_HOST` is the official client's variable; this pipeline does not
read it. `EMAIL_TO_DISK_LLM_HOST` is the setting that moves the host, and
it is still gated.

The hole was the hop. `urllib.request.urlopen` builds an opener that
honours `HTTP_PROXY` / `http_proxy`. A factory that had allowed
`http://127.0.0.1:11434` would POST the prompt — the mail — to the proxy,
intact. The same opener follows a 302. POST becomes GET and the body is
dropped, but that is still a hop the gate did not name. The "31 crafted
bypass attempts, all blocked" line in
[`docs/bugs/README.md`](../bugs/README.md) was the hostname check. It did
not cover this.

This wave does not rewrite the audit snapshot.

## What changed

`llm/transport.py` owns `is_loopback_host` and the HTTP hop. Ollama and
oMLX call `transport.urlopen`; they do not call `urllib.request.urlopen`.
The opener is private to the module — no `install_opener` — so the rest of
the process is untouched.

Env proxies are ignored. Passing `ProxyHandler({})` into `build_opener`
replaces the default env-proxy handler. An empty map has no `http_open`, so
the instance is not kept on the opener; the effect is no proxy handler at
all, which is the only setting that keeps a loopback POST from being
forwarded with its body intact. A test points `HTTP_PROXY` at a closed port
and still delivers the prompt to a local `ThreadingHTTPServer`. A contrast
test builds a default opener under the same env and shows it *would* have
routed `http` through that proxy.

A 30x is followed only when the target is still this machine (loopback to
loopback, even when the literal changes: `localhost` → `127.0.0.1`) or the
same hostname the request already named (the opted-in remote case). Anything
else raises `HTTPError` naming the refused URL.

[Bug 58](../bugs/llm.md) records the proxy/redirect leak. Tests live in
`tests/test_local_only_gate.py`.

The cost is one more module between the providers and the socket, and a
CPython quirk (empty `ProxyHandler` is not registered) that the tests pin
rather than paper over. No archive files. No model calls. No
`allow_remote_providers` change.

## What it deliberately left alone

- **The rest of [§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean).**
  Ollama/oMLX parity (the feature-25 asymmetry inventory), `chunking.py`
  overlap vs budget, `translator.py` (idempotency, translation-of-a-translation,
  pointing at its own output), bug 29's survivor (callers of
  `generate_structured` that still swallow a bad payload), OCR provenance,
  `.sidecars.json` merge under concurrency, and macOS case-folding / NFC-NFD
  collisions in attachment names. Those remain unknown, not clean.

- **Fail-closed host forms.** Decimal `2130706433`, octal/hex/short IPv4,
  `0.0.0.0`, a trailing dot, punycode: urllib might treat some of those as
  `127.0.0.1`; `ipaddress` does not, so the gate refuses. Write `127.0.0.1`.
  DNS is still never consulted.

- **[`allow_remote_providers`](../features/35-remote-models-on-explicit-request.md).**
  Still default false. Still a construction-time error, not a warning.
  `config.json` still cannot open the gate by naming `openai`. Feature 35
  is held — it amends a hard rule; the owner's call. When it ships, the hop
  tests stay: the gate opens only on the explicit path, and the opener still
  refuses a redirect off the named host.

- **No global opener.** `urllib.request.urlopen` in the rest of the process
  is unchanged. The providers go through `transport.urlopen`.

- **14b / [feature 29](../features/29-naming-what-this-became.md)** stay last.
  The rename pass migrates a live archive.

- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.

There is no queued next product slice. Remaining unbuilt product is 14b, then
[feature 29](../features/29-naming-what-this-became.md) (last). Feature 35 is
held. Remaining §7.4 items are still the audit-spine; the gate re-attack is
this wave.
