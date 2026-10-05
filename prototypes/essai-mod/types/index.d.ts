export type LastRun = { text: string; preview: string | null }

declare module 'claude-code' {
  interface PluginState {
    'essai-mod': { lastRun: LastRun | null }
  }
}
