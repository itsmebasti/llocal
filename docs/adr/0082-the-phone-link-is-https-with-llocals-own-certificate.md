# ADR-0082: The phone link is https with llocal's own certificate

- Date: 2026-11-04
- Status: Accepted

## Context

Phones reach llocal on port 7880 in the home network by the PC's address. Browsers allow the microphone only on a
secure address, so voice input (ADR-0081) did not work on the phone over plain http, and the access cookie and every
prompt crossed the Wi-Fi unencrypted. A public certificate cannot name a private address like 192.168.x.x. The user
asked for https on the phone.

## Decision

The phone port speaks https only. llocal makes its own certificate authority once and, at each start, a certificate
for the PC's current network address signed by it. Both are made with the openssl that comes with Git for Windows, which
llocal needs anyway. The authority's certificate is served without the access code, so the phone can install it once and
stop warning; without it, the browser warns once and the page still works. The access cookie is marked `Secure`.

## Rejected

- Plain http: no microphone on the phone, and everything readable on the Wi-Fi.
- A self-signed certificate without an authority: a new address from the router would mean a new warning and a new install.
- The `cryptography` package for making certificates: a new dependency for what Git's openssl already does.
- A browser flag on the phone that treats llocal's http address as secure: per phone, hidden, and still unencrypted.

## Consequences

- The phone link starts with https; links saved before stop working and are opened once again from "Phone link".
- A phone without llocal's certificate shows a warning the first time.
- llocal's start needs Git for Windows' openssl.
