# essai-mod (throwaway, issue #120)

Checks, before the Eyepiece is designed, that a mod loads in a session started by
`claude remote-control --spawn same-dir` and draws on the terminal, the desktop Code tab and the
mobile app. It draws a band, a pane (band button or `/essai`), a `SessionMode` label, a
`PromptHint` tail, a link, a button that runs the `nebula` CLI, and toasts. Everything it sees
(session start, attached surfaces, each component drawn on each surface, each press) is written to
`~/.cache/nebula-essai-mod.json` of `dev`, so the results can be read from the server.

Not part of Nebula: removed from the server once the trial is over.
