# The Observatory

The web application that supervises and drives Nebula, on `nebula.<your-domain>`, for your Devices
only (ADR 0016, ADR 0017). A Vue 3 interface (shadcn-vue, Tailwind) and a Hono server in TypeScript;
every action goes through the `nebula` CLI.

npm never runs on the Mac: everything below runs in a throwaway container of the image the server
builds with, through `scripts/observatory-npm.sh`.

```bash
scripts/observatory-npm.sh run check   # types, tests (Vitest) and build
scripts/observatory-npm.sh run demo    # demo mode, on http://localhost:5173
```

## The sync of the Guests

The Guests (ADR 0020) live in a state file on the server, `~/.config/nebula/guests.json` of `dev`,
backed up by restic. `server/sync-guests.ts`, bundled into `sync-guests.mjs`, syncs it with Cloudflare
Access: one application per shared Proto, with every hostname of its Previews, carrying the policy of
the owner and a policy of the Guests of that Proto. It only touches objects named `Nebula Proto: …`
and `Nebula Proto guests: …`, and the emails of the policy `Nebula guests, MFA enrollment`. A Guest
removed or cut at the end of its access leaves the policies, then its sessions end, then it leaves the
Zero Trust organization.

The Observatory changes that file: its page Guests invites a Guest, extends its access, changes its
Protos or removes it, and the tab Sharing of a Proto adds or takes off its Guests and sets "Require
MFA of the Guests". Each action is checked by the server (never the email of the owner, nor what is no
email; only Protos that exist), written in Activity, then starts the sync. It writes the file through
`nebula guests write`, only over the file it read, under the lock `nebula proto delete` takes to take
a deleted Proto out of the Guests: a change made meanwhile is read again, never lost. The overview
alerts on the Guests whose access ended while they still have Protos.

The sync runs as the user unit `nebula-guests-sync.service`: every 5 minutes on its timer, after each
action of the Observatory on the Guests, and after `nebula proto expose`, `unexpose` and `delete`,
which only start the unit. A failure is written in
Activity and alerts the phone, then again once a day while it lasts. The tests run it against a fake
API of Cloudflare (`test/fake-cloudflare.ts`).

## Demo mode

`run demo` starts the real server of the Observatory (`createApp`) and the development server of
Vite in one process, published on the loopback of the Mac only (`127.0.0.1:5173`). It prints the
password of the demo (`nebula-demo`). The interface reloads at each change of its sources.

The server runs on two stand-ins, in `demo/`:

- a **demo `nebula` CLI** (`demo/nebula.ts`), which answers the same commands with the same JSON and
  refusals as the real one, from sample data covering every state (a Proto stopped, partial or that
  Docker Compose cannot read, several Previews, Pulses failed, skipped or timed out, Pulsars paused,
  orphan volumes, failed actions in Activity, Guests expired or for good). The Guests live in their
  own state file, which the server of the demo writes as on Nebula; no sync runs, since the demo has
  no Cloudflare. Its actions change that data: a Proto started runs, a
  Pulsar created shows, a Pulse run now appears;
- **demo metrics**, which move every 5 seconds, over a history of 7 days filled at the start.

Everything lives in a temporary folder, forgotten when the demo stops (Ctrl-C). The demo never enters
a build: neither the interface nor the bundled server imports it, and the `observatory` role does not
copy `demo/` to the server.

## Languages

The interface is written in English, then translated into French, Spanish and German (ADR 0019):
`src/i18n/en.ts` is the source, and `fr.ts`, `es.ts` and `de.ts` have exactly the same keys, which
`test/locales.test.ts` checks. The Observatory opens in the language of the browser among the four,
English otherwise; the language chosen in the top bar is kept on the Device. Dates, numbers, sizes
and durations follow it.

The names of the platform (Proto, Preview, Pulsar, Pulse, Nursery, First Light) stay the
same in every language; Activity and Guest, common words, are translated. What comes from the server or the
CLI (error messages, logs, reports of the Pulses) stays as it was written.
