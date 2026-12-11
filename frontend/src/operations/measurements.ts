export function elapsedSeconds(start: string, end: number | string) {
  return Math.max(
    0,
    ((typeof end === 'number' ? end : Date.parse(end)) - Date.parse(start)) /
      1000,
  )
}

export function duration(seconds: number | null | undefined) {
  if (seconds == null) return '—'
  if (seconds < 60) return `${seconds.toFixed(1)} s`
  const whole = Math.floor(seconds)
  return `${Math.floor(whole / 60)}m ${whole % 60}s`
}
