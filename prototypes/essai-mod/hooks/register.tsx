import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { LastRun } from '../types'

const PANE = 'essai-pane'
const LOG = '/home/dev/.cache/nebula-essai-mod.json'
const NEBULA = '/usr/local/bin/nebula'

const lastRun = atom({ plugin: 'essai-mod', key: 'lastRun' } as const, null as LastRun | null)

const events: { at: number; what: string }[] = []
const once = new Set<string>()

async function note($: EngineInterface, what: string) {
  events.push({ at: await $.clock.now(), what })
  try {
    await $.fs.write(LOG, JSON.stringify(events, null, 1))
  } catch (error) {
    $.ui.log(`essai-mod: cannot write ${LOG}: ${String(error)}`)
  }
}

function noteOnce($: EngineInterface, what: string) {
  if (!once.has(what)) {
    once.add(what)
    void note($, what)
  }
}

async function runNebula($: EngineInterface, from: string) {
  const ran = await $.process.run([NEBULA, 'proto', 'list', '--json'])
  let text = `exit ${ran.exitCode}`
  let preview: string | null = null
  try {
    const list = JSON.parse(ran.stdout) as { protos: { name: string; previews: { url: string }[] }[] }
    text = `${list.protos.length} Protos (${list.protos.map(p => p.name).join(', ')})`
    preview = list.protos.flatMap(p => p.previews).map(p => p.url)[0] ?? null
  } catch {
    text = `exit ${ran.exitCode}: ${ran.stderr.slice(0, 120)}`
  }
  await update($, lastRun, () => ({ text, preview }))
  $.ui.toast(`essai-mod: ${text}`)
  await note($, `press run from ${from}: ${text}`)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'essai', description: 'Open the pane of the #120 trial mod' })
    const surfaces = await $.session.surfaces()
    await note($, `session.start cwd=${await $.session.cwd()} surfaces=${surfaces.join(',') || 'none'}`)
    return next(e)
  })

  on('session.attach', async ($, e, next) => {
    await note($, `attach ${e.surface} ${e.clientId} fullscreen=${String(e.viewport?.isFullscreen)}`)
    $.ui.toast(`essai-mod: ${e.surface} attached`)
    return next(e)
  })

  on('command.run', { command: 'essai' }, async ($, e) => {
    await $.ui.open({ id: PANE, title: 'Essai #120' })
    await note($, 'command /essai')
    return { text: 'Essai pane opened.' }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e) => {
    noteOnce($, `render AbovePrompt on ${e.surface} columns=${e.viewport?.columns}`)
    const { Box, Text, Button } = $.ui.resolve(e)
    const last = await read($, lastRun)
    return (
      <Box>
        <Text>● Nebula (essai #120) · {e.surface} · {last ? last.text : 'no run yet'} </Text>
        <Button
          key="open"
          label="Open pane"
          onPress={async () => {
            await $.ui.open({ id: PANE, title: 'Essai #120' })
            await note($, `press open from ${e.surface}`)
          }}
        />
        <Button key="run" label="Run nebula" onPress={() => runNebula($, e.surface)} />
      </Box>
    )
  })

  on('ui.render', { component: 'SessionMode' }, ($, e, next) => {
    noteOnce($, `render SessionMode on ${e.surface}`)
    return next({ ...e, props: { ...e.props, modes: [...e.props.modes, 'essai CPU 12 %'] } })
  })

  on('ui.render', { component: 'PromptHint' }, ($, e, next) => {
    noteOnce($, `render PromptHint on ${e.surface}`)
    return next({ ...e, props: { ...e.props, tail: 'essai-tail' } })
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    noteOnce($, `render Pane on ${e.surface} fullscreen=${String(e.viewport?.isFullscreen)}`)
    const { Box, Text, Button, Link } = $.ui.resolve(e)
    const last = await read($, lastRun)
    return (
      <Box flexDirection="column">
        <Text bold>Essai #120 on {e.surface}</Text>
        <Text>Last run: {last ? last.text : 'none (press Run nebula)'}</Text>
        {last?.preview ? <Link href={last.preview} label={`Preview: ${last.preview}`} /> : <Text dimColor>No Preview found yet.</Text>}
        <Link href="https://example.com/" label="Plain link: example.com" />
        <Button key="pane-run" label="Run nebula" onPress={() => runNebula($, `${e.surface} pane`)} />
        <Button
          key="toast"
          label="Toast"
          onPress={async () => {
            $.ui.toast(`essai-mod: toast from ${e.surface}`)
            await note($, `press toast from ${e.surface}`)
          }}
        />
      </Box>
    )
  })
}
